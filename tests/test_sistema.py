"""Pruebas de lo que Teledesko hace con el sistema: inicio automático, una sola copia, servicio y Wayland."""
import json
import subprocess
import sys
import threading
import time
import types
from contextlib import contextmanager
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_motor import Events, connect, setup  # noqa: F401
from teledesko import anfitrion, inicio, pipewire, quien, teclas_wayland
from teledesko.anfitrion import fixed_credentials

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="solo Linux")
windows = pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")


# --- inicio automático y una sola copia ---

@linux
def test_inicio_automatico(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPIMAGE", '/home/ana/Mis cosas/100% "Tele".AppImage')
    file = tmp_path / "autostart" / "teledesko.desktop"
    assert not inicio.enabled()
    inicio.set_enabled(True)
    assert inicio.enabled()
    line, = (row for row in file.read_text().splitlines() if row.startswith("Exec="))
    assert line == r'Exec="/home/ana/Mis cosas/100%% \\"Tele\\".AppImage" "--bandeja"'
    file.write_text(file.read_text() + "Hidden=true\n")  # desactivado desde el escritorio
    assert not inicio.enabled()
    inicio.set_enabled(False)
    assert not file.exists()


def test_una_sola_copia(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication
    from teledesko.ui import bandeja
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("TELEDESKO_HOME", str(tmp_path))
    first, seen = bandeja.OnlyOne(), []
    assert not first.other(True)
    first.listen()
    first.sig_show.connect(lambda: seen.append("show"))
    first.sig_quit.connect(lambda: seen.append("quit"))

    def second(show, version=bandeja.VERSION):
        """La segunda copia, en otro proceso. Devuelve si la abierta se ha encargado."""
        code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                "from PySide6.QtCore import QCoreApplication; app = QCoreApplication([])\n"
                "from teledesko.ui import bandeja; bandeja.VERSION, bandeja.CLOSE_MS = sys.argv[2], 100\n"
                "sys.exit(10 + bandeja.OnlyOne().other(sys.argv[3] == '1'))")
        process = subprocess.Popen([sys.executable, "-c", code, str(Path(bandeja.__file__).parents[2]),
                                    version, str(int(show))])
        while process.poll() is None:
            app.processEvents()
        return process.returncode == 11

    assert second(show=False) and not seen
    assert second(show=True) and seen == ["show"]
    assert not second(show=True, version="9.9.9") and seen == ["show", "quit"]
    first.server.close()


# --- servicio de Windows ---

@pytest.fixture
def instalar(monkeypatch):
    if sys.platform != "win32":
        monkeypatch.setitem(sys.modules, "teledesko.servicio.win32", types.ModuleType("win32"))
        import teledesko.servicio
        monkeypatch.setattr(teledesko.servicio, "win32", sys.modules["teledesko.servicio.win32"], raising=False)
    from teledesko.servicio import instalar
    yield instalar
    if sys.platform != "win32":
        sys.modules.pop("teledesko.servicio.instalar", None)


def test_ajustes_del_servicio(instalar):
    good = {**fixed_credentials("una clave muy larga 7"), "clipboard": False, "port": 0, "internet_port": 5000,
            "id": "123456789", "language": "es"}
    assert instalar._valid(good, ("fixed_secret", "id"))
    assert not instalar._valid({"internet": True}, ("fixed_secret",))
    for bad in ({"internet": 1}, {"ask": True}, {"port": 80}, {"port": True}, {"port": 21211}, {"fixed_secret": ""}, {"id": "1"},
                {"fixed_salt": "../x"}, {"language": "xx"}, {"fixed_secret": None}, {"otro": True}, [], "x"):
        assert not instalar._valid(bad), bad


def test_ficheros_como_la_persona(setup, monkeypatch, tmp_path):  # noqa: F811
    """El servicio es el sistema: todo lo que toque un fichero debe pasar por quien.acting()."""
    host, hev, cfg = setup
    inside, used = threading.local(), []

    @contextmanager
    def acting():
        depth = getattr(inside, "depth", 0)
        inside.depth = depth + 1
        try:
            yield
        finally:
            inside.depth = depth

    monkeypatch.setattr(quien, "acting", acting)
    from teledesko import ficheros
    for owner, name in ((ficheros, "list_dir"), (ficheros.Transfers, "send_file"), (ficheros.Transfers, "_begin"),
                        (ficheros.Transfers, "_finish")):
        def spy(*args, _original=getattr(owner, name), _name=name, **kwargs):
            used.append((_name, getattr(inside, "depth", 0) > 0))
            return _original(*args, **kwargs)
        monkeypatch.setattr(owner, name, spy)
    from teledesko import anfitrion
    monkeypatch.setattr(anfitrion, "list_dir", ficheros.list_dir)
    remote, local = tmp_path / "r", tmp_path / "l"
    remote.mkdir()
    local.mkdir()
    (remote / "a").write_bytes(b"a" * 9000)
    (local / "b").write_bytes(b"b" * 9000)
    client, ev = connect(host, cfg)
    ev.wait("ready")
    client.send(t="list", path=str(remote))
    ev.wait("listing")
    client.download(str(remote / "a"), str(local))
    ev.wait("transfer", lambda tid, state, *a: state == "done" and tid == 1)
    client.upload(str(local / "b"), str(remote))
    ev.wait("transfer", lambda tid, state, *a: state == "done" and tid == 2)
    assert (remote / "b").read_bytes() == b"b" * 9000
    names = {name for name, _ in used}
    assert names == {"list_dir", "send_file", "_begin", "_finish"}
    # El cliente también recibe y envía ficheros, pero solo el anfitrión tiene que cambiar de permisos.
    assert ("list_dir", True) in used and ("send_file", True) in used and all(
        ok for name, ok in used if name in ("_begin", "_finish"))

    def nobody():
        raise PermissionError("err_no_user")
    monkeypatch.setattr(quien, "acting", nobody)
    client.send(t="list", path="")
    ev.wait("listing", lambda data: data.get("error") == "err_no_user")
    client.close()


def test_carpeta_personal_en_el_servicio(monkeypatch, tmp_path):
    """Windows solo dice quién ha iniciado sesión al sistema, no a un hilo que ya actúa como esa persona."""
    from teledesko import ficheros, servicio
    (tmp_path / "nota.txt").write_text("hola")
    thread, signed_in = types.SimpleNamespace(acting=False), [True]

    def user_token(session):
        if thread.acting:
            raise PermissionError("falta un privilegio")
        return 7 if signed_in[0] else None

    def act(value):
        thread.acting = value
        return True
    fake = types.SimpleNamespace(
        user_token=user_token, profile_folder=lambda token: str(tmp_path), check=lambda result: result,
        kernel32=types.SimpleNamespace(CloseHandle=lambda handle: True),
        advapi32=types.SimpleNamespace(ImpersonateLoggedOnUser=lambda token: act(True),
                                       RevertToSelf=lambda: act(False)))
    monkeypatch.setitem(sys.modules, "teledesko.servicio.win32", fake)
    monkeypatch.setattr(servicio, "win32", fake, raising=False)
    monkeypatch.delitem(sys.modules, "teledesko.servicio.escritorio", raising=False)
    from teledesko.servicio import escritorio
    try:
        user = escritorio.User(1)
        monkeypatch.setattr(quien, "acting", user.acting)
        monkeypatch.setattr(quien, "home", user.home)
        with quien.acting():
            assert [item["name"] for item in ficheros.list_dir("")["entries"]] == ["nota.txt"]
        assert not thread.acting and user.present()
        signed_in[0] = False
        assert not user.present()
        with pytest.raises(PermissionError, match="err_no_user"), quien.acting():
            pass
    finally:
        sys.modules.pop("teledesko.servicio.escritorio", None)
        delattr(servicio, "escritorio")


def test_ventana_de_ficheros_espera_a_que_inicien_sesion(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication
    from teledesko.ui import ficheros
    from teledesko.ui.puente import ClientBridge
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(ficheros, "RETRY_MS", 50)
    asked, bridge = [], ClientBridge()
    nobody = {"error": "err_no_user"}
    folder = {"path": "C:\\Users\\ana", "parent": "C:\\Users",
              "entries": [{"name": "a", "path": "C:\\Users\\ana\\a", "dir": False, "size": 1}]}
    client = types.SimpleNamespace(send=lambda **message: asked.append(message))
    window = ficheros.FilesWindow(client, bridge, "PC")
    bridge.sig_listing.emit(nobody)
    window.show()

    def wait_for(count):
        end = time.monotonic() + 5
        while len(asked) < count and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        assert len(asked) >= count
    wait_for(2)
    bridge.sig_listing.emit(nobody)
    wait_for(3)
    assert window.remote.error.text() and not window.remote.error.isHidden()
    bridge.sig_listing.emit(folder)
    assert window.remote.error.isHidden() and window.remote.tree.topLevelItemCount() == 1
    seen, end = len(asked), time.monotonic() + 0.3
    while time.monotonic() < end:
        app.processEvents()
    assert len(asked) == seen  # ya no insiste
    window.remote.tree.topLevelItem(0).setSelected(True)
    assert window.receive_button.isEnabled()
    window.close()


def test_con_contrasena_fija_no_se_pregunta(setup):  # noqa: F811
    host, hev, cfg = setup
    host.config.data.update(fixed_secret="", ask=True)
    assert anfitrion.asks(host.config)
    host.set_fixed_password("una clave larga 7")
    assert not anfitrion.asks(host.config)
    client, ev = connect(host, cfg, "una clave larga 7")
    ev.wait("ready")
    assert not [name for name, _ in hev.log if name == "ask"]
    client.close()
    host.config.data["ask"] = False
    host.set_fixed_password("")
    assert host.config["ask"] and anfitrion.asks(host.config)  # al quitarla se vuelve a preguntar


@pytest.mark.parametrize("console, others, expected", [
    ("ana", {2: ("ana", 0)}, 1),   # alguien en la pantalla del equipo
    (None, {2: ("ana", 0)}, 2),    # solo por escritorio remoto, como en Hyper-V
    (None, {2: ("ana", 4)}, 1),    # se fue sin cerrar la sesión
    (None, {2: (None, 0)}, 1),
    (None, {}, 1)])
def test_sesion_visible(console, others, expected):
    """win32.py solo se puede importar en Windows: se prueba la función suelta."""
    import ast
    source = (Path(anfitrion.__file__).parent / "servicio" / "win32.py").read_text("utf-8")
    wanted = [node for node in ast.parse(source).body if getattr(node, "name", "") == "visible_session"]
    people = {1: console, **{number: who for number, (who, _) in others.items()}}
    listed = [types.SimpleNamespace(number=0, state=4), types.SimpleNamespace(number=1, state=1)] + [
        types.SimpleNamespace(number=number, state=state) for number, (_, state) in others.items()]

    def enumerate_sessions(_server, _zero, _version, sessions, count):
        sessions[:], count.value = listed, len(listed)
        return True
    space = dict(NO_SESSION=0xFFFFFFFF, SessionInfo=None, POINTER=lambda _: list, byref=lambda value: value,
                 w=types.SimpleNamespace(DWORD=lambda: types.SimpleNamespace(value=0)),
                 kernel32=types.SimpleNamespace(WTSGetActiveConsoleSessionId=lambda: 1),
                 wtsapi32=types.SimpleNamespace(WTSEnumerateSessionsW=enumerate_sessions,
                                                WTSFreeMemory=lambda _: None),
                 _occupied=lambda number: bool(people.get(number)))
    exec(compile(ast.Module(wanted, []), "win32.py", "exec"), space)
    assert space["visible_session"]() == expected


@windows
def test_marca_de_administrador(monkeypatch):
    """Windows no abre al iniciar los programas marcados como administrador: se detecta y se puede quitar."""
    import winreg
    name = r"C:\no existe\Teledesko.exe"
    monkeypatch.setattr(inicio, "command", lambda: [name])
    assert not inicio.blocked()
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, inicio.LAYERS) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, "~ RUNASADMIN HIGHDPIAWARE")
    assert inicio.blocked()
    inicio.unblock()
    assert not inicio.blocked()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, inicio.LAYERS, 0, winreg.KEY_ALL_ACCESS) as key:
        assert winreg.QueryValueEx(key, name)[0] == "~ HIGHDPIAWARE"
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, "~ RUNASADMIN")
        inicio.unblock()
        with pytest.raises(FileNotFoundError):
            winreg.QueryValueEx(key, name)


