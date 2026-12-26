"""El servicio que arranca Windows. No acepta conexiones: mantiene abierto el motor en la sesión visible."""
import logging
import os
import sys
import threading

from . import ENGINE, NAME, data_folder, win32

log = logging.getLogger("vigilante")
CHECK_SECONDS = 1
MAX_WAIT = 30  # entre intentos, si el motor falla una y otra vez
STOPPED, START_PENDING, STOP_PENDING, RUNNING = 1, 2, 3, 4
STOP, INTERROGATE, SHUTDOWN = 1, 4, 5


class Watcher:
    def __init__(self):
        self.stop = threading.Event()
        self.job = win32.make_job()
        self.process = self.session = None

    def run(self):
        wait, alive = CHECK_SECONDS, 0
        while not self.stop.wait(wait):
            wait = CHECK_SECONDS
            visible = win32.visible_session()
            if self.process:
                code = win32.exit_code(self.process)
                if code is None and visible == self.session:
                    alive += 1
                    continue
                log.info("motor cerrado (%s); sesión visible: %s", code, visible)
                self.close()
                if code is not None and alive < MAX_WAIT:
                    wait = MAX_WAIT / 3
            elif visible != win32.NO_SESSION:
                try:
                    self.process = win32.start_as_system([sys.executable, ENGINE], visible, self.job)
                    self.session, alive = visible, 0
                    log.info("motor abierto en la sesión %d", visible)
                except OSError as exc:
                    log.warning("no se pudo abrir el motor: %s", exc)
                    wait = MAX_WAIT / 3
        self.close()

    def close(self):
        if self.process:
            win32.kernel32.TerminateProcess(self.process, 0)
            win32.kernel32.CloseHandle(self.process)
            self.process = None


def main():
    os.environ["TELEDESKO_HOME"] = str(data_folder())
    from ..registro import setup_log
    setup_log("servicio.log")
    watcher = Watcher()
    status = win32.ServiceStatus(type=0x10, state=START_PENDING)
    handle = None

    def report(state):
        status.state = state
        status.accepts = 0x1 | 0x4 if state == RUNNING else 0  # admite parar y avisa al apagar
        win32.advapi32.SetServiceStatus(handle, win32.byref(status))

    def control(code, _event, _data, _context):
        if code in (STOP, SHUTDOWN):
            report(STOP_PENDING)
            watcher.stop.set()
        elif code != INTERROGATE:
            return 120  # no se atiende
        return 0

    def service_main(_count, _arguments):
        nonlocal handle
        handle = win32.advapi32.RegisterServiceCtrlHandlerExW(NAME, handler, None)
        report(RUNNING)
        try:
            watcher.run()
        except Exception:
            log.exception("el servicio ha fallado")
            os._exit(1)  # sin avisar de que ha parado: así Windows lo vuelve a arrancar
        report(STOPPED)

    handler, entry = win32.Handler(control), win32.ServiceMain(service_main)
    table = (win32.TableEntry * 2)(win32.TableEntry(NAME, entry), win32.TableEntry(None, win32.ServiceMain(0)))
    win32.check(win32.advapi32.StartServiceCtrlDispatcherW(table))
    return 0
