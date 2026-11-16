"""Tests for midifile (run: python -m unittest discover tests)."""

import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "midifile", os.path.join(ROOT, "addon", "appModules", "melodyne", "midifile.py"))
midifile = importlib.util.module_from_spec(spec)
spec.loader.exec_module(midifile)

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "vocal_export.mid")


def tiny_midi():
    """One track: 120 bpm, 3/4, notes C4 at 0 (1 beat) and E4 at beat 4."""
    events = (
        b"\x00\xff\x51\x03\x07\xa1\x20"              # tempo 500000 us
        b"\x00\xff\x58\x04\x03\x02\x18\x08"          # 3/4
        b"\x00\x90\x3c\x40" b"\x83\x60\x80\x3c\x00"  # C4 on, 480 ticks later off
        b"\x8b\x20\x90\x40\x40" b"\x83\x60\x80\x40\x00"   # 1440 later E4 on, off
        b"\x00\xff\x2f\x00"
    )
    return b"MThd\x00\x00\x00\x06\x00\x00\x00\x01\x01\xe0" + b"MTrk" + len(events).to_bytes(4, "big") + events


class MidiTests(unittest.TestCase):
    def test_tiny(self):
        song = midifile.parse(tiny_midi())
        self.assertEqual([(n.start, n.end, n.key) for n in song.notes], [(0, 480, 60), (1920, 2400, 64)])
        self.assertEqual(song.signatures, [(0, 3, 4)])
        self.assertEqual(song.bar_beat(1920), (2, 2, 0.0))     # 3/4: beat 4 is bar 2 beat 2
        self.assertAlmostEqual(song.seconds(1920), 2.0)        # 4 beats at 120 bpm
        self.assertEqual(song.tick_at(2, 2), 1920)

    def test_not_midi(self):
        with self.assertRaises(ValueError):
            midifile.parse(b"RIFF....")

    def test_melodyne_export(self):
        # A vocal exported by Melodyne studio 5.4.2 (2026-10-22).
        song = midifile.read(FIXTURE)
        self.assertEqual(len(song.notes), 2049)
        self.assertEqual(song.signatures, [(0, 11, 16), (5280, 5, 4)])
        self.assertEqual(song.names[1], "1_Amir-Tataloo-Treadmill-128_(Vocals)")
        first = song.notes[0]
        self.assertEqual((first.key, song.bar_beat(first.start)[:2]), (58, (2, 4)))   # A#3
        self.assertAlmostEqual(song.seconds(first.start), 4.01, places=2)
        for tick in (0, 5280, 12754, 100000, 500000):
            bar, beat, frac = song.bar_beat(tick)
            self.assertEqual(song.tick_at(bar, beat, frac), tick)
        for tick in (0, 12754, 400000):
            self.assertAlmostEqual(song.tick_at_seconds(song.seconds(tick)), tick, delta=1)
        self.assertIs(song.near(58, first.start + 100, 480), first)
        self.assertIsNone(song.near(58, first.start + 2000, 480))


class BeatHeard(unittest.TestCase):
    """A note a hair before a beat is said on that beat (2026-11-16)."""

    def test_next_beat_only_at_its_very_end(self):
        song = midifile.read(FIXTURE)
        beat = song.division * 4 // song.signatures[-1][2]
        at = song.tick_at(5, 3)
        self.assertEqual(song.bar_beat_heard(at), (5, 3))
        self.assertEqual(song.bar_beat_heard(at - beat // 100), (5, 3))      # 1 % before: beat 3
        self.assertEqual(song.bar_beat_heard(at - beat // 2), (5, 2))        # half way: still beat 2
        self.assertEqual(song.bar_beat_heard(at + beat // 2), (5, 3))

    def test_last_beat_goes_to_the_next_bar(self):
        song = midifile.read(FIXTURE)
        beat = song.division * 4 // song.signatures[-1][2]
        self.assertEqual(song.bar_beat_heard(song.tick_at(6, 1) - beat // 100), (6, 1))


if __name__ == "__main__":
    unittest.main()
