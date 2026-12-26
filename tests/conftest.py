"""Las pruebas no necesitan una pantalla de verdad: así no dependen de las bibliotecas de ventanas del equipo."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
