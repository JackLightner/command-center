"""Draw web/favicon.ico (for the Windows shortcuts) and web/icon-192.png / icon-512.png (the installed app's icons,
listed in web/manifest.webmanifest) from the same shapes as web/favicon.svg.

    python tools/make_icon.py

Pure Python (no Pillow): the SVG is a rounded square and one thick arc, so each pixel's coverage
is computed directly with 4x4 supersampling and written as PNG frames inside an .ico.
Re-run it if favicon.svg changes.
"""
import math
import os
import struct
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web", "favicon.ico")
SIZES = (16, 24, 32, 48, 64, 256)
APP_SIZES = (192, 512)          # web/icon-<n>.png

BG = (0xd9, 0x77, 0x57)        # rect fill
FG = (0x1f, 0x1e, 0x1c)        # arc stroke
RX = 9                          # rect corner radius (32-unit viewBox)
A0, A1 = (21.7, 10.3), (21.7, 21.7)   # arc ends, radius 8.2, large arc through the left
R, HALF_W = 8.2, 2.2            # radius, half the stroke width (round caps)
CX = A0[0] - math.sqrt(R * R - ((A1[1] - A0[1]) / 2) ** 2)
CY = (A0[1] + A1[1]) / 2
GAP = math.atan2(A0[1] - CY, A0[0] - CX)   # ends sit at -GAP..+GAP on the right; the arc is the rest


def in_rect(x, y):
    dx = max(RX - x, 0, x - (32 - RX))
    dy = max(RX - y, 0, y - (32 - RX))
    return 0 <= x <= 32 and 0 <= y <= 32 and dx * dx + dy * dy <= RX * RX


def in_arc(x, y):
    if abs(math.atan2(y - CY, x - CX)) >= abs(GAP):
        return abs(math.hypot(x - CX, y - CY) - R) <= HALF_W
    return any(math.hypot(x - px, y - py) <= HALF_W for px, py in (A0, A1))


def render(n):
    ss, rows = 4, []
    for j in range(n):
        row = bytearray([0])                 # PNG filter: none
        for i in range(n):
            bg = fg = 0
            for sj in range(ss):
                for si in range(ss):
                    x = (i + (si + 0.5) / ss) * 32 / n
                    y = (j + (sj + 0.5) / ss) * 32 / n
                    if in_rect(x, y):
                        if in_arc(x, y):
                            fg += 1
                        else:
                            bg += 1
            cov = bg + fg
            if cov:
                row += bytes(round((b * bg + f * fg) / cov) for b, f in zip(BG, FG))
                row.append(round(255 * cov / ss / ss))
            else:
                row += b"\0\0\0\0"
        rows.append(bytes(row))
    return png(n, b"".join(rows))


def png(n, raw):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    frames = [render(n) for n in SIZES]
    head = struct.pack("<HHH", 0, 1, len(frames))
    offset, entries = 6 + 16 * len(frames), b""
    for n, data in zip(SIZES, frames):
        entries += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    with open(OUT, "wb") as f:
        f.write(head + entries + b"".join(frames))
    print(f"{os.path.relpath(OUT, ROOT)} written ({offset // 1024} KB, sizes {', '.join(map(str, SIZES))}).")
    for n in APP_SIZES:
        with open(os.path.join(ROOT, "web", f"icon-{n}.png"), "wb") as f:
            f.write(render(n))
    print(f"web/icon-{{{','.join(map(str, APP_SIZES))}}}.png written.")


if __name__ == "__main__":
    main()
