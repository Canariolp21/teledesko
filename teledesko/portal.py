"""Ver y controlar un escritorio Wayland.

Wayland no deja que un programa mire la pantalla ni mueva el ratón por su cuenta: hay que pedírselo al
portal del escritorio (xdg-desktop-portal), que pregunta a la persona. Con su permiso, la imagen llega por
PipeWire y el ratón y el teclado se manejan con mensajes. El portal da una clave para no preguntar otra vez.
"""
import ctypes
import logging
import secrets
import socket
import threading
import time

from jeepney import (DBusAddress, HeaderFields, MatchRule, MessageType, Properties, message_bus,
                     new_method_call)
from jeepney.io.blocking import open_dbus_connection

from . import teclas_wayland
from .pipewire import Connection

log = logging.getLogger("portal")
BUS, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
CONTROL, SCREEN = "org.freedesktop.portal.RemoteDesktop", "org.freedesktop.portal.ScreenCast"
REQUEST, SESSION = "org.freedesktop.portal.Request", "org.freedesktop.portal.Session"
KEYBOARD, POINTER = 1, 2
MONITORS = 1
CURSOR_HIDDEN, CURSOR_DRAWN, CURSOR_DATA = 1, 2, 4
UNTIL_REVOKED = 2
ANSWER_SECONDS = 180  # lo que se espera a que la persona conteste
CALL_SECONDS = 25
REPLY_SECONDS = 1


class NotAllowed(Exception):
    """La persona no ha dado permiso, o este escritorio no lo permite."""


