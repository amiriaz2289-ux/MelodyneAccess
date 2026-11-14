"""The metronome's volume: the wheel's steps and the dial's tool tip (metromodel.py)."""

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
metromodel = load("metromodel")


def ppm_lum(name):
    with open(os.path.join(ROOT, "tests", "fixtures", name), "rb") as f:
        parts = f.read().split(maxsplit=4)
    w, h, px = int(parts[1]), int(parts[2]), parts[4]
    return [[(299 * px[(y * w + x) * 3] + 587 * px[(y * w + x) * 3 + 1] + 114 * px[(y * w + x) * 3 + 2]) // 1000
             for x in range(w)] for y in range(h)]


class Steps(unittest.TestCase):
    def test_wheel_from_measured_values(self):
        # Seen 2026-11-08: -5.94 up -5.24 up -4.54 down -5.24 (off the ladder: after a drag).
        self.assertAlmostEqual(metromodel.after(-5.94, 1), -5.24, places=2)
        self.assertAlmostEqual(metromodel.after(-5.24, 1), -4.54, places=2)
        self.assertAlmostEqual(metromodel.after(-4.54, -1), -5.24, places=2)

    def test_ladder_from_the_top(self):
        self.assertEqual(metromodel.after(0.0, -10), -6.99)
        self.assertEqual(metromodel.after(0.0, -46), -32.17)
        self.assertEqual(metromodel.after(-32.17, -3), -34.87)

    def test_ends(self):
        self.assertEqual(metromodel.after(0.0, 3), 0.0)
        self.assertEqual(metromodel.after(-35.0, -5), -36.0)
        self.assertEqual(metromodel.notches_to_end(-6.99, True), 10)
        self.assertEqual(metromodel.notches_to_end(-6.99, False), -40)
        self.assertEqual(metromodel.notches_to_end(0.0, True), 0)
        self.assertEqual(metromodel.notches_to_end(None, False), -52)

    def test_position_round_trip(self):
        for db in metromodel.LADDER:
            self.assertAlmostEqual(metromodel.level(metromodel.position(db)), db, places=6)

    def test_spoken(self):
        self.assertEqual(metromodel.spoken(-4.19), "-4.19 dB")
        self.assertEqual(metromodel.spoken(0.0), "0.00 dB, loudest")
        self.assertEqual(metromodel.spoken(-36.0), "-36.00 dB, softest")
        self.assertEqual(metromodel.spoken(-0.0, bounded=False), "0.00 dB")


class ToolTip(unittest.TestCase):
    def test_read(self):
        # The tip as it showed over the dial (yellow box only), 2026-11-08.
        words = glyphs.read_words(ppm_lum("metronome_tip.ppm"), glyphdata.METRONOME_TIP)
        self.assertEqual(metromodel.value_from_words(words), -5.24)

    def test_words(self):
        self.assertEqual(metromodel.value_from_words([("Metronome:", 2), ("0.00", 64), ("dB", 89)]), 0.0)
        self.assertIsNone(metromodel.value_from_words([("dB", 89)]))
        self.assertIsNone(metromodel.value_from_words([("-40.00", 64)]))


if __name__ == "__main__":
    unittest.main()
