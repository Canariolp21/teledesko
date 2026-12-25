"""Teclado en pantalla para enviar teclas y combinaciones al equipo remoto."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ..i18n import tr
from .tema import button

COMBOS = [("key_task", "Ctrl+Shift+Esc", ["ctrl", "shift", "esc"]), ("key_win", "Win", ["cmd"]),
          ("key_tab", "Alt+Tab", ["alt", "tab"]), ("key_close", "Alt+F4", ["alt", "f4"]),
          ("key_desktop", "Win+D", ["cmd", "d"]), ("key_run", "Win+R", ["cmd", "r"])]
MODIFIERS = ("ctrl", "alt", "shift", "cmd")
ARROWS = {"left": "←", "up": "↑", "down": "↓", "right": "→"}
# Por idioma: cuatro filas de caracteres y las mismas con Mayús.
LAYOUTS = {
    "es": (("º1234567890'¡", "qwertyuiop`+", "asdfghjklñ´ç", "<zxcvbnm,.-"),
           ("ª!\"·$%&/()=?¿", "QWERTYUIOP^*", "ASDFGHJKLÑ¨Ç", ">ZXCVBNM;:_")),
    "pt": (("\\1234567890'«", "qwertyuiop+´", "asdfghjklçº~", "<zxcvbnm,.-"),
           ("|!\"#$%&/()=?»", "QWERTYUIOP*`", "ASDFGHJKLÇª^", ">ZXCVBNM;:_")),
    "en": (("`1234567890-=", "qwertyuiop[]\\", "asdfghjkl;'", "zxcvbnm,./"),
           ("~!@#$%^&*()_+", "QWERTYUIOP{}|", "ASDFGHJKL:\"", "ZXCVBNM<>?")),
}


class Keyboard(QWidget):
    """Ctrl, Alt, Mayús y Win se quedan pulsadas hasta la siguiente tecla."""
    output = Signal(object)
    unsupported = Signal()

    def __init__(self, language):
        super().__init__()
        self.setObjectName("keyboard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.held, self.chars = {}, []
        plain, shifted = LAYOUTS.get(language, LAYOUTS["en"])
        rows = QVBoxLayout()
        rows.setSpacing(4)

        def row(*items):
            line = QHBoxLayout()
            line.setSpacing(4)
            for item, stretch in items:
                line.addWidget(item, stretch)
            rows.addLayout(line)

        def chars(n):
            return [(self._char(a, b), 4) for a, b in zip(plain[n], shifted[n])]

        special = self._special
        row((special("esc", "Esc"), 5), *((special(f"f{n}", f"F{n}"), 4) for n in range(1, 13)))
        row(*chars(0), (special("backspace", "⌫"), 7))
        row((special("tab", "Tab"), 6), *chars(1), (special("enter", tr("k_enter")), 6))
        row((self._modifier("shift", tr("k_shift")), 7), *chars(2), (special("caps_lock", tr("k_caps")), 7))
        row((self._modifier("ctrl", "Ctrl"), 6), (self._modifier("cmd", "Win"), 5),
            (self._modifier("alt", "Alt"), 5), *chars(3), (special("space", tr("k_space")), 12))

        side = QGridLayout()
        side.setSpacing(4)
        for x in range(3):
            side.setColumnMinimumWidth(x, 62)
        for y, names in enumerate((("print_screen", "pause", "menu"), ("insert", "home", "page_up"),
                                   ("delete", "end", "page_down"), (None, "up", None),
                                   ("left", "down", "right"))):
            for x, name in enumerate(names):
                if name:
                    key = special(name, ARROWS.get(name) or tr("k_" + name))
                    key.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
                    side.addWidget(key, y, x)

        quick = QVBoxLayout()
        quick.setSpacing(4)
        for key, shortcut, keys in COMBOS:
            quick.addWidget(self._key(tr(key), lambda k=keys: self.output.emit(dict(t="combo", keys=k)), shortcut))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(14)
        layout.addStretch(1)
        layout.addLayout(rows, 30)
        layout.addLayout(side)
        layout.addLayout(quick)
        layout.addStretch(1)

    # --- teclas ---
    def _key(self, text, on_click, tip=None):
        key = button(text, "key", on_click=on_click, tip=tip)
        key.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # el teclado de verdad sigue escribiendo en el remoto
        key.setSizePolicy(QSizePolicy.Policy.Ignored if tip is None else QSizePolicy.Policy.Minimum,
                          QSizePolicy.Policy.Fixed)
        return key

    def _char(self, plain, shifted):
        key = self._key(self._shown(plain), lambda: self._press(plain, shifted))
        key.setAutoRepeat(True)
        self.chars.append((key, plain, shifted))
        return key

    @staticmethod
    def _shown(char):
        return "&&" if char == "&" else char

    def _special(self, name, text):
        key = self._key(text, lambda: self._press(name))
        key.setAutoRepeat(name in ("left", "right", "up", "down", "backspace", "delete", "space"))
        return key

    def _modifier(self, name, text):
        key = self._key(text, self._relabel)
        key.setCheckable(True)
        self.held[name] = key
        return key

    def _relabel(self):
        shift = self.held["shift"].isChecked()
        for key, plain, shifted in self.chars:
            key.setText(self._shown(shifted if shift else plain))

    def _press(self, name, shifted=None):
        held = [m for m in MODIFIERS if self.held[m].isChecked()]
        if shifted and held in ([], ["shift"]):
            self.output.emit(dict(t="text", s=shifted if held else name))
        elif name == "delete" and "ctrl" in held and "alt" in held:
            self.unsupported.emit()
        else:
            self.output.emit(dict(t="combo", keys=held + [name]))
        for key in self.held.values():
            key.setChecked(False)
        if held:
            self._relabel()
