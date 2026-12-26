"""Ventana de carga.

En el .exe la muestra PyInstaller mientras lo descomprime, antes de que arranque Python (ver
teledesko.spec). Aquí solo se dibuja cuando se ejecuta desde el código, o si esa falta.
"""
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QSplashScreen

try:
    import pyi_splash as native  # solo existe en el .exe
except (ImportError, KeyError, RuntimeError):
    native = None


class Loading(QSplashScreen):
    def __init__(self, text):
        super().__init__(QPixmap(str(Path(__file__).parent.parent / "recursos" / "carga.png")))
        self.text = text

    def drawContents(self, painter):
        font = QFont()
        font.setPixelSize(19)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(font)
        painter.setPen(QColor("#dcebf0"))
        painter.drawText(QPoint(50, 252), self.text)

    def mousePressEvent(self, event):
        pass  # no se cierra al pulsarla: dura lo que tarda en cargar


def close_loading():
    """Quita la ventana de carga del .exe cuando no se va a abrir ninguna ventana."""
    if native and native.is_alive():
        native.close()


def show_loading(app, text):
    """Muestra la ventana de carga y devuelve la función que la quita."""
    if native and native.is_alive():
        return native.close
    splash = Loading(text)
    splash.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, False)
    splash.show()
    app.processEvents()
    return splash.close
