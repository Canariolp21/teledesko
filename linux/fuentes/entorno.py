"""Se ejecuta al arrancar la aplicación empaquetada.

PyInstaller pone sus bibliotecas en LD_LIBRARY_PATH y lo heredan los programas que se abren desde
Teledesko, como el gestor de ficheros, que podrían fallar con ellas. Se deja como estaba.
"""
import os

original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
if original:
    os.environ["LD_LIBRARY_PATH"] = original
else:
    os.environ.pop("LD_LIBRARY_PATH", None)
