"""Compresión de vídeo H.264 para el escritorio, con la tarjeta gráfica si es posible."""
import functools
import logging
import struct
import time
from fractions import Fraction

import av
import numpy as np
from av.video.reformatter import VideoReformatter

log = logging.getLogger("video")
HEADER = struct.Struct(">IB")  # secuencia, 1 si empieza un vídeo nuevo
# calidad (crf, menor es mejor), escala, formato de color
QUALITIES = {"fast": (28, 0.67, "yuv420p"), "balanced": (23, 1.0, "yuv420p"), "sharp": (18, 1.0, "yuv444p")}
NOMINAL_FPS = 60
# Con poco caudal comprime mejor el procesador, y además cambia de caudal sin empezar de nuevo.
HARDWARE_ON, HARDWARE_OFF = 6_000_000, 3_000_000
HARDWARE = {
    "h264_nvenc": dict(preset="p2", tune="ull", rc="vbr", delay="0", zerolatency="1"),
    "h264_amf": dict(usage="ultralowlatency", quality="speed", rc="vbr_latency"),
    "h264_qsv": dict(preset="veryfast", async_depth="1", look_ahead="0"),
}


def _limits(rate, fps):
    """(caudal, reserva) que hay que pedir a x264 para gastar `rate` enviando `fps` imágenes.

    x264 reparte el caudal entre las 60 imágenes por segundo que se le anuncian. Si se envían
    menos, sin esta corrección cada una saldría con una parte mínima y nunca se vería nítida.
    """
    return int(rate * NOMINAL_FPS / fps), int(max(rate / 8, rate * 1.5 / fps))


def _open(codec, width, height, fmt, crf, rate, preset="superfast", fps=NOMINAL_FPS):
    ctx = av.CodecContext.create(codec, "w")
    ctx.width, ctx.height, ctx.pix_fmt = width, height, fmt
    ctx.time_base, ctx.framerate = Fraction(1, NOMINAL_FPS), NOMINAL_FPS
    ctx.gop_size, ctx.max_b_frames = 100_000, 0  # la conexión no pierde datos: basta un fotograma clave
    if codec == "libx264":
        ctx.thread_count = 2
        limit, reserve = _limits(rate, fps)
        ctx.options = dict(preset=preset, tune="zerolatency", crf=str(crf),
                           maxrate=str(limit), bufsize=str(reserve))
    else:
        ctx.bit_rate, ctx.max_bit_rate = int(rate * 0.8), int(rate)
        ctx.rc_buffer_size = int(rate / 8)
        ctx.options = HARDWARE[codec]
    ctx.open()
    return ctx


@functools.lru_cache(1)
def hardware_encoder():
    """El primer codificador de la tarjeta gráfica que funciona de verdad en este equipo.

    Se comprueba con unas imágenes: debe responder al momento y la imagen debe ser fiel.
    """
    y, x = np.mgrid[0:480, 0:640]
    for codec in HARDWARE:
        try:
            encoder = _open(codec, 640, 480, "nv12", 23, 20_000_000)
            decoder = av.CodecContext.create("h264", "r")
            for n in range(6):
                luma = ((x * 2 + y + n * 8) % 200 + 20).astype(np.uint8)
                source = np.vstack([luma, np.full((240, 640), 128, np.uint8)])
                frame = av.VideoFrame.from_ndarray(source, format="nv12")
                frame.pts = n
                packets = encoder.encode(frame)
                if not packets:
                    raise RuntimeError("responde con retraso")
                shown = [f for p in packets for f in decoder.decode(av.Packet(bytes(p)))]
            plane = shown[-1].planes[0]
            result = np.frombuffer(plane, np.uint8).reshape(-1, plane.line_size)[:480, :640]
            if np.abs(result.astype(int) - luma).mean() > 6:
                raise RuntimeError("imagen incorrecta")
            log.info("codificador: %s", codec)
            return codec
        except Exception as exc:  # cada controlador falla a su manera
            log.info("%s no disponible: %s", codec, exc)
    log.info("codificador: libx264")
    return None


