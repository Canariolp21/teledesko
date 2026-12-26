#!/bin/sh
# Instala Teledesko. Sin sudo, solo para tu usuario; con sudo, para todos.
#   ./instalar.sh             instalar o actualizar
#   ./instalar.sh --quitar    desinstalar (también vale --uninstall)
set -eu
cd "$(dirname "$0")"

case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in
    es*) done_="Instalado. Abre Teledesko desde el menú de aplicaciones o con:"
         gone="Teledesko se ha desinstalado. Tus ajustes siguen en"
         missing="Falta la carpeta de la aplicación: descomprime el .tar.gz entero." ;;
    pt*) done_="Instalado. Abra o Teledesko no menu de aplicações ou com:"
         gone="O Teledesko foi desinstalado. As suas definições continuam em"
         missing="Falta a pasta da aplicação: descomprima o .tar.gz completo." ;;
    *)   done_="Installed. Open Teledesko from the applications menu or run:"
         gone="Teledesko has been uninstalled. Your settings are still in"
         missing="The application folder is missing: extract the whole .tar.gz." ;;
esac

if [ "$(id -u)" = 0 ]; then
    app=/opt/teledesko bin=/usr/local/bin share=/usr/local/share
else
    app="$HOME/.local/opt/teledesko" bin="$HOME/.local/bin" share="${XDG_DATA_HOME:-$HOME/.local/share}"
fi
menu="$share/applications/teledesko.desktop"
icons="$share/icons/hicolor/scalable/apps"

refresh() {
    update-desktop-database "$share/applications" >/dev/null 2>&1 || true
    gtk-update-icon-cache -q -t "$share/icons/hicolor" >/dev/null 2>&1 || true
}

case "${1:-}" in
    --quitar|--uninstall|--remover)
        rm -rf "$app"
        rm -f "$bin/teledesko" "$menu" "$icons/teledesko.svg"
        # El inicio automático que se activa en Ajustes, si abría esta copia.
        auto="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/teledesko.desktop"
        if grep -qF "\"$app/teledesko\"" "$auto" 2>/dev/null; then rm -f "$auto"; fi
        refresh
        echo "$gone ${XDG_CONFIG_HOME:-$HOME/.config}/teledesko"
        exit 0 ;;
esac

[ -x teledesko/teledesko ] || { echo "$missing" >&2; exit 1; }
mkdir -p "$(dirname "$app")" "$bin" "$share/applications" "$icons"
# Se copia al lado y se cambia al final: si algo falla, la versión anterior sigue ahí.
rm -rf "$app.nuevo"
cp -R teledesko "$app.nuevo"
[ "$(id -u)" != 0 ] || chown -R root:root "$app.nuevo"
chmod -R u+rwX,go+rX "$app.nuevo"
rm -rf "$app"
mv "$app.nuevo" "$app"
ln -sf "$app/teledesko" "$bin/teledesko"
install -m 644 teledesko.svg "$icons/teledesko.svg"
# Ruta completa: ~/.local/bin no siempre está en el PATH del escritorio.
sed "s|^Exec=.*|Exec=\"$app/teledesko\"|" teledesko.desktop > "$menu"
chmod 644 "$menu"
refresh
echo "$done_ $bin/teledesko"
