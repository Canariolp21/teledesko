"""Mide la línea entre los dos equipos de una sesión, para saber por qué va lenta.

Envía datos por UDP y por TCP sin pasar por iroh ni por el control de caudal, y a la vez anota lo
que tarda la conexión de Teledesko. Si la línea responde bien y Teledesko no, el límite está en
Teledesko; si las dos van mal, está en la red.

Los dos equipos se ponen de acuerdo por la sesión, que ya está cifrada: por ahí viajan las direcciones
y una clave que solo sirve para esta prueba. Quien no la conoce no recibe respuesta.
"""
import hashlib
import hmac
import logging
import os
import platform
import queue
import re
import secrets
import socket
import struct
import subprocess
import threading
import time
from dataclasses import dataclass

from . import VERSION
from .i18n import tr
from .red import local_ip

log = logging.getLogger("medidor")
STUN = (("stun.l.google.com", 19302), ("stun.cloudflare.com", 3478))
TCP_TARGETS = (("8.8.8.8", 443), ("1.1.1.1", 443))
ALONE_SECONDS = 12       # cada equipo por su cuenta contra internet
CONTACT_SECONDS = 20
GAP = 1.5                # entre pruebas, para que llegue lo que venga con retraso
BIG, TINY = 1100, 100    # bytes por paquete
GROUP = 8                # paquetes por envío agrupado
HELLO = struct.Struct(">c8sB")         # tipo, firma, si ya se oye al otro
GO = struct.Struct(">c8sd")            # segundos que faltan para empezar
DATA = struct.Struct(">c8sB")          # tipo, firma, prueba
PROBE = struct.Struct(">c8sBdd")       # ..., hora de salida, hora en el otro equipo


@dataclass(frozen=True)
class Test:
    name: str            # su texto es «m_» más esto
    up: int = 0          # kbit/s del equipo controlado al que controla
    down: int = 0
    size: int = BIG
    burst: float = 0     # segundos entre ráfagas
    grouped: bool = False
    tcp: str = ""        # "ping", "up" o "down"
    seconds: float = 6


TESTS = (
    Test("idle", seconds=8),
    Test("up", up=100),
    Test("up", up=300),
    Test("up", up=700),
    Test("up", up=1500),
    Test("up_small", up=300, size=TINY),
    Test("up_burst", up=700, burst=0.1),
    Test("up_grouped", up=700, grouped=True),
    Test("down", down=300),
    Test("down", down=1500),
    Test("tcp_idle", tcp="ping"),
    Test("tcp_up", tcp="up", seconds=9),
    Test("tcp_down", tcp="down", seconds=9),
    Test("idle_end"),
)
TOTAL_SECONDS = ALONE_SECONDS + round(sum(test.seconds + GAP for test in TESTS))


def stun(sock):
    """Dirección con la que sale este socket a internet, o None."""
    transaction = secrets.token_bytes(12)
    request = struct.pack(">HHI", 1, 0, 0x2112A442) + transaction
    for server in STUN * 2:
        try:
            sock.sendto(request, (socket.gethostbyname(server[0]), server[1]))
            sock.settimeout(1)
            data = sock.recvfrom(1024)[0]
        except OSError:
            continue
        if data[8:20] != transaction:
            continue
        at = 20
        while at + 4 <= len(data):
            kind, size = struct.unpack_from(">HH", data, at)
            if kind == 0x20 and size == 8:
                port, ip = struct.unpack_from(">HI", data, at + 6)
                return socket.inet_ntoa(struct.pack(">I", ip ^ 0x2112A442)), port ^ 0x2112
            at += 4 + (size + 3) // 4 * 4
    return None


