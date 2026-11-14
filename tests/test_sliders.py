"""Tests for how a macro slider's letters are taken (run: python tests/test_sliders.py)."""

import importlib.util
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, "addon", "appModules", "melodyne")
package = types.ModuleType("melodyne_sl")
package.__path__ = [FOLDER]
sys.modules["melodyne_sl"] = package
for name in ("actuator", "devlog", "forms", "glyphdata", "glyphs", "ocr", "prefs", "screen", "winapi"):
    module = types.ModuleType("melodyne_sl." + name)
    sys.modules["melodyne_sl." + name] = module
    setattr(package, name, module)
forms = sys.modules["melodyne_sl.forms"]
for kind in ("COMBO", "CHECKBOX", "BUTTON", "SLIDER", "RADIO", "EDIT", "TEXT"):
    setattr(forms, kind, kind.lower())
forms.FormController = object
spec = importlib.util.spec_from_file_location("melodyne_sl.windows", os.path.join(FOLDER, "windows.py"))
windows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(windows)


class PercentText(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(windows.percent_text("82 %"), "82 %")
        self.assertEqual(windows.percent_text("82%"), "82 %")
        self.assertEqual(windows.percent_text("0 %"), "0 %")
        self.assertEqual(windows.percent_text("100 %"), "100 %")

    def test_range(self):
        self.assertEqual(windows.percent_text("0-80%"), "0 to 80 %, the notes differ")
        self.assertEqual(windows.percent_text("0 - 80 %"), "0 to 80 %, the notes differ")

    def test_not_a_percent(self):
        # Read while the window was being drawn, for 82 % (2026-11-14).
        for text in ("-80%", "180 %", "80-20%", "O %", "% 30", "", None):
            self.assertIsNone(windows.percent_text(text), text)


if __name__ == "__main__":
    unittest.main()
