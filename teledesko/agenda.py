"""Agenda de conexiones, cifrada con una contraseña maestra que solo conoce el usuario.

El fichero entero (nombres, direcciones y contraseñas) va con AES-256-GCM. La clave sale de la
contraseña maestra con Argon2id, que hace muy lento probar contraseñas si alguien copia el
fichero. La maestra no se guarda en ningún sitio: si se olvida, el contenido no se recupera.
"""
import base64
import json
import os
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from .config import config_dir

HEADER = b"teledesko agenda 1"  # si cambian los parámetros de abajo, cambia el número
MEMORY, ITERATIONS, LANES = 128 * 1024, 3, 4  # 128 MB por intento
FIELDS = ("name", "address", "password")


class WrongPassword(Exception):
    pass


def _derive(password, salt):
    return Argon2id(salt=salt, length=32, iterations=ITERATIONS, lanes=LANES,
                    memory_cost=MEMORY).derive(password.encode("utf-8"))


class Agenda:
    def __init__(self):
        self.path = config_dir() / "agenda.json"
        self._key = self._salt = None
        self.contacts = []

    @property
    def exists(self):
        return self.path.exists()

    @property
    def unlocked(self):
        return self._key is not None

    def create(self, password):
        """Crea la agenda, o cambia la contraseña maestra si ya está abierta."""
        if self.exists and not self.unlocked:
            raise RuntimeError("la agenda está bloqueada")
        salt = secrets.token_bytes(16)
        self._write(_derive(password, salt), salt, self.contacts)

    def unlock(self, password):
        try:
            stored = json.loads(self.path.read_text("utf-8"))
            salt, data = (base64.b64decode(stored[k], validate=True) for k in ("salt", "data"))
            key = _derive(password, salt)
            plain = AESGCM(key).decrypt(data[:12], data[12:], HEADER + salt)
        except (InvalidTag, OSError, ValueError, KeyError, TypeError) as exc:
            raise WrongPassword from exc
        self.contacts = json.loads(plain)
        self._key, self._salt = key, salt

    def lock(self):
        self._key = self._salt = None
        self.contacts = []

    def erase(self):
        self.lock()
        self.path.unlink(missing_ok=True)

    def put(self, contact, old=None):
        """Añade `contact` o, si se indica, sustituye a `old`."""
        contact = {field: contact[field] for field in FIELDS}
        rest = [c for c in self.contacts if c is not old]
        self._save(sorted([*rest, contact], key=lambda c: c["name"].casefold()))

    def remove(self, contact):
        self._save([c for c in self.contacts if c is not contact])

    def _save(self, contacts):
        if not self.unlocked:
            raise RuntimeError("la agenda está bloqueada")
        self._write(self._key, self._salt, contacts)

    def _write(self, key, salt, contacts):
        nonce = secrets.token_bytes(12)
        data = nonce + AESGCM(key).encrypt(nonce, json.dumps(contacts).encode(), HEADER + salt)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump({"salt": base64.b64encode(salt).decode(), "data": base64.b64encode(data).decode()}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)
        # Solo se da por bueno lo que ya está en el disco.
        self._key, self._salt, self.contacts = key, salt, contacts
