# Contributing

**English** · [Español](docs/es/CONTRIBUTING.md) · [Português](docs/pt/CONTRIBUTING.md)

You can write issues and pull requests in English, Spanish or Portuguese.

## Bugs and ideas

Open an issue and fill in the form. For bugs, attach the relevant part of the log
(`%APPDATA%\Teledesko\teledesko.log` on Windows, `~/.config/teledesko/teledesko.log` on Linux) after removing personal data. For vulnerabilities, follow [SECURITY.md](SECURITY.md).

## Code

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt pytest     # on Windows: .venv\Scripts\pip
.venv/bin/python -m pytest
```

- Open an issue before starting a large change.
- Code comments are in Spanish. Follow the style of the file you are editing.
- Add a test when you change the connection, the encryption or the file transfer.
- Every text in the interface goes in `teledesko/i18n.py`, in all three languages.

| File | Contents |
|---|---|
| `teledesko/canal.py` | Authentication and encryption |
| `teledesko/red.py`, `internet.py` | Local network and internet |
| `teledesko/anfitrion.py`, `cliente.py` | Controlled and controlling side |
| `teledesko/pantalla.py`, `video.py`, `ritmo.py` | Capture, compression and network adaptation |
| `teledesko/entrada.py`, `teclado_x11.py`, `ficheros.py` | Mouse and keyboard, files |
| `teledesko/puntero.py` | Position and shape of the mouse pointer |
| `teledesko/agenda.py` | Encrypted address book |
| `teledesko/portal.py`, `pipewire.py`, `teclas_wayland.py` | Screen, mouse and keyboard on Wayland |
| `teledesko/servicio/` | Windows service |
| `teledesko/inicio.py` | Automatic start |
| `teledesko/ui/` | Interface |

## Linux packages

This builds the AppImage and the `.tar.gz` and leaves them in `dist/`. Run it on Ubuntu 22.04: the packages only work on systems as
recent as the one that builds them. It installs the system packages it needs with `apt`.

```sh
bash linux/fuentes/generar.sh dist
```

By contributing you agree that your work is distributed under the project's [license](LICENSE).
