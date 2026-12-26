"""Preferencias e identidad de este equipo, guardadas en un JSON del usuario."""
import json
import os
import platform
import secrets
import sys
import threading
from pathlib import Path

DEFAULTS = {
    "language": "", "theme": "auto", "internet": True,
    "ask": True, "allow_control": True, "allow_files": True, "clipboard": True,
    "fixed_salt": "", "fixed_secret": "", "recent": [], "quality": "balanced", "gpu": True,
    "agenda_lock": 10,  # minutos sin usarla; 0: no se bloquea sola
    "shots_folder": "",  # vacío: se pregunta en cada captura
    "wayland_token": "",  # para no volver a pedir permiso en Linux con Wayland
    "minimize_tray": True, "tray_told": False,  # si ya se ha avisado de que sigue en la bandeja
    "program": "",  # dónde está Teledesko.exe, para volver a él al quitar el servicio
    "port": 0, "internet_port": 0,  # 0: los habituales
}


def config_dir() -> Path:
    if os.environ.get("TELEDESKO_HOME"):
        return Path(os.environ["TELEDESKO_HOME"])
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "Teledesko"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Teledesko"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "teledesko"


def wayland() -> bool:
    """En Wayland la pantalla y el ratón se piden al escritorio: ver portal.py."""
    return sys.platform.startswith("linux") and (
        os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY")))


def new_id() -> str:
    return str(secrets.randbelow(900_000_000) + 100_000_000)


def new_password() -> str:
    # Sin caracteres que se confunden al dictarlos (0/o, 1/l/i).
    return "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))


class Config:
    def __init__(self):
        self.path = config_dir() / "config.json"
        self._lock = threading.Lock()
        self.data = dict(DEFAULTS)
        source = self.path
        if not source.exists():
            # La aplicación se llamaba PyDesk: conserva el ID y los ajustes de entonces.
            source = self.path.parent.with_name("PyDesk") / "config.json"
        try:
            stored = json.loads(source.read_text("utf-8"))
            if isinstance(stored, dict):
                self.data.update(stored)
        except (OSError, ValueError):
            pass
        fresh = not self.data.get("id")
        if fresh:
            self.data["id"] = new_id()
        if fresh or not self.path.exists():
            self.save()

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value
        self.save()

    def save(self):
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)

    @property
    def name(self) -> str:
        return platform.node() or "PC"

    def remember(self, address, name):
        rest = [r for r in self.data["recent"] if r["address"] != address]
        self["recent"] = [{"address": address, "name": name}] + rest[:7]
