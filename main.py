"""Punto de entrada de Teledesko:  python main.py"""
import logging
import logging.handlers
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from teledesko import APP_NAME, VERSION
from teledesko.config import Config, config_dir
from teledesko.i18n import start_language, tr
from teledesko.ui.carga import show_loading
from teledesko.ui.tema import app_icon


def setup_log():
    """El .exe no tiene consola: los avisos se guardan en un fichero."""
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handlers = [logging.handlers.RotatingFileHandler(
        folder / "teledesko.log", maxBytes=500_000, backupCount=1, encoding="utf-8")]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(name)s: %(message)s")
    sys.excepthook = lambda *exc: logging.getLogger("error").critical("fallo inesperado", exc_info=exc)
    logging.info("%s %s en %s", APP_NAME, VERSION, sys.platform)


def main():
    setup_log()
    if sys.platform == "win32":
        import ctypes
        # Sin esto, la barra de tareas mostraría el icono de Python.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Teledesko.App")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setDesktopFileName("teledesko")  # en Linux, enlaza la ventana con su icono del menú
    app.setWindowIcon(app_icon())
    config = Config()
    start_language(config)
    hide_loading = show_loading(app, tr("loading"))
    # Lo que más tarda se carga ya con la ventana de carga a la vista.
    from teledesko.ui.principal import MainWindow
    window = MainWindow(app, config)
    window.show()
    window.activateWindow()
    QTimer.singleShot(100, hide_loading)  # da tiempo a que la ventana se dibuje
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