class Encoder:
    """Convierte capturas BGRA en H.264, cambiando de calidad sobre la marcha."""

    def __init__(self, use_hardware=True):
        self.use_hardware = use_hardware
        self.context, self.key, self.codec = None, None, None
        self.rate = self.fps = self.pts = 0
        self.preset, self.cost, self.slow = None, 0.0, False  # cost: segundos por imagen
        self.convert = VideoReformatter()

    def reset(self):
        """La siguiente imagen irá completa."""
        self.context = None

    def encode(self, pixels, quality, rate, scale, fps=NOMINAL_FPS):
        """Devuelve (datos, es_nuevo). `fps` son las imágenes por segundo que se están enviando."""
        start = time.perf_counter()
        crf, base_scale, fmt = QUALITIES[quality]
        scale = min(scale, base_scale)
        height, width = pixels.shape[:2]
        size = tuple(max(64, int(v * scale)) & ~1 for v in (width, height))
        enough = rate >= (HARDWARE_OFF if self.codec in HARDWARE else HARDWARE_ON)
        codec = hardware_encoder() if self.use_hardware and enough and fmt == "yuv420p" else None
        if codec:
            fmt = "nv12"
        self.preset = self._choose_preset(rate)
        key = (codec, size, fmt, crf, None if codec else self.preset)
        changed = abs(rate - self.rate) > 0.12 * self.rate or fps != self.fps
        if self.context is None or key != self.key or (codec and changed and self._worth_reopening(rate)):
            self.key, self.rate, self.fps, self.codec = key, rate, fps, codec or "libx264"
            try:
                self.context = _open(self.codec, *size, fmt, crf, rate, self.preset, fps)
            except Exception:
                if not codec:
                    raise
                return self._fall_back(pixels, quality, rate, scale, fps)
            new = True
        else:
            new = False
            if changed and not codec:
                # x264 admite el cambio sin empezar de nuevo.
                self.context.max_bit_rate, self.context.rc_buffer_size = _limits(rate, fps)
                self.rate, self.fps = rate, fps
        frame = av.VideoFrame.from_numpy_buffer(pixels, format="bgra")
        frame = self.convert.reformat(frame, *size, format=fmt, threads=2,
                                      interpolation="POINT" if scale == 1 and fmt == "yuv444p" else "BILINEAR")
        frame.pts = self.pts
        self.pts += 1
        try:
            data = b"".join(bytes(p) for p in self.context.encode(frame))
        except Exception:
            if not codec:
                raise
            return self._fall_back(pixels, quality, rate, scale, fps)
        self.cost += (time.perf_counter() - start - self.cost) * 0.05
        return data, new

    def _choose_preset(self, rate):
        """Con red de sobra, o si este equipo no llega a 60 imágenes, se ahorra procesador;
        con poca red se comprime más. El margen entre los límites evita ir y venir."""
        if self.preset == "ultrafast":
            keep = 1_800_000 if self.slow else 7_000_000
            return "ultrafast" if rate >= keep else "superfast"
        self.slow = self.cost > 0.010
        return "ultrafast" if rate >= (2_500_000 if self.slow else 12_000_000) else "superfast"

    def _worth_reopening(self, rate):
        # Reabrir cuesta una imagen completa: solo por cambios grandes.
        return rate < self.rate * 0.7 or rate > self.rate * 1.6

    def _fall_back(self, pixels, quality, rate, scale, fps):
        log.warning("%s ha fallado; se sigue con el procesador", self.codec, exc_info=True)
        self.use_hardware, self.context = False, None
        return self.encode(pixels, quality, rate, scale, fps)


class Decoder:
    MAX_SIDE = 8192

    def __init__(self):
        self.context = None

    def decode(self, data):
        """Devuelve (secuencia, imagen o None)."""
        seq, new = HEADER.unpack_from(data)
        if new or self.context is None:
            self.context = av.CodecContext.create("h264", "r")
            self.context.thread_type, self.context.thread_count = "SLICE", 2
        frame = None
        for frame in self.context.decode(av.Packet(bytes(data[HEADER.size:]))):
            if max(frame.width, frame.height) > self.MAX_SIDE:
                raise ValueError("imagen demasiado grande")
        return seq, frame
