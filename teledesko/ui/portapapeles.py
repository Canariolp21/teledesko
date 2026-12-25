"""Comparte el portapapeles durante una sesión: texto e imágenes, en los dos sentidos.

Solo viaja lo que se copia con la sesión abierta, nunca lo que ya había antes.
"""
import logging
import threading

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QTimer
from PySide6.QtGui import QImage, QImageReader
from PySide6.QtWidgets import QApplication

from ..ficheros import MAX_CLIP

log = logging.getLogger("portapapeles")
MAX_PIXELS = 60_000_000
# Los gestores de contraseñas marcan así lo que no se debe guardar ni difundir.
PRIVATE = ("ExcludeClipboardContentFromMonitorProcessing", "x-kde-passwordManagerHint",
           "org.nspasteboard.ConcealedType")
PRIVATE_IF_ZERO = ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")


def is_private(data):
    return any(any(p in name for p in PRIVATE)
               or any(p in name for p in PRIVATE_IF_ZERO) and not any(bytes(data.data(name)))
               for name in data.formats())


def encode_image(image):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG", 85)  # poca compresión: importa más que sea rápido
    return bytes(buffer.data())


def decode_image(data):
    """Imagen recibida, o None si no es un PNG de tamaño razonable."""
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, b"PNG")
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > MAX_PIXELS:
        return None
    image = reader.read()
    return None if image.isNull() else image


class ClipboardLink(QObject):
    """send(tipo, datos) recibe lo copiado aquí; apply(tipo, datos) aplica lo copiado allí."""

    def __init__(self, send, allowed, parent):
        super().__init__(parent)
        self.send, self.allowed = send, allowed
        self.clipboard = QApplication.clipboard()
        # Muchos programas avisan varias veces por cada copia: se espera a la última.
        self._timer = QTimer(self, interval=40, singleShot=True)
        self._timer.timeout.connect(self._copied)
        self.clipboard.dataChanged.connect(self._timer.start)

    def _copied(self):
        # Si el contenido lo ha puesto Teledesko, ha llegado del otro equipo o es una contraseña suya.
        if not self.allowed() or self.clipboard.ownsClipboard():
            return
        data = self.clipboard.mimeData()
        if data is None or data.hasUrls() or is_private(data):
            return
        if data.hasText():
            if data.text():
                self.send("text", data.text())
        elif data.hasImage():
            image = QImage(self.clipboard.image())
            if not image.isNull() and image.width() * image.height() <= MAX_PIXELS:
                threading.Thread(target=self._send_image, args=(image,), daemon=True).start()

    def _send_image(self, image):
        data = encode_image(image)
        if len(data) < MAX_CLIP:
            self.send("image", data)
        else:
            log.info("imagen demasiado grande para compartirla")

    def apply(self, kind, data):
        if not self.allowed():
            return
        if kind == "text":
            self.clipboard.setText(data)
        elif (image := decode_image(data)) is not None:
            self.clipboard.setImage(image)

    def stop(self):
        self._timer.stop()
        self.clipboard.dataChanged.disconnect(self._timer.start)
        self.deleteLater()