def alone():
    """Lo que tarda este equipo en llegar a internet por UDP, TCP y ping, sin contar con el otro.

    Separa el tramo de cada equipo de la ruta entre los dos. Devuelve listas de ms, con None si no
    hubo respuesta.
    """
    udp, tcp, stop = {}, [], threading.Event()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(0.3)
    sock.bind(("0.0.0.0", 0))

    def answers():
        while not stop.is_set():
            try:
                data = sock.recvfrom(1024)[0]
            except OSError:
                continue
            asked = udp.get(data[8:20])
            if asked and asked[1] is None:
                asked[1] = (time.monotonic() - asked[0]) * 1000

    def calls():
        turn = 0
        while not stop.is_set():
            begin = time.monotonic()
            try:
                socket.create_connection(TCP_TARGETS[turn % len(TCP_TARGETS)], timeout=4).close()
                tcp.append((time.monotonic() - begin) * 1000)
            except OSError:
                tcp.append(None)
            turn += 1
            stop.wait(0.4)

    servers = []
    for host, port in STUN:
        try:
            servers.append((socket.gethostbyname(host), port))
        except OSError:
            pass
    ping = Ping()
    begin, turn = time.monotonic(), 0
    for work in (answers, calls):
        threading.Thread(target=work, daemon=True).start()
    while time.monotonic() - begin < ALONE_SECONDS:
        if servers and time.monotonic() - begin < ALONE_SECONDS - 2:  # el final, para las respuestas lentas
            transaction = secrets.token_bytes(12)
            udp[transaction] = [time.monotonic(), None]
            try:
                sock.sendto(struct.pack(">HHI", 1, 0, 0x2112A442) + transaction, servers[turn % len(servers)])
            except OSError:
                pass
            turn += 1
        time.sleep(0.2)
    stop.set()
    ping.stop()
    sock.close()
    return dict(udp=[ms for _, ms in udp.values()], tcp=list(tcp), ping=ping.between(begin, time.monotonic()))


def percentile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else None


def number(value):
    return "-" if value is None else f"{value:.0f}"


def pair(values):
    return f"{number(percentile(values, .5))} / {number(percentile(values, .95))}"


def seen(values):
    """Resumen de una lista de ms en la que None es «sin respuesta»."""
    got = [value for value in values if value is not None]
    return tr("m_seen", usual=pair(got), top=number(max(got, default=None)), lost=len(values) - len(got), sent=len(values))


class Ping:
    """El ping del sistema a internet, mientras dura la prueba."""

    def __init__(self):
        self.times = []  # (hora, ms o None)
        windows = platform.system() == "Windows"
        command = ["ping", "-t" if windows else "-n", "8.8.8.8"]
        try:
            self._process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                             stdin=subprocess.DEVNULL, creationflags=0x08000000 if windows else 0)
        except OSError:
            self._process = None
            return
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self._process.stdout:
            if not line.strip() or b"8.8.8.8" in line and b"ttl" not in line.lower():
                continue  # la cabecera
            found = re.search(rb"[=<]\s*([\d.]+)\s*ms", line) if b"ttl" in line.lower() else None
            self.times.append((time.monotonic(), float(found[1]) if found else None))

    def stop(self):
        if self._process:
            self._process.kill()
            self._process.wait()

    def between(self, start, end):
        return [ms for when, ms in list(self.times) if start <= when <= end]


