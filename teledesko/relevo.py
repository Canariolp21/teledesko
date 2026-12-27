"""Pasa la sesión abierta a otra copia de Teledesko con permisos de administrador, sin que haya que volver a entrar.

Quien está delante lo pide en el aviso de la sesión y lo acepta en el de Windows. La copia nueva recibe por
una tubería lo que hace falta para que el otro equipo se reconecte solo, y esta se cierra.

No se reparte el trabajo entre las dos: si esta copia, que no es de administrador, diera órdenes a la otra,
cualquier programa de la persona podría manejarla y conseguir así esos permisos.
"""
import _winapi
import logging
import os
import secrets
import sys
import time
from pathlib import Path

from .config import config_dir
from .servicio import enlace, win32

log = logging.getLogger("relevo")
OPTION = "--relevo"
PREFIX = "\\\\.\\pipe\\Teledesko-relevo-"
START_SECONDS = 120  # el .exe se descomprime, y el antivirus puede revisarlo
CLOSE_SECONDS = 10
# Solo quien ya tiene permisos de administrador: ningún otro programa puede recibir la sesión.
PERMISSIONS = f"D:P(A;;FA;;;SY)(A;;{enlace.CLIENT_ACCESS:#x};;;BA)"


def _command(name):
    main = [] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve().parent.parent / "main.py")]
    return sys.executable, [*main, OPTION, name]


def offer(hand_over, visible, accepted):
    """Abre la otra copia y le pasa lo que devuelve hand_over(). Hay que llamarlo desde otro hilo.

    `accepted` se llama en cuanto la persona da el permiso. Devuelve True si ya se encarga ella, None si no se ha dado el permiso o False si no ha podido ser.
    """
    name = PREFIX + secrets.token_hex(16)
    handle, process = enlace.create(name, PERMISSIONS), None
    # Con esta marca, la ventana de carga de la copia nueva dice lo que pasa (teledesko.spec). Solo cambia ese texto.
    mark = config_dir() / "relevo"
    try:
        waiting = _winapi.ConnectNamedPipe(handle, overlapped=True)
        mark.write_bytes(b"")
        process = win32.start_as_administrator(*_command(name))
        if process is None:
            waiting.cancel()
            return None
        accepted()
        deadline = time.monotonic() + START_SECONDS
        while _winapi.WaitForSingleObject(waiting.event, 200) != _winapi.WAIT_OBJECT_0:
            if win32.exit_code(process) is not None or time.monotonic() > deadline:
                waiting.cancel()
                log.warning("la copia de administrador no se ha abierto")
                return False
        waiting.GetOverlappedResult(True)
        pipe, handle = enlace.Pipe(handle), None
        pipe.send(t="hello", home=str(config_dir().resolve()))
        pipe.receive()  # ya ha cargado todo: el corte será lo más corto posible
        session = hand_over()
        pipe.send(t="session", session=session, visible=visible)
        if session is None:
            pipe.close()
            return False
        _keep.append(pipe)  # se cierra al terminar este proceso
        return True
    finally:
        mark.unlink(missing_ok=True)
        if handle:
            win32.kernel32.CloseHandle(handle)
        if process:
            win32.kernel32.CloseHandle(process)


_keep = []


class Heir:
    """El lado de la copia nueva."""

    def __init__(self, name):
        if not name.startswith(PREFIX):
            raise ValueError("nombre no válido")
        self.pipe = enlace.open_pipe(name)
        self.old = win32.pipe_server(self.pipe.connection.fileno())
        if not os.path.samefile(win32.process_path(self.old), sys.executable):
            raise PermissionError("no lo ha pedido Teledesko")
        home = self.pipe.receive()[0]["home"]
        if Path(home) != config_dir().resolve():  # el permiso lo ha dado otra persona, con su cuenta
            os.environ["TELEDESKO_HOME"] = home

    def take(self):
        """(sesión, si la ventana estaba a la vista) cuando la otra copia ya se ha cerrado."""
        self.pipe.send(t="ready")
        message, _ = self.pipe.receive()
        if message["session"] is None:
            raise ValueError("la sesión ha terminado")
        if win32.kernel32.WaitForSingleObject(self.old, CLOSE_SECONDS * 1000):
            log.warning("la otra copia tarda en cerrarse")
        self.pipe.close()
        return message["session"], bool(message["visible"])
