Teledesko for Linux
===================

Runs on 64-bit computers (x86_64) with Ubuntu 22.04, Linux Mint 21, Debian 12, Fedora 36 or later.
Python is not required.

APPIMAGE (a single file, nothing to install)
  1. Allow it to run: right click > Properties, or   chmod +x Teledesko-*.AppImage
  2. Double-click it.
  If it doesn't open, install FUSE (on Ubuntu and Debian: sudo apt install fuse3) or run it like this:
     ./Teledesko-*.AppImage --appimage-extract-and-run

TAR.GZ (manual installation, with a menu entry)
  1. Extract the .tar.gz.
  2. Open a terminal in the folder and run:   ./instalar.sh
     "sudo ./instalar.sh" installs it for every user of the computer.
  3. Open Teledesko from the applications menu.
  It also works without installing: teledesko/teledesko

UNINSTALL
  ./instalar.sh --uninstall   (with sudo if it was installed with sudo)
  Your settings stay in ~/.config/teledesko; delete them by hand if you don't want them.

UPDATE
  Close Teledesko, extract the new version and run ./instalar.sh again.

WHAT WORKS ON X11 AND WAYLAND
  Controlling other computers from Linux: on both.
  Letting others see and control this Linux computer: only in an X11 (Xorg) session. Wayland doesn't allow
  capturing the screen or moving the mouse that way, and Teledesko says so on its Home page.
  To find out which one you use:   echo $XDG_SESSION_TYPE
  - Ubuntu 22.04 and 24.04: when you log in, choose "Ubuntu on Xorg" from the gear menu.
  - Ubuntu 25.10 and later with its usual desktop (GNOME): X11 is no longer offered, so it isn't possible.
  - Linux Mint (Cinnamon) and Xfce usually run on X11.

FIREWALL
  If it is on, allow TCP 21210 and UDP 21211 to be reached from the local network:
    Ubuntu, Mint:  sudo ufw allow 21210/tcp && sudo ufw allow 21211/udp
    Fedora:        sudo firewall-cmd --permanent --add-port=21210/tcp --add-port=21211/udp
                   sudo firewall-cmd --reload

Log of warnings and errors: ~/.config/teledesko/teledesko.log