class Side:
    """La parte de la medición que es igual en los dos equipos."""

    def __init__(self, key, controls, port=0):
        self.controls = controls
        self.token = hmac.digest(key, b"medidor", hashlib.sha256)[:8]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.server, self.stopped = None, threading.Event()
        try:
            if platform.system() == "Windows":  # que un aviso de «puerto cerrado» no corte la recepción
                self.sock.ioctl(0x9800000C, False)
        except (OSError, ValueError):
            pass
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
        self.sock.bind(("0.0.0.0", port))
        self.port = self.sock.getsockname()[1]
        self.public = stun(self.sock)
        self.sock.settimeout(0.5)
        self.peer = None
        self.heard, self.go = threading.Event(), threading.Event()
        self.start = self.test = 0
        blank = lambda: dict(sent=0, packets=0, bytes=0, first=0.0, last=0.0, probes_sent=0, probes=0)
        self.counts = [blank() for _ in TESTS]
        self.samples = [[] for _ in TESTS]  # (ida, vuelta) de cada sonda, con los relojes sin ajustar
        self.tcp = {}

    # --- contacto ---
    def addresses(self, extra=()):
        """Por dónde puede encontrar el otro equipo a este."""
        found = [self.public] if self.public else []
        found += [(ip, self.port) for ip in (*([self.public[0]] if self.public else []), *extra, local_ip())]
        return list(dict.fromkeys(found))[:8]

    def meet(self, addresses, patience=0):
        """Llama a esas direcciones hasta que los dos se oyen."""
        threading.Thread(target=self._receive, daemon=True).start()
        deadline = time.monotonic() + CONTACT_SECONDS + patience
        while time.monotonic() < deadline and not self.stopped.is_set():
            hello = HELLO.pack(b"H", self.token, self.peer is not None)
            for address in ([self.peer] if self.peer else addresses):
                self._send(hello, address)
            if self.heard.wait(0.2):
                break
        else:
            return False
        for _ in range(3):  # que el otro equipo también lo sepa
            self._send(HELLO.pack(b"H", self.token, True), self.peer)
        if self.controls:
            begin = time.monotonic() + 3
            self.start = begin
            while (left := begin - time.monotonic()) > 0.3:
                self._send(GO.pack(b"G", self.token, left), self.peer)
                time.sleep(0.1)
            return True
        return self.go.wait(10)

    def _send(self, data, address):
        try:
            self.sock.sendto(data, tuple(address))
        except OSError:
            pass

    def _receive(self):
        while not self.stopped.is_set():
            try:
                data, address = self.sock.recvfrom(2048)
            except TimeoutError:
                continue
            except OSError:
                if self.stopped.is_set():
                    return
                time.sleep(0.01)
                continue
            now, kind = time.monotonic(), data[:1]
            if not hmac.compare_digest(data[1:9], self.token):
                continue
            if kind == b"H" and len(data) == HELLO.size:
                self.peer = address
                if data[9]:
                    self.heard.set()
                else:
                    self._send(HELLO.pack(b"H", self.token, True), address)
            elif kind == b"G" and len(data) == GO.size and not self.controls:
                start = now + min(5, GO.unpack(data)[2])
                self.start = min(self.start or start, start)  # el aviso que menos ha tardado
                self.go.set()
            elif kind in (b"D", b"B", b"b") and len(data) > 9 and data[9] < len(TESTS):
                self._count(kind, data, now)

    def _count(self, kind, data, now):
        count = self.counts[data[9]]
        if kind == b"D":
            count["packets"] += 1
            count["bytes"] += len(data)
            count["first"] = count["first"] or now
            count["last"] = now
        elif kind == b"B" and len(data) >= PROBE.size:
            count["probes"] += 1
            sent = PROBE.unpack_from(data)[3]
            self._send(PROBE.pack(b"b", self.token, data[9], sent, now), self.peer)
        elif kind == b"b" and len(data) == PROBE.size:
            sent, there = PROBE.unpack(data)[3:]
            self.samples[data[9]].append((there - sent, now - there))

    # --- pruebas ---
    def run(self):
        """Hace todas las pruebas a sus horas. Los dos equipos siguen el mismo horario."""
        threading.Thread(target=self._probes, daemon=True).start()
        at = self.start
        for number, test in enumerate(TESTS):
            time.sleep(max(0, at - time.monotonic()))
            self.test, end = number, at + test.seconds
            rate = test.down if self.controls else test.up
            if test.tcp and not self.controls:
                self._tcp(test, end)
            elif rate:
                self._transmit(number, test, rate, end)
            time.sleep(max(0, end - time.monotonic()))
            at = end + GAP
        time.sleep(GAP)

    def _probes(self):
        while not self.stopped.is_set():
            number, now = self.test, time.monotonic()
            if now >= self.start:
                self.counts[number]["probes_sent"] += 1
                self._send(PROBE.pack(b"B", self.token, number, now, 0) + bytes(40), self.peer)
            time.sleep(0.1)

    def _group(self, size):
        """Pide al sistema que parta cada envío en paquetes de ese tamaño, como hace iroh."""
        self.sock.setsockopt(17, 2 if platform.system() == "Windows" else 103, size)

    def _transmit(self, number, test, rate, end):
        each = GROUP if test.grouped else 1
        data = DATA.pack(b"D", self.token, number).ljust(test.size, b"\0") * each
        try:
            if test.grouped:
                self._group(test.size)
        except OSError:
            self.counts[number]["sent"] = -1  # este sistema no sabe hacerlo
            return
        try:
            begin, gap, sent = time.monotonic(), test.size * 8 / (rate * 1000), 0
            while (now := time.monotonic()) < end:
                due = now - begin
                if test.burst:
                    due = (due // test.burst + 1) * test.burst
                while (sent + each) * gap <= due:
                    self._send(data, self.peer)
                    sent += each
                time.sleep(0.002)
            self.counts[number]["sent"] = sent
        finally:
            if test.grouped:
                self._group(0)

    # --- TCP: llama el equipo controlado, que suele ser el que no puede recibir llamadas ---
    def listen(self):
        try:
            self.server = socket.create_server(("0.0.0.0", self.port))
        except OSError as exc:
            log.info("no se medirá por TCP: %s", exc)
            return
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while not self.stopped.is_set():
            try:
                sock = self.server.accept()[0]
            except OSError:
                return
            threading.Thread(target=self._answer, args=(sock,), daemon=True).start()

    def _answer(self, sock):
        with sock:
            try:
                sock.settimeout(10)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                hello = b""
                while len(hello) < 9 and (piece := sock.recv(9 - len(hello))):
                    hello += piece
                if len(hello) < 9 or not hmac.compare_digest(hello[:8], self.token):
                    return
                if hello[8:] == b"p":
                    while byte := sock.recv(1):
                        sock.sendall(byte)
                elif hello[8:] == b"u":
                    total = first = 0
                    while piece := sock.recv(65536):
                        last = time.monotonic()
                        first = first or last
                        total += len(piece)
                        self.tcp["up"] = total * 8 / 1000 / max(0.5, last - first)
                elif hello[8:] == b"d":
                    end = time.monotonic() + 6
                    while time.monotonic() < end:
                        sock.sendall(bytes(8192))
            except OSError:
                pass

    def _tcp(self, test, end):
        if test.tcp != "ping" and "ping" not in self.tcp:
            return
        try:
            with socket.create_connection(self.peer, timeout=5) as sock:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.sendall(self.token + test.tcp[:1].encode())
                if test.tcp == "ping":
                    times = []
                    while time.monotonic() < end - 0.3:
                        begin = time.monotonic()
                        sock.sendall(b".")
                        if not sock.recv(1):
                            break
                        times.append((time.monotonic() - begin) * 1000)
                        self.tcp["ping"], self.tcp["ping_worst"] = percentile(times, 0.5), percentile(times, 0.95)
                        time.sleep(0.1)
                elif test.tcp == "up":
                    while time.monotonic() < end - 3:
                        sock.sendall(bytes(8192))
                else:
                    total, begin = 0, time.monotonic()
                    while piece := sock.recv(65536):
                        total += len(piece)
                        self.tcp["down"] = total * 8 / 1000 / max(0.5, time.monotonic() - begin)
        except OSError as exc:
            log.info("medición por TCP: %s", exc)

    def close(self):
        self.stopped.set()
        self.sock.close()
        if self.server:
            try:
                self.server.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.server.close()


def open_side(key, controls, port=0):
    """Con un puerto fijo, espera un poco a que quede libre; si no, usa cualquiera."""
    deadline = time.monotonic() + 8
    while port and time.monotonic() < deadline:
        try:
            return Side(key, controls, port)
        except OSError:
            time.sleep(0.5)
    return Side(key, controls)


class Hosted:
    """El equipo controlado: hace su parte cuando se lo pide quien controla."""

    def __init__(self, reply):
        self.reply, self.busy = reply, False

    def message(self, msg):
        if msg["step"] == "start" and not self.busy:
            key = bytes.fromhex(msg["key"])
            addresses = [(str(ip), int(port)) for ip, port in msg["addresses"][:8] if 1024 <= int(port) <= 65535]
            for ip, _ in addresses:
                socket.inet_aton(ip)  # solo direcciones: ni nombres ni otra cosa
            if len(key) != 32:
                raise ValueError("clave")
            self.busy = True
            threading.Thread(target=self._run, args=(key, addresses), daemon=True).start()

    def _run(self, key, addresses):
        side = ping = None
        result = dict(contact=False)
        try:
            side = Side(key, controls=False)
            self.reply(dict(t="measure", step="ready", addresses=side.addresses()))
            result["alone"] = alone()
            met = side.meet(addresses)
            log.info("medición: puerto propio %d, visto desde internet %s; se oye al otro equipo: %s; contacto: %s",
                     side.port, side.public[1] if side.public else "?", side.peer is not None, met)
            if met:
                ping = Ping()
                side.run()
                result.update(contact=True, counts=side.counts, tcp=side.tcp,
                              ping=[ping.between(side.start, side.start + TESTS[0].seconds),
                                    ping.between(side.start, time.monotonic())])
        except Exception:
            log.exception("no se pudo medir")
        finally:
            if side:
                side.close()
            if ping:
                ping.stop()
            self.busy = False
            self.reply(dict(t="measure", step="result", **result))


class Meter:
    """El equipo que controla: organiza la medición y escribe el informe."""

    def __init__(self, send, path, port=0, free_port=None, addresses=()):
        self.send = send            # al otro equipo, por la sesión
        self.path = path            # () -> [(ms, vía)] de las conexiones de Teledesko
        self.port, self.free_port, self.extra = port, free_port, addresses
        self.inbox = queue.Queue()
        self.link = []              # (hora, ms de la mejor conexión, ms de la peor)

    def run(self):
        """Devuelve el informe. Si los dos equipos no logran hablarse aparte de la sesión, solo lleva
        lo que ha medido cada uno por su cuenta."""
        key, side, ping = secrets.token_bytes(32), None, None
        if self.free_port:
            self.free_port()
        try:
            side = open_side(key, True, self.port)
            side.listen()
            self.send(t="measure", step="start", key=key.hex(), addresses=side.addresses(self.extra))
            other = self._wait("ready", 40)
            watching = threading.Thread(target=self._watch, args=(side,), daemon=True)
            watching.start()
            mine = alone()
            met = bool(other) and side.meet([(str(ip), int(port)) for ip, port in other["addresses"][:8]], patience=10)
            log.info("medición: puerto propio %d, visto desde internet %s; el otro equipo %s; se le oye: %s; contacto: %s", side.port,
                     side.public[1] if side.public else "?", "responde" if other else "no responde",
                     side.peer is not None, met)
            if met:
                ping = Ping()
                side.run()
            result = self._wait("result", 90) or {}
            return self._heading(mine, result.get("alone")) + (self._report(side, ping, result) if met else
                                                               tr("m_no_contact") + "\n")
        finally:
            if side:
                side.close()
            if ping:
                ping.stop()

    def _wait(self, step, seconds):
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            try:
                msg = self.inbox.get(timeout=left)
            except queue.Empty:
                break
            if msg.get("step") == step:
                return msg
        return None

    def _watch(self, side):
        while not side.stopped.wait(0.5):
            found = self.path()
            if found:
                self.link.append((time.monotonic(), min(found), max(found)))

    def _heading(self, mine, theirs):
        delays = [low for _, low, _ in self.link]
        lines = [f"{tr('m_title')} · {time.strftime('%Y-%m-%d %H:%M')} · Teledesko {VERSION}",
                 tr("m_alone")]
        for name, found in ((tr("m_remote"), theirs), (tr("m_this"), mine)):
            lines += [f"· {name}"] + ([f"    {kind}: {seen(found[key])}" for kind, key in
                                       (("UDP", "udp"), (tr("m_tcp_open"), "tcp"), ("Ping", "ping"))] if found else ["    " + tr("m_no_data")])
        lines += ["· " + tr("m_meanwhile", delay=pair(delays)), "", ""]
        return "\n".join(lines)

    def _report(self, side, ping, result):
        if not result.get("contact"):
            result = dict(counts=None, tcp={}, ping=[[], []])
        theirs, tcp = result["counts"], {**side.tcp, **result["tcp"]}
        lost = lambda sent, got: f"{max(0, 100 * (sent - got) / sent) if sent else 0:.1f} %"
        every = [sample for samples in side.samples for sample in samples]
        if not every:
            return tr("m_no_answer") + "\n"
        there, back = min(s[0] for s in every), min(s[1] for s in every)
        idle = percentile([(a + b) * 1000 for a, b in side.samples[0]], 0.5)
        lines = [tr("m_between"), tr("m_legend"), ""]
        good, at = 0, side.start
        for n, test in enumerate(TESTS):
            end = at + test.seconds
            trips = [(a + b) * 1000 for a, b in side.samples[n]]
            mine, other = side.counts[n], theirs[n] if theirs else None
            lines += ["· " + tr("m_" + test.name, rate=test.up or test.down),
                      "    " + tr("m_line", trip=pair(trips), up=pair([(b - back) * 1000 for a, b in side.samples[n]]),
                                  down=pair([(a - there) * 1000 for a, b in side.samples[n]]),
                                  lost=lost(mine["probes_sent"], len(trips)))]
            link = [(low, high) for when, low, high in self.link if at <= when <= end + GAP]
            lines.append("    " + tr("m_teledesko", best=pair([v[0] for v in link]), worst=pair([v[1] for v in link])))
            sender, receiver = (other, mine) if test.up else (mine, other)
            if (test.up or test.down) and sender and receiver:
                if sender["sent"] < 0:
                    lines.append("    " + tr("m_unsupported"))
                else:
                    rate = receiver["bytes"] * 8 / 1000 / max(0.5, receiver["last"] - receiver["first"])
                    lines.append("    " + tr("m_arrived", rate=f"{rate:.0f}", sent=sender["sent"],
                                                lost=lost(sender["sent"], receiver["packets"])))
                    fine = (sender["sent"] and receiver["packets"] > sender["sent"] * 0.95 and rate > test.up * 0.85
                            and trips and idle is not None and percentile(trips, 0.5) < idle + 200)
                    if test.up and test.size == BIG and not test.burst and not test.grouped and fine:
                        good = max(good, test.up)
            at = end + GAP
        ours = ping.between(side.start, time.monotonic())
        lines += ["", tr("m_tcp", trip=number(tcp.get("ping")), worst=number(tcp.get("ping_worst")), up=number(tcp.get("up")),
                        down=number(tcp.get("down"))) if "ping" in tcp else tr("m_no_tcp"),
                  tr("m_ping_remote", idle=seen(result["ping"][0]), total=seen(result["ping"][1])),
                  tr("m_ping_this", total=seen(ours)), "", tr("m_verdict")]
        during = [low for when, low, _ in self.link if side.start <= when <= side.start + TESTS[0].seconds + GAP]
        teledesko = percentile(during, 0.5)
        if idle is not None and teledesko is not None and teledesko > idle * 1.5 + 150:
            lines.append("- " + tr("m_by_teledesko", line=f"{idle:.0f}", teledesko=f"{teledesko:.0f}"))
        elif idle is not None and idle > 400:
            lines.append("- " + tr("m_by_network", line=f"{idle:.0f}"))
        lines.append("- " + (tr("m_up_good", rate=good) if good else tr("m_up_bad")))
        return "\n".join(lines) + "\n"
