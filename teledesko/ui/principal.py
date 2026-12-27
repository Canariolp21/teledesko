"""Ventana principal: Inicio, Agenda, Equipos y Ajustes."""
import logging
import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QLineEdit, QMainWindow, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout,
                               QWidget)

from .. import APP_NAME, DIRECT_PORT, DISCOVERY_PORT, VERSION, inicio, servicio
from ..agenda import Agenda
from ..anfitrion import ASK_TIMEOUT, Host, fixed_credentials
from ..cliente import Client
from ..config import wayland
from ..i18n import LANGUAGES, set_language, tr
from ..red import discover, local_ip, normalize_id
from .agenda import AgendaPage, pretty, strong
from .bandeja import Tray
from .idioma import translate_qt
from .puente import ClientBridge, HostBridge
from .tema import C, Switch, app_icon, apply_theme, button, card, label, line, pictures, setting_row

log = logging.getLogger("principal")
LOCK_TIMES = (2, 5, 10, 30, 60)  # minutos


def valid_port(text):
    return not text or (text.isascii() and text.isdigit() and 1024 <= int(text) <= 65535
                        and int(text) != DISCOVERY_PORT)


def version_problem(other):
    """Explica qué equipo hay que actualizar. `other` es la versión del otro, si se sabe."""
    number = lambda text: tuple(map(int, text.split(".")))
    if not other or other == VERSION:
        return tr("err_version")
    older = number(other) < number(VERSION)
    return tr("err_version_other" if older else "err_version_this", mine=VERSION, other=other)


def pretty_id(value):
    return f"{value[:3]} {value[3:6]} {value[6:]}"


class AskDialog(QDialog):
    def __init__(self, parent, name, origin, can_control):
        super().__init__(parent)
        self.setWindowTitle(tr("ask_title"))
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        layout.addWidget(label(tr("ask_title"), "subtitle"))
        layout.addWidget(label(tr("ask_text" if can_control else "ask_text_view", peer=name), wrap=True))
        where = tr("origin_internet") if origin == "internet" else tr("origin_lan", ip=origin)
        layout.addWidget(label(where, "muted"))
        layout.addSpacing(8)
        row = QHBoxLayout()
        reject = button(tr("reject"), on_click=self.reject)
        # Rechazar es la opción por defecto: un Intro accidental no da acceso.
        reject.setDefault(True)
        accept = button(tr("accept"), "accent", on_click=self.accept)
        accept.setAutoDefault(False)
        row.addWidget(accept, 1)
        row.addWidget(reject, 1)
        layout.addLayout(row)
        reject.setFocus()
        QTimer.singleShot((ASK_TIMEOUT - 1) * 1000, self.reject)


class Banner(QFrame):
    """Aviso siempre visible mientras alguien está conectado."""

    def __init__(self, name, on_disconnect):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setObjectName("banner")
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 6, 6, 6)
        row = QHBoxLayout()
        column.addLayout(row)
        row.addWidget(label("●"))
        row.itemAt(0).widget().setStyleSheet(f"color: {C['danger']};")
        row.addWidget(label(tr("banner", peer=name)))
        row.addWidget(button(tr("disconnect"), "danger", "close", on_disconnect))
        self.offer = QWidget()
        row = QHBoxLayout(self.offer)
        row.setContentsMargins(0, 0, 0, 0)
        self.offer_text, self.allow = label("", wrap=True), button(tr("raise_allow"), "accent")
        self.offer_text.setFixedWidth(330)
        row.addWidget(self.offer_text, 1)
        row.addWidget(self.allow)
        column.addWidget(self.offer)
        self.offer.hide()
        self._place()

    def show_offer(self, text, ready):
        """Ofrece dar permiso de administrador. Se queda a la vista: al pulsarlo, el programa de delante ya es este."""
        self.offer_text.setText(text)
        self.allow.setEnabled(ready)
        self.offer.show()
        self._place()

    def _place(self):
        self.adjustSize()
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.center().x() - self.width() // 2, screen.top())


