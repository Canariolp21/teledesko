"""Aspecto inspirado en Windows 11: colores, iconos, estilos y controles propios."""
from pathlib import Path
from string import Template

from PySide6.QtCore import (Property, QByteArray, QEasingCurve, QPropertyAnimation, QRectF, QSize,
                            QStandardPaths, Qt)
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from ..config import config_dir

LIGHT = dict(bg="#f3f3f3", layer="#f9f9f9", card="#ffffff", border="#e5e5e5", text="#1b1b1b",
             muted="#5f5f5f", accent="#005fb8", accent_hover="#1a6fbf", accent_press="#3380c6",
             on_accent="#ffffff", control="#fdfdfd", control_hover="#f5f5f5", control_press="#ededed",
             stroke="#d1d1d1", bottom="#8a8a8a", nav="#e9e9e9", danger="#c42b1c", ok="#0f7b0f",
             warn="#9d5d00", error_bg="#fde7e9", info_bg="#eef4fb",
             light_good="#16a34a", light_fair="#f59e0b", light_bad="#dc2626")
DARK = dict(bg="#202020", layer="#272727", card="#2d2d2d", border="#1d1d1d", text="#ffffff",
            muted="#c5c5c5", accent="#60cdff", accent_hover="#5abce9", accent_press="#52a9d1",
            on_accent="#000000", control="#373737", control_hover="#3d3d3d", control_press="#323232",
            stroke="#454545", bottom="#9a9a9a", nav="#2f2f2f", danger="#ff99a4", ok="#6ccb5f",
            warn="#fce100", error_bg="#442726", info_bg="#2a3640",
            light_good="#22c55e", light_fair="#fbbf24", light_bad="#ff4d4d")
C = dict(LIGHT)

ICONS = {
    "home": "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
    "devices": "M3 4h18v12H3zM8 20h8M12 16v4",
    "settings": "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5M9 14.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5",
    "agenda": "M6 3h14v18H6zM6 7H3M6 12H3M6 17H3M13 8.5a2 2 0 1 1 0 4 2 2 0 0 1 0-4M9.5 17c.5-2 1.8-3 3.5-3s3 1 3.5 3",
    "lock": "M5 11h14v10H5zM8 11V7.5a4 4 0 0 1 8 0V11",
    "edit": "M4 20l1-4L16.5 4.5l3 3L8 19z",
    "trash": "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6",
    "copy": "M8 8h12v12H8zM16 8V4H4v12h4",
    "renew": "M20 11a8 8 0 1 0-1.5 5.5M20 5v6h-6",
    "camera": "M3 7h4l2-3h6l2 3h4v13H3zM12 9.5a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7",
    "files": "M3 5h6l2 2.5h10V19H3z",
    "file": "M6 3h8l4 4v14H6zM14 3v4h4",
    "keys": "M2 6h20v12H2zM6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10",
    "full": "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
    "pulse": "M3 12h4l3-8 4 16 3-8h4",
    "zoom": "M4 4h16v16H4zM9 9v6M15 9v6M12 10v.01M12 14v.01",
    "close": "M6 6l12 12M18 6 6 18",
    "right": "M4 12h15M13 6l6 6-6 6",
    "left": "M20 12H5M11 6l-6 6 6 6",
    "up": "M12 20V5M6 11l6-6 6 6",
}


def pixmap(name, color, size=20, ratio=2.0):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="{ICONS[name]}"/></svg>')
    image = QPixmap(QSize(int(size * ratio), int(size * ratio)))
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    image.setDevicePixelRatio(ratio)
    return image


def icon(name, color=None):
    result = QIcon(pixmap(name, color or C["text"]))
    result.addPixmap(pixmap(name, C["bottom"]), QIcon.Mode.Disabled)
    return result


def app_icon():
    renderer = QSvgRenderer(str(Path(__file__).parent.parent / "recursos" / "icono.svg"))
    result = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        image = QPixmap(size, size)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter)
        painter.end()
        result.addPixmap(image)
    return result


