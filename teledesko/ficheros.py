"""Transferencia de ficheros por una conexión propia, para no estorbar al vídeo.

Quien recibe confirma los bytes escritos. Si la conexión se corta, al volver cada extremo
dice por dónde iba y el envío sigue desde ahí.
"""
import json
import logging
import os
import re
import string
import struct
import sys
import threading
import time
from collections import deque
from pathlib import Path

from . import quien
from .canal import ChannelError

log = logging.getLogger("ficheros")
MIN_CHUNK, MAX_CHUNK = 16 * 1024, 1024 * 1024
MIN_WINDOW, MAX_WINDOW = 48 * 1024, 32 * 1024 * 1024
QUEUE = 0.05  # segundos de datos que se dejan esperando en la red: llena la línea sin atascarla
MAX_ENTRIES = 5000
SMALL_CLIP = 32 * 1024
MAX_CLIP = 12 * 1024 * 1024  # lo máximo que se comparte del portapapeles
MAX_ACTIVE = 2000
DATA = struct.Struct(">I")
CANCELLED = "err_cancelled"


def safe_name(name):
    """Deja solo un nombre de fichero válido, sin carpetas."""
    name = re.split(r"[\\/]", str(name))[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(". ")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        name = "_" + name
    return name[:200] or "fichero"


def free_path(folder: Path, name: str) -> Path:
    path, n = folder / name, 1
    while path.exists():
        path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    return path


def list_dir(path):
    """Contenido de una carpeta. La ruta vacía es la carpeta personal."""
    if path == "/" and sys.platform == "win32":
        drives = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
        return {"path": "/", "parent": None,
                "entries": [{"name": d, "path": d, "dir": True, "size": 0} for d in drives]}
    folder = Path(path).resolve() if path else quien.home()
    entries = []
    with os.scandir(folder) as items:
        for item in items:
            if len(entries) >= MAX_ENTRIES:
                break
            try:
                is_dir = item.is_dir()
                entries.append({"name": item.name, "path": item.path, "dir": is_dir,
                                "size": 0 if is_dir else item.stat().st_size})
            except OSError:
                continue
    entries.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    parent = str(folder.parent)
    if folder.parent == folder:
        parent = "/" if sys.platform == "win32" else None
    return {"path": str(folder), "parent": parent, "entries": entries}


def pack_clip(kind, data):
    """Prepara algo copiado. Devuelve (True, None) si es un texto corto, que cabe en un mensaje,
    o (False, datos) para el canal de ficheros; datos es None si no cabe."""
    if kind == "text":
        raw = data.encode("utf-8", "replace")
        if len(raw) <= SMALL_CLIP:
            return True, None
        raw = b"T" + raw
    else:
        raw = b"I" + data
    return False, raw if len(raw) <= MAX_CLIP else None


def unpack_clip(data):
    return ("text", data[1:].decode("utf-8", "replace")) if data[:1] == b"T" else ("image", data[1:])


def _reason(exc):
    return str(getattr(exc, "strerror", None) or exc)


class Sending:
    def __init__(self, stream, name, size, extra):
        self.stream, self.name, self.size, self.extra = stream, name, size, extra
        self.position = self.acked = 0
        self.ready = True          # False mientras se espera saber por dónde seguir
        self.announced = self.ended = False


class Receiving:
    def __init__(self, folder, name=None, request=None):
        self.folder, self.name, self.request = Path(folder), name, request
        self.file = self.part = None
        self.size = self.done = 0


class Transfers:
    """Envíos y recepciones de un extremo. Los ids los elige siempre el cliente.

    on_event(id, estado, hechos, total, detalle), con estado "progress", "done", "error" o
    "cancelled".
    on_request(mensaje) atiende lo que no es parte de un envío (lo usa el anfitrión).
    on_clip(datos) recibe lo copiado en el otro equipo cuando es grande.
    """

    def __init__(self, on_event, on_request=None, on_clip=None):
        self.on_event, self.on_request, self.on_clip = on_event, on_request, on_clip
        self._clip = None  # pendiente de enviar; solo interesa lo último que se copió
        self.channel = None
        self.sending, self.receiving, self.finished = {}, {}, {}
        self._cancelled = {}  # avisos que el otro equipo aún no ha confirmado, por si hay un corte
        self._work = threading.Condition(threading.RLock())
        self._inbox = threading.Lock()
        self._closed = False
        self._worker = None
        self._rate, self._mark, self._count = 0.0, 0.0, 0
        self._flights, self._delays = deque(), deque()
        self._reported = {}
        self._outbox, self._acks = deque(), {}

    @property
    def busy(self):
        return bool(self.sending or self.receiving or self._clip or self._cancelled)

    # --- conexión ---
    def attach(self, channel):
        """Usa `channel` hasta que se cierre. Bloquea: es el bucle de lectura."""
        with self._work:
            if self._closed:
                channel.close()
                return
            old, self.channel = self.channel, channel
            self._flights.clear()
            self._delays.clear()
            self._outbox.clear()
            self._acks.clear()
            for state in self.sending.values():
                # Lo que ya se había anunciado sigue desde donde diga el otro extremo.
                state.ready = not state.announced
                state.announced = state.ended = False
                state.position = state.acked
            pending = [s.request for s in self.receiving.values() if s.request and not s.file]
            self._outbox.extend(self._cancelled.values())
            if self._worker is None:
                self._worker = threading.Thread(target=self._send_loop, daemon=True)
                self._worker.start()
            self._work.notify_all()
        if old:
            old.close()
        try:
            for request in pending:
                self._tell(**request)
            while True:
                kind, data = channel.recv()
                with self._inbox:
                    if self.channel is not channel:
                        break  # ya hay otra conexión: lo que quedaba en esta se volverá a enviar
                    if kind == b"F":
                        self._on_data(data)
                    elif kind == b"C":
                        if self.on_clip and len(data) <= MAX_CLIP:
                            self.on_clip(bytes(data))
                    elif kind == b"J":
                        self._on_message(json.loads(bytes(data)))
        except ChannelError:
            pass
        except (KeyError, ValueError, TypeError, struct.error):
            log.warning("mensaje de ficheros no válido", exc_info=True)
        finally:
            channel.close()
            with self._work:
                if self.channel is channel:
                    self.channel = None

    def _tell(self, **message):
        """Lo envía el hilo de envío. Si lo hiciera el de lectura, con las dos direcciones
        llenas ambos extremos podrían quedarse esperando a que el otro leyera."""
        with self._work:
            if self.channel:
                if message["t"] == "file_ack":
                    self._acks[message["id"]] = message["at"]  # basta con la más reciente
                else:
                    self._outbox.append(message)
                self._work.notify_all()

    def send_clip(self, data):
        """Envía `data` en cuanto haya conexión. Devuelve False si aún no la hay."""
        with self._work:
            self._clip = data
            self._work.notify_all()
            return self.channel is not None

    # --- pedir ---
    def send_file(self, tid, path, **extra):
        path = Path(path)
        stream = open(path, "rb", buffering=0)
        self.send_stream(tid, stream, path.name, os.fstat(stream.fileno()).st_size, **extra)

    def send_stream(self, tid, stream, name, size, **extra):
        with self._work:
            if tid in self.sending or len(self.sending) >= MAX_ACTIVE:
                stream.close()
                return
            self.sending[tid] = Sending(stream, name, size, extra)
            self._work.notify_all()

    def request(self, tid, folder, name=None, **message):
        """Pide algo al otro extremo y anota dónde guardarlo."""
        message["id"] = tid
        with self._work:
            self.receiving[tid] = Receiving(folder, name, message)
        self._tell(**message)

    def expect(self, tid, folder):
        with self._work:
            if tid not in self.receiving and tid not in self.finished and len(self.receiving) < MAX_ACTIVE:
                self.receiving[tid] = Receiving(folder)

    def cancel(self, tid):
        """Abandona un envío o una recepción. En los dos equipos se borra la parte ya copiada."""
        with self._inbox:  # así no puede terminar justo mientras se cancela
            if self._drop(tid, "", "cancelled"):
                notice = {"t": "file_error", "id": tid, "error": CANCELLED}
                with self._work:
                    self._cancelled[tid] = notice
                self._tell(**notice)

    # --- envío: un solo hilo, primero lo que menos falta ---
    def _next(self):
        """Lo siguiente que hay que enviar: (canal, mensajes, id, envío) o None."""
        channel = self.channel
        if not channel:
            return None
        if self._outbox or self._acks:
            notes = [{"t": "file_ack", "id": tid, "at": at} for tid, at in self._acks.items()]
            notes = [(b"J", json.dumps(note).encode()) for note in (*notes, *self._outbox)]
            self._acks.clear()
            self._outbox.clear()
            return channel, notes, None, None
        if self._clip is not None:
            clip, self._clip = self._clip, None
            return channel, [(b"C", clip)], None, None
        ready = [(s.size - s.position, tid) for tid, s in self.sending.items()
                 if (s.ready or not s.announced) and not s.ended]
        flying = sum(s.position - s.acked for s in self.sending.values())
        delay = min((d for _, d in self._delays), default=0.1)
        window = min(MAX_WINDOW, MIN_WINDOW + self._rate * (delay + QUEUE))
        if not ready or flying >= window:
            return None
        tid = min(ready)[1]
        return channel, (), tid, self.sending[tid]

    def _send_loop(self):
        while True:
            with self._work:
                while not self._closed and (job := self._next()) is None:
                    self._work.wait()
                if self._closed:
                    return
            channel, notes, tid, state = job
            try:
                for kind, data in notes:
                    channel.send(kind, data)
                if state:
                    self._send_step(channel, tid, state)
            except ChannelError:
                with self._work:
                    if self.channel is channel:
                        self.channel = None
            except (OSError, ValueError) as exc:
                self._drop(tid, _reason(exc))
                self._tell(t="file_error", id=tid, error=_reason(exc))

    def _send_step(self, channel, tid, state):
        if not state.announced:
            state.announced = True
            channel.send_json(t="file_begin", id=tid, name=state.name, size=state.size,
                              fresh=state.ready, **state.extra)
            return
        chunk = int(min(MAX_CHUNK, max(MIN_CHUNK, self._rate * 0.05)))
        with self._work:
            position = state.position
            state.stream.seek(position)
            data = state.stream.read(min(chunk, state.size - position)) if position < state.size else b""
            state.position += len(data)
            self._flights.append((tid, state.position, time.monotonic()))
        if data:
            channel.send(b"F", b"".join((DATA.pack(tid), data)))
        elif position < state.size:
            raise ValueError("err_incomplete")  # el fichero ha menguado
        else:
            state.ended = True
            channel.send_json(t="file_end", id=tid)

    # --- recepción ---
    def _begin(self, tid, state, msg):
        if state.file and state.size == int(msg["size"]):
            self._tell(t="file_from", id=tid, at=state.done)
            return
        if state.file:
            state.file.close()
            state.part.unlink(missing_ok=True)
        state.folder.mkdir(parents=True, exist_ok=True)
        state.name = safe_name(state.name or msg["name"])
        state.size, state.done = int(msg["size"]), 0
        state.part = free_path(state.folder, state.name + ".part")
        state.file = open(state.part, "xb", buffering=0)
        if not msg.get("fresh"):
            self._tell(t="file_from", id=tid, at=0)

    def _on_data(self, payload):
        tid, = DATA.unpack_from(payload)
        state = self.receiving.get(tid)
        if not state or not state.file:
            return
        data = payload[DATA.size:]
        try:
            if state.done + len(data) > state.size:
                raise ValueError("err_incomplete")
            state.file.write(data)
        except (OSError, ValueError) as exc:
            self._drop(tid, _reason(exc))
            self._tell(t="file_error", id=tid, error=_reason(exc))
            return
        state.done += len(data)
        self._tell(t="file_ack", id=tid, at=state.done)
        self._progress(tid, state.done, state.size)

    def _finish(self, tid, state):
        state.file.close()
        if state.done != state.size:
            raise ValueError("err_incomplete")
        final = free_path(state.folder, state.name)
        state.part.rename(final)
        self.receiving.pop(tid, None)
        self.finished[tid] = str(final)
        self._tell(t="file_done", id=tid, path=str(final))
        self.on_event(tid, "done", state.size, state.size, str(final))

    def _progress(self, tid, done, total):
        now = time.monotonic()
        if now - self._reported.get(tid, 0) > 0.1:
            self._reported[tid] = now
            self.on_event(tid, "progress", done, total, "")

    # --- mensajes de control ---
    def _on_message(self, msg):
        kind, tid = msg["t"], msg.get("id")
        if kind == "file_begin":
            if tid in self.finished:
                self._tell(t="file_done", id=tid, path=self.finished[tid])
                return
            if self.on_request and tid not in self.receiving and not self.on_request(msg):
                return
            state = self.receiving.get(tid)
            if state:
                self._guarded(tid, self._begin, state, msg)
        elif kind == "file_end":
            state = self.receiving.get(tid)
            if state and state.file:
                self._guarded(tid, self._finish, state)
        elif kind in ("file_ack", "file_from", "file_done"):
            self._on_sent(kind, tid, msg)
        elif kind == "file_error":
            if msg.get("error") == CANCELLED:
                self._tell(t="file_cancelled", id=tid)
                if tid in self.finished:
                    self._undo(tid)
                    return
            self._drop(tid, str(msg.get("error", "")))
        elif kind == "file_cancelled":
            with self._work:
                self._cancelled.pop(tid, None)
        elif self.on_request:
            self.on_request(msg)

    def _guarded(self, tid, action, *args):
        try:
            with quien.acting():
                action(tid, *args)
        except (OSError, ValueError) as exc:
            self._drop(tid, _reason(exc))
            self._tell(t="file_error", id=tid, error=_reason(exc))

    def _on_sent(self, kind, tid, msg):
        with self._work:
            state = self.sending.get(tid)
            if not state:
                return
            if kind == "file_done":
                del self.sending[tid]
                state.stream.close()
            else:
                at = min(state.size, max(0, int(msg["at"])))
                if kind == "file_from":
                    state.position, state.ready = at, True
                else:
                    self._measure(tid, at, at - state.acked)
                state.acked = at
            self._work.notify_all()
        if kind == "file_done":
            self.on_event(tid, "done", state.size, state.size, str(msg.get("path", "")))
        else:
            self._progress(tid, state.acked, state.size)

    def _measure(self, tid, at, size):
        """Actualiza la velocidad de entrega y el menor retardo de los últimos segundos."""
        now = time.monotonic()
        while self._flights and (self._flights[0][0] != tid or self._flights[0][1] <= at):
            owner, _, start = self._flights.popleft()
            if owner == tid:
                self._delays.append((now, now - start))
        while self._delays and self._delays[0][0] < now - 10:
            self._delays.popleft()
        self._count += max(0, size)
        elapsed = now - self._mark
        if elapsed > 2:  # llevaba parado
            self._mark, self._count = now, 0
        elif elapsed > 0.1:
            speed = self._count / elapsed
            self._rate += (speed - self._rate) * 0.5
            self._mark, self._count = now, 0

    def _undo(self, tid):
        """Quien enviaba lo canceló cuando aquí acababa de terminar, y aún no lo sabía."""
        try:
            with quien.acting():
                Path(self.finished.pop(tid)).unlink(missing_ok=True)
        except OSError as exc:
            log.warning("no se pudo borrar un fichero cancelado: %s", exc)

    def _drop(self, tid, detail, state="error"):
        """Quita una transferencia y lo que hubiera a medias. Devuelve si existía."""
        with self._work:
            sent, got = self.sending.pop(tid, None), self.receiving.pop(tid, None)
            self._work.notify_all()
        if sent:
            sent.stream.close()
        if got and got.file:
            got.file.close()
            try:
                with quien.acting():
                    got.part.unlink(missing_ok=True)
            except OSError as exc:
                log.warning("quedó un fichero a medias: %s", exc)
        if sent or got:
            self.on_event(tid, state, 0, (sent or got).size, detail)
        return bool(sent or got)

    def close(self):
        with self._work:
            self._closed = True
            self._work.notify_all()
        if self.channel:
            self.channel.close()
        for tid in list(self.sending) + list(self.receiving):
            self._drop(tid, "")
