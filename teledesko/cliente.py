"""Lado que controla: abre la conexión, la recupera si se corta y reparte lo que llega."""
import itertools
import json
import logging
import threading
import time

from .canal import ChannelError, attach_client, client_handshake
from .ficheros import Transfers, pack_clip, unpack_clip
from .red import open_link

log = logging.getLogger("cliente")
RESUME_SECONDS = 55
# Motivos tras los que no tiene sentido volver a intentarlo.
FINAL = {"err_expired", "err_auth", "err_version", "err_not_found", "err_protocol"}


class Client:
    """`events` recibe avisos desde otros hilos: waiting(), ready(info), frame(imagen),
    latency(ms, vía), others(kbit/s que suben otros programas de allí), listing(datos), transfer(id, estado, hechos, total, detalle),
    reconnecting(sí o no), clipboard(tipo, datos), pointer(datos), blocked(sí o no), asking(sí o no), raising(sí o no), screens(pantallas), closed(código).
    """

    def __init__(self, events):
        self.events, self.channel, self.link = events, None, None
        self.transfers = Transfers(events.transfer, on_clip=self._on_clip)
        self._ids = itertools.count(1)
        self._cancelled = False
        self._files_wanted = threading.Event()
        self._decoder = None
        self.info = self._meter = None
        self.other_version = ""  # la del otro equipo, si no coincide con la de este

    def start(self, target, password, config):
        threading.Thread(target=self._run, args=(target, password, config), daemon=True).start()

    # --- ciclo de vida ---
    def _run(self, target, password, config):
        code = "err_closed"
        try:
            self.link = open_link(target, config["id"], config["internet_port"])
            self.channel = client_handshake(self.link.socket, password, config.name, self.link.peer_id)
            password = None
            while not self._cancelled:
                code = self._read_until_cut()
                if code != "err_closed" or self._cancelled or not self.info:
                    return
                self.events.reconnecting(True)
                code = self._reconnect(target, config)
                if code:
                    return
        except ChannelError as exc:
            code = exc.code
            if code == "err_version":
                self.other_version = exc.detail
        except Exception:
            log.exception("error en la conexión")
            code = "err_protocol"
        finally:
            self._cancelled = True
            self._files_wanted.set()
            if self.channel:
                self.channel.close()
            self.transfers.close()
            self.events.closed(code)

    def _read_until_cut(self):
        """Devuelve el motivo por el que ha terminado."""
        try:
            while True:
                kind, data = self.channel.recv()
                if kind == b"V":
                    self._frame(data)
                elif kind == b"J":
                    msg = json.loads(bytes(data))
                    if msg.get("t") in ("refused", "bye"):
                        return str(msg.get("reason", "err_ended"))
                    self._message(msg)
        except ChannelError as exc:
            # Un mensaje dañado también cierra: se vuelve a empezar con claves nuevas.
            log.info("conexión interrumpida: %s", exc.code)
            return "err_closed"
        finally:
            self.channel.close()

    def _reconnect(self, target, config):
        """Devuelve None si la sesión sigue, o el motivo por el que no se ha podido."""
        deadline, wait = time.monotonic() + RESUME_SECONDS, 0.3
        while time.monotonic() < deadline and not self._cancelled:
            try:
                link = open_link(target, config["id"], config["internet_port"])
                self.channel = attach_client(link.socket, self.channel, "resume")
                self.link = link
                self._decoder = None
                log.info("conexión recuperada")
                return None
            except ChannelError as exc:
                log.info("reintento fallido: %s", exc.code)
                if exc.code in FINAL:
                    return "err_closed"
            time.sleep(wait)
            wait = min(wait * 1.7, 4)
        return "err_closed"

    def close(self):
        self._cancelled = True
        if self.channel:
            self.channel.close(bye="err_ended")

    # --- mensajes ---
    def _frame(self, data):
        if self._decoder is None:
            from .video import Decoder
            self._decoder = Decoder()
        seq, frame = self._decoder.decode(data)
        self.send(t="ack", seq=seq)
        if frame is not None:
            self.events.frame(frame)

    def _message(self, msg):
        kind = msg.get("t")
        if kind == "probe":
            self.send(t="probe", n=msg["n"])
        elif kind == "waiting":
            self.events.waiting()
        elif kind == "ready":
            again = self.info is not None
            self.info = {**msg, "route": self.link.route(), "peer": self.channel.peer}
            threading.Thread(target=self._ping, args=(self.channel,), daemon=True).start()
            if again:
                self.events.reconnecting(False)
            else:
                threading.Thread(target=self._files, daemon=True).start()
                self.events.ready(self.info)
        elif kind == "screens":
            self.events.screens(msg["monitors"])
        elif kind == "pong":
            self.events.latency(int((time.monotonic() - msg["ts"]) * 1000), self.link.route())
            self.events.others(int(msg.get("others", 0)))
        elif kind == "pointer":
            self.events.pointer(msg)
        elif kind == "asking":
            self.events.asking(bool(msg["on"]))
        elif kind == "raising":
            self.events.raising(bool(msg["on"]))
        elif kind == "blocked":
            self.events.blocked(bool(msg["on"]))
        elif kind == "clip":
            self.events.clipboard("text", str(msg["text"]))
        elif kind == "clip_wait":  # hay algo grande copiado allí y falta la conexión para traerlo
            self._files_wanted.set()
        elif kind == "listing":
            self.events.listing(msg)
        elif kind == "measure" and self._meter:
            self._meter.inbox.put(msg)

    def measure(self, port, free_port, done):
        """Mide la línea. `done` recibe el informe, o None, en otro hilo."""
        if self._meter:
            return
        from .medidor import Meter
        self._meter = Meter(self.send, lambda: self.link.delays(), port, free_port, self.link.own_addresses())

        def work():
            report = None
            try:
                report = self._meter.run()
                log.info("%s", report or "no se pudo medir: sin contacto aparte de la sesión")
            except Exception:
                log.exception("no se pudo medir")
            self._meter = None
            done(report)

        threading.Thread(target=work, daemon=True).start()

    def _on_clip(self, data):
        self.events.clipboard(*unpack_clip(data))

    def send_clipboard(self, kind, data):
        """`kind` es "text" o "image" (PNG)."""
        small, packed = pack_clip(kind, data)
        if small:
            # Por el mismo camino que las teclas: así llega antes que el Ctrl+V.
            self.send(t="clip", text=data)
        elif packed:
            self.transfers.send_clip(packed)
            self._files_wanted.set()

    def _ping(self, channel):
        while not channel.closed:
            try:
                channel.send_json(t="ping", ts=time.monotonic())
            except ChannelError:
                return
            time.sleep(2)

    def send(self, **msg):
        if self.channel:
            try:
                self.channel.send_json(**msg)
            except ChannelError:
                pass

    # --- ficheros: su conexión se abre la primera vez que hace falta ---
    def _files(self):
        while True:
            self._files_wanted.wait()
            if self._cancelled:
                return
            session = self.channel
            if not session.closed:
                try:
                    channel = attach_client(self.link.open(), session, "files")
                    self.transfers.attach(channel)
                except ChannelError as exc:
                    log.info("canal de ficheros: %s", exc.code)
            if not self.transfers.busy:
                self._files_wanted.clear()
                if self.transfers.busy:  # ha llegado algo justo ahora
                    self._files_wanted.set()
            time.sleep(0.3)

    def upload(self, path, remote_folder):
        tid = next(self._ids)
        self.transfers.send_file(tid, path, folder=remote_folder)
        self._files_wanted.set()
        return tid

    def download(self, remote_path, folder):
        tid = next(self._ids)
        # El nombre lo pone quien pide, no el otro equipo: así no puede enviar otra cosa en su lugar.
        name = remote_path.replace("\\", "/").rpartition("/")[2]
        self.transfers.request(tid, folder, name, t="get", path=remote_path)
        self._files_wanted.set()
        return tid

    def cancel(self, tid):
        self.transfers.cancel(tid)
        self._files_wanted.set()  # si justo no había conexión, hay que abrirla para avisar al otro equipo

    def screenshot(self, folder, name):
        tid = next(self._ids)
        self.transfers.request(tid, folder, name, t="shot")
        self._files_wanted.set()
        return tid
