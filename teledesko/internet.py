"""Conexión por internet sin servidor propio, mediante la biblioteca iroh.

Los dos equipos se localizan por el ID y abren un camino directo entre sus routers.
Si la red no lo permite, iroh reenvía el tráfico por sus repetidores públicos. Por
encima va siempre el cifrado de canal.py, así que nadie en medio puede leer nada.

Entre los dos equipos se abren varias conexiones y cada flujo de datos se reparte entre
ellas (clase Flow). QUIC frena mucho una conexión cada vez que se pierde un paquete; con
varias, una wifi mala o un móvil con poca cobertura solo frenan una parte.

En iroh cada equipo es una clave pública. Aquí la clave se calcula a partir del ID de
9 cifras: quien conoce el ID sabe a quién buscar sin preguntar a ningún servidor
nuestro. Por eso esa clave NO demuestra la identidad; de eso se encarga la contraseña.
"""
import asyncio
import functools
import gc
import hashlib
import ipaddress
import logging
import secrets
import socket
import struct
import threading
import time

import iroh

from .canal import ChannelError
from .subida import HEADERS, Others

log = logging.getLogger("internet")
ALPN = b"teledesko/3"
CONNECT_TIMEOUT = 25
MAX_INCOMING = 24
CONNECTIONS, FILE_CONNECTIONS = 4, 8  # para la sesión y para los ficheros
MAX_FLOWS = 4                      # la sesión, los ficheros y los que se están sustituyendo
MIN_PIECE, MAX_PIECE = 8 * 1024, 128 * 1024
FAR = 0.25                         # segundos de ida y vuelta que ya son muchos
SMALL = 600                        # hasta este tamaño se envía por duplicado
WINDOW = 32 * 1024 * 1024
HELLO = struct.Struct(">16sI")     # a qué grupo de conexiones y a qué flujo pertenece
PIECE = struct.Struct(">II")       # número y tamaño; con tamaño 0, el número son bytes recibidos


@functools.lru_cache(8)
def key_for(peer_id: str) -> bytes:
    # Costosa a propósito, para que no se puedan recorrer todos los ID con facilidad.
    return hashlib.scrypt(peer_id.encode(), salt=b"teledesko-id-v1", n=2**16, r=8, p=1,
                          maxmem=128 * 1024 * 1024, dklen=32)


def address_of(peer_id):
    public = iroh.SecretKey.from_bytes(key_for(peer_id)).public()
    return iroh.EndpointAddr(public, None, [])


def public_ip(addresses):
    """La IP pública entre las direcciones que iroh ha averiguado de este equipo, o ""."""
    found = []
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address.rsplit(":", 1)[0].strip("[]"))
        except ValueError:
            continue
        if ip.is_global:
            found.append(ip)
    return str(min(found, key=lambda ip: ip.version, default=""))  # mejor la IPv4, si hay


async def announce(endpoint, port):
    """Con un puerto fijo abierto en el router, da por buena la dirección pública con ese puerto.

    Es lo que permite el camino directo cuando el otro equipo está en una red que no deja
    entrar a nadie, como la de los móviles: desde allí sí se puede llamar a esta dirección.
    """
    while port and not endpoint.is_closed():
        ip = public_ip(endpoint.addr().direct_addresses())
        if ip:
            if ":" not in ip:  # por IPv6 no hay puertos que traducir
                await endpoint.add_external_addr(f"{ip}:{port}")
            return
        await asyncio.sleep(0.5)


async def bind_fixed(key, ports):
    """Abre el primero de esos puertos que esté libre; si no hay ninguno, uno cualquiera.

    Devuelve también el puerto, o 0 si no es ninguno de los pedidos.
    """
    for port in ports:
        try:
            return await bind(key, port), port
        except iroh.IrohError as exc:
            log.warning("puerto UDP %d no disponible: %s", port, exc.message())
    return await bind(key), 0


async def bind(key=None, port=0):
    builder = iroh.EndpointBuilder()
    builder.apply_n0()
    builder.alpns([ALPN])
    if key:
        builder.secret_key(key)
    if port:
        builder.bind_addr(f"0.0.0.0:{port}")
    return await builder.bind()


