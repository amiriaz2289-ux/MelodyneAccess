"""Unit tests for the pure modules (run: python -m unittest discover tests)."""

import importlib.util
import os
import sys
import types
import unittest
from collections import namedtuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG_DIR = os.path.join(ROOT, "addon", "appModules", "melodyne")

# Load catalog and screen as a package without importing the NVDA-only __init__.
pkg = types.ModuleType("melpkg")
pkg.__path__ = [PKG_DIR]
sys.modules["melpkg"] = pkg
for name in ("catalog", "lexicon", "screen", "prefs"):
    spec = importlib.util.spec_from_file_location("melpkg." + name, os.path.join(PKG_DIR, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["melpkg." + name] = mod
    spec.loader.exec_module(mod)
catalog = sys.modules["melpkg.catalog"]
screen = sys.modules["melpkg.screen"]

Word = namedtuple("Word", "text cx cy left")


def line(y, *words):
    x = 100
    out = []
    for w in words:
        out.append(Word(w, x + len(w) * 3, y, x))
        x += len(w) * 7 + 6
    return out


# Real pixels of the "Show this window when Melodyne opens" check box (checked),
# captured 2026-10-20 at screen x 630-660, y 580-598: '#' < 80, '+' < 160,
# '.' < 220, ' ' brighter.
CHECKED_DUMP = """\
...............................
...............................
................+..............
...++++++++++++##+.............
...+..........###..............
...+.........###........++.....
...+..+.....###....###+.++.....
...+.+##...###+...++..+.++.....
...+..###.###.+...++....++##+..
...+...#####..+...+##...+#.+#.+
...+....###...+.....+#+.++..#.+
...+.....#....+......+#.++..#.+
...+..........+...+..+#.++..#.+
...+..........+...+###..++..#..
....++++++++++.................
...............................
...............................
..............................."""

_LUM = {"#": 40, "+": 130, ".": 200, " ": 240}


def dump_to_lum(dump, width=None):
    rows = [[_LUM[c] for c in r] for r in dump.splitlines()]
    return [r[:width] for r in rows] if width else rows


class TitleTests(unittest.TestCase):
    def test_titles(self):
        self.assertEqual(screen.title_speech("Untitled"), "Melodyne")
        self.assertEqual(screen.title_speech("Untitled *"), "Melodyne, modified")
        self.assertEqual(screen.title_speech("Vocal take 3"), "Melodyne, Vocal take 3")
        self.assertEqual(screen.title_speech("Song*"), "Melodyne, Song, modified")
        self.assertEqual(screen.title_speech("Untitled - Melodyne"), "Melodyne")
        self.assertEqual(screen.title_speech("Melodyne - Song *"), "Melodyne, Song, modified")
        self.assertEqual(screen.title_speech("Melodyne *"), "Melodyne, modified")
        self.assertEqual(screen.title_speech("Melodyne"), "Melodyne")
        self.assertEqual(screen.title_speech("Song * - Melodyne"), "Melodyne, Song, modified")

    def test_window_title(self):
        self.assertEqual(screen.window_title("Untitled"), "Melodyne")
        self.assertEqual(screen.window_title("Untitled *"), "Melodyne *")
        self.assertEqual(screen.window_title("Vocal take"), "Melodyne - Vocal take")
        self.assertEqual(screen.window_title("Preferences"), "Melodyne - Preferences")
        self.assertEqual(screen.window_title("Untitled - Melodyne"), "Melodyne")   # older form
        self.assertIsNone(screen.window_title("Melodyne"))
        self.assertIsNone(screen.window_title("Melodyne - Preferences"))
        self.assertEqual(screen.window_title(""), "Melodyne")
        self.assertEqual(screen.bare_title("Melodyne - Preferences"), "Preferences")


class DialogTests(unittest.TestCase):
    def welcome_lines(self):
        return [
            [Word("Welcome!", 733, 166, 706)],
            line(187, "Please", "click", "on", "“Activate”", "to", "activate", "Melodyne"),
            line(200, "wish", "to", "perform", "the", "activation", "now,", "click", "on", "“Melodyne", "player”."),
            [Word("Melodyne", 978, 278, 961), Word("player", 1022, 278, 1005)],
        ]

    def test_welcome_found_and_activate_derived(self):
        lines = self.welcome_lines()
        spec = catalog.find_spec(screen.all_text(lines))
        self.assertIs(spec, catalog.WELCOME)
        places = screen.place_controls(spec, lines)
        # "melodyne player" must be the button row, not the mention in the text.
        self.assertEqual(places["melodyne player"][1], 278)
        self.assertEqual(places["activate"][1], 278)

    def test_welcome_real_ocr_without_buttons(self):
        # What Windows OCR really returned on 2026-10-20: the heading and text,
        # but none of the button captions. Positions come from the heading.
        lines = [
            [Word("0:01", 325, 111, 313)],
            [Word("Welcome!", 733, 166, 706)],
            [Word("Please", 722, 186, 707), Word('"Activate"', 804, 186, 783), Word("Melodyne", 912, 187, 890)],
            [Word('"Melodyne', 951, 200, 928), Word('player".', 999, 200, 980)],
        ]
        spec = catalog.find_spec(screen.all_text(lines))
        places = screen.place_controls(spec, lines)
        self.assertEqual(places["melodyne player"][:2], (1000, 278))
        self.assertEqual(places["activate"][:2], (1151, 278))

    def test_scaled_offsets(self):
        lines = [[Word("Welcome!", 733, 166, 706)]]
        places = screen.place_controls(catalog.WELCOME, lines, scale=1.5)
        self.assertEqual(places["melodyne player"][:2], (706 + 441, 166 + 168))

    def test_activate_in_text_is_not_a_button_when_button_row_read(self):
        lines = self.welcome_lines()
        lines[-1] = lines[-1] + [Word("Activate", 1151, 278, 1130)]
        places = screen.place_controls(catalog.WELCOME, lines)
        self.assertEqual(places["activate"], (1151, 278, 1130))

    def test_intro(self):
        lines = [
            line(301, "What", "you", "need", "to", "know", "now"),
            line(491, "To", "the", "Quick", "Start", "guide"),
            line(589, "Show", "this", "window", "when", "Melodyne", "opens", "Close"),
        ]
        spec = catalog.find_spec(screen.all_text(lines))
        self.assertIs(spec, catalog.INTRO)
        places = screen.place_controls(spec, lines)
        self.assertEqual(set(places), {"to the quick start guide", "show this window when melodyne opens", "close"})
        self.assertEqual(places["close"][1], 589)

    def test_intro_from_heading(self):
        heading = [Word(t, 0, 301, x) for t, x in
                   (("What", 729), ("you", 800), ("need", 860), ("to", 930), ("know", 970), ("now", 1060))]
        places = screen.place_controls(catalog.INTRO, [heading])
        self.assertEqual(places["to the quick start guide"][:2], (960, 491))
        self.assertEqual(places["close"][:2], (1253, 589))
        # Check box: click the box (639), label starts 9 px to its right.
        self.assertEqual(places["show this window when melodyne opens"], (639, 589, 648))

    def test_no_dialog(self):
        lines = [line(10, "B", "Bb", "A"), line(30, "New", "Track")]
        self.assertIsNone(catalog.find_spec(screen.all_text(lines)))

    def test_generic_buttons(self):
        lines = [
            line(100, "Do", "you", "want", "to", "save", "changes?"),
            line(150, "Don't", "Save", "Cancel", "Save"),
        ]
        found = [b[0] for b in screen.generic_buttons(lines)]
        self.assertEqual(found, ["don't save", "cancel", "save"])


# High Contrast 2, box at screen 276-287 x 149-160 (measured 2026-10-21):
# '@' < 50, '#' < 90, '+' < 130, '-' < 170, '.' < 210.
HC2_CHECKED = """\
###########+
#.........-@
#........-@@
#.-+-...-@@@
#-#@@---@@@#
#--@@@-@@@-#
#---@@@@@--#
#----@@@---#
#----+@+---#
#----------#
#----------#
+##########+"""
HC2_EMPTY = """\
###########+
#..........#
#..........#
#..........#
#----------#
#----------#
#----------#
#----------#
#----------#
#----------#
#----------#
+##########+"""
_HC = {"@": 30, "#": 70, "+": 110, "-": 150, ".": 190, " ": 230}


def hc_lum(dump):
    return [[_HC[c] for c in r] for r in dump.splitlines()]


class SliderKnobTests(unittest.TestCase):
    """Note Leveling's sliders as measured 2026-11-03: the line 183, the knob
    13 px wide; the second slider runs from right to left."""

    KNOB = [163, 184, 187, 189, 191, 192, 192, 191, 189, 187, 184, 176, 157]

    def row(self, left, right, knob_middle):
        out = [183] * (right - left)
        for i, v in enumerate(self.KNOB):
            out[knob_middle - 6 - left + i] = v
        return out

    def test_at_zero(self):
        self.assertEqual(screen.slider_knob_percent(self.row(745, 960, 757), 745, 757, 943), 0)

    def test_in_the_middle(self):
        self.assertEqual(screen.slider_knob_percent(self.row(745, 960, 850), 745, 757, 943), 50)

    def test_the_other_way_round(self):
        self.assertEqual(screen.slider_knob_percent(self.row(965, 1175, 1162), 965, 1162, 977), 0)
        self.assertEqual(screen.slider_knob_percent(self.row(965, 1175, 977), 965, 1162, 977), 100)

    def test_no_knob(self):
        self.assertIsNone(screen.slider_knob_percent([183] * 200, 745, 757, 943))


class TickTests(unittest.TestCase):
    def test_high_contrast(self):
        self.assertTrue(screen.tick_in_box(hc_lum(HC2_CHECKED)))
        self.assertFalse(screen.tick_in_box(hc_lum(HC2_EMPTY)))

    def test_default_look(self):
        # The Default-look capture from 2026-10-20, box only (columns 3-14, rows 3-14).
        rows = dump_to_lum(CHECKED_DUMP)
        box = [r[3:15] for r in rows[3:15]]
        self.assertTrue(screen.tick_in_box(box))
        empty = [[130] * 12] + [[130] + [235] * 10 + [130] for _ in range(10)] + [[130] * 12]
        self.assertFalse(screen.tick_in_box(empty))


class HighlightTests(unittest.TestCase):
    def test_high_contrast_rows(self):
        lay = screen.PopupLayout([], 45, 15, pad=0)
        lum = [[210] * 100 if y < 30 else [84] * 100 for y in range(45)]
        self.assertEqual(screen.layout_highlight(lum, 0, lay), 2)
        lum = [[210 + (y // 15)] * 100 for y in range(45)]   # gradient, nothing highlighted
        self.assertEqual(screen.layout_highlight(lum, 0, lay), -1)


class CheckboxTests(unittest.TestCase):
    def test_checked_real_pixels(self):
        # Strip left of the label: the label starts at column 18 of the dump.
        lum = dump_to_lum(CHECKED_DUMP, width=16)
        self.assertTrue(screen.checkbox_checked(lum))

    def test_unchecked(self):
        rows = []
        for y in range(18):
            r = []
            for x in range(16):
                border = y in (3, 14) and 3 <= x <= 14 or x in (3, 14) and 3 <= y <= 14
                r.append(130 if border else 235)
            rows.append(r)
        self.assertFalse(screen.checkbox_checked(rows))

    def test_nothing(self):
        self.assertIsNone(screen.checkbox_checked([[240] * 16 for _ in range(18)]))


prefs = sys.modules["melpkg.prefs"]


class PopupTests(unittest.TestCase):
    # Row brightness measured on the page selector's pop-up, 2026-10-20:
    # normal rows about 240, the highlighted row about 160.
    def popup(self, highlight, checked, rows=5, h=15, w=120):
        lum = []
        for y in range(rows * h):
            row_i = y // h
            bg = 160 if row_i == highlight else 245
            line = [bg] * w
            if row_i == checked and 4 <= y % h <= 10:
                for x in range(3, 12):
                    line[x] = 40
            if 5 <= y % h <= 9:          # some text
                for x in range(25, 60, 3):
                    line[x] = 30
            lum.append(line)
        return lum, [i * h + h // 2 for i in range(rows)]

    def test_highlight_and_check(self):
        lum, cys = self.popup(highlight=2, checked=0)
        self.assertEqual(screen.popup_highlight(lum, cys), 2)
        self.assertEqual(screen.popup_checked(lum, cys), 0)

    def test_white_check_on_highlighted_row(self):
        lum, cys = self.popup(highlight=1, checked=-1)
        for y in range(15 + 4, 15 + 11):
            for x in range(3, 12):
                lum[y][x] = 250
        self.assertEqual(screen.popup_checked(lum, cys), 1)

    def test_no_highlight(self):
        lum, cys = self.popup(highlight=-1, checked=3)
        self.assertEqual(screen.popup_highlight(lum, cys), -1)
        self.assertEqual(screen.popup_checked(lum, cys), 3)

    def test_rows_and_words_in(self):
        lines = [[Word("User", 50, 30, 40), Word("Interface", 90, 30, 70)], [Word("Shortcuts", 60, 15, 40)]]
        self.assertEqual(screen.popup_rows(lines), [("Shortcuts", 15), ("User Interface", 30)])
        self.assertEqual(screen.words_in(lines, (30, 22, 100, 16)), "User Interface")


class LayoutTests(unittest.TestCase):
    def test_all_rows_seen(self):
        texts = [("Shortcuts", 7), ("User Interface", 22), ("Recording", 37), ("Audio", 52), ("Check for Updates", 67)]
        lay = screen.PopupLayout(texts, 75, 15)
        self.assertEqual(lay.count, 5)
        self.assertEqual(lay.names[3], "Audio")
        self.assertEqual(lay.index_at(52), 3)

    def test_first_rows_off_screen(self):
        # Pop-up top at screen y -30: the first two rows were not read.
        texts = [("Recording", 37), ("Audio", 52), ("Check for Updates", 67)]
        lay = screen.PopupLayout(texts, 75, 15, known=prefs.PAGE_NAMES)
        self.assertEqual(lay.count, 5)
        self.assertEqual(lay.names, list(prefs.PAGE_NAMES))
        self.assertEqual(lay.index_at(37), 2)

    def test_highlight_with_offscreen_part(self):
        lay = screen.PopupLayout([("a", 7), ("b", 22), ("c", 37), ("d", 52)], 60, 15)
        # Only y 30..59 of the pop-up is on screen; row 3 (45..60) is grey.
        lum = [[160] * 100 if 30 + y >= 45 else [245] * 100 for y in range(30)]
        self.assertEqual(screen.layout_highlight(lum, 30, lay), 3)
        self.assertEqual(screen.layout_checked(lum, 30, lay), -1)


class MergedRowsTests(unittest.TestCase):
    def test_run_together_rows_not_trusted(self):
        # Real reading of the Pitch labels list (rows at 7, 22, 37): "Enet" at 14.
        lay = screen.PopupLayout([("Enet", 14), ("Latin", 31)], 45, 15, pad=0)
        self.assertEqual(lay.count, 3)
        self.assertEqual(lay.names, ["", "", ""])  # 31 is off centre too: read again
        lay = screen.PopupLayout([("English", 7), ("German", 22), ("Latin", 37)], 45, 15, pad=0)
        self.assertEqual(lay.names, ["English", "German", "Latin"])

    def test_uniform_height(self):
        self.assertTrue(screen.uniform_height(45, 15))
        self.assertTrue(screen.uniform_height(75, 15))
        self.assertFalse(screen.uniform_height(145, 15))


class ClosestTests(unittest.TestCase):
    def test_lookalikes(self):
        self.assertEqual(screen.closest("A7", ("maj7", "Δ7")), "Δ7")
        self.assertEqual(screen.closest("-", ("−", "m")), "−")
        self.assertEqual(screen.closest("Espaäol", ("English", "Deutsch", "Français", "Español", "日本語")), "Español")
        self.assertEqual(screen.closest("+/o/o", ("aug/dim", "+/o/ø")), "+/o/ø")
        self.assertIsNone(screen.closest("xyz", ("10", "25", "50", "100")))


class DashTests(unittest.TestCase):
    """Real pixels of the Audio page, 2026-10-21: Default input shows "-",
    Master output shows "1-2" (fixtures/dash_grids.py)."""

    @classmethod
    def setUpClass(cls):
        grids = {}
        with open(os.path.join(ROOT, "tests", "fixtures", "dash_grids.py"), encoding="utf-8-sig") as f:
            exec(f.read(), grids)
        cls.dash, cls.one_two = grids["DASH"], grids["ONE_TWO"]

    def test_dash(self):
        self.assertTrue(screen.lone_dash(self.dash))

    def test_text_is_not_a_dash(self):
        self.assertFalse(screen.lone_dash(self.one_two))

    def test_empty(self):
        self.assertFalse(screen.lone_dash([[235] * 20 for _ in range(12)]))


class MainWindowHelpersTests(unittest.TestCase):
    def test_digits(self):
        self.assertEqual(screen.as_digits("I.I.I"), "1.1.1")
        self.assertEqual(screen.as_digits("877.3.4"), "877.3.4")
        self.assertEqual(screen.as_digits("C Major"), "C Major")
        self.assertEqual(screen.as_digits("4/4"), "4/4")

    def test_lit(self):
        self.assertTrue(screen.is_lit([[249] * 9] * 9))
        self.assertFalse(screen.is_lit([[203] * 9] * 9))
        self.assertFalse(screen.is_lit(None))
        # The Main Tool's dark arrow over half of a lit button.
        half = [[249] * 13 for _ in range(7)] + [[20] * 13 for _ in range(6)]
        self.assertTrue(screen.is_lit(half))
        self.assertFalse(screen.is_lit([[204] * 13 for _ in range(7)] + [[20] * 13 for _ in range(6)]))

    def test_selected_span(self):
        orange, crimson, white = (200, 130, 110), (205, 50, 75), (250, 250, 250)
        width = 20
        pixels = [white] * (width * 10)
        for y in range(3, 8):
            for x in range(6, 11):
                pixels[y * width + x] = crimson
        for y in range(3, 8):                     # another note: crimson outline only
            pixels[y * width + 14] = crimson
            pixels[y * width + 15] = orange
            pixels[y * width + 16] = crimson
        self.assertEqual(screen.selected_span(pixels, width, step=2), (14, 18))
        self.assertIsNone(screen.selected_span([white] * 40, 20))

    def test_selected_span_real(self):
        # Real Note Editor pictures (BGRA), 2026-10-21: a thin selected G 6
        # (300 x 80 from screen x 660; the note is at 746-765), and many
        # notes none of them selected.
        def load(name):
            with open(os.path.join(ROOT, "tests", "fixtures", name), "rb") as f:
                return f.read()
        self.assertEqual(screen.selected_span_raw(load("editor_g6_crop.bin"), 300, 80), (88, 103))
        self.assertIsNone(screen.selected_span_raw(load("editor_none_crop.bin"), 600, 230))

    def test_pitch_rows(self):
        self.assertEqual(screen.note_number("Eb 3"), 51)
        self.assertEqual(screen.note_number("A 4"), 69)
        self.assertEqual(screen.note_number("C# 5"), 73)
        self.assertEqual(screen.note_number("Cb 3"), 59)       # Melodyne's B 3 in some keys
        self.assertEqual(screen.note_number("Fb 4"), 64)
        self.assertEqual(screen.note_number("E# 4"), 65)
        self.assertEqual(screen.note_number("B# 3"), 48)
        self.assertIsNone(screen.note_number("-"))
        # D minor: octave on D (seen 2026-10-21); rows 12 px apart.
        lines = [("A", 100), ("Ab", 112), ("G", 124), ("Gb", 136), ("F", 148), ("E", 160),
                 ("Eb", 172), ("D 5", 184), ("C#", 196)]
        rows = screen.pitch_rows(lines)
        self.assertEqual(rows, (74, 184, 12))
        self.assertEqual(screen.row_of(81, rows), 100)     # A 5
        self.assertEqual(screen.row_of(73, rows), 196)     # C# 5
        # One octave misread ("E 3" for E 5) is outvoted by two that agree.
        lines = [("E 3", 100), ("E 4", 244), ("E 3", 388)] + [("x", 100 + 12 * i) for i in range(1, 12)]
        lines.sort(key=lambda l: l[1])
        rows = screen.pitch_rows(lines)
        self.assertEqual(screen.row_of(76, rows), 100)

    def test_bar_position_cases(self):
        self.assertEqual(screen.bar_position(519, [(2, 519), (3, 721)]), (2, 1))

    def test_bar_position(self):
        marks = [(1, 100), (2, 300), (3, 500)]
        self.assertEqual(screen.bar_position(100, marks), (1, 1))
        self.assertEqual(screen.bar_position(260, marks), (1, 4))
        self.assertEqual(screen.bar_position(350, marks), (2, 2))
        self.assertIsNone(screen.bar_position(50, marks))
        # A cut "38" read "31" at the right edge; "37" misread "87".
        cleaned = screen.clean_marks([(34, 68), (35, 273), (36, 479), (37, 694), (31, 910)])
        self.assertEqual(cleaned, [(33, -137), (34, 68), (35, 273), (36, 479), (37, 694), (38, 909)])
        self.assertEqual(screen.bar_position(771, cleaned), (37, 2))
        cleaned = screen.clean_marks([(34, 68), (35, 273), (87, 479), (37, 694)])
        self.assertEqual([n for n, _x in cleaned], [33, 34, 35, 37, 39])
        # Zoomed out: a number every 4th bar.
        wide = [(1, 64), (5, 168), (9, 272)]
        self.assertEqual(screen.bar_position(64 + 26 + 13, wide), (2, 3))
        self.assertEqual(screen.bar_position(200, wide), (6, 1))
        self.assertEqual(screen.bar_position(203, wide), (6, 2))

    def test_spoken_note(self):
        self.assertEqual(screen.spoken_note("Bb 4", "-6 ct"), "B flat 4, -6 cents")
        self.assertEqual(screen.spoken_note("A 4", "0 ct"), "A 4, 0 cents")
        self.assertEqual(screen.spoken_note("C# 5", "+10 ct"), "C sharp 5, +10 cents")
        self.assertEqual(screen.spoken_note("-", "-"), "no note selected")

    def test_greyed(self):
        self.assertTrue(screen.is_greyed([[105, 190, 200], [150, 120, 210]]))
        self.assertFalse(screen.is_greyed([[0, 190, 200], [150, 120, 210]]))

    def test_coloured(self):
        self.assertTrue(screen.is_coloured([(230, 120, 60)] * 10))
        self.assertFalse(screen.is_coloured([(200, 200, 200)] * 10))


class TriangleTests(unittest.TestCase):
    def grid(self, art):
        shade = {"#": 40, "+": 150, ".": 220, " ": 250}
        return [[shade[c] for c in line] for line in art]

    def test_expanded_on_selected_row(self):
        # Real pixels, "Transport Bar" selected (white), 2026-10-21.
        art = ["               ",
               "  .+++++++++.  ",
               "   +#######+   ",
               "    +#####+    ",
               "     +###+     ",
               "      +#+      ",
               "       +       ",
               "               "]
        self.assertEqual(screen.triangle_state(self.grid(art)), "expanded")

    def test_collapsed(self):
        art = ["  #     ", "  ##    ", "  ###   ", "  ####  ", "  ##### ",
               "  ####  ", "  ###   ", "  ##    ", "  #     "]
        self.assertEqual(screen.triangle_state(self.grid(art)), "collapsed")


class PrefsTests(unittest.TestCase):
    def test_match_page(self):
        self.assertEqual(prefs.match_page("Check for Lpdates"), "Check for Updates")
        self.assertEqual(prefs.match_page("user Interface"), "User Interface")
        self.assertEqual(prefs.match_page("Shortcuts"), "Shortcuts")
        self.assertIsNone(prefs.match_page(""))

    def test_every_page_has_controls(self):
        for name, specs in prefs.PAGES:
            self.assertTrue(specs, name)
            for spec in specs:
                self.assertEqual(len(spec.rect), 4)

    def test_to_screen(self):
        self.assertEqual(prefs.to_screen((150, 50, 219, 17), (8, 31)), (158, 81, 219, 17))
        self.assertEqual(prefs.to_screen((150, 50, 219, 17), (8, 31), 1.25), (196, 93, 274, 21))

    def test_scroll_shift(self):
        import random
        rnd = random.Random(7)
        # A tall list: rows of 19 px, text 9 px high in each, grey ground.
        tall = []
        for r in range(60):
            text = [[60 if rnd.random() < 0.3 else 190 for _ in range(120)] for _ in range(9)]
            tall += [[190] * 120] * 5 + text + [[190] * 120] * 5
        view = lambda top: tall[top:top + 285]
        for move in (25, 50, 75, 147, -25, -100):
            self.assertEqual(screen.scroll_shift(view(300), view(300 + move)), move)
        self.assertEqual(screen.scroll_shift(view(300), view(300)), 0)
        other = [[rnd.choice((60, 190)) for _ in range(120)] for _ in range(285)]
        self.assertIsNone(screen.scroll_shift(view(300), other))

    def test_list_rows_named_by_print(self):
        # Shortcuts list, client x 0..359, from y 80 at some scroll position.
        spec = importlib.util.spec_from_file_location("melpkg.treedata", os.path.join(PKG_DIR, "treedata.py"))
        treedata = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(treedata)
        path = os.path.join(ROOT, "tests", "fixtures", "shortcuts_rows.txt")
        with open(path) as f:
            lum = [[int(v) for v in line.split()] for line in f if line.strip()]
        rows = screen.list_rows(lum, 22, 234)
        self.assertEqual([treedata.NAMES.get(n) for t, l, n, k in rows],
                         ["Set Cycle to Selection", "View Configuration", "Show Tracks"])
        self.assertEqual(treedata.KEYS.get(rows[0][3]), "Shift-/ (Num)")
        self.assertEqual(rows[2][3], "")
        self.assertLess(rows[1][1], 35)       # a category starts further left
        self.assertGreater(rows[2][1], 35)

    def test_position_steps(self):
        self.assertEqual(screen.parse_position("21.3.1"), (21, 3, 1))
        self.assertEqual(screen.parse_position("-1. 1 . 1"), (-1, 1, 1))
        self.assertIsNone(screen.parse_position("21.3"))
        self.assertEqual(screen.step_position(21, 4, 4, 0, 1, 1), (22, 1))
        self.assertEqual(screen.step_position(0, 1, 4, 0, 1, -1), (-1, 4))
        self.assertEqual(screen.step_position(5, 2, 3, 4, 0, -1), (1, 2))
        self.assertEqual(screen.clock(65.4), "1:05")
        self.assertEqual(screen.clock(3723), "1:02:03")

    def test_overview_time(self):
        # One row through the editor's scroll bar (2026-10-22, 1920 px):
        # ground 191, bar 180, thumb 108 / 94 over the waveform, waveform 149.
        row = [191] * 99 + [164] + [108] * 10 + [101] + [94] * 206 + [121] + [149] * 1535 \
            + [170] * 26 + [180] * 28 + [188] + [191] * 38
        ov = screen.overview(row)
        self.assertEqual(ov["thumb"], (96, 320))
        self.assertEqual(ov["audio"][0], 110)        # (101: the waveform's blended edge)
        t = screen.time_at(1552, (54, 1882), ov, 369.072)
        self.assertAlmostEqual(t, 35.5, delta=0.6)    # 35.71 on the real capture
        # The thumb at the file's end: its quiet tail (104) is audio too.
        row = [191] * 12 + [180] * 4 + [149] * 1400 + [94] * 100 + [101, 98, 103] + [104] * 22 \
            + [108] * 60 + [191] * 20
        ov = screen.overview(row)
        self.assertEqual(ov["audio"][1], 12 + 4 + 1400 + 100 + 3 + 22)
        # A row through notes is not the bar.
        self.assertIsNone(screen.overview([250] * 500 + [51] + [173] * 150 + [51] + [250] * 500))

    def test_changed_left(self):
        w, h = 100, 10
        before = bytearray([250, 250, 250, 255] * (w * h))
        after = bytearray(before)
        for y in range(3, 7):
            for x in range(40, 60):            # the newly selected note
                after[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes([120, 40, 200])
            for x in range(10, 20):            # the note selected before, same row
                after[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes([100, 100, 100])
        self.assertEqual(screen.changed_left(bytes(before), bytes(after), w, h), 40)
        self.assertEqual(screen.changed_left(bytes(before), bytes(after), w, h, avoid=15), 40)
        self.assertIsNone(screen.changed_left(bytes(before), bytes(before), w, h))
        moved = bytes([0, 0, 0, 255] * (w * h))      # the whole view scrolled
        self.assertIsNone(screen.changed_left(bytes(before), moved, w, h))

    def test_no_octave_no_rows(self):
        # A short editor (2026-10-22): D down to F, no octave in view - the
        # octave is unknown, so no rows (a D 4 row is not a D 3 row).
        lines = [(n, 324 + 14 * i) for i, n in enumerate(["D", "C#", "C", "B", "A#", "A", "G#", "G", "F#", "F"])]
        self.assertIsNone(screen.pitch_rows(lines))

    def test_file_for_track(self):
        settings = importlib.util.spec_from_file_location("melpkg.settingsfile", os.path.join(PKG_DIR, "settingsfile.py"))
        sf = importlib.util.module_from_spec(settings)
        settings.loader.exec_module(sf)
        paths = ["D:\\Music\\Amir Tataloo - Alo 3 [320].mp3", "D:\\Music\\Amir Tataloo - Tabassome Dard (320).mp3"]
        self.assertEqual(sf.file_for_track("Amir Tataloo...Alo 3 [320]", paths), paths[0])
        self.assertEqual(sf.file_for_track("Amir Tatal0o...Alo 3 [320]", paths), paths[0])
        self.assertIsNone(sf.file_for_track("Amir Tataloo...", paths))
        more = paths + ["D:\\Music\\Amir Tataloo - Chesham Faghat Zoome Roo To.mp3"]
        self.assertEqual(sf.file_for_track("ir T...Roo To", more), more[2])
        self.assertIsNone(sf.file_for_track("Something else", paths))
        # The user's track: "Billie " lost, 0 read as O, "]" as ")" (2026-11-08).
        vocal = more + [r"D:\Music\Billie Eilish - WILDFLOWER (Isolated Vocals) [kOEgia0uT2c].mp3"]
        self.assertEqual(sf.file_for_track("Eilis...kOEgiaOuT2c)", vocal), vocal[3])
        self.assertEqual(sf.file_for_track("Billie Eilis...kOEgia0uT2c]", vocal), vocal[3])

    def test_lexicon_values(self):
        lexicon = sys.modules["melpkg.lexicon"]
        self.assertEqual(lexicon.correct("Automaticaly"), "Automatically")
        self.assertEqual(lexicon.correct("tch labels:"), "Pitch labels:")
        # A key of the main window is not the Preferences label "Minor:".
        self.assertEqual(lexicon.correct("D Minor"), "D Minor")


if __name__ == "__main__":
    unittest.main()
