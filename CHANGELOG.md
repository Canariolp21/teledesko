# Changelog

**English** · [Español](CHANGELOG.es.md) · [Português](CHANGELOG.pt.md)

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
