# Third-party software

The Teledesko packages include the following software. Each project keeps its own license and copyright.

## All packages

| Project | License | Source code |
|---|---|---|
| Python | PSF-2.0 | https://github.com/python/cpython |
| Qt and PySide6 | LGPL-3.0 / GPL-2.0 / GPL-3.0 | https://code.qt.io |
| PyAV | BSD-3-Clause | https://github.com/PyAV-Org/PyAV |
| FFmpeg (inside PyAV) | LGPL-3.0-or-later | https://ffmpeg.org |
| x264 (inside PyAV) | GPL-2.0-or-later | https://www.videolan.org/developers/x264.html |
| x265 (inside PyAV) | GPL-2.0-or-later | https://www.videolan.org/developers/x265.html |
| iroh | MIT / Apache-2.0 | https://github.com/n0-computer/iroh |
| cryptography | Apache-2.0 / BSD-3-Clause | https://github.com/pyca/cryptography |
| spake2 | MIT | https://github.com/warner/python-spake2 |
| cffi | MIT-0 | https://github.com/python-cffi/cffi |
| NumPy | BSD-3-Clause and others | https://github.com/numpy/numpy |
| mss | MIT | https://github.com/BoboTiG/python-mss |
| pynput | LGPL-3.0 | https://github.com/moses-palmer/pynput |
| six | MIT | https://github.com/benjaminp/six |
| PyInstaller bootloader | GPL-2.0-or-later with an exception for packaged apps | https://github.com/pyinstaller/pyinstaller |

## Only in `Teledesko.exe`

| Project | License | Source code |
|---|---|---|
| dxcam | MIT | https://github.com/ra1nty/DXcam |
| comtypes | MIT | https://github.com/enthought/comtypes |
| Tcl/Tk | TCL | https://github.com/tcltk |

## Only in the Linux packages

| Project | License | Source code |
|---|---|---|
| python-xlib | LGPL-2.1-or-later | https://github.com/python-xlib/python-xlib |
| jeepney | MIT | https://gitlab.com/takluyver/jeepney |
| evdev | BSD-3-Clause | https://github.com/gvalkov/python-evdev |
| X.Org and XCB libraries, libxkbcommon | MIT / X11 | https://gitlab.freedesktop.org/xorg |
| D-Bus | AFL-2.1 / GPL-2.0-or-later | https://gitlab.freedesktop.org/dbus/dbus |
| OpenSSL | Apache-2.0 | https://github.com/openssl/openssl |
| Libgcrypt, Libgpg-error | LGPL-2.1-or-later | https://gnupg.org |
| MIT Kerberos | MIT | https://github.com/krb5/krb5 |
| PCRE, PCRE2, Brotli, LZ4, XZ, libpng, libffi, libbsd, libcap | Permissive (BSD, MIT, zlib, public domain) | Ubuntu 22.04 source packages, https://packages.ubuntu.com/jammy/ |
| AppImage runtime, with squashfuse and zstd (AppImage only) | MIT, BSD | https://github.com/AppImage/type2-runtime |
| libfuse (inside the AppImage runtime) | LGPL-2.1 | https://github.com/libfuse/libfuse |

## Versions

PyAV also bundles other codec libraries; its repository lists them. The exact versions of the Python packages are in a
`dependencies.txt` file: attached to each release for Windows, and inside the `.tar.gz` and the AppImage for Linux.
