"""Marca que ve la persona del equipo controlado donde le mueven el puntero.

Windows no dibuja el puntero si no hay ratón conectado o si se ha usado la pantalla táctil, así que
aquí se dibuja una flecha. Si lo dibuja, el círculo ayuda a seguirlo.
"""
import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QPen, QRegion
from PySide6.QtWidgets import QWidget

from .tema import C

log = logging.getLogger("marca")
SIZE, WIDTH = 50, 6  # del círculo; el borde de fuera y el de dentro son blancos
KEEP_MS = 1500
TOPMOST = -1
NO_SIZE, NO_ACTIVATE, NO_OWNER_ORDER = 0x0001, 0x0010, 0x0200
EXCLUDE_FROM_CAPTURE = 0x11
ARROW = ((0, 0), (0, 17), (4, 13.4), (6.8, 19.6), (9.8, 18.3), (7.1, 12.2), (12.6, 12.2))


class PointerMark(QWidget):
    """Solo para Windows. Deja pasar los clics y no aparece en la imagen que se envía."""

    def __init__(self):
        flags = Qt.WindowType
        super().__init__(None, flags.Tool | flags.FramelessWindowHint | flags.WindowStaysOnTopHint
                         | flags.WindowTransparentForInput | flags.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(SIZE, SIZE)
        outside = QRect(0, 0, SIZE, SIZE)
        inside = outside.adjusted(WIDTH, WIDTH, -WIDTH, -WIDTH)
        ellipse = QRegion.RegionType.Ellipse
        self._ring = QRegion(outside, ellipse).subtracted(QRegion(inside, ellipse))
        center = QPointF(SIZE / 2, SIZE / 2)
        self._arrow = QPainterPath(center)
        for point in ARROW[1:]:
            self._arrow.lineTo(center + QPointF(*point))
        self._arrow.closeSubpath()
        stroker = QPainterPathStroker()
        stroker.setWidth(2.4)
        self._edge = stroker.createStroke(self._arrow).united(self._arrow)
        self._arrow_region = QRegion()
        for polygon in self._edge.toFillPolygons():
            self._arrow_region += QRegion(polygon.toPolygon())
        self._shown = None
        self._timer = QTimer(self, interval=KEEP_MS, singleShot=True)
        self._timer.timeout.connect(self._rest)
        self._user32 = ctypes.WinDLL("user32")
        self._user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
        self._user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self._user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        self._shape(True, False)
        if not self._user32.SetWindowDisplayAffinity(int(self.winId()), EXCLUDE_FROM_CAPTURE):
            log.info("la marca del puntero saldrá en la imagen: Windows anterior a 10 2004")

    def follow(self, x, y, hidden):
        """`x`, `y` son píxeles de la pantalla real, sin la escala de Windows."""
        self._shape(True, hidden)
        self._timer.start()
        if not self.isVisible():
            self.show()
        window, area = int(self.winId()), wintypes.RECT()
        # Dos veces como mucho: al pasar a una pantalla con otra escala, la ventana cambia de tamaño.
        for _ in range(2):
            self._user32.GetWindowRect(window, ctypes.byref(area))
            left, top = x - (area.right - area.left) // 2, y - (area.bottom - area.top) // 2
            if (area.left, area.top) == (left, top):
                break
            self._user32.SetWindowPos(window, TOPMOST, left, top, 0, 0, NO_SIZE | NO_ACTIVATE | NO_OWNER_ORDER)

    def _rest(self):
        """El puntero se ha parado: el círculo sobra, pero la flecha indica dónde está."""
        if self._shown == (True, True):
            self._shape(False, True)
        else:
            self.hide()

    def _shape(self, ring, arrow):
        if self._shown == (ring, arrow):
            return
        self._shown = ring, arrow
        # La ventana se recorta en vez de ser transparente: gasta menos y se puede excluir de la captura.
        self.setMask((self._ring if ring else QRegion()) + (self._arrow_region if arrow else QRegion()))
        self.update()

    def paintEvent(self, _):
        ring, arrow = self._shown
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("white"))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if ring:
            painter.setPen(QPen(QColor(C["accent"]), WIDTH - 2.5))
            painter.drawEllipse(QPointF(SIZE / 2, SIZE / 2), (SIZE - WIDTH) / 2, (SIZE - WIDTH) / 2)
        if arrow:
            painter.fillPath(self._edge, QColor("black"))
            painter.fillPath(self._arrow, QColor("white"))
