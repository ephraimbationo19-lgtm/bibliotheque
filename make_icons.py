#!/usr/bin/env python3
"""Génère les icônes PWA en PNG sans dépendance externe."""

import struct
import zlib
from pathlib import Path

BASE = Path(__file__).resolve().parent

FOND = (31, 42, 68, 255)      # #1f2a44
LIVRE = (255, 255, 255, 255)
TRAIT = (91, 141, 239, 255)   # #5b8def
TEXTE = (205, 214, 230, 255)


def rectangle(pixels, x0, y0, x1, y1, color):
    for y in range(max(0, y0), min(len(pixels), y1)):
        row = pixels[y]
        for x in range(max(0, x0), min(len(row), x1)):
            row[x] = color


def ecrire_png(chemin, taille):
    pixels = [[FOND for _ in range(taille)] for _ in range(taille)]
    # Marge maskable : le dessin reste dans 80 % de l'icône.
    m = int(taille * 0.18)
    xa, xb = m, taille - m
    ya, yb = int(taille * 0.28), int(taille * 0.72)
    rectangle(pixels, xa, ya, xb, yb, LIVRE)
    # Dos du livre et lignes de texte.
    ep = max(3, taille // 42)
    rectangle(pixels, xa, ya, xa + ep * 2, yb, TRAIT)
    for i in range(3):
        y = ya + int((yb - ya) * (0.32 + i * 0.18))
        rectangle(pixels, xa + ep * 4, y, xb - ep * 3, y + max(2, ep // 2), TEXTE)

    raw = b"".join(b"\x00" + b"".join(bytes(px) for px in row) for row in pixels)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", taille, taille, 8, 6, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(raw)) +
           chunk(b"IEND", b""))
    chemin.write_bytes(png)
    print(f"{chemin.name} écrit ({len(png)} octets)")


if __name__ == "__main__":
    ecrire_png(BASE / "icon-192.png", 192)
    ecrire_png(BASE / "icon-512.png", 512)
