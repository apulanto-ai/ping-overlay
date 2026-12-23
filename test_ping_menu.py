"""Tests für die gezeichneten Formen in ping_menu. Start: python -m unittest"""
import struct
import unittest
import zlib

import ping_menu as pm


def pixels(png):
    """PNG aus rounded_png in Zeilen mit (r, g, b, a) zerlegen."""
    w, h = struct.unpack(">II", png[16:24])
    start = png.index(b"IDAT")
    size = struct.unpack(">I", png[start - 4:start])[0]
    raw = zlib.decompress(png[start + 4:start + 4 + size])
    rows = [raw[y * (w * 4 + 1) + 1:(y + 1) * (w * 4 + 1)] for y in range(h)]
    return [[tuple(row[x * 4:x * 4 + 4]) for x in range(w)] for row in rows]


class RoundedTest(unittest.TestCase):
    def test_ecken_durchsichtig_und_symmetrisch(self):
        p = pixels(pm.rounded_png(40, 21, 8, "#2f6ae0"))
        self.assertEqual((len(p), len(p[0])), (21, 40))
        self.assertEqual(p[0][0][3], 0)
        self.assertEqual(p[10][20], (0x2f, 0x6a, 0xe0, 255))
        self.assertEqual(p, p[::-1])
        self.assertEqual(p, [row[::-1] for row in p])

    def test_rand(self):
        p = pixels(pm.rounded_png(40, 20, 6, "#000000", "#ffffff"))
        for x, y in ((20, 0), (20, 19), (0, 10), (39, 10)):
            self.assertEqual(p[y][x], (255, 255, 255, 255))
        self.assertEqual(p[1][20], (0, 0, 0, 255))

    def test_farbverlauf_je_spalte(self):
        p = pixels(pm.rounded_png(30, 8, 4, [(x, 0, 0) for x in range(30)]))
        self.assertEqual([c[0] for c in p[4]], list(range(30)))

    def test_radius_groesser_als_flaeche(self):
        p = pixels(pm.rounded_png(10, 10, 99, "#ffffff"))
        self.assertEqual((p[0][0][3], p[5][5][3]), (0, 255))


if __name__ == "__main__":
    unittest.main()
