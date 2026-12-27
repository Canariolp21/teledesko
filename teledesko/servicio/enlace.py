"""Comunicación entre el motor, que es el sistema, y Teledesko, que es un programa cualquiera de la persona.

Por aquí solo pasan avisos, el portapapeles y «desconectar». La contraseña y
los permisos no: si no, cualquier programa podría abrir la puerta del equipo sin permiso de administrador.
"""
import _winapi
import json
import logging
import struct
import threading
import time
from contextlib import contextmanager
from ctypes import byref
from ctypes import wintypes as w
from multiprocessing.connection import PipeConnection

from .. import DIRECT_PORT
from ..ficheros import MAX_CLIP
from . import win32

log = logging.getLogger("enlace")
HEAD = struct.Struct(">I")
MAX_MESSAGE = MAX_CLIP + 64 * 1024
BUFFER = 64 * 1024
# Leer y escribir, pero no crear otra tubería con el mismo nombre.
CLIENT_ACCESS = 0x12019B
# El sistema, todo; quien haya iniciado sesión en este equipo, usarla; nadie más.
PERMISSIONS = f"D:P(A;;FA;;;SY)(A;;{CLIENT_ACCESS:#x};;;IU)"
OVERLAPPED = 0x40000000
PATIENCE = 15  # segundos hasta avisar de que el servicio no responde


def pipe_name(session):
    return rf"\\.\pipe\Teledesko-{session}"


class Pipe:
    """Mensajes JSON con datos opcionales detrás."""

    def __init__(self, handle):
        self.connection = PipeConnection(handle)
        self._lock = threading.Lock()

    @staticmethod
    @contextmanager
    def _cuts():
        """Cerrarla desde otro hilo hace fallar a PipeConnection de varias formas."""
        try:
            yield
        except (EOFError, RuntimeError, AssertionError, TypeError, AttributeError) as exc:
            raise OSError("conexión cerrada") from exc

    def send(self, data=b"", **message):
        text = json.dumps(message).encode()
        with self._lock, self._cuts():
            self.connection.send_bytes(HEAD.pack(len(text)) + text + data)

    def receive(self):
        """(mensaje, datos). Lanza OSError o ValueError si la conexión ya no sirve."""
        with self._cuts():
            raw = self.connection.recv_bytes(MAX_MESSAGE)
        if len(raw) < HEAD.size:
            raise ValueError("mensaje no válido")
        size, = HEAD.unpack_from(raw)
        message = json.loads(raw[HEAD.size:HEAD.size + size])
        if not isinstance(message, dict):
            raise ValueError("mensaje no válido")
        return message, raw[HEAD.size + size:]

    def close(self):
        try:
            win32.kernel32.CancelIoEx(self.connection.fileno(), None)  # despierta a quien esté leyendo
            self.connection.close()
        except OSError:
            pass


def create(name, permissions):
    duplex, first, message_mode, local_only = 0x3, 0x80000, 0x4 | 0x2, 0x8
    with win32.permissions(permissions) as attributes:
        handle = win32.kernel32.CreateNamedPipeW(name, duplex | first | OVERLAPPED,
                                                 message_mode | local_only, 1, BUFFER, BUFFER, 0, attributes)
    if handle == win32.INVALID_HANDLE:
        raise win32.ctypes.WinError(win32.ctypes.get_last_error())
    return handle


def accept(session):
    """Espera a que se conecte Teledesko desde esa sesión."""
    handle = create(pipe_name(session), PERMISSIONS)
    try:
        waiting = _winapi.ConnectNamedPipe(handle, overlapped=True)
        waiting.GetOverlappedResult(True)
        client = w.DWORD()
        win32.check(win32.kernel32.GetNamedPipeClientSessionId(handle, byref(client)))
        if client.value != session:
            raise PermissionError("conexión desde otra sesión")
    except BaseException:
        win32.kernel32.CloseHandle(handle)
        raise
    return Pipe(handle)


def connect(session):
    return open_pipe(pipe_name(session), by_system=True)


def open_pipe(name, by_system=False):
    handle = _winapi.CreateFile(name, CLIENT_ACCESS, 0, _winapi.NULL, _winapi.OPEN_EXISTING,
                                OVERLAPPED, _winapi.NULL)
    try:
        if by_system and not win32.owned_by_system(handle):
            raise PermissionError("la tubería no es del servicio")
        _winapi.SetNamedPipeHandleState(handle, _winapi.PIPE_READMODE_MESSAGE, None, None)
    except BaseException:
        _winapi.CloseHandle(handle)
        raise
    return Pipe(handle)


class ServiceHost:
    """Lo que usa la ventana en lugar de Host cuando el servicio está activo."""
    password = None  # con el servicio siempre hay contraseña fija

    def __init__(self, config, events):
        self.config, self.events = config, events
        self.settings, self.id, self.version = {}, "", ""
        self._pipe, self._closed = None, False

    @property
    def port(self):
        return self.settings.get("port") or DIRECT_PORT

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._closed = True
        if self._pipe:
            self._pipe.close()

    def _run(self):
        session, waiting = win32.current_session(), 0
        while not self._closed:
            try:
                pipe = self._pipe = connect(session)
            except OSError as exc:
                waiting += 1
                if waiting == PATIENCE:
                    log.warning("sin contacto con el servicio en la sesión %d: %s", session, exc)
                    self.events.internet("service", "")
                time.sleep(1)
                continue
            log.info("en contacto con el servicio")
            waiting = 0
            try:
                while not self._closed:
                    self._message(pipe, *pipe.receive())
            except (OSError, ValueError, KeyError, TypeError) as exc:
                log.info("contacto con el servicio terminado: %s", exc)
            finally:
                self._pipe = None
                pipe.close()
                if not self._closed:
                    self.events.session(None)
                    self.events.internet("connecting", "")
                    time.sleep(1)

    def _message(self, pipe, message, data):
        kind = message["t"]
        if kind == "hello":
            self.settings, self.id, self.version = message["settings"], message["id"], message["version"]
            self.events.service(self.version)
        elif kind == "lan":
            self.events.lan(message["ok"])
        elif kind == "internet":
            self.events.internet(message["state"], message["ip"])
        elif kind == "session":
            self.events.session(message["name"])
        elif kind == "pointer":
            self.events.pointer(*message["place"])
        elif kind == "clip":
            self.events.clipboard(message["kind"], data.decode() if message["kind"] == "text" else data)

    def _send(self, data=b"", **message):
        pipe = self._pipe
        if pipe:
            try:
                pipe.send(data, **message)
            except (OSError, ValueError):
                pass  # el hilo de lectura se entera y vuelve a conectar

    def disconnect(self):
        self._send(t="disconnect")

    def send_clipboard(self, kind, data):
        raw = data.encode("utf-8", "replace") if kind == "text" else data
        if len(raw) < MAX_CLIP:
            self._send(raw, t="clip", kind=kind)
