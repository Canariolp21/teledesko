"""Ventana con la pantalla del equipo remoto."""
import shutil
import sys
import time
from collections import deque
from html import escape
from pathlib import Path
from statistics import median_high
from tempfile import TemporaryDirectory

from PySide6.QtCore import QEvent, QPointF, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QScrollArea,
                               QVBoxLayout, QWidget)

from ..i18n import tr
from .ficheros import FilesWindow
from .portapapeles import ClipboardLink
from .teclado import Keyboard
from .tema import C, button, icon, label, pictures
from .visor import Viewer

K = Qt.Key
SPECIAL = {
    K.Key_Return: "enter", K.Key_Enter: "enter", K.Key_Escape: "esc", K.Key_Tab: "tab",
    K.Key_Backtab: "tab", K.Key_Backspace: "backspace", K.Key_Delete: "delete",
    K.Key_Insert: "insert", K.Key_Home: "home", K.Key_End: "end", K.Key_PageUp: "page_up",
    K.Key_PageDown: "page_down", K.Key_Left: "left", K.Key_Right: "right", K.Key_Up: "up",
    K.Key_Down: "down", K.Key_Menu: "menu", K.Key_Print: "print_screen", K.Key_Pause: "pause",
    K.Key_Control: "ctrl", K.Key_Shift: "shift", K.Key_Alt: "alt", K.Key_Meta: "cmd",
    **{getattr(K, f"Key_F{n}"): f"f{n}" for n in range(1, 13)},
}
MOUSE = {Qt.MouseButton.LeftButton: "left", Qt.MouseButton.RightButton: "right",
         Qt.MouseButton.MiddleButton: "middle"}
FAIR_MS, SLOW_MS = 100, 300  # desde qué retardo la conexión va justa y desde cuál va mal
MIN_WIDTH = 820  # de la ventana; la barra se adapta
BUSY_SECONDS = 15  # cuándo se avisa de que otros programas ocupan la red
S = Qt.CursorShape
SHAPES = {"text": S.IBeamCursor, "wait": S.WaitCursor, "busy": S.BusyCursor, "cross": S.CrossCursor,
          "hand": S.PointingHandCursor, "forbidden": S.ForbiddenCursor, "size_all": S.SizeAllCursor,
          "size_ns": S.SizeVerCursor, "size_we": S.SizeHorCursor, "size_nwse": S.SizeFDiagCursor,
          "size_nesw": S.SizeBDiagCursor}


class RemotePointer(QWidget):
    """El puntero del otro equipo, cuando lo mueve alguien que está allí."""
    OUTLINE = QPolygonF([QPointF(*p) for p in ((1, 1), (1, 17), (5, 13.5), (7.6, 19.4), (10.4, 18.2),
                                               (7.9, 12.4), (13, 12.4))])

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(15, 21)
        self.hide()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("black"), 1.2))
        painter.setBrush(QColor("white"))
        painter.drawPolygon(self.OUTLINE)


