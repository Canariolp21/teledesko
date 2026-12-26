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
  Letting others see and control this Linux computer: on both.
  On X11 there is nothing to do. On Wayland, the desktop asks for permission the first time someone connects, or when
  you choose "Allow now" on the Home page. Turn on remote interaction in that window too, or they can only view.
  It needs PipeWire and the desktop portal, which GNOME and KDE include. It has only been tested with GNOME.
  Desktops with no remote control portal, such as Sway or Hyprland, can only be viewed.
  To find out which one you use:   echo $XDG_SESSION_TYPE

SYSTEM TRAY AND AUTOMATIC START
  Closing the window keeps Teledesko in the tray: to close it, right-click its icon and choose "Exit".
  If the desktop has no tray (GNOME without an extension), closing the window exits the program.
  Automatic start is turned on in Settings. If you move the AppImage to another folder, open it once again.

FIREWALL
  If it is on, allow TCP 21210 and UDP 21211 to be reached from the local network:
    Ubuntu, Mint:  sudo ufw allow 21210/tcp && sudo ufw allow 21211/udp
    Fedora:        sudo firewall-cmd --permanent --add-port=21210/tcp --add-port=21211/udp
                   sudo firewall-cmd --reload

Log of warnings and errors: ~/.config/teledesko/teledesko.log
