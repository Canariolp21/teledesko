<h1 align="center">
  <img src="docs/images/banner.png" alt="Teledesko">
</h1>
<p align="center">
  Open-source remote desktop for Windows and Linux. Two people open it, one shares an ID and a password, and they are connected.
</p>
<p align="center">
  <b>English</b> · <a href="README.es.md">Español</a> · <a href="README.pt.md">Português</a>
</p>
<p align="center">
  <a href="../../releases/latest"><b>Download for Windows or Linux</b></a>
</p>

![A Teledesko session](docs/images/session-en.png)

> [!WARNING]
> This is the first public version (1.0). It has not had an external security audit. On Linux it has only been tested on Ubuntu
> with virtual screens, not on everyday desktops. Read [Security](#security) and [Known limits](#known-limits) before you rely on it.

## What it does

- **View and control** another computer, over the local network or the internet.
- **No server to set up** and no account. Each computer has a 9-digit ID.
- **Transfer files** in both directions. Interrupted transfers resume on their own.
- **Shared clipboard.** Copy text or an image on one computer and paste it on the other.
- **On-screen keyboard** to send shortcuts such as Alt+Tab or Win+R to the remote computer.
- **Encrypted address book** for your connections and their passwords, protected by a master password.
- **Take screenshots** of the remote computer without quality loss, saved to a folder you choose.
- **Smooth on poor networks.** H.264 video at up to 60 fps that adapts to the connection.
- **Reconnects by itself** if the connection drops for less than about a minute.
- **End-to-end encryption**, and the other person has to accept each connection by default.
- Interface in **English, Spanish and Portuguese**, with light and dark themes.

## Install

Both computers need the same version: otherwise Teledesko refuses the connection and tells you which one to update. A Windows computer and a Linux one can connect to each other.

### Windows

1. Download `Teledesko.exe` from the [latest release](../../releases/latest). It needs 64-bit Windows and no installation.
2. Open it.

The file is not signed, so Windows SmartScreen may warn you the first time: choose **More info > Run anyway** if you
downloaded it from this page. Each release includes a `SHA256SUMS.txt` file to check the download.

### Linux

You need a 64-bit (x86_64) system: Ubuntu 22.04, Linux Mint 21, Debian 12, Fedora 36 or later. Download one of these from the
[latest release](../../releases/latest):

- **AppImage**, a single file with nothing to install. Allow it to run and open it:

  ```sh
  chmod +x Teledesko-*.AppImage
  ./Teledesko-*.AppImage
  ```

  If it doesn't open, install FUSE (`sudo apt install fuse3` on Ubuntu and Debian) or add `--appimage-extract-and-run`.
- **tar.gz**, for a manual installation with a menu entry. Extract it and run `./instalar.sh` in its folder, or
  `sudo ./instalar.sh` to install it for every user. To uninstall, run `./instalar.sh --uninstall`.

You can check the download with `SHA256SUMS-linux.txt`.

> [!IMPORTANT]
> Letting others see and control a Linux computer only works in an **X11 (Xorg)** session. In a **Wayland** session you can
> still control other computers, and Teledesko shows a notice on its home screen. `echo $XDG_SESSION_TYPE` tells you which
> one you use. On Ubuntu 22.04 and 24.04, choose **Ubuntu on Xorg** from the gear menu when you log in. Ubuntu 25.10 and later
> no longer offer it with their usual desktop.

### From source

You need [Python](https://www.python.org/downloads/) 3.12 or later.

- **Windows:** download the code and double-click `iniciar.bat`. To build the `.exe`, double-click `generar_exe.bat`.
- **Linux:** to build the packages, see [CONTRIBUTING.md](CONTRIBUTING.md#linux-packages).

  ```sh
  python -m venv .venv
  .venv/bin/pip install -r requirements.txt
  .venv/bin/python main.py
  ```

## Connect

![Home screen](docs/images/home-en.png)

1. On the computer you want to control, read out the **ID** and the **one-time password**.
2. On the other one, type them under **Control another computer** and choose **Connect**.
3. On the first computer, choose **Accept**.

Teledesko remembers the last computer you connected to, so next time you only need the password.

If the Windows firewall asks, allow access on **private networks**. On a local network you can also use the IP address.
On Linux, if a firewall is on, allow TCP 21210 and UDP 21211, for example with `sudo ufw allow 21210/tcp` and
`sudo ufw allow 21211/udp`.

During a session, press **Ctrl+Alt+Enter** to enter or leave full screen, or use the button in the bar.
If someone moves the mouse on the remote computer, you see its pointer move too.
On Windows, a circle follows the pointer on the remote computer while you move it, so the person there can see what you do.

![On-screen keyboard](docs/images/keyboard-en.png)

### Address book

![Address book](docs/images/address-book-en.png)

Choose a master password of at least 12 characters, then add your connections. Save the other computer's **fixed password**,
which is set in its Settings: the one-time password changes with every connection.

For everything else, read the [user manual](docs/manual/teledesko-manual-en.pdf) (PDF).

## Security

- Traffic is encrypted end to end with AES-256-GCM. A message that is altered, repeated or reordered closes the connection.
- The password is never sent. SPAKE2 stops anyone who records the traffic from testing passwords offline, and the key is
  combined with ML-KEM-768 to withstand future quantum computers.
- The one-time password changes every time the app starts, after each session and after 5 failed attempts.
- Five failed attempts lock access for 60 seconds, and for twice as long each time after that, up to 15 minutes.
- The ID is not secret. The password is what protects your computer: give it only to people you trust.
- The address book is encrypted with AES-256-GCM. Its key is derived from the master password with Argon2id (128 MB per
  attempt). The master password is not stored, so a forgotten one cannot be recovered. The book locks after 10 minutes
  without use; you can change that time or turn it off in Settings.
- The clipboard is shared only during a session, only with what you copy while it is open, and never when the session is
  view-only. Content that password managers mark as private is skipped. You can turn it off in Settings.
- Only the person who connects can start a file transfer, in either direction. If you allow it, whoever connects can reach every file your user can open.

> [!CAUTION]
> Nobody legitimate will call you out of the blue and ask to connect to your computer. If that happens, it is a scam.

Found a vulnerability? See [SECURITY.md](SECURITY.md).

## How the internet connection works

Teledesko uses the open-source library [iroh](https://iroh.computer) to find the other computer and open a direct path
between both routers. When the network does not allow it, the encrypted data goes through iroh's public relays. They cannot
read it, but they do see IP addresses, times and the amount of data.

Those public services are free, rate-limited and offered without guarantees. Their authors recommend them for development
and personal use. You can turn off internet connections in Settings. On a local network nothing goes through them.

### Ports

You normally don't need to change them. In **Settings > Ports** you can choose:

- **Local network port** (TCP 21210), if another program is using it. Connecting by ID keeps working as before. Connecting by
  IP needs the port too, for example `192.168.1.34:5000`.
- **Internet port** (UDP, automatic). A fixed one is only useful if you open it on your router to get a direct connection.

Computers find each other on the local network through UDP 21211, which cannot be changed.

## Known limits

- On Windows it cannot show or control administrator prompts (UAC), the lock screen or windows opened as administrator.
- Ctrl+Alt+Del cannot be sent.
- The clipboard carries plain text and images up to 12 MB, not files or formatted text.
- No sound, whole-folder transfer or unattended Windows service yet.
- On Linux, the screen can only be shared in X11 sessions, not Wayland. macOS is untested.

## Contribute

Bug reports, ideas and translations are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

The changes in each version are in the [changelog](CHANGELOG.md).

## License

[GPL-3.0-or-later](LICENSE). The libraries it uses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
