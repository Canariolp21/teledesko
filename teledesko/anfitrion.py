"""Lado controlado: acepta conexiones, envía la pantalla y aplica las órdenes."""
import io
import json
import logging
import platform
import queue
import secrets
import socket
import sys
import threading
import time

from . import DIRECT_PORT, quien
from .canal import ChannelError, LostChannel, clean_name, derive_password, host_handshake
from .config import new_password, wayland
from .ficheros import Transfers, list_dir, pack_clip, unpack_clip
from .red import DiscoveryResponder, is_local, tune

log = logging.getLogger("anfitrion")
MAX_FPS = 60
MAX_FAILURES = 5
LOCK_SECONDS, MAX_LOCK = 60, 900
MAX_HANDSHAKES, MAX_PER_ORIGIN = 8, 3
ASK_TIMEOUT = 40
RESUME_SECONDS = 60
PROBE_SIZE = 9000
POINTER_SECONDS = 0.02
ASKING_SECONDS = 0.5
REPORT_SECONDS = 10
REFINE_SECONDS = 15  # lo más que se sigue afinando una pantalla que se ha parado
INPUT_KINDS = {"move", "button", "wheel", "key", "text", "combo", "release"}


def fixed_credentials(password):
    """Lo que se guarda de una contraseña fija, que no es la contraseña; vacío si no hay."""
    salt = secrets.token_bytes(16) if password else b""
    secret = derive_password(password, salt) if password else b""
    return {"fixed_salt": salt.hex(), "fixed_secret": secret.hex()}


def asks(config):
    """La contraseña fija es para entrar sin nadie delante: con ella no se pide permiso."""
    return config["ask"] and not config["fixed_secret"]


