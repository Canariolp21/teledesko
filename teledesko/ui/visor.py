"""Dibuja la imagen remota. Con la tarjeta gráfica si es posible y, si no, con el procesador."""
import logging
import sys
from pathlib import Path

from PySide6.QtCore import QFile, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QImage, QPainter, QRhiDepthStencilClearValue,
                           QRhiSampler, QRhiShaderResourceBinding,
                           QRhiShaderStage, QRhiTexture, QRhiTextureSubresourceUploadDescription,
                           QRhiTextureUploadDescription, QRhiTextureUploadEntry, QRhiVertexInputLayout,
                           QRhiViewport, QShader)
from PySide6.QtWidgets import QRhiWidget, QWidget

log = logging.getLogger("visor")
RESOURCES = Path(__file__).parent.parent / "recursos"
PASS_THROUGH = Qt.WidgetAttribute.WA_TransparentForMouseEvents


def fit(width, height, image_width, image_height, scale=None):
    """Zona que ocupa la imagen centrada, a la escala dada o ajustada al espacio."""
    scale = scale or min(width / image_width, height / image_height)
    w, h = image_width * scale, image_height * scale
    return QRectF((width - w) / 2, (height - h) / 2, w, h)


class RhiView(QRhiWidget):
    """Direct3D en Windows, Metal en macOS y OpenGL en Linux. El color se convierte en la gráfica."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(PASS_THROUGH)
        self.setApi({"win32": self.Api.Direct3D11, "darwin": self.Api.Metal}.get(sys.platform, self.Api.OpenGL))
        self.frame, self.area = None, QRectF()
        self.painted = 0
        self._device = self._pipeline = self._layout = None
        self._textures, self._dirty = [], False

    def show_frame(self, frame, area):
        self.frame, self.area, self._dirty = frame, area, True
        self.update()

    def set_area(self, area):
        self.area = area
        self.update()

    def initialize(self, _):
        if self._device is self.rhi() and self._pipeline:
            return
        self.releaseResources()
        self._device = self.rhi()
        self._dirty = self.frame is not None

    def releaseResources(self):
        self._pipeline = self._layout = None
        self._textures = []

    def _shader(self, stage):
        file = QFile(str(RESOURCES / f"video.{stage}.qsb"))
        file.open(QFile.OpenModeFlag.ReadOnly)
        return QShader.fromSerialized(file.readAll())

    def _build(self, sizes):
        rhi = self._device
        self._textures = []
        for size in sizes:
            texture = rhi.newTexture(QRhiTexture.Format.R8, size)
            texture.create()
            self._textures.append(texture)
        linear, clamp = QRhiSampler.Filter.Linear, QRhiSampler.AddressMode.ClampToEdge
        self._sampler = rhi.newSampler(linear, linear, QRhiSampler.Filter(0), clamp, clamp)
        self._sampler.create()
        fragment = QRhiShaderResourceBinding.StageFlag.FragmentStage
        self._layout = rhi.newShaderResourceBindings()
        self._layout.setBindings([
            QRhiShaderResourceBinding.sampledTexture(n, fragment, texture, self._sampler)
            for n, texture in enumerate(self._textures)])
        self._layout.create()
        self._pipeline = rhi.newGraphicsPipeline()
        self._pipeline.setShaderStages([
            QRhiShaderStage(QRhiShaderStage.Type.Vertex, self._shader("vert")),
            QRhiShaderStage(QRhiShaderStage.Type.Fragment, self._shader("frag"))])
        self._pipeline.setVertexInputLayout(QRhiVertexInputLayout())
        self._pipeline.setShaderResourceBindings(self._layout)
        self._pipeline.setRenderPassDescriptor(self.renderTarget().renderPassDescriptor())
        if not self._pipeline.create():
            raise RuntimeError("no se pudo preparar la tarjeta gráfica")

    def render(self, commands):
        updates = None
        if self._dirty and self.frame:
            planes = self.frame.planes[:3]
            sizes = [QSize(p.width, p.height) for p in planes]
            if not self._pipeline or [t.pixelSize() for t in self._textures] != sizes:
                self._build(sizes)
            updates = self._device.nextResourceUpdateBatch()
            for texture, plane in zip(self._textures, planes):
                part = QRhiTextureSubresourceUploadDescription(memoryview(plane), plane.buffer_size)
                part.setDataStride(plane.line_size)
                updates.uploadTexture(texture, QRhiTextureUploadDescription(QRhiTextureUploadEntry(0, 0, part)))
            self._dirty = False
        target = self.renderTarget()
        commands.beginPass(target, QColor(0, 0, 0), QRhiDepthStencilClearValue(1.0, 0), updates)
        if self._pipeline:
            ratio, height = self.devicePixelRatioF(), target.pixelSize().height()
            area = self.area
            commands.setGraphicsPipeline(self._pipeline)
            commands.setViewport(QRhiViewport(area.x() * ratio, height - area.bottom() * ratio,
                                              area.width() * ratio, area.height() * ratio))
            commands.setShaderResources(self._layout)
            commands.draw(3)
        commands.endPass()
        self.painted += 1


class PainterView(QWidget):
    """Alternativa sin tarjeta gráfica."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(PASS_THROUGH)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.image, self.area, self.painted = None, QRectF(), 0

    def show_frame(self, frame, area):
        pixels = frame.reformat(format="bgra", interpolation="POINT")
        plane = pixels.planes[0]
        self._keep = pixels  # QImage no copia los datos
        self.image = QImage(memoryview(plane), pixels.width, pixels.height, plane.line_size,
                            QImage.Format.Format_RGB32)
        self.set_area(area)

    def set_area(self, area):
        self.area = area
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if self.image:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                                  self.area.width() != self.image.width())
            painter.drawImage(self.area, self.image)
        self.painted += 1


class Viewer(QWidget):
    """Muestra las imágenes y cambia de método si la tarjeta gráfica falla."""

    def __init__(self, use_gpu=True):
        super().__init__()
        self.image_size = None
        self.real_size = False
        self._shown = 0
        self.view = None
        self._use(RhiView if use_gpu else PainterView)

    def _use(self, kind):
        if self.view:
            self.view.hide()
            self.view.deleteLater()
        try:
            self.view = kind(self)
        except Exception:
            log.warning("sin tarjeta gráfica", exc_info=True)
            self.view = PainterView(self)
        if isinstance(self.view, RhiView):
            self.view.renderFailed.connect(self._gpu_failed)
        self.view.setGeometry(self.rect())
        self.view.show()

    def _gpu_failed(self):
        if isinstance(self.view, RhiView):
            log.warning("la tarjeta gráfica no puede dibujar; se usa el procesador")
            frame = self.view.frame
            self._use(PainterView)
            if frame:
                self.view.show_frame(frame, self.area())

    def show_frame(self, frame, remote_size):
        if self.image_size != remote_size:
            self.image_size = remote_size
            self.apply_size()
        self.view.show_frame(frame, self.area())
        self._shown += 1
        if self._shown == 60 and not self.view.painted and self.isVisible():
            self._gpu_failed()

    def apply_size(self):
        ratio = self.devicePixelRatioF()
        self.setMinimumSize((self.image_size / ratio) if self.real_size and self.image_size else QSize(0, 0))
        if self.image_size:
            self.view.set_area(self.area())

    def area(self):
        size = self.image_size
        return fit(self.width(), self.height(), size.width(), size.height(),
                   1 / self.devicePixelRatioF() if self.real_size else None)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.view.setGeometry(self.rect())
        if self.image_size:
            self.view.set_area(self.area())
