"""Pruebas del motor sin interfaz: canal, conexión por internet, límites y ficheros."""
import asyncio
import hashlib
import io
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
from teledesko.ritmo import Pacer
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
    host.session.injector = types.SimpleNamespace(placed=lambda x, y: (x, y) in moved, release_all=lambda: None)
    moved.add((20, 20))
    state["at"] = (20, 20, "text")  # lo ha llevado ahí quien controla: solo llega la forma
    ev.wait("pointer", lambda m: m == dict(t="pointer", shape="text"))
    hev.wait("pointer", lambda *place: place == (20, 20, True))  # y aquí se marca dónde está
    state["at"] = (150, 25, "text")
    ev.wait("pointer", lambda m: m.get("x") == 0.75 and m["y"] == 0.25)
    assert [args for name, args in hev.log if name == "pointer"][-1] == (None,)
    client.close()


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
    async def bound():
        endpoint = await listener._bind(internet.key_for("123456789"))
        try:
            return int(endpoint.bound_sockets()[0].rsplit(":", 1)[1])
        finally:
            await endpoint.close()

    listener = object.__new__(internet.Listener)
    listener.port = free(socket.SOCK_DGRAM)
    run = lambda: asyncio.run_coroutine_threadsafe(bound(), internet._loop()).result(20)
    assert run() == listener.port
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as taken:
        taken.bind(("", listener.port))
        assert run() != listener.port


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
