"""El motor del servicio: acepta las conexiones en la sesión que se ve, con los permisos del sistema."""
import json
import logging
import os
import queue
import sys
import threading
import time

from .. import VERSION, quien
from . import ACCESS_KEYS, SECRET_KEYS, data_folder, win32

log = logging.getLogger("motor")
CHECK_SECONDS = 2
OPEN_AGAIN = 60


class Relay:
    """Recibe los avisos de Host y los pasa a Teledesko, si la persona lo tiene abierto."""

    def __init__(self, session, user):
        self.session_number, self.user = session, user
        self.host = None
        self.pipe = None
        self.state = {}  # lo último de cada aviso, para quien se conecte después
        self._lock = threading.Lock()
        self._queue = queue.Queue(256)

    def serve(self):
        while True:
            try:
                from .enlace import accept
                pipe = accept(self.session_number)
            except OSError as exc:
                log.info("no se pudo atender a Teledesko: %s", exc)
                time.sleep(1)
                continue
            self._attend(pipe)

    def _attend(self, pipe):
        config, sender = self.host.config, threading.Thread(target=self._send_loop, args=(pipe,), daemon=True)
        settings = {k: config[k] for k in ACCESS_KEYS if k not in SECRET_KEYS}
        with self._lock:
            self._queue = queue.Queue(256)
            self._queue.put((b"", dict(t="hello", version=VERSION, id=config["id"], settings=settings)))
            for message in self.state.values():
                self._queue.put((b"", message))
            self.pipe = pipe
        sender.start()
        try:
            while True:
                self._message(*pipe.receive())
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.info("Teledesko se ha cerrado: %s", exc)
        finally:
            with self._lock:
                self.pipe = None
                self._queue.put((b"", None))
            pipe.close()

    def _message(self, message, data):
        kind = message["t"]
        if kind == "disconnect":
            self.host.disconnect()
        elif kind == "clip" and message["kind"] in ("text", "image"):
            self.host.send_clipboard(message["kind"], data.decode() if message["kind"] == "text" else data)

    def _send_loop(self, pipe):
        """Aparte: si Teledesko tarda en leer, la sesión no se frena."""
        messages = self._queue
        while (item := messages.get())[1] is not None:
            try:
                pipe.send(item[0], **item[1])
            except (OSError, ValueError):
                return

    def _tell(self, data=b"", keep=False, **message):
        with self._lock:
            if keep:
                self.state[message["t"]] = message
            if self.pipe:
                try:
                    self._queue.put_nowait((data, message))
                except queue.Full:
                    if keep:  # no se puede quedar con un aviso viejo: se vuelve a conectar y recibe todo
                        self.pipe.close()

    def renew(self):
        """Han cambiado los ajustes: al volver a conectar los recibe."""
        with self._lock:
            if self.pipe:
                self.pipe.close()

    # --- avisos de Host ---
    def password(self, _): pass
    def lan(self, ok): self._tell(keep=True, t="lan", ok=ok)
    def internet(self, state, ip): self._tell(keep=True, t="internet", state=state, ip=ip)
    def session(self, name): self._tell(keep=True, t="session", name=name)
    def blocked(self): pass  # con los permisos del sistema no ocurre
    def pointer(self, *place): self._tell(t="pointer", place=place)

    def clipboard(self, kind, data):
        self._tell(data.encode() if kind == "text" else bytes(data), t="clip", kind=kind)


def _open_window(user, session):
    """Abre Teledesko en la bandeja, para que la persona vea que hay alguien conectado."""
    token = None
    try:
        token = win32.user_token(session)
        if not token:
            return
        from ..inicio import TRAY_OPTION
        win32.start_as_user([sys.executable, TRAY_OPTION], token)
        log.info("se abre Teledesko en la sesión de la persona")
    except OSError as exc:
        log.warning("no se pudo abrir Teledesko: %s", exc)
    finally:
        if token:
            win32.kernel32.CloseHandle(token)


def _stamp(path):
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _reload(host, relay):
    """Aplica los ajustes que ha guardado instalar.py."""
    try:
        new = json.loads(host.config.path.read_text("utf-8"))
        new = {k: new[k] for k in ACCESS_KEYS}
    except (OSError, ValueError, KeyError) as exc:
        log.warning("ajustes no válidos: %s", exc)
        return
    old = {k: host.config[k] for k in ACCESS_KEYS}
    if new == old or not new["fixed_secret"]:
        return
    host.config.data.update(new)
    log.info("ajustes nuevos")
    host.refresh_password()
    if new["port"] != old["port"]:
        host.restart_lan()
    if (new["internet"], new["internet_port"]) != (old["internet"], old["internet_port"]):
        host.restart_internet()
    relay.renew()


def main():
    os.environ["TELEDESKO_HOME"] = str(data_folder())
    sys.coinit_flags = 0  # COM sin ventanas ocultas: impedirían a los hilos cambiar de escritorio
    win32.ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(win32.ctypes.c_void_p(-4))  # píxeles reales
    from ..registro import setup_log
    setup_log("motor.log")
    from ..anfitrion import Host
    from ..config import Config
    from . import escritorio
    while not escritorio.input_ready():
        time.sleep(1)
    session = win32.current_session()
    config, user = Config(), escritorio.User(session)
    if not config["fixed_secret"]:
        log.error("no hay contraseña fija: no se acepta ninguna conexión")
        return 1
    quien.acting, quien.home = user.acting, user.home
    relay = Relay(session, user)
    host = relay.host = Host(config, relay)
    host.follow, host.type_text = escritorio.follow, escritorio.type_text
    threading.Thread(target=relay.serve, daemon=True).start()
    host.start()
    stamp, opened = _stamp(config.path), 0.0
    while True:
        time.sleep(CHECK_SECONDS)
        if (now := _stamp(config.path)) != stamp:
            stamp = now
            _reload(host, relay)
        if host.session and not relay.pipe and (not opened or time.monotonic() - opened > OPEN_AGAIN):
            if user.present():
                opened = time.monotonic()
                _open_window(user, session)
