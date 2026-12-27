"""Aplica en este equipo el ratón y el teclado que llegan del equipo remoto."""
import sys
from collections import deque

from .config import wayland
from .delante import front, show_desktop

if wayland():  # pynput no funciona ahí
    from .portal import BUTTON_CODES as BUTTONS, KEY_CODES as KEYS, Keyboard, Mouse, keysym as char_key
else:
    from pynput.keyboard import Key, KeyCode
    from pynput.mouse import Button, Controller as Mouse

    if sys.platform.startswith("linux"):
        from .teclado_x11 import Keyboard
    else:
        from pynput.keyboard import Controller as Keyboard

    BUTTONS = {"left": Button.left, "right": Button.right, "middle": Button.middle}
    KEYS = {name: getattr(Key, name) for name in (
        "enter esc tab backspace delete insert home end page_up page_down left right up down "
        "space menu print_screen pause caps_lock num_lock scroll_lock "
        "f1 f2 f3 f4 f5 f6 f7 f8 f9 f10 f11 f12 ctrl shift alt cmd").split() if hasattr(Key, name)}
    char_key = KeyCode.from_char


def absolute(value, start, size):
    """Coordenada de 0 a 65535 que pide SendInput; Windows hace la cuenta inversa y redondea hacia abajo."""
    return ((value - start) * 2 + 1) * 65536 // (2 * size)


def send_move(x, y):
    """Mueve el puntero en Windows como lo haría un ratón de verdad. Con SetCursorPos, Windows no se
    entera de que hay un ratón en uso y puede dejarlo oculto, por ejemplo después de tocar la pantalla."""
    from ctypes import byref, sizeof, windll
    from pynput._util.win32 import INPUT, MOUSEINPUT, INPUT_union, SendInput
    left, top, width, height = map(windll.user32.GetSystemMetrics, (76, 77, 78, 79))  # todas las pantallas
    move, all_screens, is_absolute = 0x0001, 0x4000, 0x8000
    event = INPUT(type=INPUT.MOUSE, value=INPUT_union(mi=MOUSEINPUT(
        dx=absolute(x, left, width), dy=absolute(y, top, height), dwFlags=move | all_screens | is_absolute)))
    return SendInput(1, byref(event), sizeof(INPUT)) == 1


class InputInjector:
    def __init__(self, type_text=None):
        self.mouse, self.keyboard = Mouse(), Keyboard()
        self.type_text = type_text
        self.keys_down, self.buttons_down = {}, set()
        self.front = front()
        self._lost = set()  # lo que se ha soltado mientras Windows no dejaba controlar
        self._placed = deque(maxlen=16)  # últimas posiciones pedidas desde el otro equipo

    def handle(self, msg, monitor):
        kind = msg["t"]
        if self._lost and not self.front.blocked():
            self._release_lost()
        if kind == "move":
            self._move(msg, monitor)
        elif kind == "button":
            self._move(msg, monitor)
            button = BUTTONS[msg["b"]]
            if msg["down"]:
                self.buttons_down.add(button)
                self.mouse.press(button)
            else:
                self.buttons_down.discard(button)
                self._up(self.mouse, button)
        elif kind == "wheel":
            clamp = lambda v: max(-20, min(20, int(v)))
            self.mouse.scroll(clamp(msg["dx"]), clamp(msg["dy"]))
        elif kind == "key":
            self._key(str(msg["k"]), bool(msg["down"]))
        elif kind == "text":
            self._text(str(msg["s"])[:4096])
        elif kind == "combo":
            if msg["keys"] == ["cmd", "d"] and self.front.blocked():
                return show_desktop()  # las teclas no llegarían
            keys = [self._resolve(str(k)) for k in msg["keys"][:5]]
            for key in keys:
                self.keyboard.press(key)
            for key in reversed(keys):
                self._up(self.keyboard, key)
        elif kind == "release":
            self.release_all()

    def _move(self, msg, monitor):
        x, y = (min(1.0, max(0.0, float(msg[k]))) for k in "xy")
        x = monitor["left"] + round(x * (monitor["width"] - 1))
        y = monitor["top"] + round(y * (monitor["height"] - 1))
        self._placed.append((x, y))
        if sys.platform != "win32" or not send_move(x, y):
            self.mouse.position = x, y

    def placed(self, x, y):
        """Si el puntero está donde lo ha llevado quien controla, y no donde lo ha movido alguien aquí."""
        if any(abs(x - a) <= 2 and abs(y - b) <= 2 for a, b in list(self._placed)):
            return True
        self._placed.clear()
        return False

    @staticmethod
    def _resolve(name):
        if name in KEYS:
            return KEYS[name]
        if len(name) != 1:
            raise ValueError("tecla desconocida")
        return char_key(name)

    def _key(self, name, down):
        key = self._resolve(name)
        if down:
            self.keys_down[name] = key
            self.keyboard.press(key)
        elif self.keys_down.pop(name, None) is not None:
            self._up(self.keyboard, key)

    def _up(self, device, item):
        """Si Windows descarta esto, se quedaría pulsado: se repite cuando vuelva a dejar."""
        device.release(item)
        if self.front.blocked():
            self._lost.add((device, item))

    def _release_lost(self):
        lost, self._lost = self._lost, set()
        for device, item in lost:
            device.release(item)

    def _text(self, text):
        # El carácter ya viene formado (mayúsculas, acentos, AltGr): se sueltan los
        # modificadores para que no lo alteren. Alt va antes que Ctrl para que Windows
        # no abra el menú de la ventana, y solo Mayús se vuelve a pulsar.
        for name in ("alt", "ctrl", "cmd"):
            self._key(name, False)
        shift = self.keys_down.get("shift")
        if shift:
            self.keyboard.release(shift)
        try:
            if self.type_text:
                self.type_text(text, self.keyboard.type)
            else:
                self.keyboard.type(text)
        finally:
            if shift:
                self.keyboard.press(shift)

    def release_all(self):
        for key in self.keys_down.values():
            self._up(self.keyboard, key)
        for button in self.buttons_down:
            self._up(self.mouse, button)
        self.keys_down.clear()
        self.buttons_down.clear()
