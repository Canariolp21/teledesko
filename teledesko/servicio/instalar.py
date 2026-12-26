"""Activa, cambia y quita el servicio.

La primera mitad la usa la ventana para pedirlo; la segunda se ejecuta aparte, con permiso de
administrador. Lo que hay que hacer viaja en la orden y no en un fichero, que otro programa podría
cambiar mientras la persona responde.
"""
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .. import DISCOVERY_PORT, VERSION
from . import (ACCESS_KEYS, INSTALL, NAME, PROGRAM, REMOVE, SECRET_KEYS, SETTINGS, WATCH, base_folder, data_folder,
               win32)
from . import program as installed_program

log = logging.getLogger("instalar")
TITLES = {"es": "Teledesko: acceso sin iniciar sesión", "en": "Teledesko: access without signing in",
          "pt": "Teledesko: acesso sem iniciar sessão"}
TEXTS = {
    "es": "Permite controlar este equipo con la contraseña fija aunque nadie haya iniciado sesión. Se quita desde los Ajustes de Teledesko.",
    "en": "Lets this computer be controlled with the fixed password even if nobody has signed in. Remove it from Teledesko's Settings.",
    "pt": "Permite controlar este computador com a palavra-passe fixa mesmo sem sessão iniciada. Remove-se nas Definições do Teledesko."}
STOP_SECONDS = 20
KEPT = (*SECRET_KEYS, "id")


# --- desde la ventana ---

def _ask(program, *arguments):
    """True si se ha hecho, False si ha fallado y None si la persona no ha dado permiso."""
    # Sin esto, el .exe creería que es una parte de la copia que ya está abierta.
    fresh = {"PYINSTALLER_RESET_ENVIRONMENT": "1", "PYINSTALLER_SUPPRESS_SPLASH_SCREEN": "1"}
    os.environ.update(fresh)
    try:
        code = win32.run_as_administrator(program, arguments)
    except OSError as exc:
        log.warning("no se pudo pedir permiso de administrador: %s", exc)
        return False
    finally:
        for name in fresh:
            os.environ.pop(name, None)
    return None if code is None else code == 0


def activate(config, update=False):
    """Al actualizar no se envían ni el ID ni la contraseña: siguen los que ya tiene el servicio."""
    keys = [k for k in (*ACCESS_KEYS, "id", "language") if not (update and k in KEPT)]
    return _ask(sys.executable, INSTALL, json.dumps({k: config[k] for k in keys}))


def change(values):
    # Mejor con la copia instalada, que ningún programa ha podido cambiar.
    return _ask(installed_program() or sys.executable, SETTINGS, json.dumps(values))


def remove():
    return _ask(sys.executable, REMOVE)


# --- con permiso de administrador ---

def _valid(values, needed=()):
    """Comprueba lo recibido: acaba en un fichero que lee el sistema."""
    port = lambda v: type(v) is int and (v == 0 or 1024 <= v <= 65535 and v != DISCOVERY_PORT)
    rules = {**dict.fromkeys(("allow_control", "allow_files", "clipboard", "internet"),
                             lambda v: type(v) is bool),
             "port": port, "internet_port": port,
             "fixed_salt": lambda v: re.fullmatch(r"[0-9a-f]{32}", v),
             "fixed_secret": lambda v: re.fullmatch(r"[0-9a-f]{64}", v),
             "id": lambda v: re.fullmatch(r"\d{9}", v),
             "language": lambda v: v in TITLES}
    if not isinstance(values, dict) or not set(needed) <= set(values):
        return False
    try:
        return all(rules[key](value) for key, value in values.items())
    except (KeyError, TypeError):
        return False


def _delete_service():
    with win32.open_service(NAME, 0xF01FF) as service:
        if not service:
            return
        if win32.service_state(service) != 1:
            win32.advapi32.ControlService(service, 1, win32.byref(win32.ServiceStatus()))
            end = time.monotonic() + STOP_SECONDS
            while win32.service_state(service) != 1 and time.monotonic() < end:
                time.sleep(0.2)
        win32.check(win32.advapi32.DeleteService(service))


