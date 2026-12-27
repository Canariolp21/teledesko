# Changelog

**English** · [Español](CHANGELOG.es.md) · [Português](CHANGELOG.pt.md)

## 1.1.5

Update Teledesko on both computers: 1.1.5 does not connect to earlier versions. Your settings, ID and address book are kept.

- **Cancel a file transfer.** Each file in progress has a **✕** on the right. It stops only that file and deletes the part already copied.
- **Clear completed.** A button above the list of transfers removes finished, cancelled and failed items. It does not delete files.
- **Notice when another program is using the network.** If the connection is slow and other programs on the remote computer are uploading data, the control window says so.
- **Connection status in color.** The status in the control window turns green, amber or red depending on the delay: good under 100 ms, poor from 300 ms. Hover over it for an explanation.
- **Measure the connection.** A new button in the control window finds out why a connection is slow. It compares the line between both computers with Teledesko's own delay and saves a report without addresses or passwords. For this it contacts public Google and Cloudflare servers.
- **Administrator windows.** If the program in front on the remote computer is running as administrator (Task Manager, Resource Monitor), the control window explains why it does not respond and has a button to show the desktop. On the remote computer, **Allow** in the Teledesko notice asks Windows for permission, and the session continues with those programs under control.
- **Notice while waiting for permission.** While Windows asks for administrator permission on the remote computer, the control window says it is waiting for the other person to answer.
- **Sharper picture on slow connections**, such as mobile data. The available bandwidth is used better, and the picture keeps improving until text is readable.
- **Less delay on slow or unstable networks.** Video, mouse and control messages adapt better to latency spikes and slow relays.
- **Direct connections are easier to get.** The fixed internet port now also works on the controlling computer. Open that port and the next one on the router.
- Hovering over "Via relay" explains what it means and what to do.
- Fixed: on narrow screens, the **Disconnect** button was cut off in full screen. The bar now shortens its texts to fit.
- Fixed: Teledesko kept its internet port busy after a session ended or the settings changed, so the next connection might not be direct.

## 1.1.0

Update Teledesko on both computers: 1.1.0 does not connect to 1.0.0. Your settings, ID and address book are kept.

### Added

- **System tray, Windows and Linux.** Minimizing or closing the window keeps Teledesko in the tray, ready for connections. Right-click its icon for **Show main window** or **Exit**. In Settings you can choose to minimize to the taskbar instead.
- **Automatic start.** Teledesko can open in the tray when you sign in.
- **Windows service (optional, off by default).** Connect with the fixed password after a restart, before anyone signs in, and control the sign-in screen, the lock screen and administrator prompts. Turning it on asks for administrator permission.
- **Linux computers with Wayland can be controlled.** The desktop asks for permission once and remembers the answer.
- With a fixed password, Teledesko no longer asks for permission on each connection. Without one, it asks as before.
- If the remote computer's screens change during a session, the session adapts.
- Opening Teledesko twice shows the window that was already open.
- On Linux, the dialog to save screenshots uses the language of the app.

### Known limits

- No external security audit yet.
- On Linux it has only been tested on Ubuntu with virtual screens, and on Wayland only with GNOME. Desktops with no remote control portal, such as Sway or Hyprland, can only be viewed.
- Signing out of Windows ends the session: connect again to reach the sign-in screen.
- The service is only for Windows. Ctrl+Alt+Del cannot be sent.
- No sound or whole-folder transfer yet.

## 1.0.0

First public version.

### Added

- View and control another computer over the local network or the internet, with a 9-digit ID, no account and no server to set up.
- End-to-end encryption (SPAKE2, ML-KEM-768 and AES-256-GCM). The other person accepts each connection by default.
- File transfer in both directions, started only by the person who connects. Interrupted transfers resume on their own.
- Shared clipboard for text and images.
- On-screen keyboard to send shortcuts to the remote computer, with quick buttons for Task Manager, Show desktop and Run.
- Encrypted address book, protected by a master password. You choose how long it can go unused before it locks. The home screen also remembers the last connection.
- Screenshots of the remote computer without quality loss, saved to a folder you choose or wherever you say each time.
- H.264 video at up to 60 fps that adapts to the connection, and automatic reconnection after a short drop.
- The pointer of the remote computer is visible, and on Windows a circle follows it so the person there can see what you do.
- Both computers need the same version. If they differ, Teledesko says which one to update.
- Configurable ports for the local network and the internet.
- English, Spanish and Portuguese, with light and dark themes and a user manual in each language.
- Packages for Windows (`.exe`) and Linux (AppImage and `.tar.gz`).

### Known limits

- No external security audit yet.
- On Linux it has only been tested on Ubuntu with virtual screens. A Linux computer can only be controlled in an X11 session, not Wayland.
- On Windows it cannot show or control administrator prompts (UAC) or the lock screen.
- No sound or whole-folder transfer yet.
