"""Pasa los avisos del motor (otros hilos) a señales de Qt (hilo de la interfaz)."""
from PySide6.QtCore import QObject, Signal


class HostBridge(QObject):
    sig_password = Signal(object)
    sig_internet = Signal(str, str)
    sig_lan = Signal(bool)
    sig_ask = Signal(str, str, object)
    sig_session = Signal(object)
    sig_clipboard = Signal(str, object)
    sig_pointer = Signal(object)
    sig_service = Signal(str)
    sig_blocked = Signal()

    def password(self, value): self.sig_password.emit(value)
    def internet(self, state, ip): self.sig_internet.emit(state, ip)
    def lan(self, ok): self.sig_lan.emit(ok)
    def ask(self, name, origin, answer): self.sig_ask.emit(name, origin, answer)
    def session(self, name): self.sig_session.emit(name)
    def pointer(self, *place): self.sig_pointer.emit(place)
    def clipboard(self, kind, data): self.sig_clipboard.emit(kind, data)
    def blocked(self): self.sig_blocked.emit()
    def service(self, version): self.sig_service.emit(version)


class ClientBridge(QObject):
    sig_waiting = Signal()
    sig_ready = Signal(object)
    sig_frame = Signal()
    sig_reconnecting = Signal(bool)
    sig_latency = Signal(int, str)
    sig_listing = Signal(object)
    sig_transfer = Signal(int, str, object, object, str)
    sig_closed = Signal(str)
    sig_clipboard = Signal(str, object)
    sig_pointer = Signal(object)
    sig_screens = Signal(object)
    sig_blocked = Signal(bool)
    sig_asking = Signal(bool)
    sig_raising = Signal(bool)
    sig_measured = Signal(object)
    sig_others = Signal(int)

    def waiting(self): self.sig_waiting.emit()
    def ready(self, info): self.sig_ready.emit(info)
    def latency(self, ms, route): self.sig_latency.emit(ms, route)
    def listing(self, data): self.sig_listing.emit(data)
    def closed(self, code): self.sig_closed.emit(code)
    def pointer(self, data): self.sig_pointer.emit(data)
    def raising(self, on): self.sig_raising.emit(on)
    def asking(self, on): self.sig_asking.emit(on)
    def blocked(self, on): self.sig_blocked.emit(on)
    def others(self, rate): self.sig_others.emit(rate)
    def measured(self, report): self.sig_measured.emit(report)
    def screens(self, monitors): self.sig_screens.emit(monitors)
    def clipboard(self, kind, data): self.sig_clipboard.emit(kind, data)

    def transfer(self, tid, state, done, total, detail):
        self.sig_transfer.emit(tid, state, done, total, detail)

    def reconnecting(self, on): self.sig_reconnecting.emit(on)

    # Solo se guarda la última imagen: si la interfaz va retrasada, salta a la más reciente
    # en vez de acumular retardo.
    latest = None

    def frame(self, image):
        waiting, self.latest = self.latest is not None, image
        if not waiting:
            self.sig_frame.emit()

    def take_frame(self):
        image, self.latest = self.latest, None
        return image
