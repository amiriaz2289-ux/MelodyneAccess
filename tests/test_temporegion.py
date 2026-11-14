"""Tests for the tempo region list's rows (run: python tests/test_temporegion.py)."""

import importlib.util
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, "addon", "appModules", "melodyne")
package = types.ModuleType("melodyne_tr")
package.__path__ = [FOLDER]
sys.modules["melodyne_tr"] = package
for name in ("actuator", "devlog", "ocr", "winapi"):
    module = types.ModuleType("melodyne_tr." + name)
    sys.modules["melodyne_tr." + name] = module
    setattr(package, name, module)
sys.modules.setdefault("ui", types.ModuleType("ui"))
spec = importlib.util.spec_from_file_location("melodyne_tr.temporegion", os.path.join(FOLDER, "temporegion.py"))
temporegion = importlib.util.module_from_spec(spec)
spec.loader.exec_module(temporegion)

# As read on 2026-11-15 (Assign Tempo, 100 %).
READ = [("= 197 bpm (I)", 459), ("2/1 = 131 bpm", 474), ("= 98 bpm (2)", 489), ("3/2", 489), ("= 87 bpm", 504),
        ("V 66 bpm (3)", 519), ("3/4 = 49 bpm (4)", 534), ("2/3 = 44 bpm", 548), ("3/5 = 39 bpm (5)", 564),
        ("1/2 = 33 bpm (6)", 579), ("Enter Subdivision...", 598)]


class Rows(unittest.TestCase):
    def test_split_row_joined(self):
        rows = temporegion.merge_rows(READ)
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[2], ("3/2 = 98 bpm (2)", 489))
        self.assertEqual(temporegion.words(rows[2][0]), "98 BPM, ratio 3/2")

    def test_only_the_ticked_row_is_current(self):
        said = [temporegion.words(t) for t, _cy in temporegion.merge_rows(READ)]
        self.assertEqual([w for w in said if "current" in w], ["66 BPM, current, 3 sub-beats"])
        self.assertEqual(said[0], "197 BPM")
        self.assertEqual(said[1], "131 BPM, ratio 2/1")

    def test_far_rows_stay_apart(self):
        self.assertEqual(len(temporegion.merge_rows([("a", 10), ("b", 25)])), 2)


if __name__ == "__main__":
    unittest.main()