async def _release(endpoint, jobs):
    """Cierra y deja libre el puerto. iroh no lo suelta al cerrar, sino cuando ya nadie recuerda la
    conexión; si no, el puerto abierto en el router seguiría ocupado y la siguiente usaría otro."""
    await endpoint.close()
    # Al cerrar terminan solas las tareas que esperaban a iroh. Cancelarlas antes las dejaría colgadas.
    if jobs:
        await asyncio.wait(jobs, timeout=1)
    for job in jobs:
        job.cancel()
    _loop().call_later(0.2, gc.collect)


@functools.lru_cache(1)
def _loop():
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    return loop


def _pair():
    """Socket normal para el canal (hilos) y su pareja para asyncio."""
    ours, theirs = socket.socketpair()
    ours.setblocking(False)
    return ours, theirs


class _Lane:
    """Una de las conexiones por las que viaja un flujo."""

    def __init__(self, connection, stream):
        self.connection, self.send, self.recv = connection, stream.send(), stream.recv()
        self.written = self.confirmed = self.received = 0
        self.ended = False
        self.lock, self.ack = asyncio.Lock(), asyncio.Event()
        self.cwnd, self.rtt, self.relayed, self._checked = 16_000, 0.1, False, 0.0

    def check(self):
        """Actualiza lo que se sabe del camino, como mucho cada 0,1 s."""
        now = time.monotonic()
        if now - self._checked > 0.1:
            self._checked = now
            for path in self.connection.paths():
                if path.is_selected:
                    self.cwnd = max(path.stats.cwnd, 3000)
                    self.rtt = max(path.stats.rtt_ms, 1) / 1000
                    self.relayed = path.is_relay

    def eta(self, size):
        """Cuánto tardaría en llegar un trozo por aquí."""
        self.check()
        return self.rtt * (0.5 + (self.written - self.confirmed + size) / self.cwnd)

    async def write(self, data):
        async with self.lock:
            await self.send.write_all(data)


