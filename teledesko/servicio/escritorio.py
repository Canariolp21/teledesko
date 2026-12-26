"""Lo que cambia al trabajar como el sistema: seguir el escritorio que se ve en cada momento, escribir en
las pantallas de Windows y tocar los ficheros como la persona que ha iniciado sesión.
"""
import logging
import threading
from contextlib import contextmanager
from ctypes import sizeof
from pathlib import Path

from . import win32

log = logging.getLogger("escritorio")
_local = threading.local()


def follow():
    """Pasa este hilo al escritorio que se está viendo. Devuelve True si ha cambiado.

    Windows usa otro para el inicio de sesión, el bloqueo y los avisos de administrador, y cada hilo solo
    puede ver y mover el suyo.
    """
    desktop = win32.open_input_desktop()
    name = win32.desktop_name(desktop)
    if name == getattr(_local, "name", None):
        win32.user32.CloseDesktop(desktop)
        return False
    try:
        win32.check(win32.user32.SetThreadDesktop(desktop))
    except OSError:
        win32.user32.CloseDesktop(desktop)
        raise
    old = getattr(_local, "desktop", None)
    if old:
        win32.user32.CloseDesktop(old)
    _local.desktop, _local.name = desktop, name
    return True


def secure():
    """True si este hilo está en una pantalla de Windows, no en el escritorio normal."""
    return getattr(_local, "name", "Default").lower() != "default"


# --- teclado en las pantallas de Windows ---

def _key(vk, scan, up):
    event = win32.Input(type=1)
    event.data.key = win32.KeyInput(vk, scan, 2 if up else 0, 0, 0)
    return event


def _keys_for(char, layout):
    """Teclas que escriben `char`, como las pulsaría una persona; ninguna si no está en el teclado."""
    code = win32.user32.VkKeyScanExW(char, layout)
    if code == -1 or code >> 8 & 0xFF > 7:
        return []
    modifiers = [vk for bit, vk in ((1, 0x10), (2, 0x11), (4, 0x12)) if code >> 8 & bit]  # Mayús, Ctrl, Alt
    keys = [(vk, win32.user32.MapVirtualKeyExW(vk, 0, layout)) for vk in (*modifiers, code & 0xFF)]
    return [_key(*key, False) for key in keys] + [_key(*key, True) for key in reversed(keys)]


def type_text(text, fallback):
    """En las pantallas de Windows escribe con teclas de verdad: pueden no admitir caracteres sueltos."""
    if not secure():
        return fallback(text)
    window = win32.user32.GetForegroundWindow()
    layout = win32.user32.GetKeyboardLayout(win32.user32.GetWindowThreadProcessId(window, None))
    for char in text:
        events = _keys_for(char, layout) if ord(char) <= 0xFFFF else []
        if events:
            win32.user32.SendInput(len(events), (win32.Input * len(events))(*events), sizeof(win32.Input))
        else:
            fallback(char)


# --- ficheros ---

class User:
    """La persona que tiene iniciada la sesión en la que trabaja el motor."""

    def __init__(self, session):
        self.session = session

    def present(self):
        try:
            token = win32.user_token(self.session)
        except OSError as exc:
            log.warning("no se sabe si hay alguien: %s", exc)
            return True  # ante la duda, que se pregunte
        if token:
            win32.kernel32.CloseHandle(token)
        return bool(token)

    @contextmanager
    def acting(self):
        """Lo que haga este hilo lo hace con los permisos de esa persona, no con los del sistema."""
        depth = getattr(_local, "depth", 0)
        if not depth:
            token = win32.user_token(self.session)
            if not token:
                raise PermissionError("err_no_user")
            try:
                _local.home = Path(win32.profile_folder(token))
                win32.check(win32.advapi32.ImpersonateLoggedOnUser(token))
            finally:
                win32.kernel32.CloseHandle(token)
        _local.depth = depth + 1
        try:
            yield
        finally:
            _local.depth = depth
            if not depth and not win32.advapi32.RevertToSelf():
                import os
                os._exit(1)  # seguir con permisos mezclados no es seguro; el vigilante lo vuelve a abrir

    def home(self):
        """Carpeta personal, dentro de acting(). Se averigua antes: Windows solo se la da al sistema."""
        return _local.home


def input_ready():
    """Para el inicio: espera a que haya un escritorio en el que trabajar."""
    try:
        win32.use_visible_station()
        follow()
        return True
    except OSError as exc:
        log.info("todavía no hay escritorio: %s", exc)
        return False