def test_inicio_con_el_servicio(monkeypatch, tmp_path):
    """Con el servicio se abre su copia; al quitarlo, la de la persona."""
    installed, own = tmp_path / "Teledesko" / "1.1.0" / "Teledesko.exe", str(tmp_path / "mio" / "Teledesko.exe")
    monkeypatch.delenv("APPIMAGE", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(installed))
    monkeypatch.setattr(inicio, "own_program", own)
    monkeypatch.setattr(inicio, "running_installed", lambda: True)
    monkeypatch.setattr(inicio.servicio, "program", lambda: str(installed))
    assert inicio.command() == [str(installed), "--bandeja"]
    monkeypatch.setattr(inicio.servicio, "program", lambda: None)
    assert inicio.command() == [own, "--bandeja"]
    monkeypatch.setattr(inicio, "running_installed", lambda: False)
    monkeypatch.setattr(sys, "executable", own)
    assert inicio.command() == [own, "--bandeja"]


def test_cambio_de_escritorio(setup, monkeypatch):  # noqa: F811
    """Al pasar de la pantalla de inicio de sesión al escritorio, la imagen sigue y se avisa del tamaño."""
    import numpy as np
    from teledesko import pantalla
    host, hev, cfg = setup
    screen, changes = dict(left=0, top=0, width=320, height=240), {"video": 0}

    class Capturer:
        cheap = False

        def __init__(self, monitor):
            self.size, self.last = (monitor["height"], monitor["width"], 4), None

        def grab(self):
            self.last = np.random.randint(0, 255, self.size, np.uint8)
            return True

        def close(self): pass

    monkeypatch.setattr(pantalla, "Capturer", Capturer)
    monkeypatch.setattr(pantalla, "monitors", lambda: [dict(screen)])
    local = threading.local()

    def follow():
        now = changes["video"]
        changed = getattr(local, "seen", now) != now
        local.seen = now
        return changed
    host.follow = follow
    client, ev = connect(host, cfg)
    ev.wait("ready")
    ev.wait("frame", lambda image: image.width == 320)
    screen.update(width=640, height=480)
    changes["video"] = 1
    monitors, = ev.wait("screens")
    assert monitors[0]["width"] == 640
    ev.wait("frame", lambda image: image.width == 640)
    client.close()


