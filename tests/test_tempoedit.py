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


class SignatureField(unittest.TestCase):
    """The field as NVDA's other edit fields speak (2026-11-16)."""

    KEYS = {"/": 0x6F, "B": 0x08, "D": 0x2E, "L": 0x25, "R": 0x27, "H": 0x24, "E": 0x23}

    def run_keys(self, orig, keys):
        tempoedit.typing.update(text=None, pos=0, orig=orig)
        said = [tempoedit.typing_key(self.KEYS.get(k) or 0x60 + int(k)) for k in keys]
        return tempoedit.field_now(), said

    def test_typed_replaces_the_selection(self):
        self.assertEqual(self.run_keys("6/4", "3/4"), ("3/4", ["3", "/", "4"]))

    def test_backspace_says_what_went(self):
        # As in the trace: 2, Left, Right three times, Backspace four times.
        text, said = self.run_keys("6/4", "2LRRRBBBB")
        self.assertEqual(text, "")
        self.assertEqual(said, ["2", "2", "", "", "", "", "", "", ""])

    def test_backspace_in_the_middle(self):
        self.assertEqual(self.run_keys("4/4", "LB"), ("4/4", [ "4", None]))
        self.assertEqual(self.run_keys("4/4", "EB8"), ("4/8", ["", "4", "8"]))

    def test_delete_and_home_end(self):
        self.assertEqual(self.run_keys("4/4", "HD3"), ("3/4", ["4", "/", "3"]))
        self.assertEqual(self.run_keys("12/8", "HRRE"), ("12/8", ["1", "2", "/", ""]))

    def test_now_and_blank(self):
        tempoedit.typing.update(text=None, pos=0, orig="6/4")
        self.assertEqual(tempoedit._spell(tempoedit.field_now()), "6 slash 4")
        self.assertEqual(tempoedit._spell(""), "blank")


class SignatureValid(unittest.TestCase):
    def test_valid(self):
        for text in ("3/4", "4/4", "6/8", "12/8", "7/16", "1/1", "5/2"):
            self.assertTrue(tempoedit.signature_valid(text), text)

    def test_not_valid(self):
        for text in ("", None, "3", "3/", "/4", "33", "4/3", "0/4", "4/0", "4/44", "3//4", "123/4"):
            self.assertFalse(tempoedit.signature_valid(text), text)


if __name__ == "__main__":
    unittest.main()
