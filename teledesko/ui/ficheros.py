"""Ventana de transferencia: este equipo a la izquierda, el remoto a la derecha."""
from pathlib import Path

from PySide6.QtCore import QLocale, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLineEdit, QProgressBar,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..ficheros import list_dir
from ..i18n import tr
from .tema import button, icon, label

RETRY_MS = 3000
CROSS = 34  # ancho de la columna con la ✕


class Pane(QWidget):
    """Explorador de una carpeta. `load(ruta)` pide su contenido."""

    def __init__(self, title, load):
        super().__init__()
        self.load, self.folder, self.parent_path = load, "", None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label(title, "strong"))
        row = QHBoxLayout()
        row.setSpacing(4)
        self.up = button("", "subtle", "up", lambda: self.load(self.parent_path), tr("up"))
        self.path = QLineEdit()
        self.path.returnPressed.connect(lambda: self.load(self.path.text()))
        row.addWidget(button("", "subtle", "home", lambda: self.load(""), tr("home_folder")))
        row.addWidget(self.up)
        row.addWidget(self.path, 1)
        layout.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setHeaderLabels([tr("col_name"), tr("col_size")])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.itemActivated.connect(self._open)
        layout.addWidget(self.tree, 1)
        self.error = label("", "muted", wrap=True)
        self.error.hide()
        layout.addWidget(self.error)

    def _open(self, item, _):
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if entry["dir"]:
            self.load(entry["path"])

    def fill(self, listing):
        failed = "error" in listing
        self.error.setVisible(failed)
        if failed:
            nobody = listing["error"] == "err_no_user"
            self.error.setText(tr("files_no_user") if nobody else tr("tr_error", detail=tr(listing["error"])))
            return
        self.folder, self.parent_path = listing["path"], listing["parent"]
        self.path.setText(self.folder)
        self.up.setEnabled(self.parent_path is not None)
        self.tree.clear()
        folder_icon, file_icon, items = icon("files"), icon("file"), []
        for entry in listing["entries"]:
            size = "" if entry["dir"] else QLocale().formattedDataSize(entry["size"])
            item = QTreeWidgetItem([entry["name"], size])
            item.setIcon(0, folder_icon if entry["dir"] else file_icon)
            item.setData(0, Qt.ItemDataRole.UserRole, entry)
            items.append(item)
        self.tree.addTopLevelItems(items)

    def selected(self):
        entries = [i.data(0, Qt.ItemDataRole.UserRole) for i in self.tree.selectedItems()]
        return [e for e in entries if not e["dir"]]