@windows
def test_tuberia_del_servicio(monkeypatch):
    from teledesko.servicio import enlace, win32
    session, received = win32.current_session(), []
    # Aquí la abre la prueba, no el sistema, y en GitHub nadie ha iniciado sesión en la pantalla.
    monkeypatch.setattr(enlace, "PERMISSIONS", "D:P(A;;FA;;;WD)")
    monkeypatch.setattr(win32, "owned_by_system", lambda _handle: True)

    def serve():
        pipe = enlace.accept(session)
        pipe.send(t="hello", version="1", id="123456789", settings={"port": 5000})
        received.append(pipe.receive())
        pipe.close()

    threading.Thread(target=serve, daemon=True).start()
    time.sleep(0.5)
    events = Events()
    host = enlace.ServiceHost({}, events)
    host.start()
    events.wait("service")
    assert host.port == 5000
    host.send_clipboard("text", "ñ")
    events.wait("session")
    assert received == [({"t": "clip", "kind": "text"}, "ñ".encode())]
    host.stop()


# --- Wayland ---

def test_formato_de_pipewire():
    raw = pipewire.build(pipewire.FORMAT_OBJECT, pipewire.FORMAT, x1=pipewire.number(pipewire.ID, 2),
                         x20001=pipewire.choice(pipewire.ENUM, pipewire.ID, (8,), (8,), (12,)),
                         x20003=pipewire.number(pipewire.RECTANGLE, 1920, 1080))
    assert len(raw) % 8 == 0
    values = pipewire.properties(raw)
    assert values[1] == (2,) and values[0x20001][0] == 8 and values[0x20003] == (1920, 1080)
    assert pipewire.properties(raw[:-20]) is not None  # cortado: no falla