class Canvas(Viewer):
    """Muestra la pantalla remota y recoge ratón y teclado."""
    output = Signal(object)
    full_key = Signal()

    def __init__(self, use_gpu):
        super().__init__(use_gpu)
        self.enabled = True
        self._pending = None
        self._wheel = QPointF()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)
        # Un ratón de juego avisa mil veces por segundo; basta con 125.
        self._timer = QTimer(self, interval=8, singleShot=True, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._flush_move)
        self.pointer, self._spot = RemotePointer(self), None

    # --- puntero del otro equipo ---
    def remote_pointer(self, msg):
        self.setCursor(SHAPES.get(msg.get("shape"), S.ArrowCursor) if self.enabled else S.ArrowCursor)
        if "x" in msg:
            self._spot = float(msg["x"]), float(msg["y"])
            self._place_pointer()

    def _place_pointer(self):
        inside = self._spot and self.image_size and all(0 <= v < 1 for v in self._spot)
        if inside:
            area = self.area()
            self.pointer.move(round(area.x() + self._spot[0] * area.width()) - 1,
                              round(area.y() + self._spot[1] * area.height()) - 1)
            self.pointer.raise_()
        self.pointer.setVisible(bool(inside))

    def _own_pointer(self):
        """Al controlar, el puntero remoto sigue al de este equipo: con uno basta."""
        if self.enabled and self._spot:
            self._spot = None
            self.pointer.hide()

    def apply_size(self):
        super().apply_size()
        self._place_pointer()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_pointer()

    # --- ratón ---
    def _emit(self, **msg):
        if self.enabled:
            self.output.emit(msg)

    def _point(self, position):
        area = self.area()
        return dict(x=round(min(1, max(0, (position.x() - area.x()) / area.width())), 5),
                    y=round(min(1, max(0, (position.y() - area.y()) / area.height())), 5))

    def set_move_interval(self, ms):
        self._timer.setInterval(ms)

    def _flush_move(self):
        if self._pending:
            self._emit(t="move", **self._pending)
            self._pending = None
            self._timer.start()

    def mouseMoveEvent(self, event):
        if self.image_size:
            self._own_pointer()
            self._pending = self._point(event.position())
            if not self._timer.isActive():
                self._flush_move()  # el primer movimiento sale sin esperar

    def _button(self, event, down):
        name = MOUSE.get(event.button())
        if name and self.image_size:
            self._own_pointer()
            self._pending = None
            self._emit(t="button", b=name, down=down, **self._point(event.position()))

    def mousePressEvent(self, event):
        self._button(event, True)

    def mouseReleaseEvent(self, event):
        self._button(event, False)

    def mouseDoubleClickEvent(self, event):
        self._button(event, True)

    def wheelEvent(self, event):
        self._flush_move()
        self._wheel += QPointF(event.angleDelta()) / 120
        dx, dy = int(self._wheel.x()), int(self._wheel.y())
        if dx or dy:
            self._wheel -= QPointF(dx, dy)
            self._emit(t="wheel", dx=dx, dy=dy)
        event.accept()

    # --- teclado ---
    def focusNextPrevChild(self, _):
        return False  # el tabulador también es para el equipo remoto

    def event(self, event):
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        special = SPECIAL.get(event.key())
        mods, text = event.modifiers(), event.text()
        if special == "enter" and mods & Qt.KeyboardModifier.ControlModifier \
                and mods & Qt.KeyboardModifier.AltModifier:
            self._emit(t="release")  # Ctrl y Alt ya habían llegado al otro equipo
            self.full_key.emit()
            return
        if special:
            self._emit(t="key", k=special, down=True)
            return
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        meta = bool(mods & Qt.KeyboardModifier.MetaModifier)
        # Windows comunica AltGr como Ctrl+Alt; si produce un carácter, es texto.
        if text and text.isprintable() and not meta and ctrl == alt:
            self._emit(t="text", s=text)
            return
        code = event.key()
        if sys.platform == "win32" and 0x30 <= event.nativeVirtualKey() <= 0x5A:
            code = event.nativeVirtualKey()  # la tecla física: Ctrl+Mayús+1 y no Ctrl+Mayús+!
        if 0x20 <= code <= 0xFF:
            char = chr(code).lower()
            self._emit(t="key", k=char, down=True)
            self._emit(t="key", k=char, down=False)

    def keyReleaseEvent(self, event):
        special = SPECIAL.get(event.key())
        if special and not event.isAutoRepeat():
            self._emit(t="key", k=special, down=False)

    def inputMethodEvent(self, event):
        if event.commitString():  # acentos compuestos y otros métodos de entrada
            self._emit(t="text", s=event.commitString())
        event.accept()

    def focusOutEvent(self, event):
        self._emit(t="release")
        super().focusOutEvent(event)


