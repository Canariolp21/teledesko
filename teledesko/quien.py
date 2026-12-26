"""En nombre de quién se tocan los ficheros.

Teledesko abre los ficheros con los permisos de quien lo usa. El servicio de Windows, en cambio, es el
sistema, que lo puede todo: cambia estas dos funciones para actuar como la persona que ha iniciado sesión.
"""
from contextlib import nullcontext
from pathlib import Path

acting = nullcontext  # with quien.acting(): ...
home = Path.home
