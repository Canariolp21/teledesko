"""Dibuja la ventana de carga:  python carga.py  (crea ../carga.png y ../carga@2x.png)

El texto "Cargando..." no va en la imagen: lo añade el programa en el idioma elegido.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath
from PySide6.QtSvg import QSvgRenderer

WIDTH, HEIGHT = 720, 360
FOLDER = Path(__file__).parent.parent


def box(p, x, y, w, h, color, radius=4):
    p.setBrush(QColor(color) if isinstance(color, str) else color)
    p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)


def gradient(x1, y1, x2, y2, start, end):
    result = QLinearGradient(QPointF(x1, y1), QPointF(x2, y2))
    result.setColorAt(0, QColor(start))
    result.setColorAt(1, QColor(end))
    return result


def session(p):
    """Una sesión de Teledesko, esquemática y sin texto para que valga en cualquier idioma."""
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(372, 74, 400, 226), 8, 8)
    p.setClipPath(clip)
    box(p, 372, 74, 400, 226, gradient(372, 74, 772, 300, "#0b3a6b", "#2f9e9e"), 0)
    box(p, 372, 74, 400, 24, "#202020", 0)
    for x, width in ((384, 34), (430, 52), (494, 38)):
        box(p, x, 83, width, 6, "#8c8c8c", 3)
    box(p, 440, 124, 240, 150, "#f3f3f3", 6)
    box(p, 496, 130, 184, 144, "#fbfbfb", 6)
    box(p, 446, 134, 44, 12, "#e2e2e2", 3)
    for y in (154, 170, 186):
        box(p, 451, y, 32, 5, "#c4c4c4", 2.5)
    for y, height in ((150, 44), (202, 56)):
        box(p, 506, y, 162, height, "#ffffff", 5)
        box(p, 514, y + 8, 62, 5, "#9a9a9a", 2.5)
    box(p, 514, 172, 90, 12, "#ececec", 3)
    box(p, 612, 172, 48, 12, "#005fb8", 3)
    box(p, 514, 222, 74, 10, "#3a3a3a", 4)
    box(p, 610, 222, 48, 8, "#8a8a8a", 4)
    box(p, 514, 244, 52, 5, "#4b9b58", 2.5)
    p.setClipping(False)


def draw(scale):
    image = QImage(WIDTH * scale, HEIGHT * scale, QImage.Format.Format_RGB32)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(scale, scale)
    p.setPen(Qt.PenStyle.NoPen)
    box(p, 0, 0, WIDTH, HEIGHT, gradient(0, 0, WIDTH, HEIGHT, "#0b2a4a", "#14626e"), 0)
    session(p)
    QSvgRenderer(str(FOLDER / "icono.svg")).render(p, QRectF(48, 62, 88, 88))
    font = QFont("Inter")
    font.setPixelSize(44)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("white"))
    p.drawText(QPointF(48, 210), "Teledesko")
    p.end()
    return image


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    draw(1).save(str(FOLDER / "carga.png"))
    draw(2).save(str(FOLDER / "carga@2x.png"))
