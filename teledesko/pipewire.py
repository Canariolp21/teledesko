"""Imagen de la pantalla en Wayland: el escritorio la entrega por PipeWire.

Usa la biblioteca del sistema, que está siempre donde hay Wayland. Solo pide imágenes en memoria normal,
sin compartir la de la tarjeta gráfica, para que funcione con cualquier controlador.
"""
import ctypes
import logging
import struct
import threading
from ctypes import (CFUNCTYPE, POINTER, Structure, c_char_p, c_int, c_int32, c_int64, c_uint32, c_uint64, c_void_p,
                    cast, string_at)

import numpy as np

log = logging.getLogger("pipewire")
# Números de las cabeceras de PipeWire (spa/utils/type.h, spa/param/*.h).
ID, INT, RECTANGLE, FRACTION, OBJECT, CHOICE = 3, 4, 10, 11, 15, 19
RANGE, ENUM, FLAGS = 1, 3, 4
FORMAT_OBJECT, BUFFERS_OBJECT, META_OBJECT = 0x40003, 0x40004, 0x40005
ENUM_FORMAT, FORMAT, BUFFERS, META = 3, 4, 5, 6
MEDIA_TYPE, MEDIA_SUBTYPE, VIDEO_FORMAT, VIDEO_SIZE, VIDEO_RATE = 1, 2, 0x20001, 0x20003, 0x20004
VIDEO, RAW = 2, 1
RGBX, BGRX, RGBA, BGRA = 7, 8, 11, 12
MEM_PTR, MEM_FD = 1, 2
META_CURSOR, CURSOR_SIZE, CURSOR_BITMAP = 5, 28, 20
CORRUPTED = 1
INPUT, AUTOCONNECT, MAP_BUFFERS = 0, 1, 4
ERROR, UNCONNECTED = -1, 0
MAX_SIDE = 16384


class Chunk(Structure):
    _fields_ = [("offset", c_uint32), ("size", c_uint32), ("stride", c_int32), ("flags", c_int32)]


class Data(Structure):
    _fields_ = [("type", c_uint32), ("flags", c_uint32), ("fd", c_int64), ("offset", c_uint32),
                ("size", c_uint32), ("data", c_void_p), ("chunk", POINTER(Chunk))]


class Meta(Structure):
    _fields_ = [("type", c_uint32), ("size", c_uint32), ("data", c_void_p)]


class SpaBuffer(Structure):
    _fields_ = [("metas", c_uint32), ("datas", c_uint32), ("meta", POINTER(Meta)), ("data", POINTER(Data))]


class Buffer(Structure):
    _fields_ = [("buffer", POINTER(SpaBuffer))]


class Hook(Structure):
    _fields_ = [("private", c_void_p * 8)]


StateChanged = CFUNCTYPE(None, c_void_p, c_int, c_int, c_char_p)
ParamChanged = CFUNCTYPE(None, c_void_p, c_uint32, c_void_p)
Process = CFUNCTYPE(None, c_void_p)


class Events(Structure):
    _fields_ = [("version", c_uint32), ("destroy", c_void_p), ("state_changed", StateChanged),
                ("control_info", c_void_p), ("io_changed", c_void_p), ("param_changed", ParamChanged),
                ("add_buffer", c_void_p), ("remove_buffer", c_void_p), ("process", Process),
                ("drained", c_void_p), ("command", c_void_p), ("trigger_done", c_void_p)]


# --- formato binario con el que se negocia ---

def pod(kind, body):
    return struct.pack("<II", len(body), kind) + body + bytes(-len(body) % 8)


def number(kind, *values):
    return pod(kind, struct.pack(f"<{len(values)}I", *values))


def choice(how, kind, *values):
    """`values` son tuplas; la primera es la preferida."""
    size = 4 * len(values[0])
    body = b"".join(struct.pack(f"<{len(v)}I", *v) for v in values)
    return pod(CHOICE, struct.pack("<IIII", how, 0, size, kind) + body)


def build(kind, param, **properties):
    body = struct.pack("<II", kind, param)
    for key, value in properties.items():
        body += struct.pack("<II", int(key[1:], 16), 0) + value
    return pod(OBJECT, body)


def properties(raw):
    """Valores de un objeto recibido, sin los que son listas de opciones."""
    size, kind = struct.unpack_from("<II", raw)
    result, position, end = {}, 16, min(8 + size, len(raw))
    while kind == OBJECT and position + 16 <= end:
        key, _, length, value_kind = struct.unpack_from("<IIII", raw, position)
        if length > end - position - 16:
            break
        value = raw[position + 16:position + 16 + length]
        if value_kind == CHOICE:  # ya elegido, puede venir todavía envuelto: vale el primero
            length, value = length, value[16:16 + struct.unpack_from("<I", value, 8)[0]]
        if len(value) % 4 == 0:
            result[key] = struct.unpack(f"<{len(value) // 4}I", value)
        position += 16 + length + (-length % 8)
    return result


