"""Pruebas del motor sin interfaz: canal, conexión por internet, límites y ficheros."""
import asyncio
import hashlib
import io
import json
import os
import socket
import sys
import time
import types
from pathlib import Path

import iroh
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from teledesko import internet, red
from teledesko.agenda import Agenda, WrongPassword
from teledesko.anfitrion import Host
from teledesko.canal import Channel, ChannelError, Keys, attach_client
from teledesko.cliente import Client
from teledesko.config import Config
from teledesko.ficheros import MAX_CLIP, safe_name
from teledesko.red import is_local
from teledesko.pantalla import same_image
from teledesko.ritmo import START_RATE, Pacer
from teledesko.video import HEADER, QUALITIES, Decoder, Encoder


class Events:
    def __init__(self):
        self.log, self.answer = [], True

    def __getattr__(self, name):
        def record(*args):
            self.log.append((name, args))
            if name == "ask":
                args[2](self.answer)
        return record

    def wait(self, name, test=lambda *a: True, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for n, args in list(self.log):
                if n == name and test(*args):
                    return args
            time.sleep(0.01)
        raise AssertionError(f"no llegó {name}: {self.log[-5:]}")


def make_config(monkeypatch, path):
    monkeypatch.setenv("TELEDESKO_HOME", str(path))
    return Config()


@pytest.fixture
def setup(monkeypatch, tmp_path):
    """Anfitrión alcanzable solo por iroh. La búsqueda en su red pública se sustituye
    por la dirección local, para que la prueba no dependa de internet."""
    endpoints, original = {}, internet.bind

    async def bind(key=None, port=0):
        endpoint = await original(key, port)
        if key:
            endpoints[key] = endpoint
        return endpoint

    def address_of(peer_id):
        endpoint = endpoints.get(internet.key_for(peer_id))
        if not endpoint:
            return iroh.EndpointAddr(iroh.SecretKey.generate().public(), None, ["127.0.0.1:9"])
        port = endpoint.bound_sockets()[0].rsplit(":", 1)[1]
        return iroh.EndpointAddr(endpoint.id(), None, [f"127.0.0.1:{port}"])

    monkeypatch.setattr(internet, "bind", bind)
    monkeypatch.setattr(internet, "address_of", address_of)
    monkeypatch.setattr(red, "discover", lambda *a, **k: [])
    host_cfg = make_config(monkeypatch, tmp_path / "h")
    client_cfg = make_config(monkeypatch, tmp_path / "c")
    events = Events()
    host = Host(host_cfg, events)
    host.restart_internet()
    end = time.monotonic() + 10
    while not endpoints and time.monotonic() < end:
        time.sleep(0.05)
    yield host, events, client_cfg
    host.config["internet"] = False
    host.restart_internet()


def connect(host, cfg, password=None):
    events = Events()
    client = Client(events)
    client.start(host.config["id"], password or host.password, cfg)
    return client, events


def test_ficheros_por_internet(setup, tmp_path):
    host, _, cfg = setup
    client, ev = connect(host, cfg)
    info, = ev.wait("ready")
    assert info["route"] == "direct"
    source = tmp_path / "año nuevo.bin"
    source.write_bytes(os.urandom(5_000_000))
    digest = hashlib.sha256(source.read_bytes()).digest()
    remote = tmp_path / "remoto"
    tid = client.upload(source, str(remote))
    ev.wait("transfer", lambda i, s, *_: (i, s) == (tid, "done"))
    assert hashlib.sha256((remote / source.name).read_bytes()).digest() == digest
    for expected in ("año nuevo.bin", "año nuevo (1).bin"):
        tid = client.download(str(remote / source.name), tmp_path / "local")
        ev.wait("transfer", lambda i, s, *_: (i, s) == (tid, "done"))
        assert hashlib.sha256((tmp_path / "local" / expected).read_bytes()).digest() == digest
    client.send(t="list", path=str(remote))
    listing, = ev.wait("listing")
    assert [e["name"] for e in listing["entries"]] == [source.name]
    tid = client.download(str(remote / "no existe"), tmp_path / "local")
    ev.wait("transfer", lambda i, s, *_: (i, s) == (tid, "error"))
    empty = tmp_path / "vacio.txt"
    empty.touch()
    tid = client.upload(empty, str(remote))
    ev.wait("transfer", lambda i, s, *_: (i, s) == (tid, "done"))
    client.close()


def leftovers(folder):
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def test_cancelar_un_fichero_no_toca_los_demas(setup, tmp_path):
    host, _, cfg = setup
    client, ev = connect(host, cfg)
    ev.wait("ready")
    big, other = tmp_path / "grande.bin", tmp_path / "otro.bin"
    with open(big, "wb") as f:
        f.truncate(2_000_000_000)
    other.write_bytes(os.urandom(3_000_000))
    up, down = client.upload(big, str(tmp_path / "r")), client.download(str(big), tmp_path / "l")
    for tid in (up, down):
        ev.wait("transfer", lambda i, s, done, *_: (i, s) == (tid, "progress") and done > 1_000_000)
    for tid in (up, down):
        client.cancel(tid)
        client.cancel(tid)  # pulsar dos veces no hace nada más
    kept = client.upload(other, str(tmp_path / "r"))
    ev.wait("transfer", lambda i, s, *_: (i, s) == (kept, "done"))
    end = time.monotonic() + 5
    while (host.session.transfers.busy or leftovers(tmp_path / "r") != ["otro.bin"]) and time.monotonic() < end:
        time.sleep(0.05)
    assert not host.session.transfers.busy and not client.transfers.busy
    assert leftovers(tmp_path / "r") == ["otro.bin"] and leftovers(tmp_path / "l") == []
    for tid in (up, down):
        assert [a[1] for n, a in ev.log if n == "transfer" and a[0] == tid and a[1] != "progress"] == ["cancelled"]
    client.close()


def test_cancelar_durante_un_corte(setup, tmp_path):
    host, _, cfg = setup
    client, ev = connect(host, cfg)
    ev.wait("ready")
    big = tmp_path / "grande.bin"
    with open(big, "wb") as f:
        f.truncate(2_000_000_000)
    tid = client.upload(big, str(tmp_path / "r"))
    ev.wait("transfer", lambda i, s, done, *_: s == "progress" and done > 1_000_000)
    theirs = host.session.transfers
    for channel in (client.channel, client.transfers.channel):
        channel.sock.shutdown(socket.SHUT_RDWR)
    client.cancel(tid)
    ev.wait("reconnecting", lambda on: not on)
    end = time.monotonic() + 10
    while (theirs.busy or leftovers(tmp_path / "r")) and time.monotonic() < end:
        time.sleep(0.05)
    assert not theirs.busy and leftovers(tmp_path / "r") == []
    client.close()


def test_cancelar_cuando_el_otro_ya_habia_terminado(tmp_path):
    from teledesko.ficheros import CANCELLED, Transfers
    transfers, log = Transfers(lambda *a: log.append(a)), []
    mine, before = tmp_path / "recibido.txt", tmp_path / "de antes.txt"
    mine.write_text("x"), before.write_text("x")
    transfers.finished[3] = str(mine)
    transfers._on_message({"t": "file_error", "id": 3, "error": CANCELLED})
    transfers._on_message({"t": "file_error", "id": 3, "error": CANCELLED})
    assert leftovers(tmp_path) == ["de antes.txt"]


def test_el_equipo_controlado_no_inicia_transferencias(setup, tmp_path):
    host, _, cfg = setup
    client, ev = connect(host, cfg)
    ev.wait("ready")
    source = tmp_path / "bueno.txt"
    source.write_text("hola")
    first = client.download(str(source), tmp_path / "local")  # abre el canal de ficheros
    ev.wait("transfer", lambda i, s, *_: (i, s) == (first, "done"))
    # Un anfitrión modificado intenta enviar un fichero, traerse otro y cambiar el nombre de uno pedido.
    theirs = host.session.transfers
    theirs.send_stream(900, io.BytesIO(b"malo"), "malo.exe", 4, folder=str(tmp_path / "local"))
    theirs._tell(t="get", id=901, path=str(source))
    theirs._tell(t="shot", id=902)
    original = theirs.send_stream
    theirs.send_stream = lambda tid, stream, name, size, **extra: original(tid, stream, "otro.exe", size, **extra)
    tid = client.download(str(source), tmp_path / "local")
    ev.wait("transfer", lambda i, s, *_: (i, s) == (tid, "done"))
    time.sleep(0.3)
    assert sorted(p.name for p in (tmp_path / "local").iterdir()) == ["bueno (1).txt", "bueno.txt"]
    assert not client.transfers.sending and not client.transfers.receiving
    assert {args[0] for name, args in ev.log if name == "transfer"} == {first, tid}
    client.close()


def test_contrasena_y_bloqueo(setup):
    host, _, cfg = setup
    old = host.password
    for _ in range(5):
        _, ev = connect(host, cfg, "incorrecta")
        assert ev.wait("closed")[0] == "err_auth"
    time.sleep(0.4)
    assert host.password != old
    _, ev = connect(host, cfg)
    ev.wait("closed")
    assert not any(n == "ready" for n, _ in ev.log)


def test_rechazo_y_permiso_de_ficheros(setup, tmp_path):
    host, hev, cfg = setup
    hev.answer = False
    _, ev = connect(host, cfg)
    assert ev.wait("closed")[0] == "err_denied"
    hev.answer = True
    host.config["allow_files"] = False
    time.sleep(0.3)
    client, ev = connect(host, cfg)
    ev.wait("ready")
    secret = tmp_path / "s.txt"
    secret.write_text("x")
    tid = client.download(str(secret), tmp_path / "l")
    ev.wait("transfer", lambda i, s, *_: (i, s) == (tid, "error"))
    tid = client.upload(secret, str(tmp_path / "r"))
    ev.wait("transfer", lambda i, s, *_: (i, s) == (tid, "error"))
    assert not (tmp_path / "r").exists()
    _, ev2 = connect(host, cfg)
    assert ev2.wait("closed")[0] == "err_busy"
    client.close()


def test_contrasena_fija(setup):
    host, _, cfg = setup
    host.set_fixed_password("mi clave larga ñ")
    assert "mi clave" not in host.config.path.read_text("utf-8")
    client, ev = connect(host, cfg, "mi clave larga ñ")
    ev.wait("ready")
    client.close()


def test_equipo_desconectado(setup, monkeypatch):
    monkeypatch.setattr(internet, "CONNECT_TIMEOUT", 2)
    _, _, cfg = setup
    ev = Events()
    Client(ev).start("999 999 999", "x", cfg)
    assert ev.wait("closed")[0] in ("err_offline", "err_no_internet")


def test_clave_estable_por_id():
    assert internet.key_for("123456789") == internet.key_for("123456789")
    assert internet.key_for("123456789") != internet.key_for("123456780")


def test_nombres_seguros():
    assert safe_name("../../etc/passwd") == "passwd"
    assert safe_name(r"C:\Windows\x.dll") == "x.dll"
    assert safe_name("..") == "fichero"
    assert safe_name("con.txt") == "_con.txt"
    assert safe_name("a:b") == "a_b"


def test_comparar_imagenes():
    rng = np.random.default_rng(1)
    old = rng.integers(0, 255, (501, 701, 4), np.uint8)
    assert same_image(old, old.copy())
    for y, x in ((0, 0), (250, 350), (500, 690)):
        new = old.copy()
        new[y, x, 1] ^= 255
        assert not same_image(old, new)


def test_video_ida_y_vuelta():
    y, x = np.mgrid[0:271, 0:483]
    for quality in QUALITIES:
        encoder, decoder = Encoder(), Decoder()
        for n in range(12):
            gray = ((x + y + n * 5) % 200 + 20).astype(np.uint8)
            pixels = np.ascontiguousarray(np.dstack([gray] * 4))
            data, new = encoder.encode(pixels, quality, 5e6 if n < 6 else 2e6, 1.0)
            seq, frame = decoder.decode(HEADER.pack(n, new) + data)
            assert seq == n and frame is not None  # una imagen entra, una sale: sin retardo
        if quality != "fast":
            shown = frame.to_ndarray(format="gray")
            assert np.abs(shown.astype(int) - gray[:270, :482]).mean() < 8


def test_no_hay_ficheros_antes_de_aceptar(setup, monkeypatch):
    """Con la contraseña pero sin permiso en el otro equipo no se puede abrir nada más."""
    host, hev, cfg = setup
    pending = []
    monkeypatch.setattr(host.events, "ask", lambda name, origin, answer: pending.append(answer), raising=False)
    client, ev = connect(host, cfg)
    ev.wait("waiting")
    with pytest.raises(ChannelError) as error:
        attach_client(client.link.open(), client.channel, "files")
    assert error.value.code == "err_expired"
    pending[0](False)
    assert ev.wait("closed")[0] == "err_denied"


def test_secreto_de_sesion_obligatorio(setup):
    host, _, cfg = setup
    client, ev = connect(host, cfg)
    ev.wait("ready")
    fake = types.SimpleNamespace(session_id=client.channel.session_id, secret=os.urandom(32), peer={})
    with pytest.raises(ChannelError):
        attach_client(client.link.open(), fake, "resume")
    assert not client.channel.closed
    client.close()


def test_reconexion_y_fichero_a_medias(setup, tmp_path):
    host, hev, cfg = setup
    client, ev = connect(host, cfg)
    ev.wait("ready")
    source = tmp_path / "grande.bin"
    source.write_bytes(os.urandom(150_000_000))
    up = client.upload(source, str(tmp_path / "r"))
    down = client.download(str(source), tmp_path / "l")
    ev.wait("transfer", lambda i, s, done, *_: s == "progress" and done > 3_000_000)
    for _ in range(2):
        ev.log.clear()
        # Corte brusco, sin despedida.
        for channel in (client.channel, client.transfers.channel):
            if channel:
                channel.sock.shutdown(socket.SHUT_RDWR)
        ev.wait("reconnecting", lambda on: on)
        ev.wait("reconnecting", lambda on: not on)
    for tid in (up, down):
        ev.wait("transfer", lambda i, s, *_: (i, s) == (tid, "done"), 60)  # un equipo lento tarda
    assert (tmp_path / "r" / source.name).read_bytes() == source.read_bytes()
    assert (tmp_path / "l" / source.name).read_bytes() == source.read_bytes()
    assert sum(n == "ask" for n, _ in hev.log) == 1  # no vuelve a pedir permiso
    password = host.password
    client.close()
    hev.wait("session", lambda name: name is None)
    time.sleep(0.3)
    assert host.password != password


def test_canal_detecta_manipulacion():
    a, b = socket.socketpair()
    keys = Keys(b"x" * 32, b"transcripcion")
    sender, receiver = Channel(a, keys, False), Channel(b, keys, True)
    sender.send(b"J", b"{}")
    assert bytes(receiver.recv()[1]) == b"{}"
    box = sender._tx.encrypt((5).to_bytes(12, "big"), b"Jrepetido", None)  # nonce fuera de orden
    a.sendall(len(box).to_bytes(4, "big") + box)
    with pytest.raises(ChannelError):
        receiver.recv()


def test_ritmo_baja_con_cola_y_se_recupera():
    """Red simulada de 3 Mbit/s y 60 ms que luego mejora a 30 Mbit/s."""
    pacer, now, seq, free_at, acks, delays = Pacer(), 0.0, 0, 0.0, [], []
    while now < 40:
        speed = 3e6 if now < 15 else 30e6
        while acks and acks[0][0] <= now:
            when, number, start = acks.pop(0)
            pacer.acked(number, when)
            delays.append((when, when - start))
        if pacer.can_send(now):
            size = int(pacer.rate / 60 / 8 * 0.9)
            seq += 1
            pacer.sent(seq, size, now)
            free_at = max(free_at, now) + size * 8 / speed
            acks.append((free_at + 0.06, seq, now))
        now += 1 / 60
        if abs(now - 14) < 0.01:
            low = pacer.rate
    late = [d for when, d in delays if 5 < when < 15]
    assert 1e6 < low < 4e6 and sum(late) / len(late) < 0.2
    assert pacer.rate > 2.5 * low


@pytest.mark.parametrize("rate, fps", [(300_000, 10), (1_500_000, 20)])
def test_con_poca_red_se_gasta_el_caudal(rate, fps):
    """x264 cree que recibe 60 imágenes por segundo: con menos, no debe enviar una parte mínima."""
    rng = np.random.default_rng(1)
    encoder = Encoder(use_hardware=False)
    sizes = []
    for _ in range(fps * 2):
        pixels = np.repeat(np.repeat(rng.integers(0, 255, (15, 20, 4), np.uint8), 48, 0), 64, 1)
        sizes.append(len(encoder.encode(np.ascontiguousarray(pixels), "balanced", rate, 1.0, fps)[0]) * 8)
    assert 0.6 * rate < sum(sizes[fps:]) < 1.5 * rate


def test_los_picos_de_retardo_no_hunden_el_caudal():
    """Línea de 1,5 Mbit/s y 800 ms con paradas de hasta 1,2 s, y un vídeo que no gasta todo."""
    import random
    chance = random.Random(1)
    pacer, now, seq, free_at, acks, next_time, rates = Pacer(), 0.0, 0, 0.0, [], 0.0, []
    stops, moment = [], 0.0
    while moment < 60:
        moment += chance.expovariate(1 / 1.5)
        stops.append((moment, moment + chance.uniform(0.2, 1.2)))
        moment = stops[-1][1]
    pacer.probed(0.5, 1e6, now)
    pacer.wants = True
    while now < 60:
        while acks and acks[0][0] <= now:
            pacer.acked(acks.pop(0)[1], now)
        if now >= next_time and pacer.can_send(now):
            next_time = now + 1 / pacer.fps
            size, seq = int(pacer.rate * 0.35 / pacer.fps / 8), seq + 1
            pacer.sent(seq, size, now)
            start = max(free_at, now)
            start = next((end for begin, end in stops if begin <= start < end), start)
            free_at = start + size * 8 / 1.5e6
            acks.append((free_at + 0.4, seq))
        now += 1 / 120
        rates.append(pacer.rate)
    assert sorted(rates)[len(rates) // 2] > 200_000


def test_no_sube_el_caudal_sin_gastarlo():
    pacer, now = Pacer(), 0.0
    for seq in range(200):  # imágenes casi vacías por una red de la que no se sabe nada
        pacer.sent(seq, 100, now)
        pacer.acked(seq, now + 0.09)
        now += 0.1
    assert pacer.rate <= START_RATE


@pytest.mark.parametrize("relayed, copies", [(True, 1), (False, 2)])
def test_por_el_repetidor_no_se_duplica(relayed, copies):
    """Un camino estrecho se llena solo con mover el ratón si cada mensaje va dos veces."""
    written = []

    class Lane:
        written = confirmed = 0
        cwnd = 16_000

        def __init__(self):
            self.relayed = relayed

        def check(self):
            pass

        def eta(self, size):
            return 0.1

        async def write(self, data):
            written.append(data)

    async def scenario():
        ours, theirs = internet._pair()
        flow = internet.Flow(ours, 0)
        flow.lanes = [Lane(), Lane(), Lane()]
        flow._room.set()
        theirs.sendall(b"raton")
        await asyncio.sleep(0.2)
        flow.close()
        await asyncio.sleep(0)
        theirs.close()

    asyncio.run(scenario())
    assert len(written) == copies


def test_conserva_los_ajustes_de_pydesk(monkeypatch, tmp_path):
    old = make_config(monkeypatch, tmp_path / "PyDesk")
    old["language"] = "pt"
    new = make_config(monkeypatch, tmp_path / "Teledesko")
    assert (new["id"], new["language"]) == (old["id"], "pt")
    assert new.path.exists()


def test_contrasena_mala_no_deja_conexiones_abiertas(setup, monkeypatch):
    host, _, cfg = setup
    for _ in range(3):
        _, ev = connect(host, cfg, "incorrecta")
        assert ev.wait("closed")[0] == "err_auth"
    listener, end = host._listener, time.monotonic() + 8
    while (listener._active or listener._flows or listener._groups) and time.monotonic() < end:
        time.sleep(0.05)
    assert not listener._active and not listener._flows and not listener._groups


def test_solo_la_red_local_entra_por_conexion_directa():
    assert all(map(is_local, ("127.0.0.1", "192.168.1.20", "10.0.0.4", "100.64.0.9", "fe80::1")))
    assert not any(map(is_local, ("8.8.8.8", "2a00:1450::1", "texto")))


def test_posicion_del_raton_en_windows():
    from teledesko.entrada import absolute
    for start, size in ((0, 1920), (-1920, 5760), (0, 1366), (-300, 7680)):
        for value in range(start, start + size):
            assert start + absolute(value, start, size) * size // 65536 == value


def test_puntero(setup, monkeypatch):
    """Quien controla recibe el puntero del otro equipo, salvo cuando lo está moviendo él."""
    from teledesko import anfitrion, pantalla, puntero
    state, moved = {"at": (100, 50, "arrow")}, set()
    monkeypatch.setattr(puntero, "Pointer", lambda: types.SimpleNamespace(read=lambda: state["at"], hidden=lambda: True))
    monkeypatch.setattr(pantalla, "monitors", lambda: [dict(left=0, top=0, width=200, height=100)])
    monkeypatch.setattr(anfitrion.Session, "_video", lambda self: None)
    host, hev, cfg = setup
    client, ev = connect(host, cfg)
    ev.wait("ready")
    ev.wait("pointer", lambda m: (m["x"], m["y"], m["shape"]) == (0.5, 0.5, "arrow"))
    blocked = [False]
    host.session.injector = types.SimpleNamespace(placed=lambda x, y: (x, y) in moved, release_all=lambda: None,
                                                  front=types.SimpleNamespace(blocked=lambda: blocked[0]))
    moved.add((20, 20))
    state["at"] = (20, 20, "text")  # lo ha llevado ahí quien controla: solo llega la forma
    ev.wait("pointer", lambda m: m == dict(t="pointer", shape="text"))
    hev.wait("pointer", lambda *place: place == (20, 20, True))  # y aquí se marca dónde está
    state["at"] = (150, 25, "text")
    ev.wait("pointer", lambda m: m.get("x") == 0.75 and m["y"] == 0.25)
    assert [args for name, args in hev.log if name == "pointer"][-1] == (None,)
    assert not any(name == "blocked" for name, _ in ev.log)
    for blocked[0] in (True, False):  # se abre y se cierra allí un programa de administrador
        ev.wait("blocked", lambda on: on == blocked[0])
    client.close()


def test_espera_de_permiso(setup, monkeypatch):
    """Quien controla sabe que Windows está preguntando allí, también si la conexión se corta entretanto."""
    from teledesko import anfitrion, delante
    state = [False]

    class Front(delante.Front):
        def asking(self): return state[0]

    monkeypatch.setattr(delante, "WindowsFront", Front)
    monkeypatch.setattr(delante, "front", Front)
    monkeypatch.setattr(anfitrion, "ASKING_SECONDS", 0.02)
    monkeypatch.setattr(anfitrion.Session, "_video", lambda self: None)
    host, _, cfg = setup
    client, ev = connect(host, cfg)
    ev.wait("ready")
    time.sleep(0.2)
    told = lambda: [args[0] for name, args in ev.log if name == "asking"]
    assert told() == []
    state[0] = True
    ev.wait("asking", lambda on: on)
    host.session.channel.close()
    ev.wait("reconnecting", lambda on: not on, timeout=30)
    end = time.monotonic() + 5
    while len(told()) < 2 and time.monotonic() < end:
        time.sleep(0.02)
    state[0] = False
    ev.wait("asking", lambda on: not on)
    assert told() == [True, True, False]
    client.close()


def test_relevo(setup, monkeypatch, tmp_path):
    """Otra copia de Teledesko sigue con la sesión: quien controla vuelve solo, sin contraseña."""
    from teledesko import anfitrion
    monkeypatch.setattr(anfitrion.Session, "_video", lambda self: None)
    host, hev, cfg = setup
    assert host.hand_over() is None
    client, ev = connect(host, cfg)
    ev.wait("ready")
    hev.wait("session", lambda name: name)
    while not host.session.accepted:
        time.sleep(0.01)
    host.raising(True)
    ev.wait("raising", lambda on: on)
    session = json.loads(json.dumps(host.hand_over()))
    assert host.hand_over() is None and host._listener is None
    ev.wait("reconnecting", lambda on: on)
    events = Events()
    heir = Host(host.config, events)
    heir.adopt(session)
    heir.restart_internet()
    try:
        ev.wait("reconnecting", lambda on: not on, timeout=40)
        assert events.wait("session", lambda name: name) == (cfg.name,)
        client.send(t="list", path=str(tmp_path))
        ev.wait("listing")
        source = tmp_path / "despues.bin"
        source.write_bytes(b"x" * 100_000)
        tid = client.download(str(source), tmp_path / "local")
        ev.wait("transfer", lambda i, s, *_: (i, s) == (tid, "done"))
        assert not any(name == "closed" for name, _ in ev.log)
        client.close()
        events.wait("session", lambda name: name is None)
        assert heir.session is None
    finally:
        heir.stop()


def test_misma_version(setup, monkeypatch):
    """Con versiones distintas no se conecta, lo note primero un lado o el otro."""
    from teledesko import canal
    host, hev, cfg = setup
    original, ours = canal.send_plain, canal.VERSION

    def pretend(where, version):
        """Uno de los dos lados dice otra versión."""
        def send(sock, obj):
            side = "client" if "app" in obj else "host" if "id" in obj else None
            if side == where:
                obj = {k: v for k, v in obj.items() if k != "ver"} | ({"ver": version} if version else {})
            return original(sock, obj)
        monkeypatch.setattr(canal, "send_plain", send)

    # El anfitrión rechaza al cliente y le dice la suya; el cliente rechaza a un anfitrión distinto o antiguo.
    for side, version, told in (("client", "0.9.0", ours), ("host", "99.0.0", "99.0.0"), ("host", None, "")):
        pretend(side, version)
        client, ev = connect(host, cfg)
        assert ev.wait("closed") == ("err_version",)
        assert client.other_version == told
    assert not host.failures and not [n for n, _ in hev.log if n == "ask"]
    monkeypatch.setattr(canal, "send_plain", original)
    client, ev = connect(host, cfg)
    ev.wait("ready")
    client.close()


def test_portapapeles(setup):
    host, hev, cfg = setup
    old = host.password
    client, ev = connect(host, cfg)
    info, = ev.wait("ready")
    assert info["clipboard"]
    # Corto, por el canal de la sesión; largo o imagen, por el de ficheros.
    long_text, image = "línea ñ €\n" * 100_000, os.urandom(3_000_000)
    for kind, data in (("text", "hola ñ €"), ("text", long_text), ("image", image)):
        client.send_clipboard(kind, data)
        hev.wait("clipboard", lambda k, d: (k, d) == (kind, data))
    client.close()
    hev.wait("password", lambda new: new != old)  # la sesión anterior ha terminado
    client, ev = connect(host, cfg)
    ev.wait("ready")
    # Aquí el canal de ficheros aún no está abierto: lo tiene que pedir el anfitrión.
    for kind, data in (("image", image), ("text", long_text), ("text", "adiós")):
        host.send_clipboard(kind, data)
        ev.wait("clipboard", lambda k, d: (k, d) == (kind, data))
    client.send_clipboard("image", bytes(MAX_CLIP + 1))
    assert not client.transfers.busy
    client.close()


@pytest.mark.parametrize("setting", ["clipboard", "allow_control"])
def test_portapapeles_sin_permiso(setup, setting):
    host, hev, cfg = setup
    host.config[setting] = False
    client, ev = connect(host, cfg)
    info, = ev.wait("ready")
    assert not info["clipboard"]
    client.send_clipboard("text", "secreto")
    client.send_clipboard("image", bytes(100_000))
    host.send_clipboard("text", "secreto")
    host.send_clipboard("image", bytes(100_000))
    time.sleep(1.5)
    assert not [n for n, _ in hev.log + ev.log if n == "clipboard"]
    client.close()


def test_agenda(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEDESKO_HOME", str(tmp_path))
    book = Agenda()
    book.create("una maestra larga ñ")
    book.put({"name": "Taller", "address": "123456789", "password": "clave remota"})
    book.put({"name": "Casa", "address": "192.168.1.9", "password": ""})
    stored = book.path.read_bytes()
    assert not any(word in stored for word in (b"Taller", b"123456789", b"clave", b"192.168"))
    if os.name == "posix":
        assert book.path.stat().st_mode & 0o077 == 0
    other = Agenda()
    with pytest.raises(WrongPassword):
        other.unlock("otra maestra larga")
    assert not other.unlocked
    with pytest.raises(RuntimeError):  # bloqueada: ni se cambia ni se sobrescribe
        other.create("otra maestra larga")
    other.unlock("una maestra larga ñ")
    assert [c["name"] for c in other.contacts] == ["Casa", "Taller"]
    home, shop = other.contacts
    other.put({**shop, "name": "Oficina"}, shop)
    other.remove(home)
    other.create("la maestra nueva")
    other.lock()
    assert not other.contacts
    with pytest.raises(WrongPassword):
        other.unlock("una maestra larga ñ")
    other.unlock("la maestra nueva")
    assert other.contacts == [{"name": "Oficina", "address": "123456789", "password": "clave remota"}]
    damaged = bytearray(other.path.read_bytes())
    damaged[-10] ^= 1
    other.path.write_bytes(damaged)
    with pytest.raises(WrongPassword):
        Agenda().unlock("la maestra nueva")


def test_ip_publica():
    local = ["192.168.1.34:5000", "10.0.0.2:5000", "100.64.3.2:5000", "[fe80::1]:5000", "raro"]
    assert internet.public_ip(local) == ""
    assert internet.public_ip([*local, "[2a01:4f8::7]:5000"]) == "2a01:4f8::7"
    assert internet.public_ip(["[2a01:4f8::7]:5000", *local, "8.8.4.4:61000"]) == "8.8.4.4"


def test_cambiar_puertos(monkeypatch, tmp_path):
    def free(kind):
        with socket.socket(socket.AF_INET, kind) as s:
            s.bind(("", 0))
            return s.getsockname()[1]

    def reachable(port):
        with socket.socket() as s:
            s.settimeout(1)
            return s.connect_ex(("127.0.0.1", port)) == 0

    first, second = free(socket.SOCK_STREAM), free(socket.SOCK_STREAM)
    cfg = make_config(monkeypatch, tmp_path / "h")
    cfg.data.update(port=first, internet=False, ask=False)
    events = Events()
    host = Host(cfg, events)
    host.restart_lan()
    assert events.wait("lan") == (True,)
    client_cfg = make_config(monkeypatch, tmp_path / "c")
    ev = Events()
    client = Client(ev)
    client.start(f"127.0.0.1:{first}", host.password, client_cfg)
    ev.wait("ready")
    # Al cambiarlo, se deja de escuchar en el anterior y la sesión abierta sigue.
    host.config["port"] = second
    host.restart_lan()
    assert reachable(second) and not reachable(first)
    client.send(t="list", path=str(tmp_path))
    ev.wait("listing")
    client.close()
    # Ocupado por otro programa: se avisa, y al volver a uno libre se recupera.
    with socket.create_server(("", first)):
        host.config["port"] = first
        host.restart_lan()
        events.wait("lan", lambda ok: not ok)
        assert not reachable(second)
    events.log.clear()
    host.config["port"] = second
    host.restart_lan()
    events.wait("lan", lambda ok: ok)

    # Internet: el puerto UDP fijo se usa si está libre; si no, se sigue con otro.
    async def bound(*more):
        endpoint, _ = await internet.bind_fixed(internet.key_for("123456789"), [port, *more])
        try:
            return int(endpoint.bound_sockets()[0].rsplit(":", 1)[1])
        finally:
            await endpoint.close()

    port = free(socket.SOCK_DGRAM)
    run = lambda *more: asyncio.run_coroutine_threadsafe(bound(*more), internet._loop()).result(20)
    assert run() == port
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as taken:
        taken.bind(("", port))
        assert run() != port
        # Quien controla usa el siguiente: el elegido lo tiene la espera de este mismo equipo.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("", 0))
            following = probe.getsockname()[1]
        assert run(following) == following


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="solo Linux")
def test_wayland(setup, monkeypatch):
    """En Wayland, sin permiso no se envía una pantalla negra: se avisa."""
    from teledesko.config import wayland
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    assert not wayland()
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    assert wayland()
    from teledesko.pantalla import monitors
    with pytest.raises(RuntimeError):
        monitors()


@pytest.mark.skipif(not sys.platform.startswith("linux") or not os.environ.get("DISPLAY"), reason="necesita X11")
def test_teclado_x11():
    """Cada carácter llega como teclas reales (XTEST), también los que no están en el teclado."""
    from Xlib import X, display
    from teledesko.entrada import InputInjector
    screen = display.Display()
    root = screen.screen().root
    window = root.create_window(0, 0, 50, 50, 0, X.CopyFromParent, event_mask=X.KeyPressMask, override_redirect=True)
    window.map()
    screen.sync()
    window.set_input_focus(X.RevertToParent, X.CurrentTime)
    screen.sync()
    injector = InputInjector()
    injector.handle(dict(t="text", s="aB1ñЖ"), None)
    injector.release_all()
    time.sleep(0.3)
    got = []
    while screen.pending_events():
        event = screen.next_event()
        if event.type == X.KeyPress and not event.send_event:
            symbol = screen.get_keyboard_mapping(event.detail, 1)[0][event.state & X.ShiftMask]
            got.append(symbol)
    letters = [s for s in got if s != 0xFFE1 and s != 0xFE03]
    assert letters[:4] == [ord("a"), ord("B"), ord("1"), ord("ñ")] and len(letters) == 5


def test_textos_de_qt():
    """Los diálogos de Qt salen en el idioma elegido, también al cambiarlo."""
    from PySide6.QtWidgets import QApplication
    from teledesko.ui.idioma import translate_qt
    app = QApplication.instance() or QApplication([])
    for code, save, name in (("es", "Guardar", "&Nombre de archivo:"), ("pt", "Guardar", "&Nome do ficheiro:"),
                             ("en", "Save", "File &name:")):
        translate_qt(code)
        assert app.translate("QPlatformTheme", "Save") == save
        assert app.translate("QFileDialog", "File &name:") == name
        assert app.translate("QFileDialog", "sin traducir") == "sin traducir"


def measure(monkeypatch, spoil=lambda key: key):
    """Mide entre dos partes de este mismo equipo. `spoil` cambia la clave que recibe la segunda."""
    from teledesko import medidor
    monkeypatch.setattr(medidor, "STUN", ())
    monkeypatch.setattr(medidor, "TCP_TARGETS", (("127.0.0.1", 9),))
    monkeypatch.setattr(medidor, "ALONE_SECONDS", 1)
    monkeypatch.setattr(medidor, "CONTACT_SECONDS", 2)
    monkeypatch.setattr(medidor, "GAP", 0.3)
    monkeypatch.setattr(medidor, "TESTS", (
        medidor.Test("idle", seconds=1), medidor.Test("up", up=300, seconds=1),
        medidor.Test("down", down=300, seconds=1), medidor.Test("tcp_idle", tcp="ping", seconds=1)))
    hosted = medidor.Hosted(lambda msg: meter.inbox.put(msg))

    def send(**msg):
        hosted.message({**msg, "key": spoil(msg["key"])})

    meter = medidor.Meter(send, lambda: [5], addresses=["127.0.0.1"])
    return meter.run()


@pytest.mark.parametrize("language", ["en", "pt"])
def test_informe_de_la_medicion_traducido(monkeypatch, language):
    from teledesko import i18n
    monkeypatch.setattr(i18n, "_current", language)
    report = measure(monkeypatch)
    assert i18n.tr("m_between") in report and i18n.tr("m_up_good", rate=300) in report
    assert "m_" not in report and "{" not in report


def test_medicion_de_la_linea(monkeypatch):
    report = measure(monkeypatch)
    assert "perdidos 0.0 %" in report and "La subida aguanta bien 300" in report
    assert "TCP: ida y vuelta" in report
    assert "127.0.0.1" not in report  # el informe se comparte: sin direcciones


def test_medicion_sin_la_clave_no_hay_respuesta(monkeypatch):
    report = measure(monkeypatch, lambda key: "00" * 32)
    assert "no han podido hablarse" in report and "Subida" not in report


@pytest.mark.parametrize("closing", ["escucha", "sesión"])
def test_al_cerrar_queda_libre_el_puerto(monkeypatch, closing):
    """El puerto abierto en el router tiene que servir también para la conexión siguiente."""
    def wait_for(test):
        end = time.monotonic() + 10
        while not test():
            assert time.monotonic() < end
            time.sleep(0.1)

    def busy():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.bind(("0.0.0.0", 45871))
            except OSError:
                return True
        return False

    async def bind(key=None, port=0):
        builder = iroh.EndpointBuilder()
        builder.apply_n0()
        builder.relay_mode(iroh.RelayMode.disabled())
        builder.alpns([internet.ALPN])
        if key:
            builder.secret_key(key)
        builder.bind_addr(f"0.0.0.0:{port}")
        return await builder.bind()

    monkeypatch.setattr(internet, "bind", bind)
    public = iroh.SecretKey.from_bytes(internet.key_for("123456789")).public()
    monkeypatch.setattr(internet, "address_of", lambda _: iroh.EndpointAddr(public, None, ["127.0.0.1:45871"]))
    sockets = []
    listener = internet.Listener("123456789", sockets.append, lambda *_: None, 45871)
    wait_for(busy)
    if closing == "sesión":
        link = internet.connect("123456789")
        time.sleep(1)
        link.socket.close()
    listener.stop()
    wait_for(lambda: not busy())


@pytest.mark.parametrize("sent, own, expected", [
    (1_000_000, 50_000, True),    # otro programa llena la subida
    (1_000_000, 900_000, False),  # es el propio Teledesko, por ejemplo con un fichero
    (20_000, 0, False),           # muy poco para estorbar
])
def test_otros_programas_ocupan_la_subida(monkeypatch, sent, own, expected):
    from teledesko import subida
    counter = iter([2 ** 32 - 10, (sent - 10) % 2 ** 32])  # el contador da la vuelta entre medias
    clock = iter([0.0, 10.0])
    monkeypatch.setattr(subida, "sent_bytes", lambda: next(counter))
    monkeypatch.setattr(subida.time, "monotonic", lambda: next(clock))
    others = subida.Others()
    assert others.read(0) == 0
    rate = others.read(own)
    assert (rate > 700) if expected else rate == 0


@pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")
def test_contador_de_la_tarjeta_de_red_en_windows():
    from teledesko import subida
    import ctypes
    assert ctypes.sizeof(subida._Row) == 860
    assert subida.sent_bytes() is not None


def test_todos_los_textos_en_los_tres_idiomas():
    from string import Formatter
    from teledesko.i18n import LANGUAGES, T
    fields = lambda text: sorted(name for _, name, *_ in Formatter().parse(text) if name)
    for key, texts in T.items():
        assert len(texts) == len(LANGUAGES) and all(texts), key
        assert fields(texts[0]) == fields(texts[1]) == fields(texts[2]), key