@linux
def test_letras_en_wayland():
    portal = pytest.importorskip("teledesko.portal")
    A, N, ACUTE, GREATER = ord("a"), 0xF1, 0xFE51, ord(">")
    keys = {A: {0: [(30, 0)]}, N: {0: [(39, 0)]}, ACUTE: {0: [(40, 0)]}, 0x20: {0: [(57, 0)]},
            GREATER: {0: [(45, 3), (86, 1)]}}
    spell = lambda char: teclas_wayland.spell(char, portal.keysym, keys)
    assert spell("ñ") == [(N, 0, False)]
    assert spell("á") == [(ACUTE, 0, False), (A, 0, False)]
    assert spell("´") == [(ACUTE, 0, False), (0x20, 0, False)]
    assert spell(">") == [(86, 1, True)]  # GNOME escribiría otra letra
    assert spell("Ж") == [(portal.keysym("Ж"), 0, False)]
    assert teclas_wayland.spell("á", portal.keysym, {}) == [(0xE1, 0, False)]


def test_with_the_service_the_user_settings_keep_no_password(tmp_path, monkeypatch):
    """Quien pudiera leerla entraría por el servicio con los permisos del sistema."""
    monkeypatch.setenv("TELEDESKO_HOME", str(tmp_path))
    from teledesko.config import Config
    from teledesko import servicio
    from teledesko.servicio import SECRET_KEYS
    from teledesko.ui.principal import MainWindow
    monkeypatch.setattr(servicio, "instalar", types.SimpleNamespace(), raising=False)  # el de verdad, solo en Windows
    config = Config()
    config.data.update(fixed_credentials("una clave larga 7"))
    config.save()
    answers = []
    window = types.SimpleNamespace(
        config=config, service=False, host=types.SimpleNamespace(stop=lambda: None, start=lambda: None, settings={}),
        tell=lambda *_: None, _make_host=lambda: None, _as_admin=lambda work, finish: finish(answers.pop(0)))
    window._forget_fixed = lambda: MainWindow._forget_fixed(window)
    stored = lambda: [json.loads(config.path.read_text("utf-8"))[key] for key in SECRET_KEYS]

    answers.append(None)  # no se da permiso: sigue como estaba
    MainWindow._set_service(window, True)
    assert all(stored())
    answers.append(True)
    MainWindow._set_service(window, True)
    assert stored() == ["", ""]

    window.service = True
    answers.append(True)
    MainWindow._set_access(window, {**fixed_credentials("otra clave larga 8"), "internet": False})
    assert stored() == ["", ""] and config["internet"] is False and config["ask"] is True


