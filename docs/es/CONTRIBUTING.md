# Colaborar

[English](../../CONTRIBUTING.md) · **Español** · [Português](../pt/CONTRIBUTING.md)

Puedes escribir las incidencias y las propuestas de cambio en español, inglés o portugués.

## Errores e ideas

Abre una incidencia y rellena el formulario. En los errores, adjunta la parte del registro que interese
(`%APPDATA%\Teledesko\teledesko.log` en Windows, `~/.config/teledesko/teledesko.log` en Linux) sin datos personales. Para las vulnerabilidades, sigue [estos pasos](SECURITY.md).

## Código

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt pytest     # en Windows: .venv\Scripts\pip
.venv/bin/python -m pytest
```

- Abre una incidencia antes de empezar un cambio grande.
- Los comentarios del código están en español. Sigue el estilo del fichero que edites.
- Añade una prueba cuando cambies la conexión, el cifrado o la transferencia de ficheros.
- Todos los textos de la interfaz van en `teledesko/i18n.py`, en los tres idiomas.

| Fichero | Contenido |
|---|---|
| `teledesko/canal.py` | Autenticación y cifrado |
| `teledesko/red.py`, `internet.py` | Red local e internet |
| `teledesko/anfitrion.py`, `cliente.py` | Equipo controlado y equipo que controla |
| `teledesko/pantalla.py`, `video.py`, `ritmo.py` | Captura, compresión y adaptación a la red |
| `teledesko/entrada.py`, `teclado_x11.py`, `ficheros.py` | Ratón y teclado, ficheros |
| `teledesko/puntero.py` | Posición y forma del puntero |
| `teledesko/agenda.py` | Agenda cifrada |
| `teledesko/portal.py`, `pipewire.py`, `teclas_wayland.py` | Pantalla, ratón y teclado en Wayland |
| `teledesko/servicio/` | Servicio de Windows |
| `teledesko/inicio.py` | Inicio automático |
| `teledesko/ui/` | Interfaz |

## Paquetes de Linux

Esto genera el AppImage y el `.tar.gz` y los deja en `dist/`. Hazlo en Ubuntu 22.04: los paquetes solo funcionan en sistemas tan
recientes como el que los genera. Instala con `apt` los paquetes del sistema que necesite.

```sh
bash linux/fuentes/generar.sh dist
```

Al colaborar aceptas que tu trabajo se distribuya con la [licencia](../../LICENSE) del proyecto.