class MainWindow(QMainWindow):
    sig_found = Signal(object)
    sig_admin = Signal(object)

    def __init__(self, app, config, session=None):
        """`session` es la que deja abierta otra copia de Teledesko (relevo.py)."""
        super().__init__()
        self.app, self.config = app, config
        self.page, self.lan_ok, self.net_state, self.net_ip = 0, None, "off", ""
        self.password = None
        self.found, self.searching = [], False
        self.client = self.banner = self.clip = self.mark = None
        self.sessions, self.notice, self.notice_error = [], "", False
        recent = config["recent"]
        self.address_text = pretty(recent[0]["address"]) if recent else ""
        self.agenda, self.agenda_pending = Agenda(), None
        apply_theme(app, self.config["theme"])
        app.styleHints().colorSchemeChanged.connect(lambda _: self._scheme_changed())
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(780, 560)
        self.resize(940, 640)
        self.quitting = self.done = False
        self.tray = Tray(self, self.quit)
        app.commitDataRequest.connect(self._system_closing)

        bridge = self.host_bridge = HostBridge()
        bridge.sig_internet.connect(self._on_internet)
        bridge.sig_lan.connect(self._on_lan)
        bridge.sig_ask.connect(self._on_ask)
        bridge.sig_session.connect(self._on_session)
        bridge.sig_clipboard.connect(self._on_clipboard)
        if sys.platform == "win32":  # en los demás sistemas el puntero siempre se ve
            bridge.sig_pointer.connect(self._on_pointer)
        bridge.sig_service.connect(self._on_service)
        bridge.sig_blocked.connect(self._on_blocked)
        self.sig_found.connect(self._on_found)
        self.sig_admin.connect(lambda done: done())
        self.service_note, self.busy, self.reopen = "", False, ""
        self._make_host()
        self.rebuild()
        if self.address_text:
            self.secret.setFocus()
        bridge.sig_password.connect(self._on_password)
        if session and not self.service:
            self.host.adopt(session)
        self.host.start()

    # --- construcción (se repite al cambiar de idioma o tema) ---
    def rebuild(self):
        scrolled = self.stack.currentWidget().verticalScrollBar().value() if self.centralWidget() else 0
        root = QWidget()
        root.setObjectName("root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(0)
        nav = QVBoxLayout()
        nav.setContentsMargins(8, 4, 8, 12)
        nav.setSpacing(4)
        self.stack = QStackedWidget()
        self.stack.setObjectName("layer")
        group = QButtonGroup(root)
        pages = (("nav_home", "home", self._home), ("nav_agenda", "agenda", self._agenda),
                 ("nav_devices", "devices", self._devices), ("nav_settings", "settings", self._settings))
        for index, (key, icon_name, build) in enumerate(pages):
            entry = button(tr(key), "nav", icon_name, lambda i=index: self._go(i))
            entry.setCheckable(True)
            entry.setChecked(index == self.page)
            entry.setMinimumWidth(180)
            group.addButton(entry)
            nav.addWidget(entry)
            self.stack.addWidget(self._page(tr(key), build))
        self.nav_group = group
        nav.addStretch()
        nav.addWidget(label(f"{APP_NAME} {VERSION}", "muted"))
        layout.addLayout(nav)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.stack.setCurrentIndex(self.page)
        self._refresh_home()
        if scrolled:  # al guardar un ajuste, la página se queda donde estaba
            bar = self.stack.currentWidget().verticalScrollBar()
            QTimer.singleShot(0, bar, lambda: bar.setValue(scrolled))

    def _page(self, title, build):
        content = QWidget()
        content.setObjectName("plain")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 22, 32, 24)
        layout.setSpacing(12)
        layout.addWidget(label(title, "title"))
        build(layout)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        return scroll

    def _go(self, index):
        self.page = index
        self.nav_group.buttons()[index].setChecked(True)
        self.stack.setCurrentIndex(index)
        if index == 1:
            self.agenda_page.setFocus()
        elif index == 2:
            self.search()

    def _scheme_changed(self):
        apply_theme(self.app, self.config["theme"])
        QTimer.singleShot(0, self.rebuild)

    # --- Inicio ---
    def _home(self, page):
        frame, box = card()
        box.addWidget(label(tr("connect_title"), "subtitle"))
        box.addWidget(label(tr("connect_hint"), "muted"))
        row = QHBoxLayout()
        self.address = QLineEdit(self.address_text)
        self.address.setPlaceholderText(tr("address"))
        self.address.setAccessibleName(tr("address"))
        self.address.setClearButtonEnabled(True)
        self.address.textChanged.connect(lambda text: setattr(self, "address_text", text))
        self.secret = QLineEdit()
        self.secret.setPlaceholderText(tr("password"))
        self.secret.setAccessibleName(tr("password"))
        self.secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.go = button(tr("connect"), "accent", on_click=self.connect_or_cancel)
        self.address.returnPressed.connect(self.secret.setFocus)
        self.secret.returnPressed.connect(self.connect_or_cancel)
        row.addWidget(self.address, 3)
        row.addWidget(self.secret, 2)
        row.addWidget(self.go)
        box.addSpacing(4)
        box.addLayout(row)
        self.last = button("", "subtle", "renew", self._use_last)
        box.addWidget(self.last, 0, Qt.AlignmentFlag.AlignLeft)
        self.info = QFrame()
        self.info.setObjectName("info")
        info_row = QHBoxLayout(self.info)
        info_row.setContentsMargins(12, 8, 12, 8)
        self.info_text = label("", wrap=True)
        info_row.addWidget(self.info_text)
        box.addWidget(self.info)
        page.addWidget(frame)

        frame, box = card()
        box.addWidget(label(tr("this_pc"), "subtitle"))
        box.addWidget(label(tr("this_pc_hint"), "muted"))
        box.addSpacing(6)
        row = QHBoxLayout()
        left, right = QVBoxLayout(), QVBoxLayout()
        left.addWidget(label(tr("your_id"), "muted"))
        id_row = QHBoxLayout()
        self.id_label = label("", "id")
        self.id_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        id_row.addWidget(self.id_label)
        id_row.addWidget(button("", "subtle", "copy", lambda: self._copy(self._id()), tr("copy")))
        id_row.addStretch()
        left.addLayout(id_row)
        self.secret_title = label("", "muted")
        right.addWidget(self.secret_title)
        secret_row = QHBoxLayout()
        self.secret_label = label("", "secret")
        self.secret_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.secret_copy = button("", "subtle", "copy", lambda: self._copy(self.password), tr("copy"))
        self.secret_renew = button("", "subtle", "renew", self._renew, tr("renew"))
        for widget in (self.secret_label, self.secret_copy, self.secret_renew):
            secret_row.addWidget(widget)
        secret_row.addStretch()
        right.addLayout(secret_row)
        row.addLayout(left, 1)
        row.addLayout(right, 1)
        box.addLayout(row)
        box.addSpacing(6)
        box.addWidget(line())
        self.lan_label, self.net_label = label(""), label("")
        self.net_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for state in (self.lan_label, self.net_label):  # un texto largo no debe ensanchar la ventana
            state.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            state.setAlignment(Qt.AlignmentFlag.AlignTop)
        states = QHBoxLayout()
        states.addWidget(self.lan_label, 1)
        states.addWidget(self.net_label, 1)
        box.addLayout(states)
        if wayland() and not self.config["wayland_token"]:
            warning = label(tr("wayland"), wrap=True)
            warning.setStyleSheet(f"color: {C['warn']};")
            box.addWidget(warning)
            allow = button(tr("wayland_allow"), on_click=self._allow_wayland)
            allow.setEnabled(not self.busy)
            box.addWidget(allow, 0, Qt.AlignmentFlag.AlignLeft)
        page.addWidget(frame)

    def _refresh_home(self):
        self.id_label.setText(pretty_id(self._id()))
        self.secret_title.setText(tr("one_time" if self.password else "fixed_active"))
        self.secret_label.setText(self.password or "••••••••")
        self.secret_copy.setVisible(bool(self.password))
        self.secret_renew.setVisible(bool(self.password))
        if self.lan_ok is not None:
            port = self.host.port
            # Quien se conecte por IP necesita el puerto si no es el habitual.
            ip = local_ip() + (f":{port}" if port != DIRECT_PORT else "")
            self.lan_label.setText(tr("lan_on", ip=ip) if self.lan_ok else tr("lan_off", port=port))
            self.lan_label.setToolTip("" if self.lan_ok else tr("lan_off_hint"))
            self.lan_label.setStyleSheet(f"color: {C['ok' if self.lan_ok else 'danger']};")
        color = {"on": "ok", "error": "danger", "service": "danger"}.get(self.net_state, "muted")
        text, tip = tr("net_" + self.net_state), ""
        if self.net_ip:
            # Una IPv6 no cabe en la misma línea.
            text += ("\n" if ":" in self.net_ip else "  ·  ") + f"IP {self.net_ip}"
            tip = f"{self.net_ip}\n{tr('net_ip_hint')}"
        self.net_label.setText(text)
        self.net_label.setToolTip(tip)
        self.net_label.setStyleSheet(f"color: {C[color]};")
        recent = self.config["recent"]
        self.last.setVisible(bool(recent))
        if recent:
            name, address = recent[0]["name"], pretty(recent[0]["address"])
            self.last.setText(tr("last", peer=name if len(name) <= 40 else name[:39] + "…", address=address))
        self.info.setVisible(bool(self.notice))
        self.info_text.setText(self.notice)
        self.info.setProperty("error", self.notice_error)
        self.info.style().unpolish(self.info)
        self.info.style().polish(self.info)
        busy = self.client is not None
        self.go.setText(tr("cancel" if busy else "connect"))
        self.address.setEnabled(not busy)
        self.secret.setEnabled(not busy)
        self.last.setEnabled(not busy)

    def _use_last(self):
        self._pick(pretty(self.config["recent"][0]["address"]))

    def tell(self, text, error=False):
        self.notice, self.notice_error = text, error
        self._refresh_home()

    def _copy(self, text):
        QApplication.clipboard().setText(text)
        self.tell(tr("copied"))
        QTimer.singleShot(1500, lambda: self.notice == tr("copied") and self.tell(""))

    def _renew(self):
        self.host.refresh_password()

    def _allow_wayland(self):
        """Pide el permiso con la persona delante, para no depender de ella cuando alguien se conecte."""
        if self.busy or self.host.session:
            return
        self.busy = True

        def done(control):
            self.busy = False
            self.rebuild()
            self.tell(tr("wayland_denied" if control is None else "wayland_ok" if control else "wayland_view"),
                      not control)

        def work():
            from ..portal import close_desktop, open_desktop
            try:
                control = open_desktop(self.config).control
                close_desktop()
            except Exception as exc:
                log.warning("sin permiso para compartir la pantalla: %s", exc)
                control = None
            self.sig_admin.emit(lambda: done(control))

        threading.Thread(target=work, daemon=True).start()
        QTimer.singleShot(0, self.rebuild)

    # --- conexión saliente ---
    def connect_or_cancel(self):
        if self.client:
            client, self.client = self.client, None
            client.close()
            self.tell("")
            return
        target, password = self.address.text().strip(), self.secret.text().strip()
        if not target:
            self.address.setFocus()
            return self.tell(tr("err_address"), True)
        if not password:
            self.secret.setFocus()
            return self.tell(tr("need_password"), True)
        self._connect(target, password)

    def connect_to(self, address, password):
        """Conecta con un equipo de la agenda. La contraseña no pasa por la pantalla de Inicio."""
        self._pick(address)
        if not self.client and password:
            self._connect(address, password)

    def _connect(self, target, password):
        bridge = ClientBridge()
        client = self.client = Client(bridge)
        self._connecting = (client, bridge)
        current = lambda: self.client is client
        bridge.sig_waiting.connect(lambda: current() and self.tell(tr("waiting")))
        bridge.sig_ready.connect(lambda info: self._ready(client, bridge, info, target))
        bridge.sig_closed.connect(lambda code: self._failed(client, code))
        self.tell(tr("connecting", peer=target))
        client.start(target, password, self.config)

    def _ready(self, client, bridge, info, target):
        if self.client is not client:
            client.close()
            return
        self.client = None
        self.config.remember(normalize_id(target) or target, info["peer"]["name"])
        self.secret.clear()
        self.tell("")
        from .sesion import SessionWindow  # solo hace falta al conectar: ahorra memoria en espera
        window = SessionWindow(client, bridge, info, self.config)
        window.setWindowIcon(self.windowIcon())
        window.finished.connect(self._session_over)
        if hasattr(self.host, "pause_internet"):  # con el servicio de Windows, el puerto lo tiene él
            window.free_port, window.use_port = self.host.pause_internet, self.host.resume_internet
        self.sessions.append(window)
        window.show_over(self)

    def _failed(self, client, code):
        if self.client is client:
            self.client = None
            self.tell(version_problem(client.other_version) if code == "err_version" else tr(code), True)
            self.secret.setFocus()
            self.secret.selectAll()

    def _session_over(self, window, code):
        if window in self.sessions:
            by_user = not window.isVisible()
            self.sessions.remove(window)
            window.close()
            window.deleteLater()
            if not by_user:
                self.tell(tr(code), True)

    # --- Agenda ---
    def _agenda(self, page):
        self.agenda_page = AgendaPage(self)
        page.addWidget(self.agenda_page)

    def _save_contact(self, name, address):
        self._go(1)
        self.agenda_page.add(name, address)

    # --- Equipos ---
    def _devices(self, page):
        head = QHBoxLayout()
        head.addWidget(label(tr("lan_devices"), "subtitle"), 1)
        head.addWidget(button(tr("search"), "subtle", "renew", self.search))
        page.addLayout(head)
        if self.searching or not self.found:
            page.addWidget(label(tr("searching" if self.searching else "none_found"), "muted"))
        for peer in [] if self.searching else self.found:
            page.addWidget(self._device(peer["name"], f"{pretty_id(peer['id'])}  ·  {peer['host']}", peer["id"]))
        page.addSpacing(8)
        page.addWidget(label(tr("recent"), "subtitle"))
        if not self.config["recent"]:
            page.addWidget(label(tr("none_recent"), "muted"))
        for peer in self.config["recent"]:
            address = peer["address"]
            page.addWidget(self._device(
                peer["name"], pretty(address), address,
                button("", "subtle", "agenda", lambda p=peer: self._save_contact(p["name"], p["address"]),
                       tr("ag_save"))))

    def _device(self, name, detail, address, *extra):
        frame, box = card()
        box.setContentsMargins(20, 8, 16, 8)
        box.addWidget(setting_row(name, detail, *extra, button(tr("connect"), on_click=lambda: self._pick(address))))
        return frame

    def _pick(self, address):
        self._go(0)
        if not self.client:
            self.address.setText(address)
            self.secret.setFocus()

    def search(self):
        if self.searching:
            return
        self.searching = True
        QTimer.singleShot(0, self.rebuild)

        def work():
            try:
                found = discover(self.config["id"])
            except OSError:
                found = []
            self.sig_found.emit(found)

        threading.Thread(target=work, daemon=True).start()

    def _on_found(self, found):
        self.searching, self.found = False, found
        if self.page == 2:
            self.rebuild()

    # --- Ajustes ---
    def _settings(self, page):
        def section(title):
            page.addWidget(label(tr(title), "subtitle"))
            frame, box = card()
            page.addWidget(frame)
            return box

        def combo(options, current, on_change):
            box = QComboBox()
            for value, text in options:
                box.addItem(text, value)
            box.setCurrentIndex(max(0, box.findData(current)))
            box.setMinimumWidth(170)
            box.currentIndexChanged.connect(lambda _: on_change(box.currentData()))
            return box

        box = section("set_look")
        box.addWidget(setting_row(tr("language"), "", combo(
            LANGUAGES.items(), self.config["language"], self._set_language)))
        box.addWidget(line())
        box.addWidget(setting_row(tr("theme"), "", combo(
            [(t, tr("theme_" + t)) for t in ("auto", "light", "dark")],
            self.config["theme"], self._set_theme)))

        box = section("set_access")
        active = self.service or bool(self.config["fixed_secret"])
        toggle = Switch(self.config["ask"] and not active, lambda on: self.config.__setitem__("ask", on), tr("set_ask"))
        toggle.setEnabled(not active)
        box.addWidget(setting_row(tr("set_ask"), tr("set_ask_fixed" if active else "set_ask_hint"), toggle))
        box.addWidget(line())
        for key, name in (("allow_control", "set_control"), ("allow_files", "set_files"),
                          ("clipboard", "set_clip")):
            toggle = Switch(self._option(key), lambda on, k=key: self._set_access({k: on}), tr(name))
            box.addWidget(setting_row(tr(name), tr(name + "_hint"), toggle))
            box.addWidget(line())
        fixed = QLineEdit()
        fixed.setEchoMode(QLineEdit.EchoMode.Password)
        fixed.setAccessibleName(tr("set_fixed"))
        fixed.setFixedWidth(170)
        save = button(tr("save"), on_click=lambda: self._set_fixed(fixed.text().strip()))
        save.setEnabled(False)
        fixed.textChanged.connect(lambda text: save.setEnabled(strong(text.strip())))
        controls = [fixed, save]
        if active and not self.service:  # el servicio no puede quedarse sin contraseña
            controls.append(button(tr("remove"), "danger", on_click=lambda: self._set_fixed("")))
        box.addWidget(setting_row(tr("set_fixed"), tr("set_fixed_on" if active else "set_fixed_hint"), *controls))
        if sys.platform == "win32":
            self._service_section(section("set_service"))

        box = section("set_start")
        toggle = Switch(inicio.enabled(), self._set_autostart, tr("set_auto"))
        box.addWidget(setting_row(tr("set_auto"), tr("set_auto_hint"), toggle))
        box.addWidget(line())
        if inicio.enabled() and inicio.blocked():
            box.addWidget(setting_row(tr("auto_admin"), tr("auto_admin_hint"),
                                      button(tr("auto_admin_fix"), on_click=self._unblock_autostart)))
            box.addWidget(line())
        toggle = Switch(self.config["minimize_tray"], lambda on: self.config.__setitem__("minimize_tray", on),
                        tr("set_tray"))
        hint = "set_tray_hint" if self.tray.available() else "set_tray_none"
        box.addWidget(setting_row(tr("set_tray"), tr(hint), toggle))

        box = section("nav_agenda")
        times = [(n, tr("minutes", n=n)) for n in LOCK_TIMES] + [(0, tr("never"))]
        box.addWidget(setting_row(tr("set_lock"), tr("set_lock_hint"), combo(
            times, self.config["agenda_lock"], self._set_lock)))

        box = section("set_shots")
        folder = self.config["shots_folder"]
        controls = [button(tr("choose"), on_click=self._choose_shots)]
        if folder:
            controls.append(button(tr("remove"), on_click=lambda: self._set_shots("")))
        # El espacio invisible deja partir en varias líneas una ruta larga.
        shown = folder.replace("\\", "\\\u200b").replace("/", "/\u200b")
        box.addWidget(setting_row(tr("set_shots_folder"), shown or tr("set_shots_hint"), *controls))

        box = section("set_internet")
        toggle = Switch(self._option("internet"), self._set_internet, tr("set_net"))
        box.addWidget(setting_row(tr("set_net"), tr("set_net_hint"), toggle))

        box = section("set_ports")
        box.addWidget(self._port_row("port", "set_port_lan", str(DIRECT_PORT),
                                     lambda: self.host.restart_lan()))
        box.addWidget(line())
        box.addWidget(self._port_row("internet_port", "set_port_net", tr("automatic"),
                                     lambda: self.host.restart_internet()))

    def _port_row(self, key, name, default, apply):
        """Campo para un puerto; vacío es el valor habitual."""
        current = str(self._option(key) or "")
        field = QLineEdit(current)
        field.setPlaceholderText(default)
        field.setAccessibleName(tr(name))
        field.setMaxLength(5)
        field.setFixedWidth(110)
        value = lambda: field.text().strip()

        def store():
            self._set_access({key: int(value() or 0)}, apply)
            QTimer.singleShot(0, self.rebuild)

        save = button(tr("save"), on_click=store)
        save.setEnabled(False)
        field.textChanged.connect(lambda _: save.setEnabled(value() != current and valid_port(value())))
        field.returnPressed.connect(save.click)
        return setting_row(tr(name), tr(name + "_hint", port=5000), field, save)

    def _set_language(self, code):
        self.config["language"] = code
        set_language(code)
        translate_qt(code)
        self.tray.set_texts()
        self.tell("")
        QTimer.singleShot(0, self.rebuild)

    def _set_theme(self, theme):
        self.config["theme"] = theme
        self._scheme_changed()

    def _set_fixed(self, password):
        if self.service:
            self._set_access(fixed_credentials(password))
        else:
            self.host.set_fixed_password(password)
            QTimer.singleShot(0, self.rebuild)

    def _set_autostart(self, on):
        try:
            inicio.set_enabled(on)
        except OSError as exc:
            log.warning("no se pudo cambiar el inicio automático: %s", exc)
        QTimer.singleShot(0, self.rebuild)  # el interruptor dice la verdad, y si hay algo que lo impide

    def _unblock_autostart(self):
        try:
            inicio.unblock()
        except OSError as exc:
            log.warning("no se pudo quitar la marca de administrador: %s", exc)
            self.tell(tr("auto_admin_failed"), True)
        QTimer.singleShot(0, self.rebuild)

    def _set_lock(self, minutes):
        self.config["agenda_lock"] = minutes
        self.agenda_page.refresh()

    def _choose_shots(self):
        folder = QFileDialog.getExistingDirectory(self, tr("set_shots_folder"),
                                                  self.config["shots_folder"] or pictures())
        if folder:
            self._set_shots(str(Path(folder)))

    def _set_shots(self, folder):
        self.config["shots_folder"] = folder
        QTimer.singleShot(0, self.rebuild)

    def _set_internet(self, on):
        self._set_access({"internet": on}, lambda: self.host.restart_internet())

    # --- quién acepta las conexiones: esta ventana o el servicio de Windows ---
    def _make_host(self):
        self.service = servicio.installed()
        if self.service:
            from ..servicio.enlace import ServiceHost
            self.host, self.net_state = ServiceHost(self.config, self.host_bridge), "connecting"
        else:
            self.host = Host(self.config, self.host_bridge)
        self.password = self.host.password

    def _id(self):
        return self.service and self.host.id or self.config["id"]

    def _option(self, key):
        """Un ajuste de acceso; con el servicio activo mandan los suyos."""
        return self.host.settings.get(key, self.config[key]) if self.service else self.config[key]

    def _set_access(self, values, apply=lambda: None):
        def store():
            # La contraseña del servicio no se queda aquí: ver _forget_fixed().
            self.config.data.update({k: v for k, v in values.items()
                                     if not (self.service and k in servicio.SECRET_KEYS)})
            self.config.save()

        if not self.service:
            store()
            return apply()
        from ..servicio import instalar
        self._as_admin(lambda: instalar.change(values), lambda done: done and store())

    def _as_admin(self, work, finish):
        """Hace `work` en otro hilo, porque Windows pregunta a la persona, y luego llama a finish(resultado)."""
        if self.busy:
            return
        self.busy, self.service_note = True, ""

        def done(result):
            self.busy = False
            self.service_note = "" if result else tr("service_denied" if result is None else "service_failed")
            finish(result)
            self.rebuild()

        def run():
            try:
                result = work()
            except Exception:
                log.exception("no se pudo cambiar el servicio")
                result = False
            self.sig_admin.emit(lambda: done(result))

        threading.Thread(target=run, daemon=True).start()
        QTimer.singleShot(0, self.rebuild)

    def _service_section(self, box):
        ready = self.service or servicio.can_install() and bool(self.config["fixed_secret"])
        hint = ("service_on" if self.service else "service_hint" if ready else
                "service_password" if servicio.can_install() else "service_exe")
        toggle = Switch(self.service, self._set_service, tr("service"))
        toggle.setEnabled(ready and not self.busy)
        box.addWidget(setting_row(tr("service"), tr(hint), toggle))
        if self.service and self.host.version not in ("", VERSION) and servicio.can_install():
            update = button(tr("update"), on_click=lambda: self._set_service(True))
            update.setEnabled(not self.busy)
            box.addWidget(line())
            box.addWidget(setting_row(tr("service_old", version=self.host.version), tr("service_old_hint"), update))
        if self.service_note or self.busy:
            note = label(self.service_note or tr("service_wait"), wrap=True)
            note.setStyleSheet(f"color: {C['muted' if self.busy else 'danger']};")
            box.addWidget(note)

    def _set_service(self, on):
        from ..servicio import instalar
        update = on and self.service
        if update:  # conserva lo que ya tenía
            self.config.data.update(self.host.settings)
            self.config.save()
        self.host.stop()  # el puerto y el ID son los mismos: solo puede atender uno

        def finish(result):
            if result:
                self.tell("")
                if on:
                    self._forget_fixed()
                try:
                    inicio.refresh()
                except OSError as exc:
                    log.warning("no se pudo revisar el inicio automático: %s", exc)
                own = self.config["program"]
                if not on and inicio.running_installed() and os.path.isfile(own):
                    self.reopen = own  # esta copia se acaba de borrar
                    return self.quit()
            self._make_host()
            self.host.start()

        self._as_admin((lambda: instalar.activate(self.config, update)) if on else instalar.remove, finish)

    def _forget_fixed(self):
        """Con lo que se guarda de la contraseña fija se puede entrar, y estos ajustes los lee cualquier programa
        de la persona: a través del servicio, llegaría a los avisos de administrador. Solo la guarda el servicio."""
        self.config.data.update({**dict.fromkeys(servicio.SECRET_KEYS, ""), "ask": True})
        self.config.save()

    def _on_service(self, version):
        if version != VERSION:
            self.tell(tr("service_old", version=version) + " " + tr("service_old_hint"), True)
        QTimer.singleShot(0, self.rebuild)

    # --- avisos del anfitrión ---
    def _on_password(self, password):
        self.password = password
        self._refresh_home()

    def _on_internet(self, state, ip):
        self.net_state, self.net_ip = state, ip
        self._refresh_home()

    def _on_lan(self, ok):
        self.lan_ok = ok
        self._refresh_home()

    def _on_ask(self, name, origin, answer):
        here = self.isVisible() and not self.isMinimized()
        dialog = AskDialog(self if here else None, name, origin, self._option("allow_control"))
        dialog.finished.connect(lambda result: answer(result == QDialog.DialogCode.Accepted))
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.ask_dialog = dialog
        dialog.open() if here else dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _on_clipboard(self, kind, data):
        if self.clip:
            self.clip.apply(kind, data)

    def _on_pointer(self, place):
        if self.banner and place[0] is not None:
            if self.mark is None:
                from .marca import PointerMark
                self.mark = PointerMark()
            self.mark.follow(*place)
        elif self.mark:
            self.mark.hide()

    def _on_session(self, name):
        if self.mark:
            self.mark.close()
            self.mark.deleteLater()
            self.mark = None
        if self.clip:
            self.clip.stop()
            self.clip = None
        if self.banner:
            self.banner.close()
            self.banner.deleteLater()
            self.banner = None
        if name is None and wayland():
            QTimer.singleShot(0, self.rebuild)  # si ya se ha dado el permiso, sobra el aviso
        if name is not None:
            self.banner = Banner(name, self.host.disconnect)
            self.banner.show()
            from .portapapeles import ClipboardLink
            self.clip = ClipboardLink(self.host.send_clipboard, lambda: self._option("clipboard"), self)

    def _on_blocked(self):
        if self.banner and self.banner.offer.isHidden():
            self.banner.allow.clicked.connect(self._raise)
            self.banner.show_offer(tr("raise_offer"), True)

    def _raise(self):
        """Abre otra copia como administrador, que sigue con la sesión, y cierra esta."""
        self.banner.show_offer(tr("raise_wait"), False)
        host, visible = self.host, self.isVisible()

        def done(result):
            if result:
                self.quit()
            elif self.banner:
                self.banner.show_offer(tr("raise_denied" if result is None else "raise_failed"), True)

        def accepted():
            host.raising(True)
            self.sig_admin.emit(lambda: self.banner and self.banner.show_offer(tr("raise_here"), False))

        def work():
            try:
                from ..relevo import offer
                result = offer(host.hand_over, visible, accepted)
            except Exception:
                log.exception("no se pudo pasar la sesión a otra copia")
                result = False
            if result is False:
                host.raising(False)
            self.sig_admin.emit(lambda: done(result))

        threading.Thread(target=work, daemon=True).start()

    # --- bandeja del sistema ---
    def _to_tray(self):
        self.hide()
        if not self.config["tray_told"]:
            self.config["tray_told"] = True
            self.tray.showMessage(APP_NAME, tr("tray_told"), self.windowIcon())

    def bring_back(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def changeEvent(self, event):
        super().changeEvent(event)
        if (event.type() == QEvent.Type.WindowStateChange and self.isMinimized() and self.isVisible()
                and self.config["minimize_tray"] and self.tray.available()):
            QTimer.singleShot(0, self, self._to_tray)

    def closeEvent(self, event):
        if not self.quitting and self.tray.available():
            event.ignore()
            self._to_tray()
            return
        super().closeEvent(event)
        self.quit()

    def _system_closing(self, _):
        self.quitting = True  # al apagar o cerrar sesión, la ventana se cierra de verdad

    def quit(self):
        if self.done:
            return
        self.quitting = self.done = True
        for window in list(self.sessions):
            window.close()
        self.host.disconnect()
        self.tray.hide()
        self.app.quit()
