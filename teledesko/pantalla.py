"""Captura de pantalla. En Windows usa la duplicación de escritorio de la tarjeta gráfica."""
import logging
import sys

import mss
import numpy as np

from .config import wayland

log = logging.getLogger("pantalla")


def monitors():
    if wayland():
        from . import portal
        if not portal.current:
            raise RuntimeError("no hay permiso para ver la pantalla")
        return portal.current.monitors
    with mss.MSS() as grabber:
        # El primero de la lista es el escritorio completo; se usan los reales.
        return [dict(left=m["left"], top=m["top"], width=m["width"], height=m["height"])
                for m in grabber.monitors[1:]]


def same_image(a, b):
    if a is None or a.shape != b.shape:
        return False
    # De 8 en 8 bytes y por franjas: si hay cambios, casi siempre termina pronto.
    a, b = a.reshape(-1), b.reshape(-1)
    end = a.size & ~7
    a, b = a[:end].view(np.uint64), b[:end].view(np.uint64)
    step = max(1, len(a) // 16)
    return all(np.array_equal(a[i:i + step], b[i:i + step]) for i in range(0, len(a), step))


class MssSource:
    def __init__(self, monitor):
        self.monitor, self.grabber = monitor, mss.MSS()

    def grab(self):
        shot = self.grabber.grab(self.monitor)
        return np.frombuffer(shot.raw, np.uint8).reshape(shot.height, shot.width, 4)

    def close(self):
        self.grabber.close()


class DxSource:
    """Duplicación de escritorio (DXGI): apenas gasta procesador y avisa si no hay cambios."""

    def __init__(self, monitor):
        import dxcam
        factory = getattr(dxcam, "__factory")
        for device, outputs in enumerate(factory.outputs):
            for index, output in enumerate(outputs):
                area = output.desc.DesktopCoordinates
                if (area.left, area.top) == (monitor["left"], monitor["top"]):
                    self.camera = dxcam.create(device_idx=device, output_idx=index, output_color="BGRA",
                                               max_buffer_len=2, processor_backend="numpy")
                    if (self.camera.height, self.camera.width) != (monitor["height"], monitor["width"]):
                        self.camera.release()
                        raise RuntimeError("tamaño distinto")
                    return
        raise RuntimeError("pantalla no encontrada")

    def grab(self):
        return self.camera.grab()

    def close(self):
        self.camera.release()


class Capturer:
    """Debe crearse y usarse en un mismo hilo."""

    def __init__(self, monitor):
        self.last, self.source = None, None
        if wayland():
            from .portal import Source
            self.source = Source(monitor)  # solo entrega algo cuando la pantalla cambia
        if sys.platform == "win32":
            try:
                self.source = DxSource(monitor)
            except Exception as exc:  # sin tarjeta gráfica, escritorio remoto de Windows, etc.
                log.info("captura rápida no disponible: %s", exc)
        self.cheap = self.source is not None  # preguntar si hay cambios no cuesta casi nada
        self.source = self.source or MssSource(monitor)
        log.info("captura: %s", type(self.source).__name__)

    def grab(self):
        """Devuelve True si la imagen, disponible en `last`, ha cambiado."""
        pixels = self.source.grab()
        if pixels is None or same_image(self.last, pixels):
            return False
        self.last = pixels
        return True

    def close(self):
        self.source.close()


def png(monitor) -> bytes:
    """Captura sin pérdida de una pantalla."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage
    if wayland():
        from .portal import Source
        source = Source(monitor)
    else:
        source = MssSource(monitor)
    try:
        pixels = source.stream.latest() if wayland() else source.grab()
        height, width = pixels.shape[:2]
        image = QImage(pixels.data, width, height, width * 4, QImage.Format.Format_RGB32)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        return bytes(buffer.data())
    finally:
        source.close()
