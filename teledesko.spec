# Receta de PyInstaller. Úsala con generar_exe.bat o:  pyinstaller --noconfirm teledesko.spec
import importlib.util
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

from teledesko import APP_NAME, VERSION
from teledesko.i18n import LANGUAGES, T

# iroh carga su biblioteca nativa, y pynput y mss eligen el módulo del sistema, al arrancar:
# PyInstaller no lo detecta solo.
datas, binaries, hiddenimports = collect_all("iroh")
backend = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "xorg")
hiddenimports += [f"pynput.keyboard._{backend}", f"pynput.mouse._{backend}"]
hiddenimports += collect_submodules("mss")
if sys.platform == "win32":
    for package in ("dxcam", "comtypes"):  # captura con la tarjeta gráfica
        found = collect_all(package)
        datas, binaries, hiddenimports = datas + found[0], binaries + found[1], hiddenimports + found[2]
datas += [("teledesko/recursos", "teledesko/recursos")]

version = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    numbers = tuple(int(n) for n in VERSION.split(".")) + (0,)
    version = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([StringTable("0C0A04B0", [
            StringStruct("FileDescription", "Teledesko: escritorio remoto"),
            StringStruct("FileVersion", VERSION),
            StringStruct("ProductName", APP_NAME),
            StringStruct("ProductVersion", VERSION),
            StringStruct("OriginalFilename", "Teledesko.exe")])]),
            VarFileInfo([VarStruct("Translation", [0x0C0A, 1200])])])

a = Analysis(["main.py"], pathex=["."], datas=datas, binaries=binaries,
             hiddenimports=hiddenimports, excludes=["tkinter", "pytest", "PIL", "cv2", "PySide6.QtQml", "PySide6.QtQuick"])

# Ventana de carga: aparece mientras el .exe se descomprime, antes de que arranque Python. La
# dibuja Tcl/Tk, que viene con Python; si no se instaló, la dibuja Teledesko algo más tarde.
loading = []
if sys.platform != "darwin" and importlib.util.find_spec("_tkinter"):
    # Solo ASCII: con otros caracteres, PyInstaller corta el final del guion.
    ascii_only = lambda text: "".join(c if c < "\x7f" else f"\\u{ord(c):04x}" for c in text)
    texts, raising = (dict(zip(LANGUAGES, map(ascii_only, T[key]))) for key in ("loading", "raise_loading"))
    script = """
set loading "%s"
catch {
    if {[info exists env(TELEDESKO_HOME)]} {
        set folder $env(TELEDESKO_HOME)
    } elseif {[info exists env(APPDATA)]} {
        set folder [file join $env(APPDATA) Teledesko]
    } else {
        set folder [file join $env(HOME) .config teledesko]
    }
    set file [open [file join $folder config.json]]
    set config [read $file]
    close $file
    array set texts {%s}
    array set raising {%s}
    if {[regexp {"language": "([a-z]+)"} $config - language]} {
        set loading $texts($language)
        # Se abre para seguir con una sesion como administrador (relevo.py). La marca caduca.
        set mark [file join $folder relevo]
        if {[file exists $mark] && [clock seconds] - [file mtime $mark] < 300} {
            set loading $raising($language)
        }
    }
}
.root.canvas create text 50 228 -anchor nw -fill "#dcebf0" -font {{Segoe UI} -19} -text $loading
""" % ("\\n".join(texts.values()), *(" ".join(f'{code} "{text}"' for code, text in t.items()) for t in (texts, raising)))

    class Loading(Splash):
        """Con el texto en el idioma elegido, o en los tres si aún no se ha abierto nunca."""

        def generate_script(self):
            full = super().generate_script() + script
            with open(self.script_name, "w", encoding="utf-8") as f:
                f.write(full)
            return full

    splash = Loading("teledesko/recursos/carga.png", binaries=a.binaries, datas=a.datas, always_on_top=False)
    loading = [splash, splash.binaries]

code = PYZ(a.pure)
extra = []
if sys.platform == "win32":
    # El servicio usa la aplicación ya descomprimida (teledesko/servicio/instalar.py): para eso hace falta
    # un segundo ejecutable, pequeño, que la abra desde una carpeta. Va dentro del .exe.
    service = EXE(code, a.scripts, exclude_binaries=True, name="TeledeskoServicio", console=False, upx=False,
                  icon="teledesko/recursos/icono.ico", version=version)
    extra = [("servicio/Teledesko.exe", service.name, "DATA")]

exe = EXE(code, a.scripts, a.binaries, a.datas, extra, *loading, name="Teledesko", console=False, upx=False,
          icon="teledesko/recursos/icono.ico", version=version)
