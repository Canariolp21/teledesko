"""Registro en un fichero: el .exe no tiene consola."""
import logging
import logging.handlers
import sys

from . import APP_NAME, VERSION
from .config import config_dir


def setup_log(name="teledesko.log"):
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handlers = [logging.handlers.RotatingFileHandler(
        folder / name, maxBytes=500_000, backupCount=1, encoding="utf-8")]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(name)s: %(message)s")
    sys.excepthook = lambda *exc: logging.getLogger("error").critical("fallo inesperado", exc_info=exc)
    logging.info("%s %s en %s", APP_NAME, VERSION, sys.platform)
