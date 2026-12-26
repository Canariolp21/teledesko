"""Servicio de Windows: permite controlar el equipo aunque nadie haya iniciado sesión.

Son tres piezas, todas de la misma aplicación con distinta opción:
- el vigilante (--servicio) lo arranca Windows y abre el motor en la sesión que se ve en la pantalla;
- el motor (--servicio-motor) es quien acepta las conexiones, con los permisos del sistema;
- Teledesko, el de siempre, deja de aceptarlas: enseña los avisos del motor y responde por la persona.

El sistema solo ejecuta la copia guardada en Archivos de programa y solo lee los ajustes que hay a su
lado, y ahí no se puede escribir sin permiso de administrador (instalar.py).
"""
import sys
from pathlib import Path

NAME, PROGRAM = "Teledesko", "Teledesko.exe"
WATCH, ENGINE, INSTALL, SETTINGS, REMOVE = (
    "--servicio", "--servicio-motor", "--servicio-activar", "--servicio-ajustes", "--servicio-quitar")
# Lo que decide quién entra: con el servicio activo, cambiarlo pide permiso de administrador.
ACCESS_KEYS = ("allow_control", "allow_files", "clipboard", "internet", "port", "internet_port",
               "fixed_salt", "fixed_secret")
SECRET_KEYS = ("fixed_salt", "fixed_secret")


def can_install():
    """Solo desde el .exe: con el código suelto, el sistema ejecutaría ficheros que cualquiera puede cambiar."""
    return sys.platform == "win32" and (getattr(sys, "frozen", False))


def installed():
    if sys.platform != "win32":
        return False
    from . import win32
    query_status = 0x4
    try:
        with win32.open_service(NAME, query_status) as service:
            return bool(service)
    except OSError:
        return False


def program():
    """El programa que abre el servicio, o None si no está instalado."""
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Services\{NAME}") as key:
            line = winreg.QueryValueEx(key, "ImagePath")[0]
    except OSError:
        return None
    path = Path(line.strip('"').rpartition(PROGRAM)[0]) / PROGRAM
    return str(path) if path.is_file() else None


def base_folder():
    from . import win32
    return Path(win32.program_files()) / NAME


def data_folder():
    return base_folder() / "datos"


def run(arguments):
    """Atiende las opciones internas de la aplicación. Devuelve el código de salida."""
    option, values = arguments[0], arguments[1:]
    if option == WATCH:
        from .vigilante import main
    elif option == ENGINE:
        from .motor import main
    else:
        from .instalar import main
        values = [option, *values]
    return main(*values)
