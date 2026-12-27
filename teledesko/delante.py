"""Saber si Windows deja controlar el programa que está delante.

Windows descarta sin avisar el ratón y el teclado simulados mientras el programa activo tenga más permisos
que quien los envía, por ejemplo si se ha abierto como administrador. Tampoco responden entonces los demás
programas, ni Win+D. La imagen, en cambio, sigue llegando.
"""
import logging
import sys
import threading

log = logging.getLogger("delante")
HIGH = 0x3000  # nivel de los programas abiertos como administrador
SYSTEM = 0x4000  # y el del servicio de Windows
ASKING = "consent.exe"  # lo abre Windows mientras pregunta si da permisos de administrador
ACCESS_DENIED = 5


class Front:
    """En los demás sistemas no pasa."""

    def blocked(self):
        return False

    def asking(self):
        return False


class WindowsFront:
    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.ctypes, self.w = ctypes, w
        # Copias propias de las bibliotecas: los tipos de los argumentos no afectan a otros módulos.
        self.user32 = ctypes.WinDLL("user32")
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        pointer = ctypes.c_void_p

        class Process(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t),
                        ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD), ("priority", w.LONG),
                        ("flags", w.DWORD), ("name", w.WCHAR * 260)]

        self.Process = Process
        for function, result, *arguments in (
                (self.user32.GetForegroundWindow, w.HWND),
                (self.user32.GetWindowThreadProcessId, w.DWORD, w.HWND, pointer),
                (self.kernel32.GetCurrentProcess, w.HANDLE),
                (self.kernel32.OpenProcess, w.HANDLE, w.DWORD, w.BOOL, w.DWORD),
                (self.kernel32.CloseHandle, w.BOOL, w.HANDLE),
                (self.kernel32.CreateToolhelp32Snapshot, w.HANDLE, w.DWORD, w.DWORD),
                (self.kernel32.Process32FirstW, w.BOOL, w.HANDLE, pointer),
                (self.kernel32.Process32NextW, w.BOOL, w.HANDLE, pointer),
                (self.kernel32.ProcessIdToSessionId, w.BOOL, w.DWORD, pointer),
                (self.kernel32.GetCurrentProcessId, w.DWORD),
                (self.advapi32.OpenProcessToken, w.BOOL, w.HANDLE, w.DWORD, pointer),
                (self.advapi32.GetTokenInformation, w.BOOL, w.HANDLE, ctypes.c_int, pointer, w.DWORD, pointer),
                (self.advapi32.GetSidSubAuthorityCount, ctypes.POINTER(ctypes.c_ubyte), pointer),
                (self.advapi32.GetSidSubAuthority, ctypes.POINTER(w.DWORD), pointer, w.DWORD)):
            function.restype, function.argtypes = result, arguments
        self.own = self._level(self.kernel32.GetCurrentProcess())
        self._last = None, False  # la última ventana mirada y su resultado
        log.info("nivel de permisos: %#x", self.own)

    def blocked(self):
        if self.own >= HIGH:
            return False
        window = self.user32.GetForegroundWindow()
        if not window:  # Windows está cambiando de una ventana a otra
            return False
        last, result = self._last
        if window != last:
            result = self._above(window) and not self._is_question(window)
            self._last = window, result
            if result:
                log.info("el programa de delante tiene más permisos: Windows no deja controlarlo")
        return result

    def asking(self):
        """True mientras Windows espera a que alguien acepte o rechace un permiso de administrador.

        Con el servicio no hace falta avisar: ese aviso se ve y se puede contestar.
        """
        return self.own < SYSTEM and self._question() is not None

    def _question(self):
        """El proceso con el que pregunta Windows en esta sesión, o None. Existe también mientras el aviso
        espera en la barra de tareas, y no con la pantalla bloqueada."""
        processes, byref = 0x2, self.ctypes.byref
        snapshot = self.kernel32.CreateToolhelp32Snapshot(processes, 0)
        if not snapshot or snapshot == self.ctypes.c_void_p(-1).value:
            return None
        try:
            item = self.Process(size=self.ctypes.sizeof(self.Process))
            more = self.kernel32.Process32FirstW(snapshot, byref(item))
            while more:
                if item.name.lower() == ASKING and self._here(item.pid):
                    return item.pid
                more = self.kernel32.Process32NextW(snapshot, byref(item))
        finally:
            self.kernel32.CloseHandle(snapshot)
        return None

    def _here(self, pid):
        """True si es de esta sesión de Windows, o si no se sabe."""
        session = lambda number, place: self.kernel32.ProcessIdToSessionId(number, self.ctypes.byref(place))
        own, other = self.w.DWORD(), self.w.DWORD()
        return (not session(pid, other) or not session(self.kernel32.GetCurrentProcessId(), own)
                or own.value == other.value)

    def _is_question(self, window):
        """Ese aviso puede salir en el escritorio normal, y no es un programa que se pueda pedir controlar."""
        pid = self.w.DWORD()
        self.user32.GetWindowThreadProcessId(window, self.ctypes.byref(pid))
        return pid.value == self._question()

    def _above(self, window):
        """True si el programa de esa ventana tiene más permisos que este."""
        pid, query_limited = self.w.DWORD(), 0x1000
        self.user32.GetWindowThreadProcessId(window, self.ctypes.byref(pid))
        process = self.kernel32.OpenProcess(query_limited, False, pid.value)
        if not process:
            return self.ctypes.get_last_error() == ACCESS_DENIED
        try:
            return self._level(process) > self.own
        except OSError as exc:
            # Tampoco deja mirar los permisos de un programa que tiene más.
            return exc.winerror == ACCESS_DENIED
        finally:
            self.kernel32.CloseHandle(process)

    def _level(self, process):
        ctypes, token, query, integrity = self.ctypes, self.w.HANDLE(), 0x8, 25
        if not self.advapi32.OpenProcessToken(process, query, ctypes.byref(token)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            # Empieza por un puntero al identificador del nivel, que va detrás en la misma memoria.
            buffer, size = (ctypes.c_void_p * 16)(), self.w.DWORD()
            if not self.advapi32.GetTokenInformation(token, integrity, buffer, ctypes.sizeof(buffer),
                                                     ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            last = self.advapi32.GetSidSubAuthorityCount(buffer[0])[0] - 1
            return self.advapi32.GetSidSubAuthority(buffer[0], last)[0]
        finally:
            self.kernel32.CloseHandle(token)


def front():
    if sys.platform == "win32":
        try:
            return WindowsFront()
        except Exception as exc:
            log.warning("no se sabrá si Windows bloquea el control: %s", exc)
    return Front()


def show_desktop():
    """Muestra el escritorio sin simular teclas: se lo pide al Explorador, que sí puede apartar esas ventanas."""
    def work():
        try:
            import comtypes
            from comtypes.client import CreateObject
            comtypes.CoInitialize()
            try:
                CreateObject("Shell.Application", dynamic=True).ToggleDesktop()
                log.info("se ha pedido al Explorador que muestre el escritorio")
            finally:
                comtypes.CoUninitialize()
        except Exception as exc:
            log.warning("no se pudo mostrar el escritorio: %s", exc)

    threading.Thread(target=work, daemon=True).start()  # aparte, para no frenar el ratón y el teclado