class Host:
    """`events` recibe avisos desde otros hilos:
    password(texto), internet(estado), lan(ok), ask(nombre, origen, responder),
    session(nombre o None), clipboard(tipo, datos),
    blocked() si Windows no deja controlar el programa que está delante,
    pointer(x, y, si el sistema lo oculta), o pointer(None) si lo mueve alguien de aquí.
    """

    # El servicio de Windows trabaja también en las pantallas de Windows: follow() pasa el hilo que lo
    # llama al escritorio que se ve, y dice si ha cambiado; type_text(texto, escribir) escribe en ellas.
    follow = staticmethod(lambda: False)
    type_text = None

    def __init__(self, config, events):
        self.config, self.events = config, events
        self._server = self._responder = None
        self.session = None
        self.failures, self.locked_until, self.lock_seconds = 0, 0.0, LOCK_SECONDS
        self._lock = threading.Lock()
        self._handshakes = []  # orígenes con una negociación en curso
        self._listener = None
        self._left = False  # si otra copia de Teledesko sigue con la sesión
        self.refresh_password()

    # --- contraseña ---
    def refresh_password(self):
        if self.config["fixed_secret"]:
            self.password = None
            self.salt = bytes.fromhex(self.config["fixed_salt"])
            self.secret = bytes.fromhex(self.config["fixed_secret"])
        else:
            password, salt = new_password(), secrets.token_bytes(16)
            self.password, self.salt = password, salt
            self.secret = derive_password(password, salt)
        self.events.password(self.password)

    def set_fixed_password(self, password):
        self.config.data.update(fixed_credentials(password))
        if not password:
            self.config.data["ask"] = True
        self.config.save()
        self.refresh_password()

    # --- escucha ---
    @property
    def port(self):
        return self.config["port"] or DIRECT_PORT

    def start(self):
        self.restart_lan()
        try:
            self._responder = DiscoveryResponder(lambda: self.config["id"], self.config.name, lambda: self.port)
            self._responder.start()
        except OSError as exc:  # se puede entrar por la IP, pero no buscar este equipo por su ID
            log.warning("no se responde a las búsquedas en la red local: %s", exc)
        self.restart_internet()

    def stop(self):
        """Deja de aceptar conexiones y corta la que haya."""
        self.disconnect()
        self._stop_listening()

    def _stop_listening(self):
        self._stop_lan()
        if self._responder:
            self._responder.stop()
            self._responder = None
        if self._listener:
            self._listener.stop()
            self._listener = None

    def _stop_lan(self):
        if self._server:
            server, self._server = self._server, None
            try:
                server.shutdown(socket.SHUT_RDWR)  # en Linux, cerrar no despierta a accept()
            except OSError:
                pass
            server.close()

    def restart_lan(self):
        """Empieza a escuchar en el puerto elegido. Las sesiones abiertas no se cortan."""
        self._stop_lan()
        try:
            self._server = socket.create_server(("", self.port))
        except OSError as exc:
            log.warning("sin escucha local: %s", exc)
        else:
            threading.Thread(target=self._accept_loop, args=(self._server,), daemon=True).start()
        self.events.lan(self._server is not None)

    def _accept_loop(self, server):
        while self._server is server:
            try:
                sock, addr = server.accept()
            except OSError:
                time.sleep(0.5)
                continue
            if is_local(addr[0]):
                self.incoming(tune(sock), addr[0])
            else:
                log.warning("conexión directa desde internet rechazada: %s", addr[0])
                sock.close()

    def restart_internet(self):
        if self._listener:
            self._listener.stop()
            self._listener = None
        if not self.config["internet"]:
            self.events.internet("off", "")
            return
        try:
            from .internet import Listener
        except ImportError as exc:
            log.warning("internet no disponible: %s", exc)
            self.events.internet("error", "")
            return
        self._listener = Listener(self.config["id"], lambda sock: self.incoming(sock, "internet"),
                                  self.events.internet, self.config["internet_port"])

    def pause_internet(self):
        """Deja libre su puerto un momento. No lo hace si hay alguien conectado a este equipo."""
        if self._listener and not self.session:
            self._listener.stop()
            self._listener = None

    def resume_internet(self):
        if not self._listener:
            self.restart_internet()

    # --- autenticación ---
    def incoming(self, sock, origin):
        if self._left:  # sin responder: así el otro equipo lo sigue intentando y llega a la copia nueva
            return sock.close()
        with self._lock:
            limit = MAX_HANDSHAKES - 2 if origin == "internet" else MAX_PER_ORIGIN
            allowed = len(self._handshakes) < MAX_HANDSHAKES and self._handshakes.count(origin) < limit
            if allowed:
                self._handshakes.append(origin)
        if allowed:
            threading.Thread(target=self._authenticate, args=(sock, origin), daemon=True).start()
        else:
            sock.close()

    def _find_secret(self, session_id):
        """Solo se puede ampliar una sesión que ya se ha aceptado en este equipo."""
        session = self.session
        if session and session.accepted and session.channel.session_id == session_id:
            return session.channel.secret
        return None

    def _authenticate(self, sock, origin):
        channel = kind = None
        try:
            # Añadirse a la sesión abierta no usa contraseña: se permite aunque haya bloqueo.
            locked = time.monotonic() < self.locked_until
            secret = secrets.token_bytes(32) if locked else self.secret
            channel, kind = host_handshake(sock, secret, self.salt, self.config["id"],
                                           self.config.name, self._find_secret)
        except ChannelError as exc:
            log.info("conexión rechazada de %s: %s", origin, exc.code)
            if exc.code == "err_auth" and not locked:
                self._failed()
        except Exception:
            log.exception("error al negociar con %s", origin)
            sock.close()
        finally:
            with self._lock:
                self._handshakes.remove(origin)
        if channel and kind:
            session = self.session
            if not session:
                channel.close()
            elif kind == "resume":
                session.resumed(channel)
            else:
                session.transfers.attach(channel)
        elif channel:
            self.failures, self.lock_seconds = 0, LOCK_SECONDS
            self._admit(channel, origin)

    def _failed(self):
        with self._lock:
            self.failures += 1
            if self.failures < MAX_FAILURES:
                return
            self.failures = 0
            self.locked_until = time.monotonic() + self.lock_seconds
            log.warning("demasiados intentos: entrada bloqueada %d s", self.lock_seconds)
            self.lock_seconds = min(MAX_LOCK, self.lock_seconds * 2)
        if not self.config["fixed_secret"]:
            self.refresh_password()  # la contraseña temporal deja de valer

    def _admit(self, channel, origin):
        session = Session(self, channel)
        with self._lock:
            busy = self.session is not None
            if not busy:
                self.session = session
        try:
            if busy:
                channel.send_json(t="refused", reason="err_busy")
                return
            if asks(self.config):
                channel.send_json(t="waiting")
                answer, ready = [], threading.Event()
                self.events.ask(channel.peer["name"], origin,
                                lambda ok: (answer.append(ok), ready.set()))
                deadline = time.monotonic() + ASK_TIMEOUT
                while not ready.wait(2) and time.monotonic() < deadline:
                    channel.send_json(t="waiting")  # mantiene viva la conexión y detecta si se va
                if not (answer and answer[0]):
                    channel.send_json(t="refused", reason="err_denied")
                    return
            if wayland():
                self._ask_desktop(channel, session)
            log.info("sesión iniciada desde %s", origin)
            self._serve(session)
        except ChannelError:
            pass
        except Exception:
            log.exception("error en la sesión")
        finally:
            session.channel.close()
            if not busy:
                if wayland():
                    from .portal import close_desktop
                    close_desktop()
                self._served()

    def _serve(self, session):
        self.events.session(session.channel.peer["name"])
        session.run()

    def _served(self):
        self.session = None
        self.events.session(None)
        if self.password:
            self.refresh_password()  # cada contraseña temporal sirve para una sesión

    # --- cambio a otra copia de Teledesko sin perder la sesión (relevo.py) ---
    def hand_over(self):
        """Deja de atender y devuelve lo necesario para que otra copia siga con la sesión; None si ya no hay."""
        session = self.session
        if not session or not session.accepted or session.ended:
            return None
        # Antes de cortar: si el otro equipo volviera aquí, se le diría que la sesión ha terminado.
        self._left = True
        self._stop_listening()
        return session.leave()

    def raising(self, on):
        """Dice a quien controla que se va a cortar por el cambio de copia, o que al final no."""
        session = self.session
        if session and session.accepted:
            session._reply(dict(t="raising", on=on))

    def adopt(self, data):
        """Sigue con la sesión de otra copia. Hay que llamarlo antes de start()."""
        lost = LostChannel(str(data["id"]), bytes.fromhex(data["secret"]), {"name": clean_name(data["name"])})
        session = self.session = Session(self, lost)
        session.accepted = True

        def work():
            try:
                self._serve(session)
            except Exception:
                log.exception("error en la sesión")
            finally:
                self._served()

        threading.Thread(target=work, daemon=True).start()

    def _ask_desktop(self, channel, session):
        """En Wayland, la primera vez el escritorio pregunta a la persona qué pantallas comparte."""
        from .portal import open_desktop

        def ask():
            try:
                open_desktop(self.config, lambda: session.finish("err_ended"))
            except Exception as exc:  # sin portal, sin permiso, sin PipeWire...
                log.warning("no se puede ver la pantalla: %s", exc)

        asking = threading.Thread(target=ask, daemon=True)
        asking.start()
        while asking.is_alive():
            channel.send_json(t="waiting")
            asking.join(2)

    def disconnect(self):
        if self.session:
            self.session.finish("err_ended")

    def send_clipboard(self, kind, data):
        session = self.session
        if session and session.accepted:
            session.send_clipboard(kind, data)


