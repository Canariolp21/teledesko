"""Arranque automático de Teledesko al iniciar sesión."""
import os
import subprocess
import sys
from pathlib import Path

from . import APP_NAME, servicio

TRAY_OPTION = "--bandeja"  # abre Teledesko sin mostrar la ventana
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Y aquí, los que se han marcado para ejecutarse siempre como administrador: esos no los abre al iniciar.
LAYERS, AS_ADMIN = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers", "RUNASADMIN"
own_program = ""  # el .exe de la persona, si esta copia es la que abre el servicio
# Aquí anota Windows lo que se desactiva desde el Administrador de tareas.
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def command():
    """Con qué se abre esta copia de Teledesko."""
    if os.environ.get("APPIMAGE"):
        return [os.environ["APPIMAGE"], TRAY_OPTION]
    if getattr(sys, "frozen", False):
        # La copia del servicio no cambia de sitio ni necesita permiso de administrador.
        return [servicio.program() or running_installed() and own_program or sys.executable, TRAY_OPTION]
    python = Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    main = Path(__file__).resolve().parent.parent / "main.py"
    return [str(windowless if windowless.exists() else python), str(main), TRAY_OPTION]


def running_installed():
    """True si esta es la copia que guarda el servicio en Archivos de programa."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    return Path(sys.executable).is_relative_to(servicio.base_folder())


# --- Windows: clave Run del usuario ---

def _value(key, name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def _delete(key, name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
            winreg.DeleteValue(handle, name)
    except FileNotFoundError:
        pass


def _windows_enabled():
    approved = _value(APPROVED, APP_NAME)
    return _value(RUN, APP_NAME) is not None and not (approved and approved[0] & 1)


def _windows_set(on):
    import winreg
    _delete(APPROVED, APP_NAME)
    if on:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as handle:
            winreg.SetValueEx(handle, APP_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(command()))
    else:
        _delete(RUN, APP_NAME)


def _marks(delete=False):
    """Marcas de «Ejecutar como administrador» de este programa, de la persona y del equipo."""
    import winreg
    name, found = command()[0], False
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, LAYERS) as handle:
                marks = winreg.QueryValueEx(handle, name)[0].split()
        except OSError:
            continue
        if AS_ADMIN not in marks:
            continue
        found = True
        if delete:
            marks.remove(AS_ADMIN)
            with winreg.OpenKey(root, LAYERS, 0, winreg.KEY_SET_VALUE) as handle:
                if any(mark != "~" for mark in marks):
                    winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, " ".join(marks))
                else:
                    winreg.DeleteValue(handle, name)
    return found


def blocked():
    """True si Windows no lo va a abrir al iniciar sesión por estar marcado como administrador."""
    return sys.platform == "win32" and _marks()


def unblock():
    _marks(delete=True)


# --- Linux: carpeta autostart del escritorio ---

def _desktop_file():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "autostart" / "teledesko.desktop"


def _quote(text):
    """Comillas de la clave Exec. La barra invertida se dobla dos veces: por las comillas y por el fichero."""
    for char in '\\"`$':
        text = text.replace(char, "\\" + char)
    return '"' + text.replace("\\", "\\\\").replace("%", "%%") + '"'


def _linux_text():
    return ("[Desktop Entry]\nType=Application\n"
            f"Name={APP_NAME}\nIcon=teledesko\nTerminal=false\n"
            f"Exec={' '.join(map(_quote, command()))}\n")


def _linux_enabled():
    try:
        text = _desktop_file().read_text("utf-8")
    except OSError:
        return False
    # Así lo desactivan los ajustes de algunos escritorios.
    return "Hidden=true" not in text and "X-GNOME-Autostart-enabled=false" not in text


def _linux_set(on):
    path = _desktop_file()
    if on:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_linux_text(), "utf-8")
    else:
        path.unlink(missing_ok=True)


enabled, set_enabled = ((_windows_enabled, _windows_set) if sys.platform == "win32"
                        else (_linux_enabled, _linux_set))


def refresh():
    """Si el programa ha cambiado de sitio, corrige la ruta guardada."""
    if (getattr(sys, "frozen", False) or os.environ.get("APPIMAGE")) and enabled():
        set_enabled(True)
