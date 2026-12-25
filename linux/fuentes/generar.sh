#!/bin/bash
# Genera el AppImage y el .tar.gz de Teledesko.  Uso: ./generar.sh [carpeta de salida]
#
# Hazlo en Ubuntu 22.04 (también vale con WSL): el resultado funciona en esa versión y en las
# posteriores, pero no en otras más antiguas que la del equipo donde se genera.
# Hace falta Python 3.12 o posterior; si no lo hay, se usa uv (https://docs.astral.sh/uv).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
export TELEDESKO_SOURCE="$here"
while [ ! -f "$TELEDESKO_SOURCE/main.py" ]; do  # la carpeta del proyecto está más arriba
    [ "$TELEDESKO_SOURCE" != / ] || { echo "No encuentro main.py de Teledesko" >&2; exit 1; }
    TELEDESKO_SOURCE="$(dirname "$TELEDESKO_SOURCE")"
done
out="$(mkdir -p "${1:-$here/..}" && cd "${1:-$here/..}" && pwd)"
[ "$(uname -m)" = x86_64 ] || { echo "Solo está preparado para x86_64" >&2; exit 1; }

work="$(mktemp -d)"  # en el disco de Linux: en una carpeta de Windows sería muy lento
trap 'rm -rf "$work"' EXIT

# Paquetes del sistema que se incluyen en Teledesko o hacen falta para prepararlo.
packages="gcc libc6-dev linux-libc-dev binutils file curl ca-certificates desktop-file-utils
    libegl1 libgl1 libopengl0 libglib2.0-0 libfontconfig1 libfreetype6 libdbus-1-3 libxkbcommon0
    libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0
    libxcb-render-util0 libxcb-shape0 libxcb-shm0 libxcb-sync1 libxcb-xfixes0 libxcb-xinerama0
    libxcb-xkb1 libx11-xcb1 libwayland-client0 libwayland-cursor0 libwayland-egl1"
if ! dpkg -s $packages >/dev/null 2>&1; then
    sudo=""; [ "$(id -u)" = 0 ] || sudo=sudo
    $sudo apt-get update
    $sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y $packages
fi

python=""
for candidate in ${PYTHON:-} python3 python3.14 python3.13 python3.12; do
    if "$candidate" -c 'import sys, venv, ensurepip; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
        python="$candidate"; break
    fi
done
if [ -n "$python" ]; then
    "$python" -m venv "$work/venv"
    pip() { "$work/venv/bin/python" -m pip "$@"; }
elif command -v uv >/dev/null; then
    uv venv --quiet --managed-python --python 3.13 "$work/venv"
    pip() { local action="$1"; shift; uv pip "$action" --python "$work/venv/bin/python" "$@"; }
else
    echo "Falta Python 3.12 o posterior, o uv" >&2; exit 1
fi
pip install -r "$TELEDESKO_SOURCE/requirements.txt" "pyinstaller>=6.16,<7"

version="$(cd "$TELEDESKO_SOURCE" && "$work/venv/bin/python" -c 'from teledesko import VERSION; print(VERSION)')"
(cd "$work" && "$work/venv/bin/python" -m PyInstaller --noconfirm --clean \
    --workpath "$work/build" --distpath "$work/dist" "$here/teledesko-linux.spec")
app="$work/dist/teledesko"
icon="$TELEDESKO_SOURCE/teledesko/recursos/icono.svg"
desktop-file-validate "$here/teledesko.desktop"

documents() {  # licencias e instrucciones que acompañan a la aplicación
    local folder="$1" file
    for file in LICENSE THIRD_PARTY_NOTICES.md; do
        for source in "$TELEDESKO_SOURCE/$file" "$TELEDESKO_SOURCE/GITHUB/teledesko/$file"; do
            if [ -f "$source" ]; then cp "$source" "$folder/"; break; fi
        done
    done
    pip freeze > "$folder/dependencies.txt"
}

# --- tar.gz ---
name="teledesko-$version-linux-x86_64"
mkdir "$work/$name"
cp -R "$app" "$work/$name/teledesko"
cp "$icon" "$work/$name/teledesko.svg"
cp "$here/teledesko.desktop" "$here"/../LEEME.txt "$here"/../README.txt "$here"/../LEIAME.txt "$work/$name/"
install -m 755 "$here/instalar.sh" "$work/$name/instalar.sh"
documents "$work/$name"
tar -C "$work" --owner=0 --group=0 --numeric-owner -czf "$out/$name.tar.gz" "$name"

# --- AppImage ---
fetch() {  # dirección, huella y destino
    curl -fsSL --retry 3 -o "$3" "https://github.com/AppImage/$1"
    echo "$2  $3" | sha256sum --check --quiet
}
fetch appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage \
    ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 "$work/appimagetool"
fetch type2-runtime/releases/download/20251108/runtime-x86_64 \
    2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d "$work/runtime"
chmod +x "$work/appimagetool"
dir="$work/AppDir"
mkdir -p "$dir/usr/share/applications" "$dir/usr/share/icons/hicolor/scalable/apps" "$dir/usr/share/doc/teledesko"
cp -R "$app" "$dir/usr/teledesko"
cp "$here/teledesko.desktop" "$dir/"
cp "$here/teledesko.desktop" "$dir/usr/share/applications/"
cp "$icon" "$dir/teledesko.svg"
cp "$icon" "$dir/usr/share/icons/hicolor/scalable/apps/teledesko.svg"
ln -s teledesko.svg "$dir/.DirIcon"
ln -s usr/teledesko/teledesko "$dir/AppRun"
documents "$dir/usr/share/doc/teledesko"
image="Teledesko-$version-x86_64.AppImage"
ARCH=x86_64 "$work/appimagetool" --appimage-extract-and-run --no-appstream \
    --runtime-file "$work/runtime" "$dir" "$out/$image"
chmod +x "$out/$image"

(cd "$out" && sha256sum "$image" "$name.tar.gz" > SHA256SUMS-linux.txt)
echo "Listo en $out:"
ls -lh "$out/$image" "$out/$name.tar.gz"
