# Responsible use, licenses and trademarks

## What videoteca is, and what it isn't

videoteca is software to **organize and play media you already have**. It does not include,
configure or document any way to obtain movies, shows, books or audiobooks: no torrent
clients, indexers, download-site scrapers, VPNs to hide traffic, or anything similar. If you
need that, this is not the project for you.

What it is designed for:

- Backups of discs (DVD/Blu-ray) and books you bought, **where the law in your country allows
  it**. Rules on private copies and on bypassing copy protection (DRM) vary a lot between
  countries; check yours first.
- DRM-free digital purchases (many ebook, audiobook and music stores sell this way).
- Public-domain content (Project Gutenberg, Internet Archive, LibriVox, classic films whose
  rights have expired).
- Openly licensed content (Creative Commons, the Blender Open Movies) and your own videos.

You are responsible for having the right to use what you put in your library.

## Sharing with other people

Jellyfin, Calibre-Web and Audiobookshelf let you create users. Family using your library at
home is usually fine; **opening your library to other people over the internet can count as
public distribution**, depending on your country and on the license of the content. By
default videoteca only exposes the services to your home network (firewall rules for the
Private profile, local subnet only).

## Third-party services

- **Hardcover** (ratings, covers, read shelf) and **Letterboxd** (export of what you watched):
  you use your own account and your own API key, under each service's terms. videoteca does
  not share your data with anyone else. Letterboxd only receives your history when you import
  the CSV yourself.
- **ntfy** (notifications, optional): if you use the public ntfy.sh server, notification
  titles pass through it. You can run your own.
- Docker images are pulled from their official registries (LinuxServer.io, GitHub Container
  Registry, Docker Hub).

## Licenses

- videoteca: **GPL-3.0** ([LICENSE](../LICENSE)).
- `patches/calibre-web-*`: derived from Calibre-Web (GPL-3.0); they keep the copyright of
  their original authors.
- Jellyfin (GPL-2.0), Calibre (GPL-3.0), Audiobookshelf (GPL-3.0) and the Jellyfin plugins are
  used as unmodified images/packages, under their own licenses.

## Trademarks

"Netflix", "Kindle", "Audible", "Jellyfin", "Letterboxd", "Hardcover", "Moonfin" and other
names are trademarks of their owners. They are mentioned only to describe compatibility or to
compare the experience. videoteca is not affiliated with, sponsored by or endorsed by any of
them.

## No warranty

Distributed "as is", without warranty of any kind (see sections 15 and 16 of the GPL-3.0).
Back up your library: videoteca backs up your **settings**, not your media files.
