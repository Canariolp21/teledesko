"""Punto de entrada de Teledesko:  python main.py"""
import logging
import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from teledesko import APP_NAME, inicio, servicio
from teledesko.config import Config
from teledesko.i18n import start_language, tr
from teledesko.registro import setup_log
from teledesko.ui.bandeja import OnlyOne
from teledesko.ui.carga import close_loading, show_loading
from teledesko.ui.idioma import translate_qt
from teledesko.ui.tema import app_icon


def main():
    if sys.platform == "win32" and sys.argv[1:] and sys.argv[1].startswith(servicio.WATCH):
        close_loading()
        return servicio.run(sys.argv[1:])  # no es la ventana, sino una parte del servicio
    heir = None
    if sys.platform == "win32" and sys.argv[1:2] == ["--relevo"]:
        from teledesko import relevo
        heir = relevo.Heir(sys.argv[2])  # antes que nada: dice dónde están los ajustes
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
    translate_qt(config["language"])
    hidden = inicio.TRAY_OPTION in sys.argv[1:]
    only = OnlyOne()
    if heir:
        from teledesko.ui import principal  # noqa: F401  lo que más tarda, antes de cortar la sesión
        from teledesko import internet  # noqa: F401
        session, visible = heir.take()
        hidden = not visible
    elif only.other(show=not hidden):
        close_loading()
        return 0
    only.listen()
    app.setQuitOnLastWindowClosed(False)  # sigue en la bandeja con la ventana cerrada
    if getattr(sys, "frozen", False) and not inicio.running_installed() and config["program"] != sys.executable:
        config["program"] = sys.executable
    inicio.own_program = config["program"]
    if hidden and not heir:
        close_loading()
    elif not hidden:
        hide_loading = show_loading(app, tr("raise_loading" if heir else "loading"))
    # Lo que más tarda se carga ya con la ventana de carga a la vista.
    from teledesko.ui.principal import MainWindow
    window = MainWindow(app, config, session if heir else None)
    only.sig_show.connect(window.bring_back)
    only.sig_quit.connect(window.quit)
    try:
        inicio.refresh()
    except OSError as exc:
        logging.warning("no se pudo revisar el inicio automático: %s", exc)
    if hidden:
        QTimer.singleShot(500, close_loading)  # si viene de otra copia, hasta que se vea el aviso de la sesión
        window.tray.when_missing(window.showMinimized)
    else:
        window.show()
        window.activateWindow()
        QTimer.singleShot(100, hide_loading)  # da tiempo a que la ventana se dibuje
    code = app.exec()
    if window.reopen:
        only.server.close()
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        os.startfile(window.reopen)  # también si está marcado para ejecutarse como administrador
    return code


if __name__ == "__main__":
    sys.exit(main())
