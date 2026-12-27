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
> Teledesko has not had an external security audit. On Linux it has only been tested on Ubuntu with virtual screens, not on
> everyday desktops. The Windows service in 1.1 is new. Read [Security](#security) and [Known limits](#known-limits) before you rely on it.

## What it does

- **View and control** another computer, over the local network or the internet.
- **No server to set up** and no account. Each computer has a 9-digit ID.
- **Transfer files** in both directions. Interrupted transfers resume on their own, and you can cancel any of them.
- **Shared clipboard.** Copy text or an image on one computer and paste it on the other.
- **On-screen keyboard** to send shortcuts such as Alt+Tab or Win+R to the remote computer.
- **Encrypted address book** for your connections and their passwords, protected by a master password.
- **Take screenshots** of the remote computer without quality loss, saved to a folder you choose.
- **Smooth on poor networks.** H.264 video at up to 60 fps that adapts to the connection.
- **Reconnects by itself** if the connection drops for less than about a minute.
- **Stays in the system tray** and can open when you sign in.
- **Unattended access on Windows**, even after a restart with nobody signed in, with an optional service.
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
> On a **Wayland** desktop, the system asks for permission the first time someone connects, or when you choose **Allow now** on
> the home screen. Also turn on the remote interaction option in that window, or they will only be able to view. It then
> remembers your answer. Desktops with no remote control portal, such as Sway or Hyprland, can only be viewed.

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

### Tray and automatic start

Minimizing or closing the window sends Teledesko to the system tray, where it keeps accepting connections. Right-click its
icon to show the window or exit. In **Settings > Startup and system tray** you can make it open when you sign in, or keep it in the
taskbar when minimized. On Linux desktops without a tray, closing the window exits the program.

### Access when nobody is there (Windows)

The **Windows service** lets you connect after a restart, before anyone signs in, and control the sign-in screen, the lock screen and
administrator prompts. It is off by default. To turn it on:

1. In **Settings**, set a **fixed password**.
2. Turn on **Windows service** and give administrator permission.

With a fixed password, Teledesko doesn't ask for permission on each connection, whether or not someone is there. If someone is
signed in, it shows them who is connected. You can remove the service with the same switch; its fixed password is deleted with it.
After updating `Teledesko.exe`, choose **Update** in Settings to update the service too.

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
- The Windows service runs with full system privileges. That is why it needs a fixed password, runs only from a copy in Program
  Files, and changing who can access asks for administrator permission. File transfers use the permissions of the person who is signed
  in, and are refused if nobody is.
- **Allow** in the session notice gives Teledesko administrator permission until it is closed. Until then, whoever connects also has it, including
  for files. To take it away, exit Teledesko and open it again.
- Only the person who connects can start a file transfer, in either direction. If you allow it, whoever connects can reach every file your user can open.

> [!CAUTION]
> Nobody legitimate will call you out of the blue and ask to connect to your computer. If that happens, it is a scam.

Found a vulnerability? See [SECURITY.md](SECURITY.md).

## How the internet connection works

At home or at work, several devices share one internet connection behind a router, which blocks calls from outside. So two
computers can't just call each other: something has to put them in touch. Teledesko uses the open-source library
[iroh](https://iroh.computer) for that, so you don't have to set up a server.

1. **Being reachable.** While Teledesko is open, it keeps in touch with one of iroh's relays, servers on the internet, and iroh's
   lookup service records how to reach it. It is registered under a key worked out from the ID, not under your name.
2. **Finding the other computer.** When you type an ID, Teledesko first looks for it on your local network. If it isn't there, it works
   out the same key and asks iroh how to reach it.
3. **Opening a direct path.** The relay puts both computers in touch, and each learns the address the other one uses on the internet.
   Both then call at the same time, so each router takes the other's call as the answer to its own and lets it through.
4. **If there is no direct path**, as on some company or mobile networks, the relay passes the data along. It is slower. According to
   iroh's authors, about 9 in 10 connections go direct.

The control window shows which path is in use:

| Status | Where your screen and files go |
|---|---|
| **Local network** | From one computer to the other, inside your network |
| **Direct** | From one computer to the other, over the internet. The servers only helped them meet |
| **Via relay** | Through an iroh relay, encrypted |

Being found is not the same as being let in: the password is still needed. Relays can't read your screen, keys or files, because only
the two computers have the encryption keys, but they do see IP addresses, times and the amount of data. If you know STUN and TURN,
these services do the same job.

The servers are run by [n0](https://n0.computer), the company behind iroh. They are free, rate-limited and offered without guarantees, and their
authors recommend them for development and personal use. If they were down, new internet connections could fail, but the local network
would still work. You can turn off internet connections in Settings.

### If the connection is slow

The status in the control window is green, amber or red depending on the delay: good under 100 ms, poor from 300 ms.
The control window warns you when other programs on the remote computer are taking up the network. To find out more, click the pulse
icon (**Measure the connection**): in about two minutes it compares the line between both computers with Teledesko's own delay and
saves a report without addresses or passwords. It uses about 15 MB and contacts public Google and Cloudflare servers, which see
the IP address of each computer. Nothing is measured unless you ask for it.

### Ports

You normally don't need to change them. In **Settings > Ports** you can choose:

- **Local network port** (TCP 21210), if another program is using it. Connecting by ID keeps working as before. Connecting by
  IP needs the port too, for example `192.168.1.34:5000`.
- **Internet port** (UDP, automatic). A fixed one is only useful if you open that port and the next one on your router to get a direct connection. It works on either computer, and helps when the other one uses mobile data.

Computers find each other on the local network through UDP 21211, which cannot be changed.

## Known limits

- Without the Windows service, it cannot show or control administrator prompts (UAC) or the lock screen. To control windows opened as administrator, someone at that computer must select **Allow** in the Teledesko notice, or Teledesko must be run there as administrator.
- Ctrl+Alt+Del cannot be sent.
- The clipboard carries plain text and images up to 12 MB, not files or formatted text.
- Signing out of Windows ends the session: connect again to reach the sign-in screen.
- No sound or whole-folder transfer yet, and no service for unattended access on Linux.
- When controlling a Wayland desktop, you can only type characters found on its keyboard layout, and the clipboard is shared only while Teledesko is the active window there.
- macOS is untested.

## Contribute

Bug reports, ideas and translations are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

The changes in each version are in the [changelog](CHANGELOG.md).

## License

[GPL-3.0-or-later](LICENSE). The libraries it uses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