class Flow:
    """Une un socket local con su pareja en el otro equipo, repartiendo los datos entre
    varias conexiones y ordenándolos al llegar."""

    def __init__(self, sock, priority):
        self.sock, self.priority = sock, priority
        self.lanes, self._tasks = [], set()
        self._room = asyncio.Event()
        self._next, self._waiting = 0, {}
        self._arrived = asyncio.Event()
        self.closed = asyncio.Event()
        self._start(self._outgoing())
        self._start(self._deliver())

    def _start(self, job):
        task = asyncio.create_task(self._guard(job))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _guard(self, job):
        """Si algo falla se cierra todo: la sesión se recupera abriendo otro flujo."""
        try:
            await job
        except (iroh.IrohError, OSError, ValueError, TimeoutError, asyncio.IncompleteReadError):
            self.close()

    async def add(self, connection, stream):
        await stream.send().set_priority(self.priority)
        lane = _Lane(connection, stream)
        self.lanes.append(lane)
        self._start(self._incoming(lane))
        self._start(self._confirm(lane))
        self._room.set()

    def close(self):
        if self.closed.is_set():
            return
        self.closed.set()
        for task in self._tasks:
            if task is not asyncio.current_task():
                task.cancel()
        # Después de cancelar: Windows no puede cancelar una lectura de un socket ya cerrado.
        asyncio.get_running_loop().call_soon(self.sock.close)

    # --- envío ---
    async def _outgoing(self):
        loop, number = asyncio.get_running_loop(), 0
        while not self.lanes:
            await self._room.wait()
        while True:
            size = min(MAX_PIECE, max(MIN_PIECE, max(lane.cwnd for lane in self.lanes)))
            data = await loop.sock_recv(self.sock, size)
            if not data:
                break
            while sum(lane.written - lane.confirmed for lane in self.lanes) > WINDOW:
                self._room.clear()
                await self._room.wait()
            self.lanes[0].check()
            if self.lanes[0].relayed:
                # Por el repetidor todas las conexiones comparten el mismo camino, a menudo muy
                # estrecho: repartir o duplicar solo lo llena.
                lanes = self.lanes[:1]
            else:
                lanes = sorted(self.lanes, key=lambda lane: lane.eta(len(data)))
            piece = PIECE.pack(number, len(data)) + data
            number = (number + 1) & 0xFFFFFFFF
            # Ratón, teclado y confirmaciones van por dos caminos: si uno pierde el paquete,
            # el otro llega a tiempo.
            for lane in lanes[:2 if len(data) <= SMALL else 1]:
                lane.written += len(piece)
                await lane.write(piece)
        for lane in self.lanes:
            await lane.send.finish()
        # Espera a que lo último llegue: cerrar antes lo descartaría.
        await asyncio.wait_for(asyncio.gather(*(lane.send.stopped() for lane in self.lanes)), 3)
        self.close()

    async def _confirm(self, lane):
        while True:
            await lane.ack.wait()
            lane.ack.clear()
            await lane.write(PIECE.pack(lane.received & 0xFFFFFFFF, 0))
            lane.check()
            await asyncio.sleep(min(0.2, max(0.005, lane.rtt / 4)) if lane.relayed or lane.rtt > FAR else 0.005)

    # --- recepción ---
    async def _incoming(self, lane):
        while True:
            try:
                head = await lane.recv.read_exact(PIECE.size)
            except iroh.IrohError:
                return await self._ended(lane)
            number, size = PIECE.unpack(head)
            if size == 0:
                lane.confirmed += (number - lane.confirmed) & 0xFFFFFFFF
                self._room.set()
                continue
            if size > MAX_PIECE or len(self._waiting) > 2 * WINDOW // MIN_PIECE:
                raise ValueError("trozo no válido")
            data = await lane.recv.read_exact(size)
            lane.received += PIECE.size + size
            lane.ack.set()
            ahead = (number - self._next) & 0xFFFFFFFF
            if ahead < 1 << 31:  # lo demás son duplicados
                self._waiting[number] = data
                if not ahead:
                    self._arrived.set()

    async def _ended(self, lane):
        """El otro lado ha cerrado: se entrega lo que falte por llegar y se termina."""
        lane.ended = True
        for _ in range(100):
            if all(other.ended for other in self.lanes) and self._next not in self._waiting \
                    and not self._delivering:
                break
            await asyncio.sleep(0.01)
        self.close()

    _delivering = False

    async def _deliver(self):
        loop = asyncio.get_running_loop()
        while True:
            await self._arrived.wait()
            self._arrived.clear()
            self._delivering = True
            while (data := self._waiting.pop(self._next, None)) is not None:
                self._next = (self._next + 1) & 0xFFFFFFFF
                await loop.sock_sendall(self.sock, data)
            self._delivering = False


def _keep(task):
    _running.add(task)
    task.add_done_callback(_running.discard)
    return task


_running = set()  # asyncio no guarda referencia a las tareas en marcha


# --- equipo controlado ---