class Desktop:
    """Un permiso concedido, con sus pantallas. on_closed() avisa si la persona lo retira."""

    def __init__(self, token="", on_closed=lambda: None):
        self.on_closed = on_closed
        self.token = token
        self.monitors, self.streams, self.connection = [], {}, None
        self.control = False
        self._session, self._closed = None, False
        self._waiting, self._answered = 0, threading.Event()
        self._lock = threading.Lock()
        self._bus = open_dbus_connection("SESSION", enable_fds=True)
        try:
            self._open()
        except BaseException:
            self.close()
            raise
        threading.Thread(target=self._listen, daemon=True).start()

    # --- mensajes ---
    def _call(self, interface, method, signature="", *body):
        message = new_method_call(DBusAddress(PATH, BUS, interface), method, signature or None, body)
        reply = self._bus.send_and_get_reply(message, timeout=CALL_SECONDS)
        if reply.header.message_type is MessageType.error:
            raise NotAllowed(f"{method}: {reply.header.fields.get(HeaderFields.error_name)} {reply.body}")
        return reply

    def _ask(self, interface, method, signature, *body, **options):
        """Llamada que termina con una señal, cuando el portal o la persona contestan."""
        token = "teledesko" + secrets.token_hex(8)
        sender = self._bus.unique_name[1:].replace(".", "_")
        path = f"{PATH}/request/{sender}/{token}"
        rule = MatchRule(type="signal", interface=REQUEST, member="Response", path=path)
        options["handle_token"] = ("s", token)
        with self._bus.filter(rule) as answers:
            self._bus.send_and_get_reply(message_bus.AddMatch(rule), timeout=CALL_SECONDS)
            self._call(interface, method, signature, *body, options)
            code, results = self._bus.recv_until_filtered(answers, timeout=ANSWER_SECONDS).body
        if code:
            raise NotAllowed(f"{method}: {'cancelado' if code == 1 else 'terminado'}")
        return {key: value for key, (_, value) in results.items()}

    def _property(self, interface, name, default):
        reply = self._bus.send_and_get_reply(
            Properties(DBusAddress(PATH, BUS, interface)).get(name), timeout=CALL_SECONDS)
        return default if reply.header.message_type is MessageType.error else reply.body[0][1]

    # --- permiso ---
    def _open(self):
        devices = self._property(CONTROL, "AvailableDeviceTypes", 0) & (KEYBOARD | POINTER)
        # Algunos escritorios solo dejan ver la pantalla.
        main = CONTROL if devices else SCREEN
        opened = self._ask(main, "CreateSession", "a{sv}",
                           session_handle_token=("s", "teledesko" + secrets.token_hex(8)))
        self._session = opened["session_handle"]
        remember = {}
        if self._property(main, "version", 1) >= (2 if devices else 4):
            remember["persist_mode"] = ("u", UNTIL_REVOKED)
            if self.token:
                remember["restore_token"] = ("s", self.token)
        if devices:
            self._ask(CONTROL, "SelectDevices", "oa{sv}", self._session, types=("u", devices), **remember)
            remember = {}
        cursors = self._property(SCREEN, "AvailableCursorModes", CURSOR_HIDDEN)
        cursor = CURSOR_DATA if cursors & CURSOR_DATA else CURSOR_DRAWN if cursors & CURSOR_DRAWN else CURSOR_HIDDEN
        self._ask(SCREEN, "SelectSources", "oa{sv}", self._session, types=("u", MONITORS), multiple=("b", True),
                  cursor_mode=("u", cursor), **remember)
        result = self._ask(main, "Start", "osa{sv}", self._session, "")
        self.control = result.get("devices", 0) & (KEYBOARD | POINTER) == KEYBOARD | POINTER
        # Sin permiso para el ratón, que es un interruptor aparte, no se guarda: así se puede dar otra vez.
        self.token = result.get("restore_token", "") if self.control or not devices else ""
        streams = result.get("streams") or []
        if not streams:
            raise NotAllowed("no se ha compartido ninguna pantalla")
        reply = self._call(SCREEN, "OpenPipeWireRemote", "oa{sv}", self._session, {})
        self.connection = Connection(reply.body[0].to_raw_fd(), [node for node, _ in streams])
        self.streams = self.connection.streams
        self._describe(streams)
        log.info("permiso concedido: %d pantallas, control: %s", len(self.monitors), self.control)

    def _describe(self, streams):
        for node, details in streams:
            stream = self.streams[node]
            height, width = stream.latest(10).shape[:2]
            # Con la pantalla ampliada, las coordenadas del ratón van sin ampliar.
            size = details.get("size", (0, (width, height)))[1]
            left, top = details.get("position", (0, (0, 0)))[1]
            self.monitors.append(dict(left=left, top=top, width=size[0], height=size[1], node=node))
        self.monitors.sort(key=lambda m: (m["left"], m["top"]))

    def _listen(self):
        rule = MatchRule(type="signal", interface=SESSION, member="Closed", path=self._session)
        try:
            self._send(message_bus.AddMatch(rule))
            while not self._closed:
                message = self._bus.receive()
                if message.header.fields.get(HeaderFields.reply_serial) == self._waiting:
                    self._answered.set()
                if rule.matches(message):
                    log.info("se ha retirado el permiso")
                    self.close()
                    self.on_closed()
                    return
        except Exception as exc:  # al cerrar la conexión desde otro hilo falla de varias formas
            if not self._closed:
                log.warning("sin contacto con el portal: %s", exc)

    # --- ratón y teclado ---
    def _send(self, message, serial=None):
        with self._lock:
            if self._closed:
                raise OSError("permiso cerrado")
            self._bus.send(message, serial)

    def notify(self, method, signature, *body):
        message = new_method_call(DBusAddress(PATH, BUS, CONTROL), method, "oa{sv}" + signature,
                                  (self._session, {}, *body))
        # El portal atiende varios mensajes a la vez: sin esperar, las letras llegarían desordenadas.
        self._answered.clear()
        self._waiting = next(self._bus.outgoing_serial)
        self._send(message, self._waiting)
        self._answered.wait(REPLY_SECONDS)

    def move(self, x, y):
        """`x`, `y` cuentan todas las pantallas juntas."""
        for monitor in self.monitors:
            left, top = x - monitor["left"], y - monitor["top"]
            if 0 <= left < monitor["width"] and 0 <= top < monitor["height"]:
                self.notify("NotifyPointerMotionAbsolute", "udd", monitor["node"], float(left), float(top))
                return

    def cursor(self):
        """Posición del puntero, o None si no se sabe."""
        for monitor in self.monitors:
            stream = self.streams[monitor["node"]]
            if stream.cursor and stream.size:
                x, y = (at * monitor[side] // real for at, side, real in zip(
                    stream.cursor, ("width", "height"), stream.size))
                if 0 <= x < monitor["width"] and 0 <= y < monitor["height"]:
                    return monitor["left"] + x, monitor["top"] + y
        return None

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._session:
                try:
                    self._bus.send(new_method_call(DBusAddress(self._session, BUS, SESSION), "Close"))
                except OSError:
                    pass
        if self.connection:
            self.connection.close()
        try:
            self._bus.sock.shutdown(socket.SHUT_RDWR)  # cerrar no despierta al hilo que está leyendo
        except OSError:
            pass
        self._bus.close()


