"""Cuánto suben a la red los demás programas de este equipo.

Con datos móviles basta uno (una copia en la nube, un antivirus que envía ficheros) para llenar la
subida, y entonces la imagen llega tarde y borrosa aunque Teledesko apenas gaste. Solo se mira el
contador de la tarjeta de red: ni qué programa es ni qué envía.
"""
import socket
import struct
import sys
import time

MIN_KBPS = 100       # por debajo de esto no estorban
HEADERS = 42         # bytes de Ethernet, IP y UDP que lleva cada paquete
MARGIN = 1.15        # lo que Teledesko gasta y no aparece en sus cuentas, como el cifrado del repetidor

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Row(ctypes.Structure):  # MIB_IFROW
        _fields_ = [("name", wintypes.WCHAR * 256), ("index", wintypes.DWORD), ("before", wintypes.DWORD * 4),
                    ("address", ctypes.c_ubyte * 8), ("middle", wintypes.DWORD * 9), ("sent", wintypes.DWORD),
                    ("after", wintypes.DWORD * 6), ("description", ctypes.c_ubyte * 256)]

    def sent_bytes():
        """Bytes enviados por la tarjeta que sale a internet, o None. Vuelve a cero cada 4 GB."""
        api, row = ctypes.windll.iphlpapi, _Row()
        index = wintypes.DWORD()
        address = struct.unpack("=I", socket.inet_aton("8.8.8.8"))[0]
        if api.GetBestInterface(wintypes.DWORD(address), ctypes.byref(index)):
            return None
        row.index = index.value
        return None if api.GetIfEntry(ctypes.byref(row)) else row.sent
else:
    def sent_bytes():
        """Bytes enviados por la tarjeta que sale a internet, o None."""
        try:
            with open("/proc/net/route") as routes:
                name = next(line.split()[0] for line in routes if line.split()[1] == "00000000")
            with open(f"/sys/class/net/{name}/statistics/tx_bytes") as counter:
                return int(counter.read()) % 2 ** 32
        except (OSError, StopIteration, ValueError, IndexError):
            return None


class Others:
    def __init__(self):
        self._last = self._when = None

    def read(self, own):
        """kbit/s que suben los demás desde la última vez, si son más que los de Teledesko; si no, 0.

        `own` son los bytes que ha enviado Teledesko en ese tiempo.
        """
        now, total = time.monotonic(), sent_bytes()
        last, when, self._last, self._when = self._last, self._when, total, now
        if total is None or last is None:
            return 0
        own *= MARGIN
        rest = (total - last) % 2 ** 32 - own
        rate = rest * 8 / 1000 / max(0.1, now - when)
        return round(rate) if rate >= MIN_KBPS and rest > own else 0
