# videoteca

**Your own streaming service for movies, shows, ebooks and audiobooks, running on a PC at home.**

videoteca sets up a self-hosted media center for **your own collection** with a single
installer: movies and shows you already have (backups of your own discs, home videos, DRM-free
purchases), ebooks and audiobooks. It runs on Docker, is built Windows-first (Windows 11 +
WSL2), and also works on Linux and macOS.

> videoteca **does not include or configure any way to obtain content**. It only organizes and
> plays what you put in your folders. See [docs/LEGAL.md](docs/LEGAL.md).

🌐 **Website and video guide:** https://edentorres.github.io/videoteca/

## What you get

| | App | What videoteca adds |
|---|---|---|
| 🎬 | **Jellyfin** (movies, shows, music) | Streaming-style theme, original-language metadata, automatic genre/theme collections that feed the home-screen rows |
| 📚 | **Calibre + Calibre-Web** (ebooks) | "Bookflix": a home screen with rows, Hardcover ratings, high-resolution covers that fix themselves, an "audiobook available" badge, read-status sync with Hardcover |
| 🎧 | **Audiobookshelf** (audiobooks) | A visual theme that matches the rest |
| 🎞️ | **Letterboxd** | Automatic export of what you watch in Jellyfin to a CSV ready to import |
| 💾 | **Backups** | Nightly backup of every app's settings (users, watch history, reading progress), integrity-checked, keeping 7 daily + 4 weekly |
| 🪟 | **Windows** | Scripts that get the PC ready: WSL2, Docker, antivirus exclusions, power settings, a home-network-only firewall, and autostart in the right order |

## Why it exists

The apps (Jellyfin, Calibre-Web, Audiobookshelf) are excellent, but setting them up properly
takes a full weekend of trial and error, especially on Windows: apps that suddenly look empty
because WSL2 hadn't started yet, ports that stop answering, SQLite databases corrupted by
copying them while in use, updates that break customizations. videoteca is that weekend,
already solved, documented, and checked automatically.

## Requirements

- Windows 11 with virtualization enabled (or Linux/macOS with Docker).
- 8 GB of RAM minimum, 16 GB recommended.
- A disk with room for your library.

## Install

**Windows:** follow [windows/README.md](windows/README.md) (7 scripts, run once), then:

```sh
git clone https://github.com/edentorres/videoteca.git
cd videoteca
./scripts/install.sh
```

**Linux/macOS:** with Docker and Docker Compose v2 installed, just run `./scripts/install.sh`.

The installer builds your `.env` by asking a few questions, validates everything
(`preflight`), starts the services, waits until they are healthy, and prints their addresses.
Step-by-step details in [docs/SETUP.md](docs/SETUP.md).

## Documentation

- [docs/SETUP.md](docs/SETUP.md): install and first run
- [docs/OPERATIONS.md](docs/OPERATIONS.md): backups, restoring, updating, logs
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md): known problems and their fixes
- [docs/JELLYFIN_NETFLIX_UI.md](docs/JELLYFIN_NETFLIX_UI.md): the Jellyfin theme in detail (Spanish for now)
- [docs/LEGAL.md](docs/LEGAL.md): responsible use, licenses, trademarks

## License

GPL-3.0 (see [LICENSE](LICENSE)). The `patches/calibre-web-*` files are modified versions of
[Calibre-Web](https://github.com/janeczku/calibre-web) (GPL-3.0) and keep their original
copyright. Jellyfin, Calibre, Calibre-Web, Audiobookshelf, Letterboxd and Hardcover are
projects and trademarks of their respective owners; videoteca is not affiliated with any of
them.

## Support the project

If it saved you a weekend, you can buy me a coffee: _(GitHub Sponsors / Ko-fi link)_.
