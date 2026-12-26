# Receta de PyInstaller para Linux. La usa generar.sh; crea una carpeta, no un único fichero:
# el AppImage ya es el único fichero, y así arranca antes.
import os
import re

from PyInstaller.utils.hooks import collect_all, collect_submodules

root = os.environ["TELEDESKO_SOURCE"]
datas, binaries, hiddenimports = collect_all("iroh")
hiddenimports += ["pynput.keyboard._xorg", "pynput.mouse._xorg"] + collect_submodules("mss")
datas += [(os.path.join(root, "teledesko/recursos"), "teledesko/recursos")]

a = Analysis([os.path.join(root, "main.py")], pathex=[root], datas=datas, binaries=binaries,
             hiddenimports=hiddenimports, runtime_hooks=[os.path.join(SPECPATH, "entorno.py")],
             excludes=["pyi_splash", "tkinter", "pytest", "PIL", "cv2", "PySide6.QtQml", "PySide6.QtQuick"])
# Fuera lo que Teledesko no usa. GTK, además, chocaría con los temas del escritorio de cada equipo.
unused = re.compile(r"plugins/(platformthemes/libqgtk3|egldeviceintegrations|generic"
                    r"|platforms/libq(eglfs|linuxfb|minimal|minimalegl|vnc|vkkhrdisplay))"
                    r"|lib(gtk-3|gdk-3|gdk_pixbuf|atk|atspi|epoxy|cairo-gobject|pangocairo|Qt6Egl)")
# Estas las trae cualquier escritorio, y los controladores de la tarjeta gráfica necesitan las de su
# sistema: con unas más antiguas, no habría OpenGL. Es la lista habitual de los AppImage.
system = re.compile(r"^lib(stdc\+\+|gcc_s|mvec|gbm|drm|expat|z|zstd|X11|X11-xcb|Xext|xcb-glx|fontconfig|freetype"
                    r"|glib-2\.0|gobject-2\.0|gio-2\.0|gmodule-2\.0|gthread-2\.0|mount|blkid|selinux|systemd"
                    r"|uuid|com_err|keyutils|pipewire-0\.3)\.so")
a.binaries = [item for item in a.binaries if not unused.search(item[0]) and not system.search(item[0])]
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="teledesko", console=False, upx=False)
COLLECT(exe, a.binaries, a.datas, name="teledesko", upx=False)