def test_lista_de_transferencias(monkeypatch, tmp_path):
    """La ✕ cancela solo su fichero y «Limpiar completados» no toca los que siguen."""
    from PySide6.QtWidgets import QApplication
    from teledesko.ui import ficheros
    from teledesko.ui.puente import ClientBridge
    app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setattr(ficheros, "list_dir", lambda path: {"path": str(tmp_path), "parent": None, "entries": []})
    bridge, cancelled = ClientBridge(), []
    client = types.SimpleNamespace(send=lambda **msg: None, cancel=cancelled.append)
    window = ficheros.FilesWindow(client, bridge, "PC")
    rows = window.transfers
    for tid in range(4):
        window._add(tid, f"{tid}.txt", "left", window.local)
        bridge.transfer(tid, "progress", 5, 10, "")
    running = window.rows[0][0]
    assert not window.clear.isEnabled()
    rows.itemWidget(window.rows[1][0], 3).click()
    assert cancelled == [1]
    stopped = window.rows[1][0]
    bridge.transfer(1, "cancelled", 0, 10, "")
    assert stopped.text(2) and rows.itemWidget(stopped, 3) is None
    bridge.transfer(2, "done", 10, 10, "")
    bridge.transfer(3, "error", 0, 10, "x")
    assert window.clear.isEnabled() and rows.topLevelItemCount() == 4
    window.clear.click()
    assert rows.topLevelItemCount() == 1 and rows.topLevelItem(0) is running
    assert not window.clear.isEnabled() and rows.itemWidget(running, 3) is not None
    window.close()


# --- ventana de control ---

def session_window(monitors=1, route="direct"):
    from PySide6.QtWidgets import QApplication
    from teledesko.config import DEFAULTS
    from teledesko.ui.puente import ClientBridge
    from teledesko.ui.sesion import SessionWindow
    app = QApplication.instance() or QApplication([])
    client = types.SimpleNamespace(send=lambda **_: None, send_clipboard=lambda *_: None, close=lambda: None)
    info = dict(peer={"name": "PC"}, control=False, files=True, monitors=[dict(width=1920, height=1080)] * monitors,
                route=route, os="Windows")
    return app, SessionWindow(client, ClientBridge(), info, dict(DEFAULTS, gpu=False))


