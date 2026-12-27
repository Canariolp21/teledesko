"""Formas de llegar a otro equipo: directa, por la red local o por internet."""
import ipaddress
import json
import re
import socket
import threading
import time

from . import DIRECT_PORT, DISCOVERY_PORT
from .canal import ChannelError, clean_name

CONNECT_TIMEOUT = 8


def split_address(text, default_port):
    text = text.strip()
    host, sep, port = text.rpartition(":")
    if sep and port.isdigit() and ":" not in host and 0 < int(port) < 65536:
        return host, int(port)
    return text, default_port


def normalize_id(text):
    """Devuelve los 9 dígitos si el texto es un ID ("123 456 789"), si no None."""
    digits = re.sub(r"[\s-]", "", text)
    return digits if re.fullmatch(r"\d{9}", digits) else None


def tune(sock):
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return sock


def connect_tcp(host, port):
    try:
        return tune(socket.create_connection((host, port), CONNECT_TIMEOUT))
    except (OSError, UnicodeError) as exc:
        raise ChannelError("err_unreachable") from exc


def local_ip():
    """IP de la interfaz principal (no envía ningún paquete)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


# --- Descubrimiento en red local (UDP) ---

def broadcast_targets():
    targets = {"255.255.255.255", "127.0.0.1"}
    ip = local_ip()
    if not ip.startswith("127."):
        targets.add(ip.rsplit(".", 1)[0] + ".255")
    return targets


def discover(my_id, wait=1.2, only=None):
    """Pregunta quién hay en la red local. Con `only`, para al encontrar ese ID."""
    found, deadline = {}, time.monotonic() + wait
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        query = json.dumps({"app": "teledesko", "q": only or "*"}).encode()
        for target in broadcast_targets():
            try:
                s.sendto(query, (target, DISCOVERY_PORT))
            except OSError:
                pass
        while (left := deadline - time.monotonic()) > 0:
            s.settimeout(left)
            try:
                data, addr = s.recvfrom(1024)
                info = json.loads(data)
                peer = {"id": str(info["id"])[:9], "name": clean_name(info["name"]),
                        "host": addr[0], "port": int(info["port"])}
            except TimeoutError:
                break
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if peer["id"] == my_id or (only and peer["id"] != only):
                continue
            found.setdefault(peer["id"], peer)
            if only:
                break
    return list(found.values())


class DiscoveryResponder(threading.Thread):
    def __init__(self, get_id, name, get_port):
        super().__init__(daemon=True)
        self.get_id, self.name_, self.get_port = get_id, name, get_port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("", DISCOVERY_PORT))

    def run(self):
        while True:
            try:
                data, addr = self.sock.recvfrom(512)
            except ConnectionResetError:
                continue  # Windows avisa así de un destino UDP que ya no escucha
            except OSError:
                return
            if not is_local(addr[0]):
                continue
            try:
                msg = json.loads(data)
                if msg["app"] == "teledesko" and msg["q"] in ("*", self.get_id()):
                    self.sock.sendto(json.dumps({
                        "id": self.get_id(), "name": self.name_, "port": self.get_port()}).encode(), addr)
            except (OSError, ValueError, KeyError, TypeError):
                pass

    def stop(self):
        self.sock.close()


def is_local(address):
    """Red local, este equipo o una VPN; nunca una dirección pública de internet."""
    try:
        return not ipaddress.ip_address(address).is_global
    except ValueError:
        return False


class TcpLink:
    """Camino directo hasta un equipo, por el que se pueden abrir varias conexiones."""

    def __init__(self, host, port, route, peer_id=None):
        self.address, self.kind, self.peer_id = (host, port), route, peer_id
        self.socket = connect_tcp(host, port)

    def open(self):
        return connect_tcp(*self.address)

    def route(self):
        return self.kind

    def delays(self):
        return []  # solo se sabe por internet

    def own_addresses(self):
        return []


def open_link(target, my_id, internet_port=0):
    """Llega a un ID o dirección. El resultado tiene socket, open(), route() y peer_id."""
    peer_id = normalize_id(target)
    if not peer_id:
        host, port = split_address(target, DIRECT_PORT)
        if not host:
            raise ChannelError("err_address")
        return TcpLink(host, port, "direct")
    if peer_id == my_id:
        raise ChannelError("err_self")
    for peer in discover(my_id, only=peer_id):
        try:
            return TcpLink(peer["host"], peer["port"], "lan", peer_id)
        except ChannelError:
            pass
    from . import internet  # carga una biblioteca nativa: solo cuando hace falta
    return internet.connect(peer_id, internet_port)
