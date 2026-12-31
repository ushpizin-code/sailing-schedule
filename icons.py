"""Draws the home-screen icons (PNG) without any image library."""
import struct, zlib

SHAPES = [((255, 255, 255), [(.52, .16), (.80, .65), (.52, .65)]),
          ((242, 182, 50), [(.46, .28), (.46, .65), (.24, .65)]),
          ((255, 255, 255), [(.18, .71), (.82, .71), (.70, .84), (.30, .84)])]
SEA = (11, 59, 79)


def inside(x, y, poly):
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def colour(x, y):
    return next((c for c, p in SHAPES if inside(x, y, p)), SEA)


def draw(path, n):
    rows = b""
    for j in range(n):
        rows += b"\0"
        for i in range(n):
            s = [colour((i + a) / n, (j + b) / n) for a in (.25, .75) for b in (.25, .75)]
            rows += bytes(sum(c) // 4 for c in zip(*s))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


draw("site/icon.png", 180)
draw("site/icon-512.png", 512)
