"""Tests for tempomap (run: python -m unittest discover tests)."""

import importlib.util
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, "addon", "appModules", "melodyne")
package = types.ModuleType("melodyne_t")
package.__path__ = [FOLDER]
sys.modules["melodyne_t"] = package


def load(name):
    spec = importlib.util.spec_from_file_location("melodyne_t." + name, os.path.join(FOLDER, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules["melodyne_t." + name] = module
    spec.loader.exec_module(module)
    return module


midifile = load("midifile")
tempomap = load("tempomap")
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "vocal_export.mid")
Q = 480


def song(tempos, signatures=((0, 4, 4),), quarters=64):
    return midifile.Song(Q, [midifile.Note(0, Q * quarters, 60, 1)], list(tempos), list(signatures), {})


class TempoMapTests(unittest.TestCase):
    def test_constant(self):
        s = song([(0, 500000)])
        self.assertEqual(tempomap.summary(s), "constant tempo 120 BPM, 4/4")
        self.assertEqual(tempomap.here(s, Q * 5), "120 BPM, bar 2")

    def test_offset_numbers_bars_as_melodyne(self):
        s = song([(0, 500000)])
        self.assertEqual(tempomap.here(s, Q * 5, offset=-1), "120 BPM, bar 1")

    def test_bar_average_against_beat(self):
        # Bar 2: three beats at 120, one at 60 -> 4 quarters in 2.5 s = 96 BPM.
        s = song([(0, 500000), (Q * 7, 1000000), (Q * 8, 500000)])
        self.assertAlmostEqual(tempomap.bar_tempo(s, 2), 96.0, places=3)
        self.assertEqual(tempomap.here(s, Q * 4), "120 BPM, bar 2 averages 96")

    def test_slowing_down_is_one_part(self):
        tempos = [(i * Q, int(500000 * (1 + i / 40.0))) for i in range(32)]
        words = tempomap.summary(song(tempos, quarters=32))
        self.assertIn("slowing down from 115.7 to", words)

    def test_steady_parts_and_signature(self):
        tempos = [(0, 600000), (Q * 32, 500000)]
        words = tempomap.summary(song(tempos, signatures=((0, 4, 4), (Q * 32, 3, 4)), quarters=64))
        self.assertIn("4/4, 3/4 from bar 9", words)
        self.assertIn("bars 1 to 8 about 100", words)
        self.assertIn("about 120", words)

    def test_pickup_before_the_music_does_not_count(self):
        # Make Tempo Constant left the empty pickup bar at 76.11 (2026-11-12).
        s = midifile.Song(Q, [midifile.Note(Q * 8, Q * 40, 60, 1)],
                          [(0, int(60e6 / 76.111)), (Q * 2, int(60e6 / 77.163))],
                          [(0, 2, 4), (Q * 2, 4, 4)], {})
        self.assertTrue(tempomap.is_constant(s))
        self.assertTrue(tempomap.summary(s).startswith("constant tempo 77.2 BPM"))

    def test_free_tempo_is_not_listed(self):
        if not os.path.exists(FIXTURE):
            self.skipTest("no fixture")
        s = midifile.read(FIXTURE)
        words = tempomap.summary(s)
        if not tempomap.is_constant(s):
            self.assertTrue(words.startswith("changing tempo"))
            self.assertLess(len(words), 260)


if __name__ == "__main__":
    unittest.main()