def _start_service():
    with win32.open_service(NAME, 0x10) as service:
        win32.check(win32.advapi32.StartServiceW(service, 0, None))


def _firewall(program=None):
    """Permite que lleguen las conexiones: sin nadie delante, Windows no preguntaría."""
    netsh = [win32.system_program("netsh.exe"), "advfirewall", "firewall"]
    rule = "name=Teledesko (servicio)"
    no_window = 0x08000000
    commands = [["delete", "rule", rule]]
    if program:
        allow = ["add", "rule", rule, "dir=in", "action=allow", f"program={program}"]
        commands += [[*allow, "profile=private,domain"], [*allow, "profile=public", "remoteip=localsubnet"]]
    for command in commands:
        done = subprocess.run([*netsh, *command], creationflags=no_window, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if done.returncode and command[0] == "add":
            log.warning("el cortafuegos no admitió la regla")


def _copy_program():
    """Copia la aplicación ya descomprimida: arranca antes y no deja nada en carpetas temporales."""
    source = Path(sys._MEIPASS)
    folder = base_folder() / f"{VERSION}-{secrets.token_hex(3)}"
    shutil.copytree(source, folder / "_internal", copy_function=shutil.copyfile)  # sin permisos ni atributos
    shutil.copyfile(source / "servicio" / PROGRAM, folder / PROGRAM)
    return folder


def _clean(folder):
    """Borra una carpeta; lo que esté en uso, al reiniciar."""
    shutil.rmtree(folder, ignore_errors=True)
    if folder.exists():
        for path in sorted(folder.rglob("*"), reverse=True):
            win32.delete_on_reboot(path)
        win32.delete_on_reboot(folder)


def _write_config(values):
    from ..config import Config
    config = Config()
    config.data.update(values)
    config.save()


def _install(values):
    if not set(KEPT) & set(values):
        stored = json.loads((data_folder() / "config.json").read_text("utf-8"))
        values = {**{k: stored[k] for k in KEPT}, **values}
    if not _valid(values, (*ACCESS_KEYS, "id", "language")):
        raise ValueError("ajustes no válidos")
    _delete_service()
    folder = _copy_program()
    try:
        _write_config(values)
        program, language = folder / PROGRAM, values["language"]
        for attempt in range(10):
            try:
                win32.create_service(NAME, TITLES[language], TEXTS[language], [str(program), WATCH])
                break
            except OSError as exc:
                # El anterior tarda un poco en desaparecer.
                if exc.winerror != win32.ERROR_SERVICE_MARKED_FOR_DELETE or attempt == 9:
                    raise
                time.sleep(1)
        _firewall(program)
        _start_service()
    except BaseException:
        _delete_service()
        _firewall()
        _clean(folder)
        raise
    for other in base_folder().iterdir():
        if other not in (folder, data_folder()):
            _clean(other)


def _remove():
    _delete_service()
    _firewall()
    _clean(base_folder())


def _change(values):
    if not _valid(values):
        raise ValueError("ajustes no válidos")
    if not (data_folder() / "config.json").is_file():
        raise FileNotFoundError("el servicio no está instalado")
    _write_config(values)


def main(option, text="{}"):
    try:
        if option != REMOVE:
            base_folder().mkdir(exist_ok=True)
            if not data_folder().exists():
                win32.make_private_folder(data_folder())
            os.environ["TELEDESKO_HOME"] = str(data_folder())
            from ..registro import setup_log
            setup_log("instalar.log")
        {INSTALL: _install, SETTINGS: _change, REMOVE: lambda _: _remove()}[option](json.loads(text))
    except Exception:
        log.exception("no se pudo completar %s", option)
        return 1
    return 0
