"""Qué caracteres hay en el teclado de un escritorio Wayland.

El escritorio solo escribe los que están en su distribución, y sin avisar de los que se salta. Aquí se le
pregunta cuál es, como haría cualquier ventana, para poder formar las letras con tilde a partir de la tecla
de la tilde y la letra.
"""
import array
import ctypes
import logging
import mmap
import os
import socket
import struct
import unicodedata

log = logging.getLogger("teclas")
WAIT_SECONDS = 2
DISPLAY, REGISTRY, SEAT, KEYBOARD = 1, 2, 3, 4
HAS_KEYBOARD = 2
# Tilde suelta de Unicode: tecla muerta que la pone.
DEAD = {0x0300: 0xFE50, 0x0301: 0xFE51, 0x0302: 0xFE52, 0x0303: 0xFE53, 0x0304: 0xFE54, 0x0306: 0xFE55,
        0x0307: 0xFE56, 0x0308: 0xFE57, 0x030A: 0xFE58, 0x030B: 0xFE59, 0x030C: 0xFE5A, 0x0327: 0xFE5B,
        0x0328: 0xFE5C}
SPACED = {"´": 0xFE51, "`": 0xFE50, "^": 0xFE52, "~": 0xFE53, "¨": 0xFE57}  # tecla muerta y espacio


def _string(text):
    raw = text.encode() + b"\0"
    return struct.pack("<I", len(raw)) + raw + bytes(-len(raw) % 4)


def read_keymap():
    """Descripción XKB del teclado, o None si no se puede saber."""
    name = os.environ.get("WAYLAND_DISPLAY") or "wayland-0"
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), name)  # si `name` es una ruta, vale esa
    descriptors = array.array("i")
    with socket.socket(socket.AF_UNIX) as link:
        link.settimeout(WAIT_SECONDS)
        link.connect(path)

        def send(target, opcode, body):
            link.sendall(struct.pack("<II", target, (8 + len(body)) << 16 | opcode) + body)

        send(DISPLAY, 1, struct.pack("<I", REGISTRY))
        pending = b""
        try:
            while True:
                data, extra, *_ = link.recvmsg(65536, socket.CMSG_SPACE(16))
                if not data:
                    return None
                for level, kind, value in extra:
                    if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                        descriptors.frombytes(value[:len(value) // 4 * 4])
                pending += data
                while len(pending) >= 8:
                    source, size = struct.unpack_from("<II", pending)
                    opcode, size = size & 0xFFFF, size >> 16
                    if size < 8 or len(pending) < size:
                        break
                    body, pending = pending[8:size], pending[size:]
                    if source == REGISTRY and opcode == 0:
                        number, length = struct.unpack_from("<II", body)
                        if body[8:8 + length - 1] == b"wl_seat":
                            send(REGISTRY, 0, struct.pack("<I", number) + _string("wl_seat")
                                 + struct.pack("<II", 1, SEAT))
                    elif source == SEAT and opcode == 0 and struct.unpack_from("<I", body)[0] & HAS_KEYBOARD:
                        send(SEAT, 1, struct.pack("<I", KEYBOARD))
                    elif source == KEYBOARD and opcode == 0 and descriptors:
                        length = struct.unpack_from("<II", body)[1]
                        with mmap.mmap(descriptors[0], length, mmap.MAP_PRIVATE, mmap.PROT_READ) as memory:
                            return memory[:].rstrip(b"\0")
                    elif source == DISPLAY and opcode == 0:
                        return None
        except TimeoutError:
            return None
        finally:
            for descriptor in descriptors:
                os.close(descriptor)


def places(keymap):
    """Dónde está cada símbolo: {símbolo: {distribución: [(código físico, nivel), ...]}}.

    Niveles: 0 la tecla sola, 1 con Mayús, 2 con AltGr y 3 con las dos.
    """
    lib = ctypes.CDLL("libxkbcommon.so.0")
    pointer, number, symbols = ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)
    for name, result, *arguments in (
            ("xkb_context_new", pointer, ctypes.c_int),
            ("xkb_keymap_new_from_string", pointer, pointer, ctypes.c_char_p, ctypes.c_int, ctypes.c_int),
            ("xkb_keymap_min_keycode", number, pointer),
            ("xkb_keymap_max_keycode", number, pointer),
            ("xkb_keymap_num_layouts_for_key", number, pointer, number),
            ("xkb_keymap_num_levels_for_key", number, pointer, number, number),
            ("xkb_keymap_key_get_syms_by_level", ctypes.c_int, pointer, number, number, number,
             ctypes.POINTER(symbols)),
            ("xkb_keymap_unref", None, pointer),
            ("xkb_context_unref", None, pointer)):
        function = getattr(lib, name)
        function.restype, function.argtypes = result, arguments
    found = {}
    context = lib.xkb_context_new(0)
    try:
        handle = context and lib.xkb_keymap_new_from_string(context, keymap, 1, 0)
        if not handle:
            return found
        for key in range(lib.xkb_keymap_min_keycode(handle), lib.xkb_keymap_max_keycode(handle) + 1):
            for layout in range(lib.xkb_keymap_num_layouts_for_key(handle, key)):
                for level in range(min(4, lib.xkb_keymap_num_levels_for_key(handle, key, layout))):
                    values = symbols()
                    for n in range(lib.xkb_keymap_key_get_syms_by_level(
                            handle, key, layout, level, ctypes.byref(values))):
                        found.setdefault(values[n], {}).setdefault(layout, []).append((key - 8, level))
        lib.xkb_keymap_unref(handle)
    finally:
        if context:
            lib.xkb_context_unref(context)
    return found


def available():
    """places() del teclado en uso; vacío si no se sabe."""
    try:
        keymap = read_keymap()
        found = places(keymap) if keymap else {}
    except (OSError, AttributeError, struct.error, ValueError) as exc:
        log.info("no se sabe qué teclado hay: %s", exc)
        return {}
    log.info("teclado con %d símbolos", len(found))
    return found


def _strokes(symbol, keys):
    """Cómo pulsar una tecla: [(símbolo, 0)] o [(código físico, nivel)]; vacío si no está en el teclado."""
    for layout, places in keys.get(symbol, {}).items():
        # GNOME elige el primer sitio donde aparece, pero no sabe pulsar Mayús y AltGr a la vez: con el
        # teclado español, «>» saldría como «x». En esos casos se le dice qué tecla es.
        if places[0][1] > 2:
            return [(*min(places, key=lambda place: place[1]), True)]
    return [(symbol, 0, False)] if symbol in keys else []


def spell(char, keysym, keys):
    """Pulsaciones para escribir `char`: (número, nivel, si el número es de una tecla física)."""
    direct = keysym(char)
    if found := _strokes(direct, keys):
        return found
    if char in SPACED:
        parts = [SPACED[char], 0x20]
    else:
        base, *marks = unicodedata.normalize("NFD", char)
        parts = [DEAD.get(ord(marks[0])), keysym(base)] if len(marks) == 1 else [None]
    strokes = [_strokes(part, keys) for part in parts]
    return sum(strokes, []) if all(strokes) else [(direct, 0, False)]
