"""Tests for tempoedit's white-area finder (run: python -m unittest discover tests)."""

import importlib.util
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, "addon", "appModules", "melodyne")
package = types.ModuleType("melodyne_te")
package.__path__ = [FOLDER]
sys.modules["melodyne_te"] = package
for name in ("actuator", "devlog", "ocr"):
    module = types.ModuleType("melodyne_te." + name)
    sys.modules["melodyne_te." + name] = module
    setattr(package, name, module)
sys.modules.setdefault("ui", types.ModuleType("ui"))
spec = importlib.util.spec_from_file_location("melodyne_te.tempoedit", os.path.join(FOLDER, "tempoedit.py"))
tempoedit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tempoedit)


def editor_column(white=99):
    """As measured 2026-11-12 (Edit Tempo, 100 %): ruler, the time signature
    strip, a line, the white area, the curve, the grey area, the pitch grid."""
    return ([200] * 20 + [60] + [205] * 10 + [60] + [230] * 23 + [60]
            + [250] * white + [40, 40] + [226] * 98 + [60] + ([255] * 12 + [236] * 12) * 8)


def pitch_grid_column():
    """The Tempo Editor closed: ruler, then the pitch grid's rows."""
    return [200] * 20 + [60] + [205] * 10 + [60] + ([255] * 12 + [236] * 12) * 20


class WhiteAreaTests(unittest.TestCase):
    def test_found_under_the_signature_strip(self):
        top, bottom = tempoedit.white_area(editor_column())
        self.assertEqual((top, bottom), (56, 154))

    def test_not_found_with_the_editor_closed(self):
        self.assertIsNone(tempoedit.white_area(pitch_grid_column()))

    def test_drag_near_the_top_far_from_the_curve(self):
        y = tempoedit.drag_height([editor_column(), editor_column(60)], 0)
        self.assertEqual(y, 56 + tempoedit.BELOW_TOP)

    def test_no_drag_when_the_curve_is_too_high(self):
        # A fast tempo near the top of the scale: little white left.
        self.assertIsNone(tempoedit.drag_height([editor_column(), editor_column(14)], 0))

    def test_no_drag_when_a_column_is_not_seen(self):
        self.assertIsNone(tempoedit.drag_height([editor_column(), pitch_grid_column()], 0))


class BarXTests(unittest.TestCase):
    def setUp(self):
        spec2 = importlib.util.spec_from_file_location("melodyne_te.midifile", os.path.join(FOLDER, "midifile.py"))
        self.midifile = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(self.midifile)

    def test_numbered_bar(self):
        self.assertEqual(tempoedit.bar_x([(1, 100), (5, 500)], 5), 500)

    def test_bar_between_numbers_by_the_tempo_map(self):
        # Zoomed out the ruler numbers every 4th bar; 4/4 at 120 then 60 from bar 3:
        # bar 3 is 4 s in, bar 5 at 12 s - so 3 lies a third of the way, not half.
        q = 480
        song = self.midifile.Song(q, [], [(0, 500000), (q * 8, 1000000)], [(0, 4, 4)], {})
        self.assertEqual(tempoedit.bar_x([(1, 100), (5, 400)], 3, song, 0), 200)

    def test_not_known_without_the_map(self):
        self.assertIsNone(tempoedit.bar_x([(1, 100), (5, 500)], 3))


class SignatureValid(unittest.TestCase):
    def test_valid(self):
        for text in ("3/4", "4/4", "6/8", "12/8", "7/16", "1/1", "5/2"):
            self.assertTrue(tempoedit.signature_valid(text), text)

    def test_not_valid(self):
        for text in ("", None, "3", "3/", "/4", "33", "4/3", "0/4", "4/0", "4/44", "3//4", "123/4"):
            self.assertFalse(tempoedit.signature_valid(text), text)


if __name__ == "__main__":
    unittest.main()
