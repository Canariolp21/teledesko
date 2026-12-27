"""Canal cifrado entre dos equipos.

Entrada con contraseña (`client_handshake` / `host_handshake`)
    La contraseña nunca viaja. SPAKE2 impide que quien intercepte la conexión, incluidos
    los repetidores de internet, la lea o pruebe contraseñas después sin conexión. La clave
    se combina con ML-KEM-768, que resiste a futuros ordenadores cuánticos.

Conexiones añadidas (`attach_client`)
    El canal de ficheros y la reconexión tras un corte demuestran el secreto de la sesión
    ya abierta y negocian claves nuevas con X25519.

Todo lo posterior va con AES-256-GCM: una clave por sentido y un contador como nonce, de
modo que un mensaje alterado, repetido, borrado o reordenado cierra la conexión.
"""
import hashlib
import hmac
import json
import re
import socket
import struct
import threading

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey, MLKEM768PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from spake2 import SPAKE2_A, SPAKE2_B, SPAKEError

from . import VERSION

APP = "teledesko"
PROTOCOL = 2
MAX_HELLO = 8192
MAX_FRAME = 16 * 1024 * 1024
HANDSHAKE_TIMEOUT = 12
IDLE_TIMEOUT = 12  # hay un latido cada 2 s


class ChannelError(Exception):
    """Fallo de conexión. `code` es una clave de traducción; con "err_version", `detail` es la versión del otro."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code} {detail}".strip())
        self.code, self.detail = code, detail


def derive_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1,
                          maxmem=64 * 1024 * 1024, dklen=32)


def recv_exact(sock, size):
    data = bytearray(size)
    view, got = memoryview(data), 0
    while got < size:
        n = sock.recv_into(view[got:])
        if not n:
            raise ChannelError("err_closed")
        got += n
    return data


def clean_name(name) -> str:
    """Nombre ajeno apto para mostrar: sin caracteres de control ni de dirección de texto."""
    return "".join(c for c in str(name or "") if c.isprintable())[:64] or "?"


def send_plain(sock, obj) -> bytes:
    raw = json.dumps(obj).encode()
    sock.sendall(struct.pack(">I", len(raw)) + raw)
    return raw


def recv_plain(sock):
    size, = struct.unpack(">I", recv_exact(sock, 4))
    if size > MAX_HELLO:
        raise ChannelError("err_protocol")
    raw = recv_exact(sock, size)
    try:
        obj = json.loads(raw)
    except ValueError:
        obj = None
    if not isinstance(obj, dict):
        raise ChannelError("err_protocol")
    return obj, bytes(raw)


class Channel:
    """Mensajes cifrados sobre un socket: un byte de tipo y el contenido."""

    def __init__(self, sock, keys, is_host, peer=None, idle=IDLE_TIMEOUT):
        self.sock, self.peer = sock, peer or {}
        self.session_id, self.secret = keys.session_id, keys.secret
        send, recv = (keys.host, keys.client) if is_host else (keys.client, keys.host)
        self._tx, self._rx = AESGCM(send), AESGCM(recv)
        self._ntx = self._nrx = 0
        self._lock = threading.Lock()
        self.closed = False
        sock.settimeout(idle)

    def send(self, kind: bytes, payload):
        with self._lock:
            if self.closed:
                raise ChannelError("err_closed")
            box = self._tx.encrypt(self._ntx.to_bytes(12, "big"), b"".join((kind, payload)), None)
            self._ntx += 1
            try:
                self.sock.sendall(b"".join((struct.pack(">I", len(box)), box)))
            except OSError as exc:
                self.close()
                raise ChannelError("err_closed") from exc

    def send_json(self, **message):
        self.send(b"J", json.dumps(message, separators=(",", ":")).encode())

    def recv(self):
        """Devuelve (tipo, contenido); el contenido es una vista de memoria."""
        try:
            size, = struct.unpack(">I", recv_exact(self.sock, 4))
            if not 17 <= size <= MAX_FRAME:
                raise ChannelError("err_protocol")
            box = recv_exact(self.sock, size)
            data = self._rx.decrypt(self._nrx.to_bytes(12, "big"), box, None)
        except InvalidTag as exc:
            raise ChannelError("err_protocol") from exc
        except OSError as exc:
            raise ChannelError("err_closed") from exc
        self._nrx += 1
        return data[:1], memoryview(data)[1:]

    def close(self, bye=None):
        """Con `bye` avisa antes de que el final es voluntario y no hay que reconectar."""
        if bye and not self.closed:
            notice = threading.Thread(target=self._say_bye, args=(bye,), daemon=True)
            notice.start()
            notice.join(0.5)  # si la red no responde, no se espera más
        self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()

    def _say_bye(self, reason):
        try:
            self.send_json(t="bye", reason=reason)
        except ChannelError:
            pass


class Keys:
    def __init__(self, shared, *transcript):
        info = b"teledesko-v2" + b"".join(hashlib.sha256(part).digest() for part in transcript)
        out = HKDF(SHA256(), 176, None, info).derive(shared)
        self.client, self.host = out[:32], out[32:64]
        self.client_proof = hmac.digest(out[64:96], b"client", "sha256").hex()
        self.host_proof = hmac.digest(out[96:128], b"host", "sha256").hex()
        self.secret, self.session_id = out[128:160], out[160:].hex()


class LostChannel:
    """Lo que queda de una sesión abierta en otra copia de Teledesko: sirve para que el otro equipo la recupere."""
    closed = True

    def __init__(self, session_id, secret, peer):
        self.session_id, self.secret, self.peer = session_id, secret, peer

    def send(self, *_):
        raise ChannelError("err_closed")

    def send_json(self, **_):
        raise ChannelError("err_closed")

    def recv(self):
        raise ChannelError("err_closed")

    def close(self, bye=None):
        pass


def _same(received, expected):
    return hmac.compare_digest(str(received).encode(), expected.encode())


class _Guard:
    """Convierte los fallos de una negociación en ChannelError y cierra el socket."""

    def __init__(self, sock):
        self.sock = sock

    def __enter__(self):
        self.sock.settimeout(HANDSHAKE_TIMEOUT)

    def __exit__(self, _, exc, __):
        if exc is None:
            return
        self.sock.close()
        if isinstance(exc, OSError):
            raise ChannelError("err_closed") from exc
        if isinstance(exc, (KeyError, ValueError, TypeError, AssertionError, SPAKEError)):
            raise ChannelError("err_protocol") from exc


def _version_of(message):
    """Versión que dice tener el otro equipo, o "" si no la dice o no parece una versión."""
    text = str(message.get("ver", ""))
    return text if re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,3}", text, re.ASCII) else ""


def _check_reply(reply):
    if reply.get("error"):
        raise ChannelError(str(reply["error"]), _version_of(reply))
    return reply


def _check_version(hello):
    """Los dos equipos deben tener exactamente la misma versión."""
    if hello.get("v") != PROTOCOL or hello.get("ver") != VERSION:
        raise ChannelError("err_version", _version_of(hello))


# --- lado cliente ---

def client_handshake(sock, password: str, name: str, expect_id=None) -> Channel:
    with _Guard(sock):
        kem = MLKEM768PrivateKey.generate()
        hello_c = send_plain(sock, {"app": APP, "v": PROTOCOL, "ver": VERSION, "name": name,
                                    "kem": kem.public_key().public_bytes_raw().hex()})
        hello, hello_h = recv_plain(sock)
        _check_version(_check_reply(hello))
        if expect_id and hello.get("id") != expect_id:
            raise ChannelError("err_not_found")
        spake = SPAKE2_A(derive_password(password, bytes.fromhex(hello["salt"])))
        mine = spake.start()
        shared = spake.finish(bytes.fromhex(hello["spake"])) + kem.decapsulate(bytes.fromhex(hello["kem"]))
        keys = Keys(shared, hello_c, hello_h)
        send_plain(sock, {"spake": mine.hex(), "proof": keys.client_proof})
        reply, _ = recv_plain(sock)
        if not _same(_check_reply(reply)["proof"], keys.host_proof):
            raise ChannelError("err_auth")
        return Channel(sock, keys, False, {"id": str(hello.get("id", "")), "name": clean_name(hello.get("name"))})


def attach_client(sock, session: Channel, kind: str) -> Channel:
    """Abre otra conexión de la misma sesión: kind es "files" o "resume"."""
    with _Guard(sock):
        key = X25519PrivateKey.generate()
        hello_c = send_plain(sock, {"app": APP, "v": PROTOCOL, "ver": VERSION, "attach": session.session_id,
                                    "kind": kind, "x": key.public_key().public_bytes_raw().hex()})
        hello, hello_h = recv_plain(sock)
        _check_version(_check_reply(hello))
        shared = key.exchange(X25519PublicKey.from_public_bytes(bytes.fromhex(hello["x"])))
        keys = Keys(shared + session.secret, hello_c, hello_h)
        send_plain(sock, {"proof": keys.client_proof})
        reply, _ = recv_plain(sock)
        if not _same(_check_reply(reply)["proof"], keys.host_proof):
            raise ChannelError("err_auth")
        return Channel(sock, keys, False, session.peer, None if kind == "files" else IDLE_TIMEOUT)


# --- lado anfitrión ---

def host_handshake(sock, secret: bytes, salt: bytes, my_id: str, name: str, find_secret):
    """Atiende una conexión. Devuelve (canal, None) o, si se añade a una sesión, (canal, kind).

    `find_secret(session_id)` da el secreto de la sesión abierta o None. Lanza
    ChannelError("err_auth") solo cuando alguien ha probado una contraseña incorrecta.
    """
    with _Guard(sock):
        hello, hello_c = recv_plain(sock)
        if hello.get("app") != APP:
            raise ChannelError("err_protocol")
        try:
            _check_version(hello)
        except ChannelError:
            send_plain(sock, {"error": "err_version", "ver": VERSION})
            raise
        if "attach" in hello:
            return _host_attach(sock, hello, hello_c, find_secret)
        pq_secret, pq_box = MLKEM768PublicKey.from_public_bytes(bytes.fromhex(hello["kem"])).encapsulate()
        spake = SPAKE2_B(secret)
        hello_h = send_plain(sock, {"v": PROTOCOL, "ver": VERSION, "id": my_id, "name": name, "salt": salt.hex(),
                                    "spake": spake.start().hex(), "kem": pq_box.hex()})
        answer, _ = recv_plain(sock)
        keys = Keys(spake.finish(bytes.fromhex(answer["spake"])) + pq_secret, hello_c, hello_h)
        # El anfitrión no revela nada hasta que el cliente demuestra la contraseña:
        # cada conexión permite probar una sola.
        if not _same(answer["proof"], keys.client_proof):
            send_plain(sock, {"error": "err_auth"})
            raise ChannelError("err_auth")
        send_plain(sock, {"proof": keys.host_proof})
        return Channel(sock, keys, True, {"name": clean_name(hello.get("name"))}), None


def _host_attach(sock, hello, hello_c, find_secret):
    kind = hello.get("kind")
    secret = find_secret(str(hello["attach"]))
    if secret is None or kind not in ("files", "resume"):
        send_plain(sock, {"error": "err_expired"})
        raise ChannelError("err_expired")
    key = X25519PrivateKey.generate()
    shared = key.exchange(X25519PublicKey.from_public_bytes(bytes.fromhex(hello["x"])))
    hello_h = send_plain(sock, {"v": PROTOCOL, "ver": VERSION, "x": key.public_key().public_bytes_raw().hex()})
    keys = Keys(shared + secret, hello_c, hello_h)
    answer, _ = recv_plain(sock)
    if not _same(answer["proof"], keys.client_proof):
        raise ChannelError("err_expired")
    send_plain(sock, {"proof": keys.host_proof})
    return Channel(sock, keys, True, None, None if kind == "files" else IDLE_TIMEOUT), kind
