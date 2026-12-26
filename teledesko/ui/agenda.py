"""Página Agenda: conexiones guardadas, protegidas con una contraseña maestra."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..agenda import WrongPassword
from ..i18n import tr
from ..red import normalize_id
from .tema import button, card, label, setting_row

MIN_MASTER = 12


def strong(password):
    """Una contraseña que protege algo de forma permanente debe ser larga y variada."""
    return len(password) >= MIN_MASTER and len(set(password)) >= 7


def pretty(address):
    number = normalize_id(address)
    return f"{number[:3]} {number[3:6]} {number[6:]}" if number else address


def secret_field(name):
    field = QLineEdit()
    field.setEchoMode(QLineEdit.EchoMode.Password)
    field.setPlaceholderText(name)
    field.setAccessibleName(name)
    return field


class Dialog(QDialog):
    def __init__(self, parent, title, text, yes, danger=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(24, 22, 24, 22)
        self.box.setSpacing(10)
        self.box.addWidget(label(title, "subtitle"))
        self.box.addWidget(label(text, "muted", wrap=True))
        self.yes = button(yes, "danger" if danger else "accent", on_click=self.accept)
        self.no = button(tr("cancel"), on_click=self.reject)
        self.yes.setAutoDefault(False)
        self.no.setAutoDefault(False)
        (self.no if danger else self.yes).setDefault(True)
        self.fields = QVBoxLayout()
        self.fields.setSpacing(10)
        self.box.addLayout(self.fields)
        self.box.addSpacing(6)
        row = QHBoxLayout()
        row.addWidget(self.yes, 1)
        row.addWidget(self.no, 1)
        self.box.addLayout(row)


class MasterDialog(Dialog):
    """Pide dos veces una contraseña maestra nueva."""

    def __init__(self, parent):
        super().__init__(parent, tr("ag_change"), tr("ag_master_hint"), tr("save"))
        self.first, self.second = secret_field(tr("ag_master")), secret_field(tr("ag_repeat"))
        for field in (self.first, self.second):
            self.fields.addWidget(field)
            field.textChanged.connect(self._check)
        self.first.setFocus()
        self._check()

    def _check(self):
        self.yes.setEnabled(strong(self.first.text()) and self.first.text() == self.second.text())


class ContactDialog(Dialog):
    def __init__(self, parent, contact, new):
        super().__init__(parent, tr("ag_new" if new else "ag_edit"), tr("ag_contact_hint"), tr("save"))
        self.saved = contact.get("password", "")
        self.name, self.address = QLineEdit(contact.get("name", "")), QLineEdit(pretty(contact.get("address", "")))
        for field, text in ((self.name, tr("ag_name")), (self.address, tr("address"))):
            field.setPlaceholderText(text)
            field.setAccessibleName(text)
            field.textChanged.connect(self._check)
            self.fields.addWidget(field)
        self.name.setFocus()
        # La contraseña guardada nunca se enseña: solo se puede usar o cambiar por otra.
        self.password = secret_field(tr("ag_keep" if self.saved else "password"))
        self.fields.addWidget(self.password)
        self._check()

    def _check(self):
        self.yes.setEnabled(bool(self.name.text().strip() and self.address.text().strip()))

    def value(self):
        address = self.address.text().strip()
        return {"name": self.name.text().strip(), "address": normalize_id(address) or address,
                "password": self.password.text().strip() or self.saved}


class AgendaPage(QWidget):
    """`window` es la ventana principal: guarda la agenda y abre las conexiones."""

    def __init__(self, window):
        super().__init__()
        self.setObjectName("plain")
        self.window_, self.agenda, self.dialog = window, window.agenda, None
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.body = None
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.lock)
        self.refresh()

    def refresh(self):
        if self.body:
            self.body.hide()
            self.body.deleteLater()
        self.body = QWidget()
        self.body.setObjectName("plain")
        page = QVBoxLayout(self.body)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(12)
        self.layout_.addWidget(self.body)
        if self.agenda.unlocked:
            self.used()
            self._list(page)
        elif self.agenda.exists:
            self._locked(page)
        else:
            self._create(page)

    def used(self):
        """Vuelve a contar el tiempo sin usar la agenda."""
        minutes = self.window_.config["agenda_lock"]
        if minutes:
            self.timer.start(minutes * 60_000)
        else:
            self.timer.stop()

    def lock(self):
        self.agenda.lock()
        if self.dialog:
            self.dialog.reject()
        self.refresh()

    # --- los tres estados ---
    def _create(self, page):
        frame, box = card()
        box.addWidget(label(tr("ag_create"), "subtitle"))
        box.addWidget(label(tr("ag_create_hint"), "muted", wrap=True))
        first, second = secret_field(tr("ag_master")), secret_field(tr("ag_repeat"))
        create = button(tr("ag_create"), "accent", on_click=lambda: self._work(self.agenda.create, first.text()))
        check = lambda: create.setEnabled(strong(first.text()) and first.text() == second.text())
        first.returnPressed.connect(second.setFocus)
        second.returnPressed.connect(create.click)
        for field in (first, second):
            field.textChanged.connect(check)
            box.addWidget(field)
        check()
        box.addWidget(label(tr("ag_master_hint"), "muted", wrap=True))
        box.addWidget(create, 0, Qt.AlignmentFlag.AlignLeft)
        page.addWidget(frame)

    def _locked(self, page):
        frame, box = card()
        box.addWidget(label(tr("ag_locked"), "subtitle"))
        minutes = self.window_.config["agenda_lock"]
        hint = tr("ag_locked_hint") + (" " + tr("ag_locked_auto", n=minutes) if minutes else "")
        box.addWidget(label(hint, "muted", wrap=True))
        self.master = secret_field(tr("ag_master"))
        self.error = label("")
        self.error.hide()
        unlock = button(tr("ag_unlock"), "accent", on_click=self._unlock)
        self.master.returnPressed.connect(self._unlock)
        row = QHBoxLayout()
        row.addWidget(self.master, 1)
        row.addWidget(unlock)
        box.addLayout(row)
        box.addWidget(self.error)
        box.addWidget(button(tr("ag_forgot"), "subtle", on_click=self._erase), 0, Qt.AlignmentFlag.AlignLeft)
        page.addWidget(frame)
        self.setFocusProxy(self.master)

    def _list(self, page):
        head = QHBoxLayout()
        head.addWidget(button(tr("ag_new"), "accent", on_click=self.add))
        head.addStretch()
        head.addWidget(button(tr("ag_change"), "subtle", on_click=self._change))
        head.addWidget(button(tr("ag_lock"), "subtle", "lock", self.lock))
        page.addLayout(head)
        if not self.agenda.contacts:
            page.addWidget(label(tr("ag_empty"), "muted", wrap=True))
        for contact in self.agenda.contacts:
            frame, box = card()
            box.setContentsMargins(20, 8, 16, 8)
            detail = pretty(contact["address"])
            if not contact["password"]:
                detail += "  ·  " + tr("ag_no_password")
            box.addWidget(setting_row(
                contact["name"], detail,
                button("", "subtle", "edit", lambda c=contact: self._edit(c), tr("ag_edit")),
                button("", "subtle", "trash", lambda c=contact: self._delete(c), tr("ag_delete")),
                button(tr("connect"), on_click=lambda c=contact: self._connect(c))))
            page.addWidget(frame)

    # --- acciones ---
    def _work(self, action, *args):
        """Derivar la clave tarda a propósito: se avisa con el cursor."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            action(*args)
        finally:
            QApplication.restoreOverrideCursor()
        self.refresh()
        self._pending()

    def _unlock(self):
        try:
            self._work(self.agenda.unlock, self.master.text())
        except WrongPassword:
            self.error.setText(tr("ag_wrong"))
            self.error.show()
            self.master.selectAll()
            self.master.setFocus()

    def _ask(self, dialog):
        self.dialog = dialog
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self.dialog = None
        dialog.deleteLater()
        self.used()
        return accepted

    def add(self, name="", address=""):
        """Guarda una conexión nueva. Si la agenda está cerrada, lo ofrece al abrirla."""
        if not self.agenda.unlocked:
            self.window_.agenda_pending = (name, address)
            return
        dialog = ContactDialog(self, {"name": name, "address": address}, True)
        if self._ask(dialog):
            self.agenda.put(dialog.value())
            self.refresh()

    def _pending(self):
        pending, self.window_.agenda_pending = self.window_.agenda_pending, None
        if pending:
            self.add(*pending)

    def _edit(self, contact):
        dialog = ContactDialog(self, contact, False)
        if self._ask(dialog):
            self.agenda.put(dialog.value(), contact)
            self.refresh()

    def _delete(self, contact):
        if self._ask(Dialog(self, tr("ag_delete"), tr("ag_delete_text", name=contact["name"]),
                            tr("ag_delete"), danger=True)):
            self.agenda.remove(contact)
            self.refresh()

    def _change(self):
        dialog = MasterDialog(self)
        if self._ask(dialog):
            self._work(self.agenda.create, dialog.first.text())

    def _erase(self):
        if self._ask(Dialog(self, tr("ag_forgot"), tr("ag_erase_text"), tr("ag_erase"), danger=True)):
            self.agenda.erase()
            self.refresh()

    def _connect(self, contact):
        self.used()
        self.window_.connect_to(contact["address"], contact["password"])
