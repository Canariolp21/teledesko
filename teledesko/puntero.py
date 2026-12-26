"""Dónde está el puntero de este equipo y qué forma tiene. La captura de pantalla no lo incluye."""
import ctypes
import logging
import sys

from .config import wayland

log = logging.getLogger("puntero")
VISIBLE, SM_MOUSEPRESENT = 1, 19
# Cursores de Windows (IDC_*). Los propios de cada programa se muestran como una flecha.
SHAPES = {32513: "text", 32514: "wait", 32515: "cross", 32642: "size_nwse", 32643: "size_nesw", 32644: "size_we",
          32645: "size_ns", 32646: "size_all", 32648: "forbidden", 32649: "hand", 32650: "busy"}


class WindowsPointer:
    def __init__(self):
        from ctypes import wintypes

        class CursorInfo(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("cursor", wintypes.HANDLE), ("point", wintypes.POINT)]

        # Copia propia de la biblioteca: los tipos de los argumentos no afectan a otros módulos.
        self.user32 = ctypes.WinDLL("user32")
        self.user32.GetCursorInfo.argtypes = [ctypes.POINTER(CursorInfo)]
        self.user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
        self.user32.LoadCursorW.restype = wintypes.HANDLE
        self.info = CursorInfo(size=ctypes.sizeof(CursorInfo))
        self.shapes = {self.user32.LoadCursorW(None, code): name for code, name in SHAPES.items()}
        self.read()
        log.info("ratón conectado: %s, puntero visible: %s", self._mouse_present(), self.info.flags == VISIBLE)

    def _mouse_present(self):
        return bool(self.user32.GetSystemMetrics(SM_MOUSEPRESENT))

    def hidden(self):
        """Windows no enseña el puntero si no hay un ratón conectado o si se está usando la pantalla táctil."""
        return self.info.flags != VISIBLE or not self._mouse_present()

    def read(self):
        """(x, y, forma), o None si Windows no lo dice, como en un aviso de administrador."""
        if not self.user32.GetCursorInfo(ctypes.byref(self.info)):
            return None
        return self.info.point.x, self.info.point.y, self.shapes.get(self.info.cursor, "arrow")


class OtherPointer:
    def __init__(self):
        from pynput.mouse import Controller
        self.mouse = Controller()

    def read(self):
        x, y = self.mouse.position
        return x, y, "arrow"

    def hidden(self):
        return False


if sys.platform == "win32":
    Pointer = WindowsPointer
elif wayland():
    from .portal import Pointer  # noqa: F401
else:
    Pointer = OtherPointer
