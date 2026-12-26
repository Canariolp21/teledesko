"""Icono en la bandeja del sistema, y una sola copia de Teledesko abierta por usuario."""
import hashlib
import logging
import sys

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .. import APP_NAME, VERSION
from ..config import config_dir
from ..i18n import tr

log = logging.getLogger("bandeja")
WAIT_MS = 2000
CLOSE_MS = 15000  # lo que puede tardar en cerrarse la copia abierta
TRAY_SECONDS = 20  # al iniciar sesión, la bandeja puede tardar en aparecer


class Tray(QSystemTrayIcon):
    def __init__(self, window, on_quit):
        super().__init__(window.windowIcon(), window)
        self.setToolTip(APP_NAME)
        self.menu = QMenu()
        self.show_action = self.menu.addAction("", window.bring_back)
        self.quit_action = self.menu.addAction("", on_quit)
        self.set_texts()
        self.setContextMenu(self.menu)
        reasons = QSystemTrayIcon.ActivationReason
        self.activated.connect(lambda why: why in (reasons.Trigger, reasons.DoubleClick) and window.bring_back())
        self.messageClicked.connect(window.bring_back)
        self.show()

    def set_texts(self):
        self.show_action.setText(tr("tray_show"))
        self.quit_action.setText(tr("tray_quit"))

    @staticmethod
    def available():
        """Hay escritorios de Linux sin bandeja: en ellos no se puede esconder la ventana."""
        return QSystemTrayIcon.isSystemTrayAvailable()

    def when_missing(self, action, tries=TRAY_SECONDS):
        """Llama a `action` si al cabo de un rato sigue sin haber bandeja."""
        if self.available():
            return
        if not tries:
            log.info("no hay bandeja del sistema")
            action()
        else:
            QTimer.singleShot(1000, self, lambda: self.when_missing(action, tries - 1))


class OnlyOne(QObject):
    """La segunda copia que se abre solo pide a la primera que enseñe su ventana."""
    sig_show = Signal()
    sig_quit = Signal()

    def __init__(self):
        super().__init__()
        folder = config_dir().resolve()
        # En Linux el enchufe es un fichero: en la carpeta del usuario nadie más puede ocuparlo.
        self.name = ("teledesko-" + hashlib.sha256(str(folder).lower().encode()).hexdigest()[:24]
                     if sys.platform == "win32" else str(folder / "abierto"))
        self.server = None

    def other(self, show):
        """True si ya hay otra copia abierta y se encarga ella."""
        socket = QLocalSocket()
        socket.connectToServer(self.name)
        if not socket.waitForConnected(WAIT_MS):
            return False
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # sin esto no podría ponerse delante
        socket.write(f"{VERSION} {'show' if show else 'hide'}\n".encode())
        socket.flush()
        answer = bytes(socket.readAll()) if socket.waitForReadyRead(WAIT_MS) else b"ok"
        if answer.strip() != b"bye":
            return True
        # Era otra versión: se cierra y sigue esta.
        log.info("había otra versión abierta")
        if socket.state() != QLocalSocket.LocalSocketState.UnconnectedState:
            socket.waitForDisconnected(CLOSE_MS)
        return False

    def listen(self):
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._incoming)
        if sys.platform != "win32":
            QLocalServer.removeServer(self.name)  # resto de una copia que no terminó bien
        if not self.server.listen(self.name):
            log.warning("no se detectarán otras copias abiertas: %s", self.server.errorString())

    def _incoming(self):
        while socket := self.server.nextPendingConnection():
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(socket.deleteLater)
            self._read(socket)  # puede haber llegado ya

    def _read(self, socket):
        if not socket.canReadLine():
            return
        version, _, action = bytes(socket.readLine(64)).decode("ascii", "replace").strip().partition(" ")
        same = version == VERSION
        socket.write(b"ok\n" if same else b"bye\n")
        socket.flush()
        if not same:
            self.sig_quit.emit()
        elif action == "show":
            self.sig_show.emit()