class Listener:
    """Recibe conexiones por internet para un ID.

    on_state("connecting" | "on" | "error", IP pública o ""), on_socket(socket).
    """

    def __init__(self, peer_id, on_socket, on_state, port=0):
        self.port = port
        self.others = 0  # kbit/s que suben los demás programas durante una sesión, si estorban
        self.peer_id, self.on_socket, self.on_state = peer_id, on_socket, on_state
        self._active = set()
        self._flows = {}   # (equipo, grupo, número) -> flujo
        self._groups = {}  # (equipo, grupo) -> sus conexiones
        self._task = asyncio.run_coroutine_threadsafe(self._run(), _loop())

    def stop(self):
        self._task.cancel()

    async def _run(self):
        self.on_state("connecting", "")
        key = await asyncio.to_thread(key_for, self.peer_id)
        while True:
            endpoint, jobs = None, []
            try:
                endpoint, port = await bind_fixed(key, [self.port] if self.port else [])
                jobs = [asyncio.create_task(job) for job in (
                    self._accept(endpoint), self._watch(endpoint), announce(endpoint, port))]
                # Con wait() y no gather(): al parar, estas tareas deben acabar solas (ver _release).
                for job in (await asyncio.wait(jobs, return_when=asyncio.FIRST_EXCEPTION))[0]:
                    job.result()
            except iroh.IrohError as exc:
                log.warning("sin conexión a internet: %s", exc.message())
            finally:
                if endpoint:
                    await _release(endpoint, jobs)
                    endpoint = None
                jobs.clear()
            self.on_state("error", "")
            await asyncio.sleep(10)

    async def _watch(self, endpoint):
        """Informa de si este equipo está localizable desde internet y de su IP pública."""
        state = None
        for _ in range(20):
            if endpoint.is_closed() or any(r.is_connected for r in endpoint.home_relay_status()):
                break
            await asyncio.sleep(0.5)
        while not endpoint.is_closed():
            if any(r.is_connected for r in endpoint.home_relay_status()):
                new = "on", public_ip(endpoint.addr().direct_addresses())
            else:
                new = "error", ""
            if new != state:
                state = new
                self.on_state(*state)
            await asyncio.sleep(0.5)  # corto: hasta que termine, el puerto sigue ocupado

    async def _accept(self, endpoint):
        while (incoming := await endpoint.accept_next()) is not None:
            if len(self._active) >= MAX_INCOMING:
                await incoming.refuse()
                continue
            task = asyncio.create_task(self._serve(incoming))
            self._active.add(task)
            task.add_done_callback(self._active.discard)

    async def _serve(self, incoming):
        try:
            async with asyncio.timeout(15):
                connection = await (await incoming.accept()).connect()
            connection.set_receive_window(WINDOW)
            limit = 15  # la primera petición debe llegar enseguida
            while True:
                async with asyncio.timeout(limit):
                    stream = await connection.accept_bi()
                    hello = HELLO.unpack(await stream.recv().read_exact(HELLO.size))
                limit = None
                await self._join(connection, stream, (str(connection.remote_id()), *hello))
        except (iroh.IrohError, TimeoutError) as exc:
            reason = exc.message() if isinstance(exc, iroh.IrohError) else "sin respuesta"
            # Son respuestas atrasadas a las consultas con las que iroh averigua la dirección de este
            # equipo, no alguien que intente entrar: llegan a menudo y no significan nada.
            ordinary = "authentication failed" in reason
            log.log(logging.DEBUG if ordinary else logging.INFO, "conexión entrante terminada: %.200s", reason)

    async def _join(self, connection, stream, key):
        flow = self._flows.get(key)
        self._groups.setdefault(key[:2], set()).add(connection)
        if flow is None:
            if sum(other[:2] == key[:2] for other in self._flows) >= MAX_FLOWS:
                connection.close(0, b"")
                return
            ours, theirs = _pair()
            # El primer flujo es la sesión y tiene preferencia; los demás son ficheros.
            flow = self._flows[key] = Flow(ours, 0 if key[2] else 10)
            _keep(asyncio.create_task(self._forget(key, flow)))
            if not key[2]:
                _keep(asyncio.create_task(self._measure(key, flow)))
            await flow.add(connection, stream)
            self.on_socket(theirs)
        elif len(flow.lanes) < FILE_CONNECTIONS:
            await flow.add(connection, stream)

    async def _measure(self, key, flow):
        meter, others = _Meter(), Others()
        others.read(0)
        while not flow.closed.is_set():
            await meter.wait(10)
            if key[:2] in self._groups:
                line = meter.read(self._groups[key[:2]])
                self.others = others.read(meter.sent)
                log.info("línea: %s; otros programas suben %d kbit/s", line, self.others)
        self.others = 0

    async def _forget(self, key, flow):
        await flow.closed.wait()
        self._flows.pop(key, None)
        # Sin flujos abiertos no hay motivo para mantener las conexiones ocupando sitio.
        if not any(other[:2] == key[:2] for other in self._flows):
            for connection in self._groups.pop(key[:2], ()):
                connection.close(0, b"")