WANTED = build(
    FORMAT_OBJECT, ENUM_FORMAT, x1=number(ID, VIDEO), x2=number(ID, RAW),
    x20001=choice(ENUM, ID, *((f,) for f in (BGRX, BGRX, BGRA, RGBX, RGBA))),
    x20003=choice(RANGE, RECTANGLE, (1920, 1080), (1, 1), (MAX_SIDE, MAX_SIDE)),
    x20004=choice(RANGE, FRACTION, (60, 1), (0, 1), (240, 1)))
MEMORY = build(BUFFERS_OBJECT, BUFFERS, x1=choice(RANGE, INT, (4,), (2,), (8,)),
               x6=choice(FLAGS, INT, (1 << MEM_PTR | 1 << MEM_FD,)))
CURSOR = build(META_OBJECT, META, x1=number(ID, META_CURSOR),
               x2=choice(RANGE, INT, (CURSOR_SIZE + CURSOR_BITMAP + 64 * 64 * 4,), (CURSOR_SIZE,),
                         (CURSOR_SIZE + CURSOR_BITMAP + 1024 * 1024 * 4,)))

_library = None


def library():
    global _library
    if _library is None:
        found = ctypes.CDLL("libpipewire-0.3.so.0", use_errno=True)
        for name, result, *arguments in (
                ("pw_init", None, c_void_p, c_void_p),
                ("pw_thread_loop_new", c_void_p, c_char_p, c_void_p),
                ("pw_thread_loop_get_loop", c_void_p, c_void_p),
                ("pw_thread_loop_start", c_int, c_void_p),
                ("pw_thread_loop_stop", None, c_void_p),
                ("pw_thread_loop_lock", None, c_void_p),
                ("pw_thread_loop_unlock", None, c_void_p),
                ("pw_thread_loop_destroy", None, c_void_p),
                ("pw_context_new", c_void_p, c_void_p, c_void_p, ctypes.c_size_t),
                ("pw_context_connect_fd", c_void_p, c_void_p, c_int, c_void_p, ctypes.c_size_t),
                ("pw_context_destroy", None, c_void_p),
                ("pw_properties_new_string", c_void_p, c_char_p),
                ("pw_stream_new", c_void_p, c_void_p, c_char_p, c_void_p),
                ("pw_stream_add_listener", None, c_void_p, POINTER(Hook), POINTER(Events), c_void_p),
                ("pw_stream_connect", c_int, c_void_p, c_int, c_uint32, c_int, POINTER(c_void_p), c_uint32),
                ("pw_stream_update_params", c_int, c_void_p, POINTER(c_void_p), c_uint32),
                ("pw_stream_dequeue_buffer", POINTER(Buffer), c_void_p),
                ("pw_stream_queue_buffer", c_int, c_void_p, POINTER(Buffer)),
                ("pw_stream_destroy", None, c_void_p)):
            function = getattr(found, name)
            function.restype, function.argtypes = result, arguments
        found.pw_init(None, None)
        _library = found
    return _library