current = None  # el permiso de la sesión abierta
_opening = threading.Lock()


def open_desktop(config, on_closed=lambda: None):
    """Pide el permiso, o usa el que ya se dio, y lo deja en `current`."""
    global current
    with _opening:
        close_desktop()
        desktop = Desktop(config["wayland_token"], on_closed)
        if desktop.token != config["wayland_token"]:
            config["wayland_token"] = desktop.token  # cada clave sirve para una vez
        current = desktop
    return desktop


def close_desktop():
    global current
    desktop, current = current, None
    if desktop:
        desktop.close()


# --- con la misma forma que los de pynput, para entrada.py ---

BUTTON_CODES = {"left": 0x110, "right": 0x111, "middle": 0x112}
KEY_CODES = {
    "enter": 0xFF0D, "esc": 0xFF1B, "tab": 0xFF09, "backspace": 0xFF08, "delete": 0xFFFF, "insert": 0xFF63,
    "home": 0xFF50, "end": 0xFF57, "page_up": 0xFF55, "page_down": 0xFF56, "left": 0xFF51, "right": 0xFF53,
    "up": 0xFF52, "down": 0xFF54, "space": 0x20, "menu": 0xFF67, "print_screen": 0xFF61, "pause": 0xFF13,
    "caps_lock": 0xFFE5, "num_lock": 0xFF7F, "scroll_lock": 0xFF14, "ctrl": 0xFFE3, "shift": 0xFFE1,
    "alt": 0xFFE9, "cmd": 0xFFEB, **{f"f{n}": 0xFFBD + n for n in range(1, 13)}}
ALTGR = 0xFE03
TYPED = {"\n": KEY_CODES["enter"], "\r": KEY_CODES["enter"], "\t": KEY_CODES["tab"]}


def _xkb():
    try:
        convert = ctypes.CDLL("libxkbcommon.so.0").xkb_utf32_to_keysym
    except (OSError, AttributeError):
        return None
    convert.restype, convert.argtypes = ctypes.c_uint32, [ctypes.c_uint32]
    return convert


_convert = _xkb()


def keysym(char):
    """Código de tecla de un carácter."""
    if char in TYPED:
        return TYPED[char]
    code = ord(char)
    if 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF:
        return code
    return _convert and _convert(code) or 0x01000000 | code


class Mouse:
    def __init__(self):
        if not (current and current.control):
            raise OSError("este escritorio no deja mover el ratón")
        self.desktop = current

    def _set(self, place):
        self.desktop.move(*place)

    position = property(None, _set)

    def press(self, button):
        self.desktop.notify("NotifyPointerButton", "iu", button, 1)

    def release(self, button):
        self.desktop.notify("NotifyPointerButton", "iu", button, 0)

    def scroll(self, dx, dy):
        for axis, steps in ((0, -dy), (1, dx)):
            if steps:
                self.desktop.notify("NotifyPointerAxisDiscrete", "ui", axis, steps)


class Keyboard:
    def __init__(self):
        self.desktop = current
        # La primera tecla prepara el teclado en el escritorio y puede perderse: que no sea una letra.
        self.press(KEY_CODES["shift"])
        self.release(KEY_CODES["shift"])
        time.sleep(0.05)
        self.keys = teclas_wayland.available()

    def press(self, key):
        self.desktop.notify("NotifyKeyboardKeysym", "iu", key, 1)

    def release(self, key):
        self.desktop.notify("NotifyKeyboardKeysym", "iu", key, 0)

    def type(self, text):
        for char in text:
            for key, level, physical in teclas_wayland.spell(char, keysym, self.keys):
                method = "NotifyKeyboardKeycode" if physical else "NotifyKeyboardKeysym"
                held = [code for bit, code in ((1, KEY_CODES["shift"]), (2, ALTGR)) if level & bit]
                for modifier in held:
                    self.press(modifier)
                self.desktop.notify(method, "iu", key, 1)
                self.desktop.notify(method, "iu", key, 0)
                for modifier in reversed(held):
                    self.release(modifier)


class Pointer:
    """Como los de puntero.py."""

    def read(self):
        place = current and current.cursor()
        return (*place, "arrow") if place else None

    def hidden(self):
        return False


class Source:
    """Como los de pantalla.py."""

    def __init__(self, monitor):
        if not current:
            raise OSError("no hay permiso para ver la pantalla")
        self.stream = current.streams[monitor["node"]]
        self.stream.restart()

    def grab(self):
        return self.stream.take()

    def close(self):
        pass