def test_semaforo_de_la_conexion():
    from teledesko.ui.sesion import Health
    health, now = Health(), 0

    def after(*delays):
        nonlocal now
        for ms in delays:
            now += 2
            health.add(ms, now)
        return health.level(now)
    assert health.level(0) is None
    assert after(40, 45, 99) == "good"
    assert after(2000, 50) == "good"              # un pico suelto no cuenta
    assert after(150, 150) == "fair"
    assert after(95, 105, 95, 105, 95) == "fair"  # en el límite no parpadea
    assert after(80, 80) == "good"
    assert after(300, 900) == "bad"
    assert after(280, 280, 280) == "bad"
    assert after(200, 200) == "fair"
    assert health.level(now + 6) == "bad"         # el otro equipo ha dejado de responder
    health.reset()
    assert health.level(now) is None


@pytest.mark.parametrize("ms, level", [(48, "good"), (164, "fair"), (2092, "bad")])
def test_estado_de_la_conexion_en_color(ms, level):
    from teledesko.i18n import tr
    from teledesko.ui.tema import C
    app, window = session_window()
    window.bridge.sig_latency.emit(ms, "direct")
    window._show_stats()
    assert C["light_" + level] in window.status.text() and f"{ms} ms" in window.status.text()
    assert tr("health_" + level, fair=100, bad=300) in window.status.toolTip()
    window._reconnecting(True)
    assert "●" not in window.status.text()
    window.close()


