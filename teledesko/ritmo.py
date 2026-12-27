"""Adapta el vídeo a la red: cuánto se envía, con qué calidad y cuántas imágenes por segundo.

La señal principal es el retraso de las confirmaciones. Si crece por encima del mínimo de la
red, los datos se están acumulando por el camino: se baja el caudal antes de que el usuario
note retardo. Cuando la cola desaparece, se vuelve a subir poco a poco.

Se mira el menor retraso reciente y no la media: un paquete perdido o un pico de la wifi
retrasan unas imágenes sueltas, mientras que una línea saturada las retrasa todas.
"""
from collections import deque

MIN_RATE, MAX_RATE = 50_000, 60_000_000  # bits por segundo
FULL_RATE = 2_000_000                     # desde aquí, 60 imágenes
POOR_RATE, HUGE = 1_000_000, 5_000_000    # con menos caudal, las pantallas 4K van a la mitad
FIRST_BURST = 300_000                     # bits en camino antes de la primera respuesta
FAR = 0.25                                # segundos de retardo que piden prudencia al empezar
START_RATE = 2_500_000                    # se dobla enseguida si la red responde bien


class Pacer:
    def __init__(self, fps=60, start_rate=START_RATE):
        self.max_fps, self.rate = fps, start_rate
        self.inflight = {}           # seq -> (instante, bytes)
        self.minimums = deque()      # (segundo, menor retardo de ese segundo)
        self.recent = deque()        # (instante, retardo) de las últimas confirmaciones
        self.queue = 0.0             # retardo añadido por la cola
        self.sent_bits = deque()     # (instante, bits) del último segundo
        self.acked_bits = deque()
        self.peaks = deque()         # (segundo, bits que llegaron en un segundo)
        self.jitter = 0.0            # cuánto cambia el retardo de una imagen a la siguiente
        self.bursts = deque()        # (instante, caudal de las últimas llegadas)
        self.wants = False           # hay algo que aún no se ve nítido por falta de caudal
        self._delay = None
        self._queue_since = None
        self._starting, self._trust = True, FIRST_BURST
        self._last_change = 0.0
        self._good_since = None
        self._small = False

    # --- lo que consulta el emisor ---
    @property
    def base(self):
        return min((v for _, v in self.minimums), default=0.03)

    @property
    def fps(self):
        if self.rate >= FULL_RATE:
            return self.max_fps
        # Con poco caudal, menos imágenes: cada una lleva más datos y el texto se lee antes.
        return min(self.max_fps, 30 if self.rate >= 1_000_000 else 20 if self.rate >= 500_000 else 10 if self.rate >= 150_000 else 5)

    def scale(self, pixels):
        """Reducir la imagen impide leer el texto por mucho que se afine después, y cambiar de
        tamaño obliga a enviarla entera. Solo se hace con pantallas enormes y muy poco caudal."""
        self._small = self.rate < (1.6 * POOR_RATE if self._small else POOR_RATE)
        return 0.5 if self._small and pixels > HUGE else 1.0

    def probed(self, delay, speed, now):
        """Sondeo previo al vídeo: retardo de la red sin carga y una idea de su caudal."""
        self.minimums.append((int(now), delay))
        # Con retardo, un solo paquete perdido estropea la medida: mejor quedarse corto.
        self.rate = min(12_000_000 if delay < 0.02 else START_RATE, max(MIN_RATE, speed * 0.6))
        self._trust = FIRST_BURST
        if delay > FAR:  # un repetidor o una red saturada: la primera imagen ya podría atascarla
            self.rate, self._trust = min(self.rate, 400_000), FIRST_BURST / 4

    def can_send(self, now):
        if not self.inflight:
            return True
        oldest = next(iter(self.inflight.values()))[0]
        waiting = sum(size for _, size in self.inflight.values()) * 8
        # Si el retardo cambia mucho de una imagen a otra, hay que contar con ello: si no, se
        # pasaría casi todo el tiempo esperando confirmaciones.
        base = min(self.base, 1) + min(0.5, self.jitter)
        # Lo que cabe en la red más un margen de 50 ms; siempre al menos dos imágenes.
        # Al empezar se confía poco en la red y se va doblando con lo que confirma.
        room = min(self.rate * (base + 0.05), self._trust)
        limit = 2 + int((base + 0.05) * self.fps)
        return len(self.inflight) < limit and (waiting < room or len(self.inflight) < 2) \
            and now - oldest < 2 * base + 0.4

    def sent(self, seq, size, now):
        self.inflight[seq] = (now, size)
        self.sent_bits.append((now, size * 8))
        while self.sent_bits[0][0] < now - 1:
            self.sent_bits.popleft()

    def acked(self, seq, now):
        """Confirma hasta `seq` incluido."""
        item = None
        size = 0
        for key in [k for k in self.inflight if k <= seq]:
            item = self.inflight.pop(key)
            size += item[1]
        if item is None:
            return
        delay = now - item[0]
        second = int(now)
        if self.minimums and self.minimums[-1][0] == second:
            self.minimums[-1] = (second, min(delay, self.minimums[-1][1]))
        else:
            self.minimums.append((second, delay))
            while len(self.minimums) > 1 and self.minimums[0][0] < second - 30:
                self.minimums.popleft()
        # Una imagen grande tarda en salir aunque no haya cola: ese tiempo no cuenta como tal.
        self.recent.append((now, delay - size * 8 / self.rate))
        while len(self.recent) > 4 and self.recent[0][0] < now - max(0.25, 1.5 * self.base):
            self.recent.popleft()
        self.queue = min(d for _, d in self.recent) - self.base
        if self._delay is not None:
            self.jitter += (abs(delay - self._delay) - self.jitter) / 16
        self._delay = delay
        self.acked_bits.append((now, size * 8))
        self._measure_burst(now)
        self._trust += size * 16
        while self.acked_bits[0][0] < now - 1:
            self.acked_bits.popleft()
        arrives = sum(bits for _, bits in self.acked_bits)
        if not self.peaks or self.peaks[-1][0] != second:
            self.peaks.append((second, arrives))
            while self.peaks[0][0] < second - 10:
                self.peaks.popleft()
        self._adjust(now, arrives)

    def _measure_burst(self, now):
        """A qué velocidad han llegado las últimas imágenes. Tras una parada de la red llegan
        todas seguidas, y eso enseña lo que la línea da de sí; en una línea estrecha, no."""
        bits, first = 0, now
        for when, size in reversed(self.acked_bits):
            if now - when > 0.5:
                break
            bits, first, last = bits + size, when, size
        self.bursts.append((now, (bits - last) / max(0.25, now - first)))
        while self.bursts[0][0] < now - 8:
            self.bursts.popleft()

    @property
    def capacity(self):
        """Caudal que la red ha demostrado hace poco."""
        return max((speed for _, speed in self.bursts), default=0)

    def lost(self):
        """La conexión se ha cortado y otra la sustituye: se empieza con prudencia."""
        self.inflight.clear()
        self.minimums.clear()
        self.recent.clear()
        self.sent_bits.clear()
        self.acked_bits.clear()
        self.peaks.clear()
        self.bursts.clear()
        self.jitter, self._delay, self._queue_since = 0.0, None, None
        self.queue, self._starting, self._trust = 0.0, True, FIRST_BURST
        self.rate = max(MIN_RATE, min(self.rate, START_RATE))

    def _adjust(self, now, arrives):
        since = now - self._last_change
        used = sum(bits for _, bits in self.sent_bits)
        # Si se envía mucho menos de lo que esta red ha llegado a llevar, el retraso no lo
        # causa el vídeo: son pérdidas o cortes breves, y bajar el caudal no los arregla.
        ours = used > max(0.5 * max(bits for _, bits in self.peaks), 0.25 * self.rate) or self.queue > 1 + 2 * self.jitter
        full = self.queue > max(0.04, self.base * 0.25)
        self._queue_since = (self._queue_since or now) if full else None
        if full and ours:
            self._good_since, self._starting = None, False
            if now - self._queue_since > 1.5 + 2 * self.base:
                self.bursts.clear()  # no es una parada breve: la red da ahora menos que antes
            if since > max(0.25, 1.5 * self.base):
                # Con mucha cola, se baja por debajo de lo que llega para que se vacíe.
                drain, least = (0.9, 0.7) if self.queue < 0.25 else (0.6, 0.5)
                lower = min(self.rate * 0.85, max(arrives * drain, self.rate * least))
                self._set(max(lower, min(self.rate, self.capacity * 0.8)), now)
        elif self.queue < max(0.015, self.base * 0.1, min(0.3, self.jitter)):
            self._good_since = self._good_since or now
            # Con mucho retardo se tarda en notar que se ha pasado el límite: no hay que alejarse
            # demasiado de lo que esta red ha demostrado que lleva.
            top = MAX_RATE
            if self.base > 0.2:
                top = max(self.rate, 2 * max(bits for _, bits in self.peaks), 500_000 if self.wants else 0)
            if self._starting:
                if since > max(0.12, 1.5 * self.base) and len(self.recent) > 3 and used > self.rate * 0.3:
                    self._set(min(top, self.rate * 1.6), now)
            # Después solo se sube si el caudal se está gastando: si no, no se sabe si la red da
            # más, y al volver a moverse la pantalla se la desbordaría. Pero con muy poco caudal
            # x264 no siempre llega a gastarlo, y sin subir nunca se saldría de ahí.
            elif now - self._good_since > 0.6 and since > 0.6 and (
                    used > self.rate * 0.5 or self.wants and self.rate < 500_000):
                self._set(min(top, self.rate * (1.25 if self.rate < FULL_RATE else 1.15)), now)

    def _set(self, rate, now):
        self.rate, self._last_change = min(MAX_RATE, max(MIN_RATE, rate)), now
        if self.rate >= MAX_RATE:
            self._starting = False
