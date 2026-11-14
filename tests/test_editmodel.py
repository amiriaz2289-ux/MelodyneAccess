"""Unit tests for the text-field model (run: python -m unittest discover tests)."""

import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "editmodel", os.path.join(ROOT, "addon", "appModules", "melodyne", "editmodel.py"))
editmodel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(editmodel)
EditModel = editmodel.EditModel


class EditModelTests(unittest.TestCase):
    def test_typing_replaces_selection(self):
        m = EditModel("440.0 Hz")
        for ch in "441":
            m.type(ch)
        self.assertEqual(m.text, "441")
        self.assertEqual(m.caret, 3)

    def test_backspace_on_selection_clears(self):
        m = EditModel("10 GB")
        self.assertEqual(m.backspace(), "10 GB")
        self.assertEqual(m.text, "")

    def test_arrows_collapse_selection(self):
        m = EditModel("10 GB")
        m.move("left")
        self.assertEqual((m.caret, m.all_selected), (0, False))
        self.assertEqual(m.char_at_caret(), "1")
        m.move("right")
        self.assertEqual(m.char_at_caret(), "0")
        m.move("end")
        self.assertEqual(m.char_at_caret(), "")

    def test_insert_and_delete_in_middle(self):
        m = EditModel("12")
        m.move("home")
        m.move("right")
        m.type("5")
        self.assertEqual(m.text, "152")
        self.assertEqual(m.delete(), "2")
        self.assertEqual(m.text, "15")
        self.assertEqual(m.backspace(), "5")
        self.assertEqual(m.text, "1")

    def test_empty(self):
        m = EditModel("")
        self.assertFalse(m.all_selected)
        self.assertEqual(m.backspace(), "")
        m.type("a")
        self.assertEqual(m.text, "a")


if __name__ == "__main__":
    unittest.main()