QSS = Template("""
* { color: $text; font-size: 14px; }
QMainWindow, QDialog, #root { background: $bg; }
QLabel, QScrollArea, #plain { background: transparent; border: none; }
#layer { background: $layer; border: 1px solid $border; border-right: none; border-bottom: none;
         border-top-left-radius: 8px; }
#card, #banner { background: $card; border: 1px solid $border; border-radius: 8px; }
#cover { background: rgba(0, 0, 0, 170); color: white; font-size: 18px; }
#title { font-size: 28px; font-weight: 600; }
#subtitle { font-size: 16px; font-weight: 600; }
#strong { font-weight: 600; }
#muted { color: $muted; font-size: 12px; }
#id { font-size: 32px; font-weight: 600; }
#secret { font-size: 20px; font-family: Consolas, "DejaVu Sans Mono", monospace; }
#line { background: $border; max-height: 1px; border: none; }
#info { background: $info_bg; border: 1px solid $border; border-radius: 6px; }
#info[error="true"] { background: $error_bg; }
QPushButton { background: $control; border: 1px solid $stroke; border-bottom-color: $bottom;
              border-radius: 4px; padding: 5px 12px; min-height: 20px; }
QPushButton:hover { background: $control_hover; }
QPushButton:pressed { background: $control_press; color: $muted; border-bottom-color: $stroke; }
QPushButton:disabled { color: $bottom; border-bottom-color: $stroke; }
QPushButton:focus { border: 2px solid $text; padding: 4px 11px; }
QPushButton#accent { background: $accent; color: $on_accent; border: 1px solid $accent; }
QPushButton#accent:hover { background: $accent_hover; }
QPushButton#accent:pressed { background: $accent_press; }
QPushButton#accent:disabled { background: $stroke; border-color: $stroke; color: $muted; }
QPushButton#accent:focus { border: 2px solid $text; }
QPushButton#subtle, QPushButton#nav { background: transparent; border: 1px solid transparent; }
QPushButton#subtle:hover, QPushButton#subtle:checked { background: $nav; }
QPushButton#subtle:focus { border: 1px solid $bottom; padding: 5px 12px; }
QPushButton#subtle::menu-indicator { image: none; }
QPushButton#subtle[on="true"] { background: $accent; color: $on_accent; }
QPushButton#cross { background: transparent; border: 1px solid transparent; padding: 0; min-height: 24px; max-height: 24px; }
QPushButton#cross:hover { background: $error_bg; }
QPushButton#cross:focus { border: 1px solid $bottom; padding: 0; }
#keyboard { background: $layer; border-top: 1px solid $border; }
QPushButton#key { padding: 0 6px; min-height: 30px; }
QPushButton#key:checked { background: $accent; color: $on_accent; border-color: $accent; }
QPushButton#danger { background: transparent; border: 1px solid transparent; color: $danger; }
QPushButton#danger:hover { background: $error_bg; }
QPushButton#nav { text-align: left; padding: 8px 12px; }
QPushButton#nav:hover { background: $nav; }
QPushButton#nav:checked { background: $nav; font-weight: 600; }
QPushButton#nav:focus { border: 1px solid $bottom; }
QLineEdit, QComboBox { background: $control; border: 1px solid $stroke; border-bottom: 1px solid $bottom;
              border-radius: 4px; padding: 5px 10px; min-height: 20px; selection-background-color: $accent;
              selection-color: $on_accent; }
QLineEdit:hover, QComboBox:hover { background: $control_hover; }
QLineEdit:focus { border-bottom: 2px solid $accent; padding-bottom: 4px; }
QComboBox:focus { border-bottom: 2px solid $accent; padding-bottom: 4px; }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox::down-arrow { image: url("$chevron"); width: 12px; height: 12px; }
QComboBox QAbstractItemView, QMenu { background: $card; border: 1px solid $stroke; border-radius: 6px;
              padding: 4px; outline: none; selection-background-color: $nav; selection-color: $text; }
QMenu::item { padding: 7px 24px 7px 12px; border-radius: 4px; }
QMenu::item:selected { background: $nav; }
QTreeWidget { background: $card; border: 1px solid $border; border-radius: 6px; outline: none; padding: 4px; }
QTreeWidget::item { height: 28px; border-radius: 4px; }
QTreeWidget::item:hover { background: $control_hover; }
QTreeWidget::item:selected { background: $nav; color: $text; }
QHeaderView::section { background: $card; color: $muted; border: none; padding: 4px 6px; font-size: 12px; }
QProgressBar { background: $stroke; border: none; border-radius: 2px; max-height: 4px; }
QProgressBar::chunk { background: $accent; border-radius: 2px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle { background: $bottom; border-radius: 3px; min-height: 30px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QToolTip { background: $card; color: $text; border: 1px solid $stroke; padding: 4px; }
""")