@pytest.mark.parametrize("language", ["es", "en", "pt"])
@pytest.mark.parametrize("full", [False, True])
def test_desconectar_siempre_cabe(monkeypatch, language, full):
    from PySide6.QtWidgets import QPushButton
    from teledesko import i18n
    monkeypatch.setattr(i18n, "_current", language)
    app, window = session_window(monitors=2, route="relay")
    window.isFullScreen = lambda: full
    window.show()
    window.bridge.sig_latency.emit(2092, "relay")
    window._show_stats()
    leave = next(b for b in window.findChildren(QPushButton) if b.objectName() == "danger")

    def fit(width):
        window.resize(width, 500)
        app.processEvents()
        assert window.width() == width and leave.mapTo(window, leave.rect().topRight()).x() < width
        return window.bar.sizeHint().width()
    # Lo que ocupan los textos depende de las fuentes del equipo: los anchos se prueban a partir de lo que pide aquí la barra.
    whole = fit(5000)
    assert window.keys.text() and bool(window.full.text()) == full
    least = fit(window.minimumWidth())
    assert not window.keys.text() and not window.full.text() and least < whole
    for width in {whole, whole - 1, (whole + least) // 2, max(least, window.minimumWidth())}:
        assert fit(width) <= width
        assert bool(window.keys.text()) == (width == whole)
        assert window.keys.text() or window.keys.toolTip()
    assert fit(whole) == whole and window.keys.text()  # al volver a haber sitio, vuelven los nombres
    window.close()


# --- programas abiertos como administrador en el equipo controlado ---

class Device:
    def __init__(self): self.calls = []
    def press(self, item): self.calls.append(("down", item))
    def release(self, item): self.calls.append(("up", item))


def test_teclas_con_un_programa_de_administrador_delante(monkeypatch):
    """Lo que Windows descarta al soltar se repite después, y «Mostrar escritorio» no depende de las teclas."""
    pytest.importorskip("pynput.keyboard", exc_type=Exception)
    from teledesko import entrada
    injector, shown = entrada.InputInjector.__new__(entrada.InputInjector), []
    blocked = [False]
    injector.mouse, injector.keyboard = Device(), Device()
    injector.keys_down, injector.buttons_down, injector._lost = {}, set(), set()
    injector.front = types.SimpleNamespace(blocked=lambda: blocked[0])
    monkeypatch.setattr(entrada, "show_desktop", lambda: shown.append(True))
    ctrl, calls = entrada.KEYS["ctrl"], injector.keyboard.calls
    injector.handle(dict(t="key", k="ctrl", down=True), None)
    blocked[0] = True
    injector.handle(dict(t="key", k="ctrl", down=False), None)
    injector.handle(dict(t="combo", keys=["cmd", "d"]), None)
    assert shown == [True] and calls == [("down", ctrl), ("up", ctrl)]
    blocked[0] = False
    injector.handle(dict(t="release"), None)
    assert calls[-1] == ("up", ctrl) and len(calls) == 3
    injector.handle(dict(t="combo", keys=["cmd", "d"]), None)
    assert shown == [True] and len(calls) == 7


def test_aviso_de_programa_de_administrador():
    from PySide6.QtWidgets import QPushButton
    from teledesko.i18n import tr
    app, window = session_window()
    sent = []
    window.client.send = lambda **msg: sent.append(msg)
    window.show()
    assert not window.blocked.isVisible()
    window.bridge.blocked(True)
    assert window.blocked.isVisible()
    next(b for b in window.blocked.findChildren(QPushButton) if b.text() == tr("key_desktop")).click()
    assert sent == [dict(t="combo", keys=["cmd", "d"])]
    window.bridge.blocked(False)
    assert not window.blocked.isVisible()
    window.close()


def test_aviso_de_que_se_espera_un_permiso():
    app, window = session_window()
    window.show()
    assert not window.asking.isVisible()
    window.bridge.asking(True)
    assert window.asking.isVisible() and not window.blocked.isVisible()
    window._reconnecting(True)
    assert not window.asking.isVisible()
    window.bridge.asking(True)
    window.bridge.asking(False)
    assert not window.asking.isVisible()
    window.close()


def test_se_explica_el_corte_al_dar_permisos():
    from teledesko.i18n import tr
    app, window = session_window()
    window.show()
    window.bridge.asking(True)
    window.bridge.raising(True)
    window.bridge.asking(False)
    assert window.asking.isVisible() and window.asking_text.text() == tr("raising")
    window._reconnecting(True)
    assert window.cover.text() == tr("raising") and not window.asking.isVisible()
    window._reconnecting(False)
    window._reconnecting(True)  # un corte cualquiera, después
    assert window.cover.text() == tr("reconnecting")
    window._reconnecting(False)
    window.bridge.raising(True)
    window.bridge.raising(False)  # al final no ha podido ser
    assert not window.asking.isVisible()
    window.bridge.asking(True)
    assert window.asking_text.text() == tr("asking")
    window.close()


@windows
def test_windows_no_esta_preguntando():
    from teledesko.delante import WindowsFront
    front = WindowsFront()
    assert front.asking() is False
    assert front._here(front.kernel32.GetCurrentProcessId())


@windows
def test_permisos_del_programa_de_delante(monkeypatch):
    from teledesko.delante import HIGH, WindowsFront
    front = WindowsFront()
    assert front.own >= 0x1000
    window = front.user32.GetForegroundWindow() or front.user32.GetDesktopWindow()
    front.own = 0
    assert front._above(window)
    front.own = HIGH
    assert not front.blocked()


def test_pantalla_completa_sigue_enviando():
    """A pantalla completa llegan el ratón, las teclas y los botones del teclado en pantalla."""
    from PySide6.QtCore import QPoint, QSize, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    from teledesko.i18n import tr
    app, window = session_window()
    sent = []
    window.canvas.output.connect(sent.append)
    window.client.send = lambda **msg: sent.append(msg)
    window.canvas.enabled = True
    window.canvas.image_size = QSize(1920, 1080)
    window.show()
    window.set_full(True)
    app.processEvents()
    assert window.isFullScreen()
    QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=QPoint(200, 200))
    QTest.keyClicks(window.canvas, "a")
    window.keys.setEnabled(True)
    window.keys.click()
    app.processEvents()
    next(b for b in window.keyboard.findChildren(QPushButton) if b.text() == tr("key_desktop")).click()
    kinds = [m["t"] for m in sent]
    assert kinds.count("button") >= 2 and "text" in kinds and sent[-1] == dict(t="combo", keys=["cmd", "d"])
    window.close()


def test_oferta_de_permiso_en_el_aviso():
    from PySide6.QtWidgets import QApplication
    from teledesko.i18n import tr
    from teledesko.ui.principal import Banner
    app = QApplication.instance() or QApplication([])
    banner = Banner("PC", lambda: None)
    banner.show()
    small = banner.height()
    assert not banner.offer.isVisible()
    banner.show_offer(tr("raise_offer"), True)
    assert banner.allow.isVisible() and banner.allow.isEnabled() and banner.height() > small
    banner.show_offer(tr("raise_wait"), False)
    assert not banner.allow.isEnabled()
    banner.close()