# --- equipo que controla ---

class IrohLink:
    """Camino por internet hasta un equipo. Misma forma que red.TcpLink."""

    def __init__(self, peer_id, address, endpoint):
        self.peer_id, self.address, self.endpoint = peer_id, address, endpoint
        self.group = secrets.token_bytes(16)
        self.connections, self.flows, self._count = [], {}, 0
        self._growing = asyncio.Lock()
        self.jobs = []  # tareas que terminan con la conexión
        self.socket, self._route = None, "direct"

    def open(self):
        try:
            return asyncio.run_coroutine_threadsafe(self.open_flow(), _loop()).result(15)
        except (iroh.IrohError, TimeoutError) as exc:
            raise ChannelError("err_closed") from exc

    async def open_flow(self):
        number, self._count = self._count, self._count + 1
        ours, theirs = _pair()
        flow = self.flows[number] = Flow(ours, 0 if number else 10)
        for connection in self.connections[:FILE_CONNECTIONS if number else CONNECTIONS]:
            await self._extend(connection, number, flow)
        _keep(asyncio.create_task(self._watch(number, flow)))
        # Las demás conexiones se abren con el flujo ya en marcha, para no retrasarlo.
        _keep(asyncio.create_task(self._grow(FILE_CONNECTIONS if number else CONNECTIONS)))
        return theirs

    async def _extend(self, connection, number, flow):
        stream = await connection.open_bi()
        await stream.send().write_all(HELLO.pack(self.group, number))
        await flow.add(connection, stream)

    async def _watch(self, number, flow):
        await flow.closed.wait()
        self.flows.pop(number, None)
        if number == 0:  # sin la sesión no queda nada que hacer
            for other in list(self.flows.values()):
                other.close()
            for connection in self.connections:
                connection.close(0, b"")
            endpoint, self.endpoint, self.connections = self.endpoint, None, []
            await _release(endpoint, self.jobs)

    async def _grow(self, target):
        async with self._growing:
            try:
                while len(self.connections) < target and 0 in self.flows:
                    if self.route() == "relay":  # no serviría de nada hasta que haya camino directo
                        await asyncio.sleep(1)
                        continue
                    connection = await self.endpoint.connect(self.address, ALPN)
                    connection.set_receive_window(WINDOW)
                    self.connections.append(connection)
                    for number, flow in list(self.flows.items()):
                        if number or len(self.connections) <= target:
                            await self._extend(connection, number, flow)
                    if target == CONNECTIONS and _rtt(connection) > FAR:
                        target = FILE_CONNECTIONS  # con mucho retardo, cada una avanza muy despacio
            except iroh.IrohError as exc:
                log.info("se sigue con %d conexiones: %s", len(self.connections), exc)

    def route(self):
        """"direct" o "relay"; puede cambiar durante la sesión."""
        if self.connections:
            relayed = any(p.is_selected and p.is_relay for p in self.connections[0].paths())
            self._route = "relay" if relayed else "direct"
        return self._route

    def delays(self):
        """Ida y vuelta de cada conexión, en ms."""
        return [p.stats.rtt_ms for c in list(self.connections) for p in c.paths() if p.is_selected]

    def own_addresses(self):
        """Las IPv4 de este equipo que conoce iroh."""
        if not self.endpoint:
            return []
        return list(dict.fromkeys(a.rsplit(":", 1)[0] for a in self.endpoint.addr().direct_addresses() if "[" not in a))


def connect(peer_id, port=0):
    return asyncio.run_coroutine_threadsafe(_connect(peer_id, port), _loop()).result()


def _rtt(connection):
    return max((p.stats.rtt_ms / 1000 for p in connection.paths() if p.is_selected), default=0)