class FilesWindow(QWidget):
    def __init__(self, client, bridge, peer):
        super().__init__()
        self.client, self.rows = client, {}
        self.setObjectName("root")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle(f"{tr('files')} · {peer}")
        self.resize(940, 600)
        self.local = Pane(tr("local_pc"), self._load_local)
        self.remote = Pane(peer, lambda path: client.send(t="list", path=path))
        middle = QVBoxLayout()
        middle.addStretch()
        self.send_button = button(tr("send"), "accent", "right", self._send)
        self.send_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.receive_button = button(tr("receive"), "accent", "left", self._receive)
        middle.addWidget(self.send_button)
        middle.addWidget(self.receive_button)
        middle.addStretch()
        panes = QHBoxLayout()
        panes.setSpacing(12)
        panes.addWidget(self.local, 1)
        panes.addLayout(middle)
        panes.addWidget(self.remote, 1)
        self.transfers = QTreeWidget()
        self.transfers.setRootIsDecorated(False)
        self.transfers.setHeaderHidden(True)
        self.transfers.setColumnCount(4)
        self.transfers.setFixedHeight(130)
        self.transfers.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        header = self.transfers.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(CROSS)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.transfers.setColumnWidth(3, CROSS)
        self.transfers.setColumnWidth(0, 320)
        self.transfers.setColumnWidth(1, 260)
        self.clear = button(tr("tr_clear"), "subtle", on_click=self._clear, tip=tr("tr_clear_hint"))
        self.clear.setEnabled(False)
        title = QHBoxLayout()
        title.addWidget(label(tr("transfers"), "strong"), 1)
        title.addWidget(self.clear)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 16)
        root.setSpacing(10)
        root.addWidget(label(tr("files_hint"), "muted"))
        root.addLayout(panes, 1)
        root.addLayout(title)
        root.addWidget(self.transfers)
        for pane in (self.local, self.remote):
            pane.tree.itemSelectionChanged.connect(self._selection_changed)
        self._selection_changed()
        self.retry = QTimer(self, singleShot=True, interval=RETRY_MS)
        self.retry.timeout.connect(lambda: self.isVisible() and self.remote.load(self.remote.folder))
        bridge.sig_listing.connect(self._remote_listing)
        bridge.sig_transfer.connect(self._progress)
        self._load_local("")
        self.remote.load("")

    def showEvent(self, event):
        super().showEvent(event)
        if not self.remote.folder:
            self.retry.start()

    def _selection_changed(self):
        ready = bool(self.local.folder and self.remote.folder)
        self.send_button.setEnabled(ready and bool(self.local.selected()))
        self.receive_button.setEnabled(ready and bool(self.remote.selected()))

    def _remote_listing(self, listing):
        self.remote.fill(listing)
        self._selection_changed()
        if listing.get("error") == "err_no_user":
            self.retry.start()  # en cuanto alguien inicie sesión, aparecen sus ficheros
        else:
            self.retry.stop()

    def _load_local(self, path):
        try:
            self.local.fill(list_dir(path))
        except OSError as exc:
            self.local.fill({"error": exc.strerror or str(exc)})

    def _add(self, tid, name, arrow, target):
        item = QTreeWidgetItem([name, "", "", ""])
        item.setIcon(0, icon(arrow))
        self.transfers.insertTopLevelItem(0, item)
        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setTextVisible(False)
        holder = QWidget()
        holder.setObjectName("plain")
        box = QHBoxLayout(holder)
        box.setContentsMargins(8, 0, 8, 0)
        box.addWidget(bar)
        self.transfers.setItemWidget(item, 1, holder)
        self.transfers.setItemWidget(item, 3, button("", "cross", "close", lambda: self.client.cancel(tid), tr("tr_cancel")))
        self.rows[tid] = (item, bar, target)

    def _send(self):
        for entry in self.local.selected():
            try:
                tid = self.client.upload(entry["path"], self.remote.folder)
            except OSError as exc:
                self.local.fill({"error": exc.strerror or str(exc)})
                continue
            self._add(tid, entry["name"], "right", self.remote)

    def _receive(self):
        for entry in self.remote.selected():
            tid = self.client.download(entry["path"], Path(self.local.folder))
            self._add(tid, entry["name"], "left", self.local)

    def _progress(self, tid, state, done, total, detail):
        if tid not in self.rows:
            return
        item, bar, target = self.rows[tid]
        if state != "progress":  # ya no se puede cancelar
            del self.rows[tid]
            self.transfers.removeItemWidget(item, 3)
            self.clear.setEnabled(True)
        if state == "cancelled":
            item.setText(2, tr("tr_cancelled"))
            return
        if state == "error":
            item.setText(2, tr("tr_error", detail=tr(detail)) if detail else tr("tr_stopped"))
            return
        bar.setValue(int(1000 * done / total) if total else 1000)
        size = QLocale().formattedDataSize
        item.setText(2, tr("tr_done") if state == "done" else f"{size(done)} / {size(total)}")
        if state == "done":
            target.load(target.folder)

    def _clear(self):
        """Quita de la lista todo lo que ya no está en curso."""
        active = {id(item) for item, *_ in self.rows.values()}
        for n in reversed(range(self.transfers.topLevelItemCount())):
            if id(self.transfers.topLevelItem(n)) not in active:
                self.transfers.takeTopLevelItem(n)
        self.clear.setEnabled(False)
