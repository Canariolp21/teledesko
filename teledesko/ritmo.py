"""Adapta el vídeo a la red: cuánto se envía, con qué calidad y cuántas imágenes por segundo.

La señal principal es el retraso de las confirmaciones. Si crece por encima del mínimo de la
red, los datos se están acumulando por el camino: se baja el caudal antes de que el usuario
note retardo. Cuando la cola desaparece, se vuelve a subir poco a poco.

Se mira el menor retraso reciente y no la media: un paquete perdido o un pico de la wifi
retrasan unas imágenes sueltas, mientras que una línea saturada las retrasa todas.
"""
from collections import deque

MIN_RATE, MAX_RATE = 200_000, 60_000_000  # bits por segundo
FULL_RATE = 2_000_000                     # desde aquí, 60 imágenes y toda la resolución
FIRST_BURST = 300_000                     # bits en camino antes de la primera respuesta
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
        self._starting, self._trust = True, FIRST_BURST
        self._last_change = 0.0
        self._good_since = None

    # --- lo que consulta el emisor ---
    @property
    def base(self):
        return min((v for _, v in self.minimums), default=0.03)

    @property
    def fps(self):
        if self.rate >= FULL_RATE:
            return self.max_fps
        return min(self.max_fps, 40 if self.rate >= 900_000 else 30 if self.rate >= 400_000 else 20)

    @property
    def scale(self):
        """Con muy poco caudal, menos resolución se ve mejor que bloques."""
        return 1.0 if self.rate >= 1_500_000 else 0.75 if self.rate >= 600_000 else 0.5

    def probed(self, delay, speed, now):
        """Sondeo previo al vídeo: retardo de la red sin carga y una idea de su caudal."""
        self.minimums.append((int(now), delay))
        # Con retardo, un solo paquete perdido estropea la medida: mejor quedarse corto.
        self.rate = min(12_000_000 if delay < 0.02 else START_RATE, max(MIN_RATE, speed * 0.6))
        self._trust = FIRST_BURST

    def can_send(self, now):
        if not self.inflight:
            return True
        oldest = next(iter(self.inflight.values()))[0]
        waiting = sum(size for _, size in self.inflight.values()) * 8
        base = min(self.base, 0.4)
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
            while len(self.minimums) > 1 and self.minimums[0][0] < second - 15:
                self.minimums.popleft()
        self.recent.append((now, delay))
        while len(self.recent) > 4 and self.recent[0][0] < now - max(0.25, 1.5 * self.base):
            self.recent.popleft()
        self.queue = min(d for _, d in self.recent) - self.base
        self.acked_bits.append((now, size * 8))
        self._trust += size * 16
        while self.acked_bits[0][0] < now - 1:
            self.acked_bits.popleft()
        arrives = sum(bits for _, bits in self.acked_bits)
        if not self.peaks or self.peaks[-1][0] != second:
            self.peaks.append((second, arrives))
            while self.peaks[0][0] < second - 10:
                self.peaks.popleft()
        self._adjust(now, arrives)

    def lost(self):
        """La conexión se ha cortado y otra la sustituye: se empieza con prudencia."""
        self.inflight.clear()
        self.minimums.clear()
        self.recent.clear()
        self.sent_bits.clear()
        self.acked_bits.clear()
        self.peaks.clear()
        self.queue, self._starting, self._trust = 0.0, True, FIRST_BURST
        self.rate = max(MIN_RATE, min(self.rate, START_RATE))

    def _adjust(self, now, arrives):
        since = now - self._last_change
        used = sum(bits for _, bits in self.sent_bits)
        # Si se envía mucho menos de lo que esta red ha llegado a llevar, el retraso no lo
        # causa el vídeo: son pérdidas o cortes breves, y bajar el caudal no los arregla.
        ours = used > 0.5 * max(bits for _, bits in self.peaks) or self.queue > 1
        if self.queue > max(0.04, self.base * 0.25) and ours:
            self._good_since, self._starting = None, False
            if since > max(0.25, 1.5 * self.base):
                # Con mucha cola, se baja por debajo de lo que llega para que se vacíe.
                drain, least = (0.9, 0.7) if self.queue < 0.25 else (0.6, 0.5)
                self._set(min(self.rate * 0.85, max(arrives * drain, self.rate * least)), now)
        elif self.queue < max(0.015, self.base * 0.1):
            self._good_since = self._good_since or now
            if self._starting:
                if since > max(0.12, 1.5 * self.base) and len(self.recent) > 3:
                    self._set(self.rate * 1.6, now)
            # Después solo tiene sentido subir si el límite se está notando: porque se gasta,
            # o porque obliga a enviar menos resolución o menos imágenes.
            elif now - self._good_since > 0.6 and since > 0.6:
                if self.rate < FULL_RATE:
                    self._set(self.rate * 1.25, now)
                elif used > self.rate * 0.6:
                    self._set(self.rate * 1.15, now)

    def _set(self, rate, now):
        self.rate, self._last_change = min(MAX_RATE, max(MIN_RATE, rate)), now
        if self.rate >= MAX_RATE:
            self._starting = False