class _Meter:
    """Resume lo que ha pasado por un grupo de conexiones desde la última vez."""

    def __init__(self):
        self.last, self.when = (0, 0, 0, 0), time.monotonic()
        self.cpu, self.lag = time.process_time(), 0.0
        self.sent = 0  # bytes en la última lectura, con las cabeceras

    async def wait(self, seconds):
        """Espera midiendo cuánto tarda este programa en atender algo: si es mucho, el retardo
        lo pone el equipo y no la red."""
        for _ in range(seconds * 5):
            start = time.monotonic()
            await asyncio.sleep(0.2)
            self.lag = max(self.lag, time.monotonic() - start - 0.2)

    def read(self, connections):
        paths = [p for c in list(connections) for p in c.paths()]
        now = time.monotonic()
        total = tuple(sum(getattr(p.stats, name) for p in paths)
                      for name in ("udp_tx_bytes", "udp_rx_bytes", "udp_tx_datagrams", "lost_packets"))
        tx, rx, packets, lost = (max(0, new - old) for new, old in zip(total, self.last))
        seconds, self.last, self.when = max(0.1, now - self.when), total, now
        self.sent = tx + packets * HEADERS
        cpu, lag = time.process_time(), self.lag
        used, self.cpu, self.lag = (cpu - self.cpu) / seconds, cpu, 0.0
        chosen = [p.stats for p in paths if p.is_selected] or [p.stats for p in paths]
        if not chosen:
            return "sin camino"
        return (f"{len(connections)} conexiones, {min(s.rtt_ms for s in chosen)}-{max(s.rtt_ms for s in chosen)} ms, "
                f"salen {tx * 8 / 1000 / seconds:.0f} y entran {rx * 8 / 1000 / seconds:.0f} kbit/s, "
                f"perdidos {lost} de {packets}, ventana {sum(s.cwnd for s in chosen) // 1024} KB; "
                f"procesador {used * 100:.0f} %, espera interna {lag * 1000:.0f} ms")


async def _report(link):
    """Deja en el registro cómo es el camino, para saber por qué una conexión va lenta."""
    before, told, meter = None, 0, _Meter()
    while link.endpoint:
        await meter.wait(10)
        if not link.connections:
            return
        log.info("línea: %s", meter.read(link.connections))
        paths = [p for p in link.connections[0].paths() if p.is_selected]
        if not paths or (link.route() == before and time.monotonic() - told < 60):
            continue
        before, told = link.route(), time.monotonic()
        own = [a.rsplit(":", 1)[0].strip("[]") for a in link.endpoint.addr().direct_addresses()]
        public = {ipaddress.ip_address(ip).version for ip in own if ipaddress.ip_address(ip).is_global}
        stats = link.endpoint.stats()
        count = lambda name: stats[name].value if name in stats else "?"
        log.info("camino: %s, %d ms; IP pública propia: %s; puertos abiertos por el router: %s; "
                 "intentos de camino directo: %s", before, paths[0].stats.rtt_ms,
                 " y ".join(f"IPv{v}" for v in sorted(public)) or "ninguna",
                 count("net_report:portmap_external_address_updated"), count("socket:holepunch_attempts"))


async def _connect(peer_id, port=0):
    address = await asyncio.to_thread(address_of, peer_id)
    endpoint = link = None
    try:
        # El primer puerto suele tenerlo este mismo equipo, a la espera de que lo controlen.
        endpoint, port = await bind_fixed(None, [p for p in (port, port + 1) if port and p < 65536])
        link = IrohLink(peer_id, address, endpoint)
        link.jobs.append(_keep(asyncio.create_task(announce(endpoint, port))))
        async with asyncio.timeout(CONNECT_TIMEOUT):
            connection = await endpoint.connect(address, ALPN)
            connection.set_receive_window(WINDOW)
            link.connections.append(connection)
            link.socket = await link.open_flow()
        link.jobs.append(_keep(asyncio.create_task(_report(link))))
    except (iroh.IrohError, TimeoutError) as exc:
        log.info("no se pudo conectar: %s", exc)
        online = endpoint and any(r.is_connected for r in endpoint.home_relay_status())
        if endpoint:
            await _release(endpoint, link.jobs if link else [])
        raise ChannelError("err_offline" if online else "err_no_internet") from exc
    return link
