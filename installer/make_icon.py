"""Draws the videoteca icon (the site's favicon: a play triangle on a rounded square).

Writes installer/windows/videoteca.ico and installer/macos/icon-1024.png. Needs Pillow;
the calibre image has it:
  docker run --rm -v "$PWD/installer:/i" --entrypoint /opt/calibre/calibre-debug \
    lscr.io/linuxserver/calibre@sha256:<pinned digest in compose/books.yaml> /i/make_icon.py
"""
import os
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
N = 1024
S = 4  # supersample, then downscale for smooth edges

img = Image.new("RGBA", (N * S, N * S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
# Same geometry as the 64x64 SVG: rect rx=14, triangle 24,18 / 46,32 / 24,46 (scaled).
k = N * S / 64
d.rounded_rectangle([0, 0, N * S - 1, N * S - 1], radius=int(14 * k), fill=(0x1B, 0x17, 0x30, 255))
d.polygon([(24 * k, 18 * k), (46 * k, 32 * k), (24 * k, 46 * k)], fill=(0xA7, 0x8B, 0xFA, 255))
img = img.resize((N, N), Image.LANCZOS)

img.save(os.path.join(HERE, "macos", "icon-1024.png"))
img.save(os.path.join(HERE, "windows", "videoteca.ico"),
         sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icon written")