def _pointers(*pods):
    """Lista de punteros a `pods`, con los datos alineados. Hay que guardar ambas cosas mientras se usen."""
    kept = [(c_uint64 * ((len(p) + 7) // 8)).from_buffer_copy(p) for p in pods]
    return (c_void_p * len(kept))(*(cast(k, c_void_p) for k in kept)), kept


class Stream:
    """Una pantalla. `take()` da la última imagen y `cursor` es la posición del puntero en ella."""

    def __init__(self, owner, node):
        self.owner, self.node = owner, node
        self.size = self.format = None
        self.cursor = None
        self.error = ""
        self._frame, self._count, self._taken = None, 0, 0
        self._ready = threading.Condition()
        lib = library()
        self._stream = lib.pw_stream_new(
            owner.core, b"Teledesko", lib.pw_properties_new_string(
                b"media.type=Video media.category=Capture media.role=Screen"))
        if not self._stream:
            raise OSError("PipeWire no abre la pantalla")
        self._hook = Hook()
        # Se guardan en el objeto: PipeWire los usa hasta que se cierra.
        self._events = Events(version=2, state_changed=StateChanged(self._on_state),
                              param_changed=ParamChanged(self._on_param), process=Process(self._on_process))
        lib.pw_stream_add_listener(self._stream, self._hook, self._events, None)
        wanted, self._kept = _pointers(WANTED)
        if lib.pw_stream_connect(self._stream, INPUT, node, AUTOCONNECT | MAP_BUFFERS, wanted, 1) < 0:
            raise OSError("PipeWire no conecta con la pantalla")

    # Estas tres las llama el hilo de PipeWire.
    def _on_state(self, _, old, new, error):
        log.info("pantalla %d: estado %d", self.node, new)
        if new == ERROR or new == UNCONNECTED and old > 0:
            with self._ready:
                self.error = (error or b"cerrada").decode("utf-8", "replace")
                self._ready.notify_all()

    def _on_param(self, _, kind, param):
        if kind != FORMAT or not param:
            return
        try:
            size = struct.unpack("<I", string_at(param, 4))[0]
            values = properties(string_at(param, 8 + min(size, 4096)))
            self.size, self.format = values[VIDEO_SIZE], values[VIDEO_FORMAT][0]
            log.info("pantalla %d: %dx%d, formato %d", self.node, *self.size, self.format)
            wanted, self._kept = _pointers(MEMORY, CURSOR)
            library().pw_stream_update_params(self._stream, wanted, 2)
        except Exception:
            log.exception("formato no válido")

    def _on_process(self, _):
        lib, newest = library(), None
        try:
            while buffer := lib.pw_stream_dequeue_buffer(self._stream):
                self._read_cursor(buffer.contents.buffer.contents)
                if self._has_image(buffer.contents.buffer.contents):
                    if newest:
                        lib.pw_stream_queue_buffer(self._stream, newest)
                    newest = buffer
                else:
                    lib.pw_stream_queue_buffer(self._stream, buffer)
            if newest:
                self._read_image(newest.contents.buffer.contents)
        except Exception:
            log.exception("imagen no válida")
        finally:
            if newest:
                lib.pw_stream_queue_buffer(self._stream, newest)

    @staticmethod
    def _has_image(buffer):
        if not buffer.datas:
            return False
        data = buffer.data[0]
        return bool(data.data and data.chunk) and data.chunk[0].size > 0 and not data.chunk[0].flags & CORRUPTED

    def _read_image(self, buffer):
        data = buffer.data[0]
        width, height = self.size
        chunk, row = data.chunk[0], width * 4
        stride = chunk.stride or row
        offset = chunk.offset % data.size if data.size else 0
        if stride < row or offset + stride * (height - 1) + row > data.size:
            return
        raw = np.ctypeslib.as_array(cast(data.data + offset, POINTER(ctypes.c_uint8)),
                                    (stride * (height - 1) + row,))
        lines = np.lib.stride_tricks.as_strided(raw, (height, row), (stride, 1), writeable=False)
        image = lines.reshape(height, width, 4) if stride == row else np.ascontiguousarray(lines).reshape(
            height, width, 4)
        # Copia: la memoria se devuelve enseguida al escritorio.
        image = image[:, :, [2, 1, 0, 3]] if self.format in (RGBX, RGBA) else image.copy()
        with self._ready:
            self._frame = image
            self._count += 1
            self._ready.notify_all()

    def _read_cursor(self, buffer):
        for n in range(buffer.metas):
            meta = buffer.meta[n]
            if meta.type == META_CURSOR and meta.size >= CURSOR_SIZE and meta.data:
                shown, _, x, y = struct.unpack("<IIii", string_at(meta.data, 16))
                if shown:
                    self.cursor = x, y

    # El resto, cualquier hilo.
    def take(self, wait=0.0):
        """La última imagen, o None si no ha cambiado desde la vez anterior."""
        with self._ready:
            if self._count == self._taken and not self.error and wait:
                self._ready.wait_for(lambda: self._count != self._taken or self.error, wait)
            if self.error:
                raise OSError(f"PipeWire: {self.error}")
            if self._count == self._taken:
                return None
            self._taken = self._count
            return self._frame

    def latest(self, wait=3.0):
        """La última imagen aunque ya se haya visto."""
        with self._ready:
            self._ready.wait_for(lambda: self._count or self.error, wait)
            if self._frame is None:
                raise OSError("no ha llegado ninguna imagen")
            return self._frame

    def restart(self):
        """Para que take() vuelva a dar la imagen actual."""
        with self._ready:
            self._taken = -1 if self._count else 0


class Connection:
    """Conexión con PipeWire a través del permiso que ha dado el portal."""

    def __init__(self, fd, nodes):
        lib = library()
        self.streams, self.core, self._context = {}, None, None
        self._loop = lib.pw_thread_loop_new(b"teledesko", None)
        try:
            self._context = lib.pw_context_new(lib.pw_thread_loop_get_loop(self._loop), None, 0)
            if not self._context or lib.pw_thread_loop_start(self._loop) < 0:
                raise OSError("PipeWire no arranca")
            lib.pw_thread_loop_lock(self._loop)
            try:
                self.core = lib.pw_context_connect_fd(self._context, fd, None, 0)  # se queda con el fd
                if not self.core:
                    raise OSError("PipeWire no responde")
                for node in nodes:
                    self.streams[node] = Stream(self, node)
            finally:
                lib.pw_thread_loop_unlock(self._loop)
        except BaseException:
            self.close()
            raise

    def close(self):
        lib = library()
        if not self._loop:
            return
        lib.pw_thread_loop_stop(self._loop)  # desde aquí ya no hay avisos
        for stream in self.streams.values():
            lib.pw_stream_destroy(stream._stream)
            stream._stream = None
        if self._context:
            lib.pw_context_destroy(self._context)
        lib.pw_thread_loop_destroy(self._loop)
        self._loop = None