def apply_theme(app: QApplication, choice):
    schemes = {"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}
    hints = app.styleHints()
    hints.setColorScheme(schemes.get(choice, Qt.ColorScheme.Unknown))
    dark = choice == "dark" or (choice != "light" and hints.colorScheme() == Qt.ColorScheme.Dark)
    C.update(DARK if dark else LIGHT)
    families = QFontDatabase.families()
    for family in ("Segoe UI Variable Text", "Segoe UI", "Inter"):
        if family in families:
            app.setFont(QFont(family))
            break
    # Las hojas de estilo de Qt solo admiten imágenes que estén en un fichero.
    chevron = config_dir() / f"flecha-{'oscuro' if dark else 'claro'}.svg"
    chevron.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><path d="M2 4l4 4 4-4" '
                       f'fill="none" stroke="{C["muted"]}" stroke-width="1.2"/></svg>', "utf-8")
    app.setStyleSheet(QSS.substitute(C, chevron=chevron.as_posix()))


# --- piezas ---

def label(text, name="", wrap=False):
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # nombres ajenos: nunca como HTML
    return widget


def button(text, name="", icon_name=None, on_click=None, tip=None):
    widget = QPushButton(text)
    widget.setObjectName(name)
    if icon_name:
        widget.setIcon(icon(icon_name, C["on_accent"] if name == "accent" else
                            C["danger"] if name == "danger" else None))
        widget.setIconSize(QSize(18, 18))
    if on_click:
        widget.clicked.connect(lambda *_: on_click())
    if tip:
        widget.setToolTip(tip)
        widget.setAccessibleName(tip)
    return widget


def card():
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(8)
    return frame, layout


def line():
    frame = QFrame()
    frame.setObjectName("line")
    frame.setFixedHeight(1)
    return frame


def pictures():
    place = QStandardPaths.StandardLocation.PicturesLocation
    return QStandardPaths.writableLocation(place) or str(Path.home())


def setting_row(title, hint, *controls):
    row = QWidget()
    row.setObjectName("plain")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 4, 0, 4)
    texts = QVBoxLayout()
    texts.setSpacing(1)
    texts.addWidget(label(title))
    if hint:
        texts.addWidget(label(hint, "muted", wrap=True))
    layout.addLayout(texts, 1)
    layout.addSpacing(16)
    for control in controls:
        layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


class Switch(QAbstractButton):
    """Interruptor como los de Ajustes de Windows 11."""

    def __init__(self, checked, on_toggle, name):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pos = float(checked)
        self._animation = QPropertyAnimation(self, b"position", self)
        self._animation.setDuration(120)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)
        self.toggled.connect(on_toggle)

    def sizeHint(self):
        return QSize(44, 24)

    def _animate(self, checked):
        self._animation.setEndValue(float(checked))
        self._animation.start()

    def _get(self):
        return self._pos

    def _set(self, value):
        self._pos = value
        self.update()

    position = Property(float, _get, _set)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(1 if self.isEnabled() else 0.4)
        track = QRectF(2, 2, 40, 20)
        if self.isChecked():
            painter.setBrush(QColor(C["accent"]))
            painter.setPen(Qt.PenStyle.NoPen)
        else:
            painter.setBrush(QColor(C["control"]))
            painter.setPen(QColor(C["bottom"]))
        painter.drawRoundedRect(track, 10, 10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(C["on_accent"] if self.isChecked() else C["muted"]))
        painter.drawEllipse(QRectF(6 + 20 * self._pos, 6, 12, 12))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor(C["text"]))
            painter.drawRoundedRect(QRectF(.5, .5, 43, 23), 11, 11)
