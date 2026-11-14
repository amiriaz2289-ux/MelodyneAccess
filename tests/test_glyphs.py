"""Reading the Note Editor tool bar's fields by letter shapes (glyphs.py)."""

import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG_DIR = os.path.join(ROOT, "addon", "appModules", "melodyne")


def load(name):
    spec = importlib.util.spec_from_file_location("mel_" + name, os.path.join(PKG_DIR, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


glyphs = load("glyphs")
glyphdata = load("glyphdata")

NOTE = (8, 4, 69, 18)
CENTS = (87, 4, 70, 18)


def field(name, rect, dx=0, dy=0):
    path = os.path.join(ROOT, "tests", "fixtures", "toolbar_%s.txt" % name)
    lum = [[int(v) for v in line.split()] for line in open(path) if line.strip()]
    x, y, w, h = rect
    x, y = x + dx, y + dy
    return [row[x:x + w] for row in lum[y:y + h]]


class GlyphTests(unittest.TestCase):
    """Real captures, 2026-10-21 (Melodyne 5.4.2.006, Default look)."""

    def check(self, name, note, cents):
        self.assertEqual(glyphs.read(field(name, NOTE), glyphdata.TOOLBAR), note)
        self.assertEqual(glyphs.read(field(name, CENTS), glyphdata.TOOLBAR), cents)

    def test_values(self):
        self.check("c0", "A 4", "-6 ct")
        self.check("c6", "A 4", "0 ct")
        self.check("c16", "A 4", "+10 ct")
        self.check("u6", "Eb 5", "-6 ct")
        self.check("d20", "Eb 4", "-6 ct")
        self.check("d24", "B 3", "-6 ct")

    def test_no_note(self):
        # No note selected: Melodyne shows "-" in both fields (was read "7").
        self.check("none", "-", "-")

    def test_shifted_field(self):
        # The tool bar's place is found on screen and may be a pixel off.
        self.assertEqual(glyphs.read(field("u6", NOTE, 1, 1), glyphdata.TOOLBAR), "Eb 5")
        self.assertEqual(glyphs.read(field("c16", CENTS, -1, 0), glyphdata.TOOLBAR), "+10 ct")

    def test_percent(self):
        for name, text in (("percent_51", "51 %"), ("percent_100", "100 %"),
                           ("percent_44", "44 %"),     # the two 4s touch
                           ("percent_99", "99 %")):    # was read "00 %"
            path = os.path.join(ROOT, "tests", "fixtures", name + ".txt")
            with open(path) as f:
                lum = [[int(v) for v in line.split()] for line in f if line.strip()]
            self.assertEqual(glyphs.read(lum, glyphdata.TOOLBAR), text)

    def test_ruler(self):
        # The editor's ruler, 700 x 12 px from x 60 (bar numbers and light lines).
        path = os.path.join(ROOT, "tests", "fixtures", "ruler.txt")
        with open(path) as f:
            lum = [[int(v) for v in line.split()] for line in f if line.strip()]
        self.assertEqual(glyphs.read_words(lum, glyphdata.TOOLBAR), [("0", 62), ("1", 265), ("2", 465), ("3", 667)])

    def test_empty(self):
        self.assertEqual(glyphs.read([[200] * 30 for _ in range(18)], glyphdata.TOOLBAR), "")


if __name__ == "__main__":
    unittest.main()


def ppm_lum(name, top=0, height=None):
    with open(os.path.join(ROOT, "tests", "fixtures", name), "rb") as f:
        parts = f.read().split(maxsplit=4)
    w, h, px = int(parts[1]), int(parts[2]), parts[4]
    rows = [[(299 * px[(y * w + x) * 3] + 587 * px[(y * w + x) * 3 + 1] + 114 * px[(y * w + x) * 3 + 2]) // 1000
             for x in range(w)] for y in range(h)]
    return rows[top:top + (height or h)]


class FriendPictures(unittest.TestCase):
    """Pictures from a friend's PC (2026-11-06)."""

    def test_ruler_under_a_tool_tip(self):
        # "Main Tool" stood over the ruler's left end, higher than the numbers.
        lum = ppm_lum("ruler_tooltip.ppm", top=4, height=12)
        self.assertEqual([t for t, _x in glyphs.read_words(lum, glyphdata.TOOLBAR)], list("2345678"))

    def test_negative_position(self):
        text = glyphs.read(ppm_lum("position_minus.ppm"), glyphdata.POSITION)
        self.assertEqual(text.replace(" ", ""), "-1.5.1")