class Health:
    """Cómo va la conexión, según el retardo: «good», «fair» o «bad». Los fps no cuentan: con la pantalla quieta bajan solos.
    Un pico suelto no la cambia, y para mejorar hay que bajar claramente del límite: así no parpadea."""
    LEVELS, SILENCE = ("good", "fair", "bad"), 5  # las respuestas llegan cada 2 s

    def __init__(self):
        self.reset()

    def reset(self):
        self._recent, self._last, self._level = deque(maxlen=3), None, None

    def add(self, ms, now):
        self._recent.append(ms)
        self._last = now
        delay = median_high(self._recent)
        level = (delay >= FAIR_MS) + (delay >= SLOW_MS)
        if self._level is not None and level < self._level:
            level = (delay >= FAIR_MS * 0.85) + (delay >= SLOW_MS * 0.85)
            level = min(level, self._level)
        self._level = level

    def level(self, now):
        if self._level is None:
            return None
        return "bad" if now - self._last > self.SILENCE else self.LEVELS[self._level]


class SessionWindow(QWidget):
    finished = Signal(object, str)
    _was_maximized = False
    # Para medir la línea hace falta el puerto fijo, que suele estar esperando conexiones.
    free_port = use_port = staticmethod(lambda: None)

    def __init__(self, client, bridge, info, config):
        super().__init__()
        self.client, self.info, self.config = client, info, config
        self.files = self.keyboard = None
        self.shots, self.frames, self.monitor = {}, deque(maxlen=90), 0
        self.shot_folder = pictures()  # donde se propone guardar las capturas
        self.latency, self.health = None, Health()
        self.setObjectName("root")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle(f"{info['peer']['name']} · Teledesko")
        self.resize(1180, 760)
        self.canvas = Canvas(config["gpu"])
        self.cover = label(tr("reconnecting"), "cover")
        self.cover.setParent(self.canvas)
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover.hide()
        self.canvas.enabled = info["control"]
        self.canvas.output.connect(lambda msg: client.send(**msg))
        self.canvas.full_key.connect(lambda: self.set_full(not self.isFullScreen()))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.canvas)
        self.scroll.setFocusProxy(self.canvas)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addLayout(self._toolbar())
        self._build_notice()
        root.addWidget(self.notice)
        self._build_busy()
        root.addWidget(self.busy)
        self._build_blocked()
        root.addWidget(self.blocked)
        root.addWidget(self.asking)
        root.addWidget(self.scroll, 1)
        self.root = root

        bridge.sig_frame.connect(self._frame)
        bridge.sig_latency.connect(self._set_latency)
        bridge.sig_transfer.connect(self._transfer)
        bridge.sig_closed.connect(self._closed)
        bridge.sig_reconnecting.connect(self._reconnecting)
        self.clip = ClipboardLink(client.send_clipboard, self._clip_allowed, self)
        bridge.sig_clipboard.connect(self.clip.apply)
        bridge.sig_pointer.connect(self.canvas.remote_pointer)
        bridge.sig_screens.connect(self._screens_changed)
        bridge.sig_measured.connect(self._measured)
        bridge.sig_others.connect(self._others)
        bridge.sig_blocked.connect(self.blocked.setVisible)
        bridge.sig_asking.connect(self._ask)
        bridge.sig_raising.connect(self._raise)
        self.bridge = bridge
        self._stats = QTimer(self, interval=1000)
        self._stats.timeout.connect(self._show_stats)
        self._stats.start()
        self._show_stats()
        client.send(t="view", quality=config["quality"], monitor=0)
        if info.get("problem"):
            self.tell(tr(info["problem"]))
        self.canvas.setFocus()

    def show_over(self, main):
        """Se abre centrada sobre la ventana principal y delante de ella."""
        space = main.screen().availableGeometry().adjusted(8, 40, -8, -8)  # deja sitio al marco
        self.resize(self.size().boundedTo(space.size()))
        place = self.rect()
        place.moveCenter(main.frameGeometry().center())
        place.moveLeft(max(space.left(), min(place.left(), space.right() - place.width())))
        place.moveTop(max(space.top(), min(place.top(), space.bottom() - place.height())))
        self.setGeometry(place)
        self.show()
        self._to_front()
        # Otra vez con la ventana ya dibujada: el sistema puede devolver el foco a la principal.
        QTimer.singleShot(150, self, self._to_front)

    def _to_front(self):
        self.raise_()
        self.activateWindow()
        self.canvas.setFocus()

    def _toolbar(self):
        self.bar = bar = QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 6)
        bar.setSpacing(4)
        self.shot_button = button(tr("screenshot"), "subtle", "camera", self.take_screenshot)
        self.shot_button.setEnabled(bool(self.info["monitors"]))
        files = button(tr("files"), "subtle", "files", self.open_files)
        files.setEnabled(self.info["files"])
        self.keys = keys = button(tr("keys"), "subtle", "keys", self._toggle_keyboard)
        keys.setCheckable(True)
        keys.setEnabled(self.info["control"])
        self.named = [(widget, widget.text()) for widget in (self.shot_button, files, keys)]
        for widget, text in self.named:
            widget.setAccessibleName(text)
            bar.addWidget(widget)
        bar.addSpacing(8)
        self.screens = QComboBox(self)
        self._fill_screens()
        self.screens.currentIndexChanged.connect(self._set_monitor)
        bar.addWidget(self.screens)
        quality = QComboBox()
        for name in ("fast", "balanced", "sharp"):
            quality.addItem(tr("q_" + name), name)
        quality.setCurrentIndex(max(0, quality.findData(self.config["quality"])))
        quality.currentIndexChanged.connect(lambda _: self._quality(quality.currentData()))
        bar.addWidget(quality)
        self.zoom = button("", "subtle", "zoom", self._toggle_zoom, tr("real_size"))
        self.zoom.setCheckable(True)
        self.full = button("", "subtle", "full", lambda: self.set_full(not self.isFullScreen()))
        self.full.setToolTip(tr("fullscreen_tip"))
        self.full.setAccessibleName(tr("fullscreen"))
        self.pulse = button("", "subtle", "pulse", self.measure, tr("measure"))
        bar.addWidget(self.pulse)
        bar.addWidget(self.zoom)
        bar.addWidget(self.full)
        bar.addStretch(1)
        self.status, self._states, self._widths = label("", "muted"), ["", ""], [0, 0]
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bar.addWidget(self.status)
        bar.addSpacing(8)
        bar.addWidget(button(tr("disconnect"), "danger", "close", self.close))
        return bar

    def _fit(self):
        """Si la barra no cabe, se van quitando textos: los de las herramientas, el de
        pantalla completa y, al final, los detalles del estado. Lo que se quita sale al pasar el ratón."""
        full = tr("full_exit") if self.isFullScreen() else ""
        # Sin esto, Qt no deja estrechar la ventana por debajo de la barra entera.
        self.setMinimumWidth(MIN_WIDTH)
        for names, exit_text, brief in ((True, full, 0), (False, full, 0), (False, "", 0), (False, "", 1)):
            for widget, text in self.named:
                widget.setText(text if names else "")
                widget.setToolTip("" if names else text)
            self.full.setText(exit_text)
            self.status.setText(self._states[brief])
            self.status.setMinimumWidth(self._widths[brief])
            self.bar.invalidate()
            if self.bar.sizeHint().width() <= self.width():
                break

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _build_notice(self):
        self.notice = QFrame()
        self.notice.setObjectName("info")
        row = QHBoxLayout(self.notice)
        row.setContentsMargins(12, 6, 6, 6)
        self.notice_text = label("")
        self.notice_open = button(tr("open"), "subtle", on_click=self._open_shot)
        row.addWidget(self.notice_text, 1)
        row.addWidget(self.notice_open)
        row.addWidget(button("", "subtle", "close", self.notice.hide, tr("cancel")))
        self.notice.hide()

    # --- aviso de que otros programas ocupan la subida del equipo remoto ---
    def _build_busy(self):
        self.busy = QFrame()
        self.busy.setObjectName("info")
        row = QHBoxLayout(self.busy)
        row.setContentsMargins(12, 6, 6, 6)
        self.busy_text = label("", wrap=True)
        row.addWidget(self.busy_text, 1)
        row.addWidget(button("", "subtle", "close", self._dismiss_busy, tr("cancel")))
        self.busy.hide()
        self._busy_off, self._busy_since = False, None

    def _dismiss_busy(self):
        self._busy_off = True  # no se repite en esta sesión
        self.busy.hide()

    def _others(self, rate):
        """Avisa si va lenta y hay otros subiendo. Ha de durar un rato, para no aparecer y desaparecer."""
        now, on = time.monotonic(), bool(rate) and (self.latency or 0) >= SLOW_MS
        if on:
            self.busy_text.setText(tr("busy_upload", rate=rate)
                                   + (tr("busy_windows") if self.info.get("os") == "Windows" else ""))
        if self._busy_off or on == self.busy.isVisibleTo(self):
            self._busy_since = None
        elif self._busy_since is None:
            self._busy_since = now
        elif now - self._busy_since >= BUSY_SECONDS:
            self.busy.setVisible(on)
            self._busy_since = None

    # --- aviso de que Windows no deja controlar el programa que está delante ---
    def _build_blocked(self):
        self.blocked = QFrame()
        self.blocked.setObjectName("info")
        row = QHBoxLayout(self.blocked)
        row.setContentsMargins(12, 6, 6, 6)
        row.addWidget(label(tr("blocked"), wrap=True), 1)
        row.addWidget(button(tr("key_desktop"), "subtle", on_click=self._show_desktop))
        row.addWidget(button("", "subtle", "close", self.blocked.hide, tr("cancel")))
        self.blocked.hide()
        # Mientras Windows pregunta allí si da permisos: la imagen puede quedarse parada.
        self.asking = QFrame()
        self.asking.setObjectName("info")
        row = QHBoxLayout(self.asking)
        row.setContentsMargins(12, 9, 12, 9)
        self.asking_text = label("", wrap=True)
        row.addWidget(self.asking_text, 1)
        self.asking.hide()
        self._raising = False

    def _ask(self, on):
        if not self._raising:
            self.asking_text.setText(tr("asking"))
            self.asking.setVisible(on)

    def _raise(self, on):
        """Allí se han dado los permisos: Teledesko se abre otra vez con ellos y la sesión se corta un momento."""
        self._raising = on
        self.asking_text.setText(tr("raising"))
        self.asking.setVisible(on)

    def _show_desktop(self):
        self.client.send(t="combo", keys=["cmd", "d"])
        self.canvas.setFocus()

    def tell(self, text, path=None, seconds=0):
        self._shot_path = path
        self.notice_text.setText(text)
        self.notice_open.setVisible(bool(path))
        self.notice.show()
        if seconds:
            QTimer.singleShot(seconds * 1000, self, lambda: self.notice_text.text() == text and self.notice.hide())

    def _open_shot(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._shot_path))

    # --- avisos del motor ---
    def _frame(self):
        image = self.bridge.take_frame()
        if image is None:
            return
        screen = self.info["monitors"][self.monitor]
        # La imagen puede llegar reducida; el tamaño de verdad es el de la pantalla remota.
        self.canvas.show_frame(image, QSize(screen["width"], screen["height"]))
        self.frames.append(time.monotonic())

    def _reconnecting(self, on):
        self.canvas.enabled = self.info["control"] and not on
        self.cover.setText(tr("raising" if self._raising else "reconnecting"))
        self.cover.setGeometry(self.canvas.rect())
        self.cover.setVisible(on)
        self.cover.raise_()
        self.latency = None
        self.health.reset()
        if on:
            self.blocked.hide()  # si sigue igual, el otro equipo lo repite al volver
            self.asking.hide()
        if not on:
            self._raising = False
            # El otro equipo recuerda la sesión, pero no si se cambió algo durante el corte.
            self.client.send(t="view", quality=self.config["quality"], monitor=self.monitor)
        self._show_stats()

    def _set_latency(self, ms, route):
        self.latency, self.info["route"] = ms, route
        self.health.add(ms, time.monotonic())
        # Con mucho retardo, cada movimiento del ratón llena un poco más el camino: se envían menos.
        self.canvas.set_move_interval(min(100, max(8, ms // 15)))

    def _show_stats(self):
        now = time.monotonic()
        parts = [tr("route_" + self.info["route"])]
        if not self.info["control"]:
            parts.append(tr("view_only"))
        if self.latency is not None:
            parts.append(f"{self.latency} ms")
        parts.append(f"{sum(now - t < 1 for t in self.frames)} fps")
        level, tips = self.health.level(now), ["  ·  ".join(parts)]
        if level:
            tips.append(tr("health_" + level, fair=FAIR_MS, bad=SLOW_MS))
        if self.info["route"] == "relay":
            tips.append(tr("route_relay_hint"))
        self.status.setToolTip("\n\n".join(tips))
        self.status.setAccessibleDescription(" ".join(tips))
        delay = f"{self.latency} ms" if self.latency is not None else parts[0]
        self._states = [self._colored(text, level) for text in (tips[0], delay)]
        for n, text in enumerate(self._states):
            self.status.setMinimumWidth(0)
            self.status.setText(text)
            # Solo crece: si la barra cambiara con cada cifra, los botones bailarían.
            self._widths[n] = max(self._widths[n], self.status.sizeHint().width())
        self._fit()

    @staticmethod
    def _colored(text, level):
        text = escape(text).replace("  ", "&nbsp;&nbsp;")
        if not level:
            return text
        color = C[{"good": "ok", "fair": "warn", "bad": "danger"}[level]]
        return (f'<span style="color:{C["light_" + level]}; font-size:16px">●</span>&nbsp;'
                f'<span style="color:{color}">{text}</span>')

    def _transfer(self, tid, state, done, total, detail):
        if tid in self.shots:
            if state == "progress":
                return
            waiting = self.shots.pop(tid)
            self.shot_button.setEnabled(True)
            if state == "done":
                QApplication.clipboard().setImage(QImage(detail))
                if waiting:
                    self._ask_shot(detail, waiting)
                else:
                    self.tell(tr("shot_saved", path=detail), detail, 8)
            else:
                self.tell(tr("shot_failed"))

    def _closed(self, code):
        self.finished.emit(self, code)

    # --- acciones ---
    def take_screenshot(self):
        """Sin una carpeta elegida, la captura espera en una temporal: así la imagen es la del momento
        en que se pulsó, y no la de cuando se termina de elegir dónde guardarla."""
        folder, waiting = self.config["shots_folder"], None
        if not folder or not Path(folder).is_dir():
            waiting = TemporaryDirectory(prefix="teledesko-", ignore_cleanup_errors=True)
            folder = waiting.name
        name = f"{self.info['peer']['name']} {time.strftime('%Y-%m-%d %H.%M.%S')}.png"
        self.shot_button.setEnabled(False)
        self.shots[self.client.screenshot(Path(folder), name)] = waiting

    def _ask_shot(self, path, temporary):
        dialog = QFileDialog(self, tr("shot_where"), self.shot_folder, "PNG (*.png)")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix("png")
        dialog.selectFile(Path(path).name)

        def done(result):
            if result:
                target = str(Path(dialog.selectedFiles()[0]))
                try:
                    shutil.move(path, target)
                    self.shot_folder = str(Path(target).parent)
                    self.tell(tr("shot_saved", path=target), target, 8)
                except OSError:
                    self.tell(tr("shot_unsaved", path=target), seconds=8)
            else:
                self.tell(tr("shot_copied"), seconds=8)
            temporary.cleanup()
            dialog.deleteLater()
            self.canvas.setFocus()

        dialog.finished.connect(done)
        dialog.open()  # sin bloquear: la sesión puede cortarse mientras se elige

    def open_files(self):
        if not self.files:
            self.files = FilesWindow(self.client, self.bridge, self.info["peer"]["name"])
        self.files.show()
        self.files.raise_()
        self.files.activateWindow()

    # --- medición de la línea ---
    def measure(self):
        from ..medidor import TOTAL_SECONDS
        from .agenda import Dialog
        dialog = Dialog(self, tr("measure"), tr("measure_ask", minutes=round(TOTAL_SECONDS / 60 + 0.5)), tr("measure_start"))
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(lambda: self._measure(TOTAL_SECONDS + 15))
        dialog.open()

    def _measure(self, seconds):
        self.pulse.setEnabled(False)
        self.canvas.enabled = False  # mover el ratón también ocuparía la línea
        self._measure_end = time.monotonic() + seconds
        self._countdown = QTimer(self, interval=1000)
        self._countdown.timeout.connect(self._show_countdown)
        self._countdown.start()
        self._show_countdown()
        self.client.measure(self.config["internet_port"], self.free_port, self.bridge.measured)

    def _show_countdown(self):
        self.tell(tr("measuring", left=max(1, round(self._measure_end - time.monotonic()))))

    def _measured(self, report):
        self._countdown.stop()
        self.use_port()
        self.pulse.setEnabled(True)
        self.canvas.enabled = self.info["control"]
        if not report:
            self.tell(tr("measure_failed"))
            return
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or str(Path.home())
        path = Path(folder) / f"Teledesko {time.strftime('%Y-%m-%d %H.%M.%S')}.txt"
        try:
            path.write_text(report, encoding="utf-8-sig")
        except OSError:
            self.tell(tr("measure_unsaved", path=path))
        else:
            self.tell(tr("measured", path=path), str(path))

    def _fill_screens(self):
        count = len(self.info["monitors"])
        self.monitor = max(0, min(self.monitor, count - 1))
        self.screens.blockSignals(True)
        self.screens.clear()
        self.screens.addItems([tr("monitor", n=n + 1) for n in range(count)])
        self.screens.setCurrentIndex(self.monitor)
        self.screens.setVisible(count > 1)
        self.screens.blockSignals(False)

    def _screens_changed(self, monitors):
        """El otro equipo ha cambiado de pantallas o de resolución, por ejemplo al iniciar sesión."""
        if monitors:
            self.info["monitors"] = monitors
            self._fill_screens()

    def _set_monitor(self, index):
        self.monitor = index
        self.client.send(t="view", monitor=index)
        self.canvas.setFocus()

    def _quality(self, name):
        self.config["quality"] = name
        self.client.send(t="view", quality=name)
        self.canvas.setFocus()

    def _toggle_zoom(self):
        self.canvas.real_size = self.zoom.isChecked()
        self.canvas.apply_size()
        self.canvas.setFocus()

    def set_full(self, on):
        if on:
            self._was_maximized = self.isMaximized()
            self.showFullScreen()
            self.tell(tr("full_hint"), seconds=6)
        else:
            self.showMaximized() if self._was_maximized else self.showNormal()
            self.notice.hide()
        self.canvas.setFocus()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            # El botón dice siempre cómo salir, también si la ventana ha cambiado por otro medio.
            on = self.isFullScreen()
            self.full.setIcon(icon("full", C["on_accent"] if on else None))
            self.full.setProperty("on", on)
            self.full.style().unpolish(self.full)
            self.full.style().polish(self.full)
            self._fit()

    def _toggle_keyboard(self):
        if self.keyboard is None:
            self.keyboard = Keyboard(self.config["language"])
            self.keyboard.hide()
            self.keyboard.output.connect(lambda msg: self.canvas.enabled and self.client.send(**msg))
            self.keyboard.unsupported.connect(lambda: self.tell(tr("no_cad"), seconds=8))
            self.root.addWidget(self.keyboard)
        self.keyboard.setVisible(self.keys.isChecked())
        self.canvas.setFocus()

    def _clip_allowed(self):
        return self.config["clipboard"] and self.info["control"] and self.info.get("clipboard", False)

    def closeEvent(self, event):
        if self.files:
            self.files.close()
        for dialog in self.findChildren(QFileDialog):  # una captura sin guardar
            dialog.reject()
        self.clip.stop()
        self.client.close()
        self.use_port()
        super().closeEvent(event)
