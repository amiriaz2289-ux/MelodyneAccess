"""Tests for navmodel (run: python -m unittest discover tests)."""

import importlib.util
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "addon", "appModules", "melodyne")


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(PKG, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


midifile = load("midifile")
navmodel = load("navmodel")

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "wildflower_export.mid")
# (A commercial song's notes: kept on the developer's computer, not in the
# repository - without it these tests are skipped.)
HAVE_FIXTURE = os.path.exists(FIXTURE)
NEEDS_FIXTURE = unittest.skipUnless(HAVE_FIXTURE, "tests/fixtures/wildflower_export.mid not present")
# The bar lines of the Note Editor's ruler for that song (2026-10-28,
# maximized window): bars -3 to 11, tempo changing.
MARKS = [(-3, 367), (-2, 472), (-1, 577), (0, 682), (1, 787), (2, 891), (3, 996), (4, 1118), (5, 1219),
         (6, 1319), (7, 1414), (8, 1511), (9, 1617), (10, 1741), (11, 1862)]


def notes(*specs):
    return [midifile.Note(start, start + 100, key, 1) for start, key in specs]


@NEEDS_FIXTURE
class NavTests(unittest.TestCase):
    def test_calibrate_from_ruler(self):
        song = midifile.read(FIXTURE)
        self.assertEqual(navmodel.calibrate(MARKS, song), -5)     # Alt+Home: start -4.1.1
        axis = navmodel.time_axis(MARKS, song, -5)
        self.assertLess(axis[2], 2)
        # The B 3 clicked on screen at x 995-1003 starts at tick 36506.
        b3 = next(n for n in song.notes if n.start == 36506 and n.key == 59)
        self.assertAlmostEqual(navmodel.x_of(b3.start, song, axis), 997, delta=3)

    def test_axis_from_two_bar_lines_read(self):
        # A 7/4 bar, then 5/4 ones (a friend's song, 2026-11-06): the ruler
        # showed bars 2 and 3, and the guessed bar 1 line one 5/4 bar before
        # bar 2 put a note of bar 1 14 px off. The two lines read are exact.
        song = midifile.Song(480, notes((0, 60)), [(0, 500000)], [(0, 7, 4), (3360, 5, 4)], {})
        x_at = lambda tick: 100 + 400 * song.seconds(tick)
        read = [(b, x_at(song.tick_at(b, 1))) for b in (2, 3)]
        # As screen.clean_marks guesses them: one bar further each way, as wide.
        (b2, x2), (b3, x3) = read
        marks = [(1, x2 - (x3 - x2))] + read + [(4, x3 + (x3 - x2))]
        inner = marks[1:-1] if len(marks) >= 4 else marks
        axis = navmodel.time_axis(inner, song, 0)
        tick = song.tick_at(1, 6)
        self.assertAlmostEqual(navmodel.x_of(tick, song, axis), x_at(tick), delta=0.5)
        guessed = navmodel.time_axis(marks, song, 0)
        self.assertGreater(abs(navmodel.x_of(tick, song, guessed) - x_at(tick)), 5)

    def test_drawn_note_between_separations(self):
        w, h = 60, 21
        raw = bytearray([250, 250, 250, 255] * (w * h))
        for y in range(7, 14):
            for x in range(5, 55):                     # one blob, x 105-154 ...
                raw[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes([0xA1, 0xE0, 0xF4])
            raw[(y * w + 30) * 4:(y * w + 30) * 4 + 3] = bytes([0x99, 0x99, 0x99])   # ... split at 130
        # The export says 128-150: the drawn note is 131-154 (after the line).
        self.assertEqual(navmodel.drawn_note(raw, 100, 200, w, h, 128.0, 150.0, 210, 12), (131, 154, 210))
        self.assertIsNone(navmodel.drawn_note(bytearray([250, 250, 250, 255] * (w * h)), 100, 200, w, h,
                                              128.0, 150.0, 210, 12))

    def test_few_bar_lines_do_not_count(self):
        # Offset 3 would leave only bars 4-6 of the file in view (3 lines:
        # always on a line); the right offset 0 keeps all 6.
        tempos = [(0, 500000), (1920, 400000), (3840, 600000), (5760, 450000), (7680, 550000), (9600, 500000)]
        song = midifile.Song(480, notes((0, 60)), tempos, [(0, 4, 4)], {})
        marks = [(b, 100 + 200 * song.seconds(song.tick_at(b, 1))) for b in range(1, 7)]
        self.assertEqual(navmodel.calibrate(marks, song, offsets=range(-2, 4)), 0)

    def test_steady_tempo_is_not_guessed(self):
        song = midifile.Song(480, notes((0, 60)), [(0, 500000)], [(0, 4, 4)], {})
        marks = [(b, 100 + 50 * b) for b in range(1, 9)]
        self.assertIsNone(navmodel.calibrate(marks, song))

    def test_calibrate_by_notes_when_tempo_is_steady(self):
        # 120 bpm 4/4: a bar is 2 s. Notes at uneven places in bars 1-8.
        starts = [0, 700, 2100, 2500, 3900, 5000, 6100, 7300, 8800, 9100, 11000, 12500, 13300, 14000]
        ns = [midifile.Note(t, t + 200, 60 + (i % 5), 1) for i, t in enumerate(starts)]
        song = midifile.Song(480, ns, [(0, 500000)], [(0, 4, 4)], {})
        offset = -2                                   # Melodyne's bar -1 is the file's bar 1
        marks = [(b + offset, 100 + 100 * (b - 1)) for b in range(1, 10)]
        self.assertIsNone(navmodel.calibrate(marks, song))     # the ruler alone cannot tell
        drawn = [(100 + 100 * (song.seconds(n.start) / 2.0), 500 - 10 * n.key) for n in ns]

        def is_note_at(x, y):
            return any(abs(x - 3 - dx) <= 2 and abs(y - dy) <= 2 for dx, dy in drawn)

        found = navmodel.calibrate_by_notes(marks, song, ns, lambda key: 500 - 10 * key, (90, 1000), is_note_at)
        self.assertEqual(found, offset)

    def test_velocity_and_playable(self):
        song = midifile.read(FIXTURE)
        self.assertTrue(all(16 <= n.velocity <= 127 for n in song.notes))
        some = navmodel.playable(song.notes)
        self.assertTrue(all(n.end > n.start for n in some))
        quiet = navmodel.playable(song.notes, skip_faint=True)
        self.assertLess(len(quiet), len(some))

    def test_first_from_playhead(self):
        ns = notes((0, 60), (100, 62), (300, 64))
        self.assertEqual(navmodel.first_from(ns, 100, 1), 1)
        self.assertEqual(navmodel.first_from(ns, 150, 1), 2)
        self.assertEqual(navmodel.first_from(ns, 150, -1), 1)
        self.assertIsNone(navmodel.first_from(ns, 400, 1))
        self.assertIsNone(navmodel.first_from(ns, 0, -1))

    def test_selection_like_a_list(self):
        ns = notes((0, 60), (100, 62), (200, 64), (300, 65))
        sel = navmodel.Selection()
        self.assertIsNone(sel.plan(ns, 1, False))
        sel.done(("select", ns[1]))
        step = sel.plan(ns, 1, True)
        self.assertEqual(step, ("add", ns[2]))
        sel.done(step, ns)
        sel.done(sel.plan(ns, 1, True), ns)                # three notes: 62 64 65
        self.assertEqual([n.key for n in sel.chosen], [62, 64, 65])
        step = sel.plan(ns, -1, True)                  # back: the last one off
        self.assertEqual(step, ("remove", ns[3], ns[2]))
        sel.done(step, ns)
        self.assertEqual([n.key for n in sel.chosen], [62, 64])
        sel.done(sel.plan(ns, -1, True), ns)               # 64 off: only the anchor
        self.assertEqual([n.key for n in sel.chosen], [62])
        step = sel.plan(ns, -1, True)                  # past the anchor: grows left
        self.assertEqual(step, ("add", ns[0]))
        sel.done(step, ns)
        self.assertEqual(sel.span(), (ns[0], ns[1]))
        step = sel.plan(ns, 1, False)                  # a plain arrow: the neighbour only
        self.assertEqual(step, ("select", ns[1]))
        sel.done(step, ns)
        self.assertEqual(sel.chosen, [ns[1]])
        sel.done(("select", ns[3]))
        self.assertEqual(sel.plan(ns, 1, False), ("edge", None))

    def test_looks_chosen(self):
        w, h = 10, 6

        def picture(outline, inside):
            raw = bytearray([250, 250, 250, 255] * (w * h))
            for y in range(1, 5):
                for x in range(1, 9):
                    edge = y in (1, 4) or x in (1, 8)
                    r, g, b = outline if edge else inside
                    raw[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes([b, g, r])
            return raw

        crimson, pale, outline = (0xAD, 0x01, 0x01), (0xF4, 0xE0, 0xA1), (0xB1, 0x15, 0x1A)
        self.assertTrue(navmodel.looks_chosen(picture(crimson, crimson), w, h))
        self.assertFalse(navmodel.looks_chosen(picture(outline, pale), w, h))     # crimson edge, pale inside
        self.assertFalse(navmodel.looks_chosen(bytearray([250, 250, 250, 255] * (w * h)), w, h))

    def test_rows_moved(self):
        w, h, row = 40, 120, 12
        raw = bytearray([250, 250, 250, 255] * (w * h))

        def note(cx, cy, colour):
            for y in range(cy - 3, cy + 4):
                for x in range(cx - 5, cx + 6):
                    raw[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes(reversed(colour))

        note(20, 60, (0xF4, 0xE0, 0xA1))        # an unchosen note where it was
        note(26, 36, (0xC0, 0x20, 0x50))        # the chosen one, two rows up
        self.assertEqual(navmodel.rows_moved(raw, w, h, 60, row, 11, True), 2)
        self.assertIsNone(navmodel.rows_moved(raw, w, h, 60, row, 11, False))
        self.assertEqual(navmodel.semitones_words(1), "a semitone")
        self.assertEqual(navmodel.semitones_words(12), "an octave")
        self.assertEqual(navmodel.semitones_words(2), "2 semitones")

    def test_pixels_changed(self):
        a = bytes([250, 250, 250, 255] * 400)
        few = bytearray(a)
        for i in range(4):                       # the mouse pointer: 4 pixels
            few[i * 4] = 0
        many = bytearray(a)
        for i in range(60):                      # a note moved: many
            many[i * 4] = 0
        self.assertFalse(navmodel.pixels_changed(a, bytes(few)))
        self.assertTrue(navmodel.pixels_changed(a, bytes(many)))

    def test_join_adds_one_note(self):
        ns = notes((0, 60), (0, 64), (100, 62))
        sel = navmodel.Selection()
        sel.done(("select", ns[0]))
        sel.done(("join", ns[1]))
        self.assertEqual(sel.chosen, [ns[0], ns[1]])
        self.assertIs(sel.anchor, ns[0])
        self.assertIs(sel.active, ns[1])
        sel.done(("join", ns[1]))
        self.assertEqual(len(sel.chosen), 2)

    def test_active_note_left_out(self):
        ns = notes((0, 60), (100, 62), (200, 64))
        sel = navmodel.Selection()
        sel.done(("select", ns[1]))
        rest = [ns[0], ns[2]]                          # ns[1] found hidden
        self.assertEqual(sel.plan(rest, 1, False), ("select", ns[2]))
        self.assertEqual(sel.plan(rest, -1, False), ("select", ns[0]))

    def test_neighbour_above_and_below(self):
        a = midifile.Note(1000, 1400, 60, 90)
        ns = [midifile.Note(0, 200, 70, 90),           # far before: out of reach
              midifile.Note(900, 1100, 64, 90),        # sounds with it, 4 up
              midifile.Note(1200, 1300, 62, 90),       # sounds with it, 2 up
              a,
              midifile.Note(1500, 1700, 61, 90),       # just after, 1 up
              midifile.Note(1450, 1600, 57, 90),       # just after, below
              midifile.Note(1100, 1200, 60, 90)]       # the same pitch: never
        self.assertIs(navmodel.neighbour(ns, a, True, 960), ns[2])
        self.assertIs(navmodel.neighbour(ns, a, False, 960), ns[5])
        self.assertIsNone(navmodel.neighbour(ns, ns[0], False, 300))
        self.assertIsNone(navmodel.neighbour([a], a, True, 960))

    def test_box_starts_away_from_other_notes(self):
        f3 = midifile.Note(1000, 1100, 53, 90)
        fs3 = midifile.Note(1000, 1200, 54, 90)        # F# 3 sounds above it
        e3 = midifile.Note(900, 950, 52, 90)           # E 3 ended below it
        near = [e3, f3, fs3]

        def x_at(tick):
            return tick / 10.0                          # 10 ticks a pixel

        # Rows 12 px apart, F 3 at y 400: above is busy, below is free.
        starts = navmodel.box_starts(f3, near, x_at, 105, 100, 110, 400, 400, 12, 100, 700)
        # (Down a column clear of where the F# 3 begins, at x 100.)
        self.assertEqual(starts[0], (107, 412))
        self.assertNotIn((105, 388), starts)
        # Not along its own row: the F# 3 above sounds there too.
        self.assertNotIn((93, 400), starts)
        alone = navmodel.box_starts(f3, [f3], x_at, 105, 100, 110, 400, 400, 12, 100, 700)
        self.assertIn((93, 400), alone)                  # its own row, before it
        # An E 3 joined to the one before (it ends where this one begins):
        # the box goes down the far side of it.
        e3a = midifile.Note(800, 1000, 52, 90)
        e3b = midifile.Note(1000, 1100, 52, 90)
        starts = navmodel.box_starts(e3b, [e3a, e3b], x_at, 105, 100, 110, 400, 400, 12, 100, 700)
        self.assertEqual(starts[0], (107, 388))
        self.assertTrue(navmodel.bare_run([(250, 250, 250)] * 6, 6))
        self.assertFalse(navmodel.bare_run([(250, 250, 250)] * 5 + [(0xF4, 0xE0, 0xA1)], 6))

    def test_remap_after_new_export(self):
        old = notes((0, 60), (100, 62))
        new = notes((0, 60), (104, 62))
        sel = navmodel.Selection()
        sel.done(("select", old[1]))
        sel.remap(new)
        self.assertIs(sel.active, new[1])

    def test_remap_deleted_note_keeps_its_place(self):
        old = notes((0, 57), (1000, 60), (2000, 57), (3000, 62))
        new = [old[0], old[1], old[3]]                  # the A 3 at 2000 deleted
        sel = navmodel.Selection()
        sel.done(("select", old[2]))
        sel.remap(new)
        self.assertIsNot(sel.active, old[0])           # not the A 3 far before
        self.assertEqual(sel.chosen, [])
        self.assertEqual(sel.plan(new, 1, False), ("select", old[3]))
        self.assertEqual(sel.plan(new, -1, False), ("select", old[1]))

    def test_key_names(self):
        self.assertEqual(navmodel.key_name(69), "A 4")
        self.assertEqual(navmodel.key_name(70), "A# 4")
        self.assertEqual(navmodel.key_name(70, flats=True), "Bb 4")
        self.assertEqual(navmodel.key_name(59), "B 3")

    def test_click_point(self):
        w, h = 30, 21
        raw = bytearray([250, 250, 250, 255] * (w * h))
        for y in range(7, 14):                         # a note from x 105 on, rows 7-13
            for x in range(5, 30):
                raw[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes([0xA1, 0xE0, 0xF4])   # BGR of F4E0A1
        point = navmodel.click_point(raw, 100, 200, w, h, 105.0, 140.0, 211, 12)
        self.assertEqual(point, (122, 211))                      # its middle
        # Never towards a note's ends (Melodyne's length tool is there).
        point = navmodel.click_point(raw, 100, 200, w, h, 105.0, 111.0, 211, 12)
        self.assertEqual(point, (108, 211))                      # 6 px wide: its middle
        self.assertEqual(navmodel.safe_x(100, 200, 0.99), 170)
        self.assertEqual(navmodel.safe_x(100, 200, 0.0), 130)
        self.assertEqual(navmodel.safe_x(100, 105), 102)
        self.assertIsNone(navmodel.click_point(bytearray([250, 250, 250, 255] * (w * h)), 100, 200, w, h,
                                               105.0, 140.0, 211, 12))


@NEEDS_FIXTURE
class BarCounts(unittest.TestCase):
    """How Melodyne's bars are counted against the export's."""

    def test_the_best_is_found_where_calibrate_cannot_tell(self):
        song = midifile.read(FIXTURE)
        expected = navmodel.calibrate(MARKS, song)
        self.assertEqual(navmodel.best_offset(MARKS, song), expected)

    def test_no_marks_no_count(self):
        self.assertIsNone(navmodel.best_offset([], midifile.read(FIXTURE)))

    def test_the_key_is_the_song_not_its_notes(self):
        song = midifile.read(FIXTURE)
        key = navmodel.tempo_key(song)
        song.notes = song.notes[:-1]         # (a note deleted)
        self.assertEqual(navmodel.tempo_key(song), key)
        song.division += 1
        self.assertNotEqual(navmodel.tempo_key(song), key)


class SmartSelection(unittest.TestCase):
    """What Melodyne's Select Special commands chose in its exports (2026-11-03)."""

    def setUp(self):
        self.all = [types.SimpleNamespace(start=i * 10, end=i * 10 + 9, key=k)
                    for i, k in enumerate((60, 62, 72, 67, 65, 69, 48, 60))]

    def keys(self, found):
        return [n.key for n in found]

    def test_same_pitch(self):
        self.assertEqual(self.keys(navmodel.same_pitch(self.all, self.all[:1])), [60, 60])

    def test_several_chosen_each_count(self):
        self.assertEqual(self.keys(navmodel.same_pitch(self.all, [self.all[0], self.all[1]])), [60, 62, 60])

    def test_all_octaves(self):
        self.assertEqual(self.keys(navmodel.same_pitch_class(self.all, self.all[:1])), [60, 72, 48, 60])

    def test_fifths_above_and_below(self):
        # C: C, the G above, the F below - in every octave.
        self.assertEqual(self.keys(navmodel.with_fifths(self.all, self.all[:1])), [60, 72, 67, 65, 48, 60])

    def test_following_begins_with_it(self):
        self.assertEqual(navmodel.from_note_on(self.all, self.all[6]), self.all[6:])

    def test_invert(self):
        self.assertEqual(navmodel.all_but(self.all, self.all[1:]), self.all[:1])

    def test_range_after_a_note_chosen_alone_keeps_it(self):
        # Melodyne's Shift+click after a Ctrl+click: chosen, and the range too.
        sel = navmodel.Selection()
        sel.done(("select", self.all[0]))
        sel.kept = [self.all[0]]
        sel.chosen = [self.all[0], self.all[3]]
        sel.anchor = sel.active = self.all[3]
        sel.done(("add", self.all[4]), self.all)
        self.assertEqual(sel.chosen, [self.all[0], self.all[3], self.all[4]])

    def test_a_plain_choice_forgets_the_kept(self):
        sel = navmodel.Selection()
        sel.kept = [self.all[0]]
        sel.done(("select", self.all[2]))
        sel.done(("add", self.all[3]), self.all)
        self.assertEqual(sel.chosen, [self.all[2], self.all[3]])

    def test_walk(self):
        self.assertIs(navmodel.step_from(self.all, self.all[1], 1), self.all[2])
        self.assertIs(navmodel.step_from(self.all, self.all[1], -1), self.all[0])
        self.assertIsNone(navmodel.step_from(self.all, self.all[-1], 1))
        self.assertIs(navmodel.step_from(self.all, None, 1), self.all[0])

    def test_walk_from_a_note_out_of_the_list(self):
        gone = types.SimpleNamespace(start=15, end=19, key=61)
        self.assertIs(navmodel.step_from(self.all, gone, 1), self.all[2])
        self.assertIs(navmodel.step_from(self.all, gone, -1), self.all[1])


class CutJoin(unittest.TestCase):
    """As Melodyne's export showed them (2026-11-03): D 4 55184-56532 cut near
    56079, and joined to the C 4 after it."""

    @staticmethod
    def spans(*items):
        return [types.SimpleNamespace(start=s, end=e, key=k) for s, e, k in items]

    def test_cut(self):
        after = self.spans((55184, 56075, 62), (56075, 56532, 62), (56532, 57161, 60))
        first, second = navmodel.cut_parts(55184, 56532, 56079, after, 100)
        self.assertEqual((first.end, second.start, second.end), (56075, 56075, 56532))

    def test_a_part_may_round_to_another_pitch(self):
        after = self.spans((55184, 56075, 62), (56075, 56532, 61))
        self.assertIsNotNone(navmodel.cut_parts(55184, 56532, 56079, after, 100))

    def test_not_cut(self):
        before = self.spans((55184, 56532, 62), (56532, 57161, 60))
        self.assertIsNone(navmodel.cut_parts(55184, 56532, 56079, before, 100))

    def test_cut_elsewhere_is_no_cut(self):
        after = self.spans((55184, 55500, 62), (55500, 56532, 62))
        self.assertIsNone(navmodel.cut_parts(55184, 56532, 56079, after, 100))

    @staticmethod
    def picture(width, height, *spots):
        raw = bytearray([250, 250, 250, 255] * (width * height))
        for x, y in spots:
            i = (y * width + x) * 4
            raw[i:i + 4] = bytes([60, 40, 200, 255])     # BGRA: a note's red
        return raw

    def test_centre_of_the_note_at_this_column(self):
        # Thin and long on line 3, thick around line 10 at column 7.
        spots = [(x, 3) for x in range(20)] + [(x, y) for x in range(5, 10) for y in range(8, 13)]
        self.assertEqual(navmodel.note_centre_at(self.picture(20, 16, *spots), 100, 200, 20, 16, 107, 208, 12), 210)

    def test_centre_found_through_stripes(self):
        spots = [(9, y) for y in range(8, 13)]
        self.assertEqual(navmodel.note_centre_at(self.picture(20, 16, *spots), 100, 200, 20, 16, 107, 208, 12), 210)

    def test_loudest_part_of_the_note(self):
        # x 0-39 thin (2 px), thickest (6 px) at x 26, which is inside 30-70 %.
        spots = [(x, y) for x in range(40) for y in (9, 10)] + [(26, y) for y in range(7, 13)]
        x = navmodel.loudest_x(self.picture(40, 20, *spots), 100, 200, 40, 20, 100, 139, 210, 12, 8)
        self.assertEqual(x, 126)

    def test_loudest_part_never_near_the_ends(self):
        # Thickest at x 2 (near the start): not taken; the middle of the rest instead.
        spots = [(x, y) for x in range(40) for y in (9, 10)] + [(2, y) for y in range(5, 15)]
        x = navmodel.loudest_x(self.picture(40, 20, *spots), 100, 200, 40, 20, 100, 139, 210, 12, 8)
        self.assertTrue(112 <= x <= 127)
        self.assertIsNone(navmodel.loudest_x(self.picture(10, 20), 100, 200, 10, 20, 100, 109, 210, 12, 8))

    def test_centre_of_nothing_drawn(self):
        self.assertIsNone(navmodel.note_centre_at(self.picture(20, 16), 100, 200, 20, 16, 107, 208, 12))

    def test_first_part_may_end_with_the_second(self):
        after = self.spans((23493, 23910, 45), (23704, 23910, 47))
        first, second = navmodel.cut_parts(23493, 23910, 23700, after, 40)
        self.assertEqual((first.key, second.start), (45, 23704))

    @staticmethod
    def notes(*items):
        return [types.SimpleNamespace(start=s, end=e, key=k, velocity=v) for s, e, k, v in items]

    def outcome(self, whole, tick, *after, others=((30000, 30500, 60, 90),)):
        all_before = self.notes(whole, *others)
        before = set((n.start, n.end, n.key, n.velocity) for n in all_before)
        return navmodel.cut_outcome(all_before[0], tick, before, self.notes(*others, *after), 40)

    def test_outcome_two_parts(self):
        first, second, cut = self.outcome((23493, 23910, 47, 105), 23700, (23493, 23910, 45, 103), (23704, 23910, 47, 106))
        self.assertEqual((first.key, second.key, cut), (45, 47, 23704))

    def test_outcome_cut_near_where_two_joined_notes_met(self):
        # Measured 2026-11-06: D 4 joined with C 4, then cut 4 px before their old boundary.
        first, second, cut = self.outcome((55184, 56991, 62, 96), 56380, (55184, 56382, 62, 103), (56564, 57161, 60, 58))
        self.assertEqual((first.end, second.start, second.key, cut), (56382, 56564, 60, 56382))

    def test_outcome_gap_far_from_the_cut_is_no_cut(self):
        self.assertIsNone(self.outcome((55184, 56991, 62, 96), 56000, (55184, 56382, 62, 103), (56564, 57161, 60, 58)))

    def test_outcome_a_sibilant_after_it(self):
        first, second, cut = self.outcome((15793, 16170, 65, 58), 15981, (15793, 15982, 65, 66))
        self.assertIsNone(second)
        self.assertEqual((first.end, cut), (15982, 15982))

    def test_outcome_cut_at_a_sibilants_edge(self):
        first, second, cut = self.outcome((11347, 11815, 54, 87), 11581, (11347, 11815, 54, 99))
        self.assertIsNone(second)
        self.assertEqual((first.velocity, cut), (99, 11581))

    def test_outcome_nothing_changed(self):
        self.assertIsNone(self.outcome((11347, 11815, 54, 87), 11581, (11347, 11815, 54, 87)))

    def test_outcome_another_note_changed(self):
        whole = (15793, 16170, 65, 58)
        other = (30000, 30500, 60, 90)
        after = self.notes((15793, 15982, 65, 66), (30000, 30500, 60, 91))
        self.assertIsNone(navmodel.cut_outcome(self.notes(whole)[0], 15981, {whole, other}, after, 40))

    def test_outcome_pitch_changed_alone_is_no_cut(self):
        self.assertIsNone(self.outcome((11347, 11815, 54, 87), 11581, (11347, 11815, 55, 87)))

    def test_outcome_shortened_elsewhere_is_no_cut(self):
        self.assertIsNone(self.outcome((15793, 16170, 65, 58), 15981, (15793, 16050, 65, 66)))

    def test_outcome_cut_elsewhere_is_no_cut(self):
        self.assertIsNone(self.outcome((55184, 56532, 62, 80), 56079, (55184, 55500, 62, 80), (55500, 56532, 62, 81)))

    def test_join(self):
        after = self.spans((55184, 56991, 62), (57161, 57300, 60))
        self.assertEqual(navmodel.joined_note(55184, 56532, after).end, 56991)

    def test_not_joined(self):
        before = self.spans((55184, 56532, 62), (56532, 57161, 60))
        self.assertIsNone(navmodel.joined_note(55184, 56532, before))


class HelperClick(unittest.TestCase):
    """The note clicked before Melodyne's arrows: on its body, not on the thin
    line at its row's middle (A 2 at 641 drawn at 646, 2026-11-16)."""

    def test_on_the_body(self):
        width, height, left, top = 40, 25, 980, 629          # rows 12 px, centre y 641
        raw = bytearray([0xFA, 0xFA, 0xFA, 255] * (width * height))
        def paint(y, x0, x1):
            for x in range(x0, x1 + 1):
                i = ((y - top) * width + (x - left)) * 4
                raw[i:i + 3] = bytes([0xA1, 0xE0, 0xF4])
        paint(641, 990, 1011)                                 # the thin line
        for y in (645, 646, 647):
            paint(y, 993, 1012)                               # the body
        x, y = navmodel.click_point(bytes(raw), left, top, width, height, 990.7, 1011.3, 641, 12)
        self.assertIn(y, (645, 646, 647))
        self.assertTrue(997 <= x <= 1005)


class CutAfterJoin(unittest.TestCase):
    """A joined note cut again (2026-11-16, trace): Melodyne cut where the two
    met and gave the second part the old end, up to the next note."""

    class N:
        def __init__(self, start, end, key, velocity):
            self.start, self.end, self.key, self.velocity = start, end, key, velocity

    def setUp(self):
        N = self.N
        self.joined = N(687824, 689294, 48, 77)
        self.next = N(689727, 690793, 56, 80)
        self.other = N(685378, 686200, 47, 60)
        self.before = set((n.start, n.end, n.key, n.velocity) for n in (self.joined, self.next, self.other))

    def test_the_cut_is_taken(self):
        N = self.N
        after = [self.other, N(687824, 688496, 48, 40), N(688496, 689727, 56, 90), self.next]
        out = navmodel.cut_outcome(self.joined, 688559, self.before, after, 196)
        self.assertIsNotNone(out)
        first, second, cut = out
        self.assertEqual((first.start, first.end, second.start, cut), (687824, 688496, 688496, 688496))

    def test_not_past_the_next_note(self):
        N = self.N
        after = [self.other, N(687824, 688496, 48, 40), N(688496, 689900, 56, 90), self.next]
        self.assertIsNone(navmodel.cut_outcome(self.joined, 688559, self.before, after, 196))

    def test_another_note_changed_is_still_refused(self):
        N = self.N
        after = [N(685378, 686300, 47, 60), N(687824, 688496, 48, 40), N(688496, 689727, 56, 90), self.next]
        self.assertIsNone(navmodel.cut_outcome(self.joined, 688559, self.before, after, 196))


class DrawnNote(unittest.TestCase):
    """A thin note line off its row's centre, rows 12 px (2026-11-15)."""

    def capture(self, width, height, line_y, x0, x1):
        raw = bytearray([0xFA, 0xFA, 0xFA, 255] * (width * height))      # bare grid
        for x in range(x0, x1 + 1):
            i = (line_y * width + x) * 4
            raw[i:i + 3] = bytes([0x7F, 0x15, 0xB1])                     # outline red (BGR)
        return bytes(raw)

    def test_half_a_row_misses_it(self):
        raw = self.capture(60, 25, 20, 10, 40)        # 8 px below the centre (y 12)
        self.assertIsNone(navmodel.drawn_note(raw, 0, 0, 60, 25, 10, 40, 12, 12))

    def test_three_quarters_find_it(self):
        raw = self.capture(60, 25, 20, 10, 40)
        self.assertEqual(navmodel.drawn_note(raw, 0, 0, 60, 25, 10, 40, 12, 12 * 1.5), (10, 40, 20))


if __name__ == "__main__":
    unittest.main()
