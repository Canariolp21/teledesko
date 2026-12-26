# Changelog

**English** · [Español](CHANGELOG.es.md) · [Português](CHANGELOG.pt.md)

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