class DesktopChanged(Exception):
    """Windows ha pasado a otra pantalla: inicio de sesión, bloqueo, aviso de administrador..."""


class Session:
    def __init__(self, host, channel):
        self.host, self.channel, self.config = host, channel, host.config
        self.follow, self.type_text = host.follow, host.type_text
        self.transfers = Transfers(lambda *a: None, self._file_request, self._on_clip)
        self.on_clipboard, self.on_pointer = host.events.clipboard, host.events.pointer
        self.on_blocked = host.events.blocked
        self.monitors, self.monitor = [], 0
        self.quality = "balanced"
        self.refresh = self.pointer_refresh = True
        self.active_until = 0.0
        self.wake = threading.Event()
        self.pacer_lock = threading.Lock()
        self.pacer = None
        self.injector = None
        self.accepted = self.ended = False
        self._resumed = queue.Queue()
        self._probe, self._probed = [], threading.Event()
        self._replies = queue.Queue(64)
        self.meter = None  # mide la línea; solo existe si lo piden

    # --- ciclo de vida ---
    def run(self):
        self.accepted = True
        problem = ""
        try:
            from .pantalla import monitors
            from .ritmo import Pacer
            self.pacer = Pacer(MAX_FPS)
            self.follow()
            self.monitors = monitors()
        except Exception as exc:
            log.warning("captura no disponible: %s", exc)
            problem = "err_capture"
        threading.Thread(target=self._reply_loop, daemon=True).start()
        try:
            self._control_allowed()
            self._say_ready(problem)
            if self.monitors:
                threading.Thread(target=self._video, daemon=True).start()
                threading.Thread(target=self._pointer, daemon=True).start()
            threading.Thread(target=self._asking, daemon=True).start()
            while True:
                self._read_until_cut()
                self._release()
                if self.ended or not self._wait_resume():
                    return
                self._say_ready(problem)
        finally:
            self.ended = True
            self.channel.close()
            self.wake.set()
            self._reply(None)
            self.transfers.close()
            self._release()

    def _say_ready(self, problem):
        self.refresh = self.pointer_refresh = True
        try:
            self.channel.send_json(
                t="ready", os=platform.system(), monitors=self.monitors, problem=problem,
                control=self.injector is not None, files=bool(self.config["allow_files"]),
                clipboard=self._clip_allowed())
            # Dos sondas con relleno en medio: la primera mide el retardo y la segunda, el caudal.
            self._probed.clear()
            self._probe = [time.monotonic()]
            self.channel.send_json(t="probe", n=1)
            self.channel.send_json(t="probe", n=2, fill="0" * PROBE_SIZE)
        except ChannelError:
            pass

    def _read_until_cut(self):
        try:
            while True:
                kind, data = self.channel.recv()
                if kind == b"J":
                    msg = json.loads(bytes(data))
                    if msg.get("t") == "bye":
                        self.ended = True
                        return
                    self._message(msg)
        except ChannelError as exc:
            log.info("conexión interrumpida: %s", exc.code)
        except (ValueError, AttributeError):
            log.warning("mensaje no válido")
            self.ended = True
        finally:
            self.channel.close()

    def _wait_resume(self):
        """Tras un corte, espera a que el mismo cliente vuelva."""
        try:
            channel = self._resumed.get(timeout=RESUME_SECONDS)
        except queue.Empty:
            return False
        if channel is None:
            return False
        channel.peer = self.channel.peer
        with self.pacer_lock:
            if self.pacer:
                self.pacer.lost()
        self.channel = channel
        log.info("sesión recuperada")
        return True

    def resumed(self, channel):
        old = self.channel
        self._resumed.put(channel)
        old.close()  # si aún no se había notado el corte

    def leave(self):
        """Corta sin despedirse, para que el otro equipo intente volver."""
        self.ended = True
        self._resumed.put(None)
        channel = self.channel
        channel.close()
        return dict(id=channel.session_id, secret=channel.secret.hex(), name=channel.peer["name"])

    def finish(self, reason):
        self.ended = True
        self._resumed.put(None)
        self.channel.close(bye=reason)

    # --- órdenes ---
    def _control_allowed(self):
        if not self.config["allow_control"]:
            self._release()
            return False
        if self.injector is None:
            try:
                from .entrada import InputInjector
                self.injector = InputInjector(self.type_text)
            except Exception as exc:  # pynput falla de muchas formas sin escritorio
                log.warning("control no disponible: %s", exc)
        return self.injector is not None

    def _release(self):
        if self.injector:
            try:
                self.injector.release_all()
            except Exception as exc:
                log.warning("no se pudieron soltar las teclas: %s", exc)

    # --- portapapeles: forma parte del control, así que quien solo mira no lo comparte ---
    def _clip_allowed(self):
        return bool(self.config["clipboard"] and self.config["allow_control"])

    def _on_clip(self, data):
        if self._clip_allowed():
            self.on_clipboard(*unpack_clip(data))

    def send_clipboard(self, kind, data):
        if not self._clip_allowed():
            return
        small, packed = pack_clip(kind, data)
        if small:
            self._reply(dict(t="clip", text=data))
        elif packed and not self.transfers.send_clip(packed):
            self._reply(dict(t="clip_wait"))

    def _message(self, msg):
        kind = msg.get("t")
        try:
            if kind in INPUT_KINDS:
                self.active_until = time.monotonic() + 1
                if self.monitors and self._control_allowed():
                    self.follow()
                    self.injector.handle(msg, self.monitors[self.monitor])
            elif kind == "ack":
                with self.pacer_lock:
                    self.pacer.acked(int(msg["seq"]), time.monotonic())
                self.wake.set()
            elif kind == "probe":
                self._on_probe()
            elif kind == "ping":
                self._reply(dict(t="pong", ts=msg["ts"], others=self._others()))
            elif kind == "view":
                from .video import QUALITIES
                if msg.get("quality") in QUALITIES:
                    self.quality = msg["quality"]
                if 0 <= int(msg.get("monitor", self.monitor)) < len(self.monitors):
                    self.monitor = int(msg.get("monitor", self.monitor))
                self.refresh = self.pointer_refresh = True
            elif kind == "clip":
                if self._clip_allowed():
                    self.on_clipboard("text", str(msg["text"]))
            elif kind == "list":
                self._reply(msg)
            elif kind == "measure":
                if not self.meter:
                    from .medidor import Hosted
                    self.meter = Hosted(self._reply)
                self.meter.message(msg)
        except ChannelError:
            raise
        except Exception as exc:
            log.warning("mensaje %.20r no aplicado: %s", kind, exc)

    def _others(self):
        """kbit/s que suben otros programas de este equipo, si quitan sitio a la sesión."""
        if self.meter and self.meter.busy:  # sería la propia medición
            return 0
        listener = self.host._listener
        return listener.others if listener else 0

    def _on_probe(self):
        self._probe.append(time.monotonic())
        if len(self._probe) == 3 and self.pacer:
            start, first, second = self._probe
            with self.pacer_lock:
                self.pacer.probed(first - start, PROBE_SIZE * 8 / max(0.001, second - first), second)
            log.info("sondeo: retardo %.0f ms, caudal %.0f kbit/s", (first - start) * 1000,
                     PROBE_SIZE * 8 / 1000 / max(0.001, second - first))
            self._probed.set()

    # Las respuestas salen por otro hilo: así, ni una red atascada ni un disco lento
    # retrasan el ratón y el teclado.
    def _reply(self, message):
        try:
            self._replies.put_nowait(message)
        except queue.Full:
            pass

    def _reply_loop(self):
        while (message := self._replies.get()) is not None and not self.ended:
            if message["t"] == "list":
                message = self._list(str(message["path"]))
            try:
                self.channel.send_json(**message)
            except ChannelError:
                pass

    def _list(self, path):
        if not self.config["allow_files"]:
            return dict(t="listing", error="err_not_allowed")
        try:
            with quien.acting():
                return dict(t="listing", **list_dir(path))
        except (OSError, ValueError) as exc:
            return dict(t="listing", error=str(getattr(exc, "strerror", None) or exc))

    def _file_request(self, msg):
        """Peticiones por el canal de ficheros. Devuelve True si se acepta una recepción."""
        kind, tid = msg["t"], int(msg["id"])
        try:
            if kind == "shot":
                from .pantalla import png
                self.follow()
                data = png(self.monitors[self.monitor])
                self.transfers.send_stream(tid, io.BytesIO(data), "captura.png", len(data))
            elif not self.config["allow_files"]:
                raise PermissionError("err_not_allowed")
            elif kind == "get":
                with quien.acting():
                    self.transfers.send_file(tid, str(msg["path"]))
            elif kind == "file_begin":
                self.transfers.expect(tid, str(msg["folder"]))
                return True
        except Exception as exc:
            log.info("petición %s rechazada: %s", kind, exc)
            self.transfers._tell(t="file_error", id=tid, error=str(getattr(exc, "strerror", None) or exc))
        return False

    def _blocked(self):
        """True si Windows no deja controlar el programa que está delante."""
        return bool(self.injector and self.config["allow_control"] and self.injector.front.blocked())

    def _asking(self):
        """Avisa a quien controla mientras Windows pregunta aquí si da permisos de administrador."""
        from .delante import WindowsFront, front
        watcher, told, channel = front(), False, None
        if not isinstance(watcher, WindowsFront):
            return
        while not self.ended:
            if channel is not self.channel:  # al volver de un corte, el otro equipo ha quitado el aviso
                channel, told = self.channel, False
            try:
                on = watcher.asking()
                if on != told:
                    channel.send_json(t="asking", on=on)
                    told = on
            except ChannelError:
                pass  # se repite cuando vuelva la conexión
            except Exception as exc:
                log.warning("no se sabrá si Windows pide permiso: %s", exc)
                return
            time.sleep(ASKING_SECONDS)

    # --- puntero: va aparte porque no sale en la captura ---
    def _pointer(self):
        try:
            from .puntero import Pointer
            pointer = Pointer()
        except Exception as exc:
            log.warning("puntero no disponible: %s", exc)
            return
        last, told = None, False
        while not self.ended:
            time.sleep(POINTER_SECONDS)
            try:
                self.follow()
            except OSError:  # Windows está cambiando de pantalla
                time.sleep(0.2)
                continue
            try:
                if self.pointer_refresh:
                    self.pointer_refresh, last, told = False, None, False
                blocked = self._blocked()
                if blocked != told:
                    if blocked:
                        self.on_blocked()
                    self.channel.send_json(t="blocked", on=blocked)
                    told = blocked
                now = pointer.read()
                if now is None or now == last:
                    continue
                x, y, shape = now
                message = dict(t="pointer", shape=shape)
                moved = last is None or last[:2] != (x, y)
                remote = moved and self.injector is not None and self.injector.placed(x, y)
                if moved:
                    self.on_pointer(*((x, y, pointer.hidden()) if remote else (None,)))
                # Si lo mueve quien controla, ya lo ve en su sitio: devolvérselo solo añadiría retraso.
                if last is None or (moved and not remote):
                    area = self.monitors[self.monitor]
                    message.update(x=round((x - area["left"]) / area["width"], 5),
                                   y=round((y - area["top"]) / area["height"], 5))
                elif last[2] == shape:
                    last = now
                    continue
                # Se envía desde aquí y no por la cola: con la red atascada se saltan posiciones
                # en vez de acumularlas.
                self.channel.send_json(**message)
                last = now
            except ChannelError:
                self.pointer_refresh = True  # al volver la conexión se envía de nuevo
                time.sleep(0.2)
            except Exception as exc:
                log.warning("puntero no disponible: %s", exc)
                return

    # --- vídeo ---
    def _video(self):
        from .pantalla import Capturer
        from .video import Encoder
        _keep_awake(True)
        encoder, capturer, watched = Encoder(), None, None
        try:
            while not self.ended:
                channel = self.channel
                if channel.closed:
                    self.wake.wait(0.1)
                    self.wake.clear()
                    continue
                monitor = self.monitors[self.monitor]
                try:
                    self.follow()
                    if capturer is None or watched != monitor:
                        if capturer:
                            capturer.close()
                        capturer, watched = None, monitor
                        capturer = Capturer(monitor)
                    self.refresh = True
                    self._probed.wait(3)
                    self._stream(channel, capturer, encoder, monitor)
                except ChannelError:
                    encoder.reset()
                except Exception as exc:
                    # Sin el servicio, Windows deniega la captura con el equipo bloqueado o en un aviso UAC.
                    changed = isinstance(exc, DesktopChanged)
                    if not changed:
                        log.warning("captura interrumpida: %s", exc)
                    if capturer:
                        capturer.close()
                    capturer = None
                    encoder.reset()
                    if not changed:
                        time.sleep(1)
                    self._check_monitors()
        finally:
            _keep_awake(False)
            if capturer:
                capturer.close()

    def _check_monitors(self):
        """El inicio de sesión puede verse con otra resolución: avisa si las pantallas ya no son las mismas."""
        from .pantalla import monitors
        try:
            now = monitors()
        except Exception as exc:
            log.warning("no se ven las pantallas: %s", exc)
            return
        if now and now != self.monitors:
            self.monitor = min(self.monitor, len(now) - 1)
            self.monitors = now
            self.pointer_refresh = True
            self._reply(dict(t="screens", monitors=now))

    _seq = 0

    def _stream(self, channel, capturer, encoder, monitor):
        """Envía vídeo hasta que cambie la pantalla elegida o se corte la conexión."""
        from .video import HEADER
        pacer = self.pacer
        next_time = last_change = time.monotonic()
        refining, small = False, 0
        told, images, sent = time.monotonic(), 0, 0
        while not self.ended and channel is self.channel and self.monitors[self.monitor] is monitor:
            now = time.monotonic()
            if images and now - told >= REPORT_SECONDS:
                log.info("vídeo: %.0f imágenes/s, enviados %.0f kbit/s de %.0f permitidos; retardo %.0f ms, "
                         "cola %.0f ms; %s, %dx%d, calidad %s", images / (now - told), sent * 8 / 1000 / (now - told),
                         rate / 1000, pacer.base * 1000, pacer.queue * 1000, encoder.codec,
                         monitor["width"] * scale, monitor["height"] * scale, self.quality)
                told, images, sent = now, 0, 0
            with self.pacer_lock:
                pacer.wants = refining
                free = pacer.can_send(now)
                fps, rate = pacer.fps, pacer.rate
                scale = pacer.scale(monitor["width"] * monitor["height"])
            if self.meter and self.meter.busy:  # la imagen ocuparía la línea que se está midiendo
                time.sleep(0.2)
                if channel.closed:
                    raise ChannelError("err_closed")
                self.refresh = True
                continue
            if not free:
                # Se captura después de esperar: lo que se envía es siempre lo más reciente.
                self.wake.clear()
                self.wake.wait(0.05)
                if channel.closed:
                    raise ChannelError("err_closed")
                continue
            if now < next_time:
                time.sleep(next_time - now)
                now = time.monotonic()
            next_time = max(next_time + 1 / fps, now - 1 / fps)

            if self.follow():
                raise DesktopChanged
            changed = capturer.grab()
            if self.refresh:
                self.refresh = False
                encoder.reset()
                changed = True
            if changed:
                last_change, refining, small = now, True, 0
            elif refining:
                # La pantalla se ha parado: se sigue enviando hasta que se ve nítida. Con una red
                # lenta son unos segundos; con una rápida, unas pocas imágenes.
                fps = min(fps, 20)
                next_time = now + 1 / fps
            else:
                calm = now - last_change > 0.5 and now > self.active_until
                if calm and not capturer.cheap:
                    next_time = now + 0.04  # en reposo se mira menos a menudo
                if channel.closed:
                    raise ChannelError("err_closed")
                continue
            if capturer.last is None:
                continue
            data, new = encoder.encode(capturer.last, self.quality, rate, scale, fps)
            if not data:
                continue
            # Varias imágenes seguidas casi vacías: ya no queda nada que afinar.
            small = small + 1 if len(data) * 8 < 0.15 * rate / fps else 0
            if not changed and (small >= 3 or now - last_change > REFINE_SECONDS):
                refining = False
            self._seq += 1
            with self.pacer_lock:
                pacer.sent(self._seq, len(data), time.monotonic())
            channel.send(b"V", HEADER.pack(self._seq, new) + data)
            images, sent = images + 1, sent + len(data)


def _keep_awake(on):
    """Evita que Windows suspenda el equipo durante la sesión (vale para el hilo que llama)."""
    if sys.platform == "win32":
        import ctypes
        continuous, system, display = 0x80000000, 1, 2
        ctypes.windll.kernel32.SetThreadExecutionState(continuous | (system | display if on else 0))
