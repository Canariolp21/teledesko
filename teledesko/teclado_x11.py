"""Teclado para equipos Linux con X11.

El de pynput envía los caracteres directamente a la ventana (XSendEvent), y muchos programas, como
xterm, no los aceptan. Aquí se pulsan las teclas como si fueran del teclado real, con XTEST.
"""
import time

from Xlib import X, display
from Xlib.ext import xtest
from pynput.keyboard import Key, KeyCode
from pynput._util.xorg_keysyms import CHARS, SYMBOLS

SHIFT, ALTGR = 0xFFE1, 0xFE03
REUSE_SECONDS = 0.15  # lo que tardan los programas en leer una tecla antes de poder cambiarla


def has_case(char):
    return char.lower() != char.upper() and len(char.lower()) == len(char.upper()) == 1


def keysyms(key):
    """Códigos X11 de una tecla de pynput. Un carácter puede tener dos: el antiguo y el de Unicode."""
    code = getattr(key, "value", key)
    if code.vk is not None:
        return [code.vk]
    number = ord(code.char)
    if 0x20 <= number <= 0xFF:
        return [number]
    named = SYMBOLS.get(CHARS.get(code.char), (None,))[0]
    return [k for k in (named, 0x01000000 | number) if k]


class Keyboard:
    def __init__(self):
        self.display = display.Display()
        self.first = self.display.display.info.min_keycode
        self.last = self.display.display.info.max_keycode
        self.held = {}      # tecla: código físico pulsado
        self.borrowed = {}  # códigos físicos libres que se usan para otros caracteres: último uso
        self._refresh()

    def _refresh(self):
        """La distribución del teclado puede cambiar en cualquier momento."""
        self.map = [list(row) for row in self.display.get_keyboard_mapping(
            self.first, self.last - self.first + 1)]
        self.state = self.display.screen().root.query_pointer().mask
        self.group = self.state >> 13 & 3
        # Con varias distribuciones cargadas no se sabe qué columnas son las de AltGr: no se usa.
        several = any(len(row) > 3 and any(row[2:4]) and row[2:4] != row[:2] for row in self.map)
        self.altgr = None if several else self._find([ALTGR], 1)

    def _find(self, codes, levels=4):
        """(código físico, nivel) en la distribución activa, o None si no está.

        Niveles: 0 la tecla sola, 1 con Mayús, 2 con AltGr y 3 con las dos.
        """
        group = self.group if self.group < 2 else 0
        for level, column in enumerate((2 * group, 2 * group + 1, 2 * group + 4, 2 * group + 5)[:levels]):
            for index, row in enumerate(self.map):
                if len(row) > column and row[column] in codes:
                    return self.first + index, level
        return None

    def _borrow(self, key):
        """Asigna a una tecla sin uso un carácter que no está en la distribución."""
        free = [self.first + n for n, row in enumerate(self.map) if not any(row)]
        if free:
            keycode = free[-1]
        else:
            idle = [k for k in self.borrowed if k not in self.held.values()]
            if not idle:
                raise ValueError("no quedan teclas libres")
            keycode = min(idle, key=self.borrowed.get)
            # Si se cambiara antes de que el programa la lea, saldría el carácter nuevo.
            time.sleep(max(0, self.borrowed[keycode] + REUSE_SECONDS - time.monotonic()))
        char = getattr(key, "char", None)
        if char and has_case(char):
            pair = [keysyms(KeyCode.from_char(c))[-1] for c in (char.lower(), char.upper())]
        else:
            pair = [keysyms(key)[-1]] * 2
        row = (pair * len(self.map[0]))[:len(self.map[0])]
        self.map[keycode - self.first] = row
        self.display.change_keyboard_mapping(keycode, [row])
        self.display.sync()
        self.borrowed[keycode] = time.monotonic()
        return keycode, int(bool(char) and has_case(char) and char == char.upper())

    def _locate(self, key):
        found = self._find(keysyms(key), 4 if self.altgr else 2) or self._borrow(key)
        return found

    def _send(self, keycode, down):
        xtest.fake_input(self.display, X.KeyPress if down else X.KeyRelease, keycode)
        if keycode in self.borrowed:
            self.borrowed[keycode] = time.monotonic()

    def press(self, key):
        self._refresh()
        # Mayús, si hace falta, ya llega aparte como otra tecla pulsada.
        self.held[key] = self._locate(key)[0]
        self._send(self.held[key], True)
        self.display.sync()

    def release(self, key):
        keycode = self.held.pop(key, None)
        if keycode is not None:
            self._send(keycode, False)
            self.display.sync()

    def type(self, text):
        self._refresh()
        special = {"\n": Key.enter, "\r": Key.enter, "\t": Key.tab}
        shift = self._find([SHIFT], 1)
        for char in text:
            keycode, level = self._locate(special.get(char) or KeyCode.from_char(char))
            if self.state & X.LockMask and level < 2 and has_case(char):
                level = 1 - level  # con Bloq Mayús activo, las letras salen al revés
            modifiers = [m[0] for m, on in ((shift, level & 1), (self.altgr, level & 2)) if m and on]
            for modifier in modifiers:
                self._send(modifier, True)
            self._send(keycode, True)
            self._send(keycode, False)
            for modifier in reversed(modifiers):
                self._send(modifier, False)
        self.display.sync()
