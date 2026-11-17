"""
The panels of Melodyne's main window as tool bars NVDA can use.

Melodyne draws its main window itself. The add-on presents its parts as
panels, like the panes of any Windows program:

    F6 / Shift+F6    next / previous panel; after the last, back to the work area
    Tab / Shift+Tab  next / previous control in the panel (arrows too)
    Escape           back to the work area (Melodyne's own keys work there)

Panels: Transport (the bar at the top), Tracks (one row of controls per
track) and Note Editor (the tool bar above the notes). Every control is a
real NVDA object with Melodyne's own name (taken from its tooltips,
2026-10-21) and its state read from the screen.

Positions are in the main window's client area at 96 DPI, measured on
Melodyne 5.4.2.006, 2026-10-21 (client area 1912 x 981). The transport
controls are centred in the window; the panel buttons at the left and right
edges stay there.
"""

import time

import controlTypes
import eventHandler
import ui

from . import actuator, devlog, forms, glyphdata, glyphs, navmodel, ocr, screen, winapi

LEFT, CENTER, RIGHT = "left", "center", "right"

# The tool bar's letters, and the Amplitude Tool's "+1.20 dB".
LEVEL_SHAPES = {c: list(glyphdata.TOOLBAR.get(c, [])) + list(glyphdata.LEVELS.get(c, []))
                for c in set(glyphdata.TOOLBAR) | set(glyphdata.LEVELS)}

# (kind, label, anchor, x, y, width, height, probe, description)
# x is measured from the anchor: the client area's left edge, its middle or
# its right edge, to the control's left edge.
TRANSPORT = (
    (forms.BUTTON, "Info Pane Left", LEFT, 19, 14, 16, 18, None, "Shows or hides the Inspector"),
    (forms.BUTTON, "Tracks", LEFT, 44, 14, 16, 18, None, "Shows or hides the track list"),
    (forms.BUTTON, "Note Editor", LEFT, 68, 14, 16, 18, None, "Shows or hides the Note Editor"),
    # Melodyne studio only (tooltip "Sound Editor", 2026-10-21).
    (forms.BUTTON, "Sound Editor", LEFT, 89, 14, 16, 18, None, "Shows or hides the Sound Editor"),
    # The level of Melodyne's main output (Preferences, Audio, Master output),
    # 2026-11-08: a slider without a tool tip of its own until pressed.
    (forms.VOLUME, "Master Volume", CENTER, -337, 14, 150, 21, None, "Up and Down: a step. 0: 0 dB"),
    (forms.BUTTON, "Record", CENTER, -175, 14, 20, 18, None,
     "Records on the tracks with Record Enable on. Num star too"),
    (forms.BUTTON, "Stop", CENTER, -152, 14, 20, 18, None, "Twice: back to the start"),
    # Start is not drawn pressed while playing when it was clicked (seen
    # 2026-10-21): playing is told from the position display moving.
    (forms.BUTTON, "Start", CENTER, -129, 14, 20, 18, None, ""),
    (forms.TOGGLE, "Cycle", CENTER, -106, 14, 20, 18, "lit", ""),
    (forms.EDIT, "Position", CENTER, -73, 13, 124, 21, None, "Bar.beat.tick; type a bar number and Enter"),
    (forms.EDIT, "Key", CENTER, 63, 13, 58, 21, None, ""),
    (forms.EDIT, "Time signature", CENTER, 141, 13, 40, 21, None, ""),
    # The metronome's dial (no tooltip name of its own: its tip shows the
    # volume, "Metronome: -4.19 dB"). Measured 2026-11-08.
    (forms.DIAL, "Metronome", CENTER, 182, 13, 21, 22, "dial",
     "Space or M: on or off. Up and Down: volume"),
    # Starts left of the "~" a free tempo shows before the number.
    (forms.EDIT, "Tempo", CENTER, 207, 13, 64, 21, None, ""),
    # Melodyne studio: a menu with Edit Tempo and Assign Tempo.
    (forms.BUTTON, "Tempo options", CENTER, 281, 15, 10, 16, None, ""),
    (forms.TOGGLE, "Auto-Stretch", CENTER, 298, 13, 38, 21, "lit", ""),
    (forms.BUTTON, "Info Pane Right", RIGHT, -33, 14, 16, 18, None, ""),
)

# Relative to the tool bar's centre line; x from the Note Editor's left edge.
EDITOR = (
    (forms.RADIO, "Edit Mode", 19, 16, "coloured", "mode"),
    (forms.RADIO, "Note Assignment Mode", 43, 16, "coloured", "mode"),
    (forms.RADIO, "Main Tool", 74, 16, "lit", "tool"),
    (forms.RADIO, "Pitch Tool", 99, 16, "lit", "tool"),
    (forms.RADIO, "Formant Tool", 122, 16, "lit", "tool"),
    (forms.RADIO, "Amplitude Tool", 145, 16, "lit", "tool"),
    (forms.RADIO, "Time Tool", 169, 16, "lit", "tool"),
    (forms.RADIO, "Note Separation Tool", 192, 16, "lit", "tool"),
    (forms.TEXT, "Selected Note", 220, 69, None, ""),
    (forms.TEXT, "Offset in cents from the specified pitch", 299, 70, None, ""),
    (forms.BUTTON, "Correct Pitch Macro", 380, 26, None, ""),
    (forms.BUTTON, "Quantize Time Macro", 419, 26, None, ""),
    (forms.BUTTON, "Note Leveling Macro", 456, 26, None, ""),
)
EDITOR_RIGHT = (
    # x from the client area's right edge
    (forms.BUTTON, "Options", -33, 18, True),
)

# The Inspector (Info Pane Left or Right): four tabs, then the controls of the
# chosen tab. Rectangles (x, y, width, height) are measured from the centre of
# the "Track" tab's caption (2026-10-21, right pane at 1745,115 on screen;
# the left pane has the same layout).
INSPECTOR_TABS = (("Track", 0), ("Note", 45), ("Project", 92), ("File", 137))
INSPECTOR = {
    "Track": (
        (forms.EDIT, "Track name", (-3, 23, 143, 17), None),
        (forms.COMBO, "Input", (70, 50, 70, 17), None),
        (forms.TOGGLE, "Record Enable", (75, 72, 25, 16), "lit"),
        (forms.COMBO, "Output", (70, 129, 70, 17), None),
        (forms.TOGGLE, "Mute", (75, 150, 25, 16), "lit"),
        (forms.TOGGLE, "Solo", (75, 171, 25, 16), "lit"),
        (forms.EDIT, "Track Level", (0, 274, 63, 17), None),
        (forms.EDIT, "Pan", (70, 274, 35, 17), None),
        (forms.EDIT, "Pitch offset", (23, 340, 40, 17), None),
        (forms.EDIT, "Formant offset", (101, 340, 39, 17), None),
        (forms.BUTTON, "Apply Offsets", (-3, 366, 143, 17), None),
    ),
    "Note": (
        # The three Pitch boxes (verified 2026-10-21 with a note selected):
        # note name "Bb 3", deviation "+10 ct", frequency "234.4 Hz". Typing
        # into them changes the note (0 + Enter in the deviation: 0 ct).
        (forms.EDIT, "Pitch", (68, 23, 72, 17), None),
        (forms.EDIT, "Pitch deviation", (68, 44, 72, 17), None),
        (forms.EDIT, "Frequency", (68, 65, 72, 17), None),
        (forms.EDIT, "Pitch Modulation", (68, 94, 72, 17), None),
        (forms.EDIT, "Pitch Drift", (68, 115, 72, 17), None),
        (forms.EDIT, "Formants", (68, 144, 72, 17), None),
        (forms.EDIT, "Amplitude", (68, 165, 72, 17), None),
        (forms.BUTTON, "Note Off", (68, 186, 72, 17), None),
        (forms.EDIT, "Attack Speed", (68, 212, 72, 17), None),
        (forms.EDIT, "Sibilant Balance", (68, 233, 72, 17), None),
        # Narrower than the pane: wider ones reached the window's frame.
        (forms.TEXT, "File", (68, 262, 80, 17), None),
        (forms.TEXT, "Algorithm", (68, 283, 80, 17), None),
    ),
    "Project": (
        # Without the file icons at the left (OCR read "nngCS.wav" with them).
        (forms.TEXT, "Files in the project", (-12, 41, 150, 120), None),
    ),
    "File": (
        (forms.COMBO, "Folders", (-2, 24, 126, 17), None),
    ),
}
NUMERIC = {"Position", "Tempo", "Time signature", "Track Level", "Pan", "Pitch offset", "Formant offset",
           "Pitch deviation", "Frequency", "Pitch Modulation", "Pitch Drift", "Formants", "Amplitude",
           "Attack Speed", "Sibilant Balance"}

# One track row: (kind, label, centre x from the left edge, centre y from the
# centre of the track's name, width, probe).
TRACK_ROW = (
    (forms.TOGGLE, "Edit Notes in Editor", 180, 0, 16, "coloured"),
    (forms.TOGGLE, "Display Notes for Reference in Editor", 159, 0, 16, "coloured"),
    (forms.TOGGLE, "Mute", 31, 17, 20, "lit"),
    (forms.TOGGLE, "Solo", 54, 17, 20, "lit"),
    (forms.TOGGLE, "Record Enable", 77, 17, 20, "lit"),
)
TRACK_HEADER = (7, 79, 198)        # x, top, width of the column with the track names


PANES = ("Info Pane Left", "Info Pane Right", "Tracks", "Note Editor", "Sound Editor")
# The Inspector's own words (its tabs and buttons): never a track's name.
INSPECTOR_WORDS = ("Track", "Note", "Project", "File", "Note Off", "Input", "Output", "Pan", "Track Level")

# Pitch names, with the tool bar's digits for octaves not seen in the names
# yet (the same font, only fainter).
PITCH_LETTERS = dict(glyphdata.PITCH_NAMES)
for _d in "0123456789":
    if _d not in PITCH_LETTERS and _d in glyphdata.TOOLBAR:
        PITCH_LETTERS[_d] = glyphdata.TOOLBAR[_d]
# A pitch name as read left of the notes: "A", "C#", "Ab", "C 4", "D -1".
_PITCH_NAME = __import__("re").compile(r"^[A-G](#|b)?( ?-?\d)?$")

# Melodyne's detection algorithms (Algorithm menu). The Inspector shortens
# them ("Polypho...ustain").
ALGORITHMS = ("Universal", "Percussive", "Percussive Pitched", "Melodic", "Polyphonic Sustain",
              "Polyphonic Decay")


def algorithm_name(text):
    """The full name of a shortened algorithm name, matched by its ends."""
    head, sep, tail = text.partition("...")
    if not sep:
        return text
    head, tail = head.strip().lower()[-4:], tail.strip().lower()[-4:]
    for name in ALGORITHMS:
        low = name.lower()
        if (not head or head in low) and (not tail or low.endswith(tail)):
            return name
    return text


def tilde_first(lum):
    """True if a field's text starts with "~": a flat wavy mark (at most 4 px
    high, 4 or more wide) set apart before the number."""
    letters = glyphs.segment(glyphs.binarize(lum or []))
    if len(letters) < 2:
        return False
    _gap, _top, rows = letters[0]
    return len(rows) <= 4 and len(rows[0]) >= 4 and letters[1][0] >= 2


def probe_lit(field):
    left, top, width, height = field.rect
    cx, cy = left + width // 2, top + height // 2
    return screen.is_lit(ocr.luminance(cx - 6, cy - 6, 13, 13))


def probe_coloured(field):
    left, top, width, height = field.rect
    return screen.is_coloured(ocr.colours(left, top, width, height))


def probe_dial(field):
    from . import metronome
    return bool(metronome.state(field.rect))


PROBES = {"lit": probe_lit, "coloured": probe_coloured, "dial": probe_dial}


class Layout:
    """Where things are in the main window right now."""

    _told_dy = 0

    def __init__(self, hwnd):
        rect = winapi.client_rect_on_screen(hwnd)
        self.ok = bool(rect)
        self.origin = rect[:2] if rect else (0, 0)
        self.size = rect[2:] if rect else (0, 0)
        self.scale = winapi.dpi_scale(hwnd)
        if rect:
            # With two songs open, Melodyne shows a bar of tabs above the
            # Transport and everything below it moves down (23 px: "position
            # not read", 2026-10-28). The window is taken as starting there.
            dy = self._tabs_height()
            if dy:
                self.origin = (self.origin[0], self.origin[1] + dy)
                self.size = (self.size[0], self.size[1] - dy)

    def _tabs_height(self):
        """Pixels the song tabs take at the top of the window (0 without tabs).

        Found on the right of the window, where no tab reaches: the tool bar
        starts lighter than the dark border above it, 6 px down without tabs.
        """
        s = self.scale
        x = self.origin[0] + self.size[0] - int(300 * s)
        lum = ocr.luminance(x, self.origin[1], 1, int(60 * s))
        if not lum:
            return 0
        border = lum[0][0]
        for y, row in enumerate(lum):
            if row[0] > border + 40:
                dy = y - int(6 * s)
                if dy < int(12 * s):
                    return 0
                if dy != Layout._told_dy:
                    devlog.trace("layout: song tabs, %d px" % dy)
                Layout._told_dy = dy
                return dy
        return 0

    def at(self, anchor, x, y, width, height):
        """Screen rectangle of a control given in 96-DPI client units."""
        s = self.scale
        if anchor == CENTER:
            left = self.size[0] // 2 + int(x * s)
        elif anchor == RIGHT:
            left = self.size[0] + int(x * s)
        else:
            left = int(x * s)
        return (self.origin[0] + left, self.origin[1] + int(y * s), max(1, int(width * s)), max(1, int(height * s)))

    def editor_bar(self):
        """(left, centre y) of the Note Editor's tool bar on screen, or None.

        Found by the orange icon of the selected mode (Edit Mode or Note
        Assignment Mode) at its left end. With the Inspector shown, the editor
        starts 206 px further right (measured 2026-10-21)."""
        s = self.scale
        for left in (0, 206):
            x0 = self.origin[0] + int((left + 12) * s)
            top = self.origin[1] + int(60 * s)
            height = self.size[1] - int(60 * s)
            width = int(50 * s)
            if height <= 0:
                # A window too small to hold the editor (just restored, or
                # while Windows lays it out): an error every 250 ms before.
                return None
            pixels = ocr.colours(x0, top, width, height)
            if not pixels:
                return None
            rows = {}
            for i, (r, g, b) in enumerate(pixels):
                if r > 150 and r - b > 70:
                    rows[i // width] = rows.get(i // width, 0) + 1
            for cy, half in icon_blocks(rows, s):
                # A blob of the track's waveform at the left of the overview
                # looked like the icon (the ruler read at the overview,
                # 2026-10-28): the waveform goes on to the right, the tool
                # bar has no orange there.
                beside = ocr.colours(x0 + width, top + cy - half, int(80 * s), 2 * half + 1)
                if beside and sum(1 for r, g, b in beside if r > 150 and r - b > 70) > 6:
                    continue
                return self.origin[0] + int(left * s), top + cy
        return None


def icon_blocks(rows, scale=1.0):
    """(centre, half height) of each block of rows that looks like a small
    orange icon, top first (rows: y -> number of orange pixels in that row).
    A waveform is orange too, but mostly wide (many pixels per row)."""
    block = []
    for y in sorted(rows) + [None]:
        if y is not None and block and y - block[-1] <= 2:
            block.append(y)
            continue
        if block:
            height = block[-1] - block[0] + 1
            widest = max(rows[b] for b in block)
            if 5 * scale <= height <= 22 * scale and widest <= 18 * scale:
                yield (block[0] + block[-1]) // 2, height // 2
        block = [y] if y is not None else []


def icon_rows(rows, scale=1.0):
    """The centre of the first block of rows that looks like a small orange icon."""
    return next((cy for cy, _half in icon_blocks(rows, scale)), None)


class MainController(forms.FormController):
    """Builds the panels of the main window and moves between them."""

    PANELS = ("transport", "tracks", "inspector", "editor", "sound")
    NAMES = {"transport": "Transport", "tracks": "Tracks", "inspector": "Inspector",
             "editor": "Note Editor tools", "sound": "Sound Editor"}

    def __init__(self, app):
        super().__init__(app)
        self.form = None
        self.hwnd = 0
        self._last = {}       # panel -> key of the field last focused
        from .notenav import NoteNav
        self.nav = NoteNav(self)

    # -- FormController -------------------------------------------------

    def parent_object(self, form):
        return self.app.main_window_object(form.hwnd)

    # The metronome's dial (metronome.py).
    def toggle_dial(self, field):
        from . import metronome
        metronome.toggle(self, field.form.hwnd, field=field)

    def turn_dial(self, field, notches=0, end=None):
        from . import metronome
        metronome.turn(self, field.form.hwnd, notches, end, field=field)

    def menu_checked_rows(self, field, names):
        """Rows of one of Melodyne's own menus that are on, or None if not
        known. Tempo options: the Tempo Editor's mode now shown, from the
        menu bar (Options > Show Tempo Editor) - its list draws no ticks."""
        if field.label != "Tempo options":
            return None
        from . import tempo
        mode = tempo._mode["value"]     # read before the list opened (remember)
        return {i for i, n in enumerate(names) if mode and n.strip() == mode}

    def before_list(self, field):
        """Tempo options with the Tempo Editor open: Melodyne's button then
        CLOSES the editor with its click - the list comes only with the
        next one (2026-11-12, three times in the trace: "not open after 1.5 s,
        clicked again", the list came, and "Edit Tempo" was then not checked).
        That second click made everything look wrong. Now: the state is read
        first (the menu's tick, no list open); open, one click, then said
        what it did; never a second click."""
        if field.label != "Tempo options":
            return False
        from . import tempo
        hwnd = field.form.hwnd
        mode = tempo.read_mode(hwnd)
        if not mode:
            return False                 # closed: Melodyne's list of modes
        devlog.trace("tempo options: the editor is open (%s): one click, no second" % mode)

        def after():
            found = forms.open_lists(self.pid)
            if found:
                self.open_list(field, found=found[-1])      # (a list after all: shown)
                return
            now = tempo.read_mode(hwnd)
            devlog.trace("tempo options: after the click the editor is %r" % (now,))
            tempo._editor_words(hwnd, "Tempo options")
            self._tempo_options_words(field)

        if not actuator.click(self.pid, *field.center, settle=200,
                              guard=lambda: not forms.open_lists(self.pid),
                              on_done=lambda: actuator.later(700, after)):
            ui.message("Melodyne is not in front")
        return True

    def _tempo_options_words(self, field):
        """What Enter on Tempo options will do now, said with the button."""
        from . import tempo
        import time
        if time.time() - getattr(self, "_list_chosen_at", 0.0) < 2.0:
            # Back on the button right after a mode was chosen from its list:
            # Melodyne opens the editor a moment later, and "Tempo Editor
            # closed. Enter: Edit Tempo or Assign Tempo" was said just before
            # "Tempo Editor open" (2026-11-14). Said by the change itself.
            field.description = ""
            return
        mode = tempo._mode["value"]
        field.description = ("Tempo Editor open, %s. Enter closes it" % mode) if mode else \
            "Tempo Editor closed. Enter: Edit Tempo or Assign Tempo"

    def menu_command_instead(self, field, title):
        """Tempo options: the mode already shown chosen again. Melodyne's own
        list only switches modes, and a posted Options > Show Tempo Editor
        command does not close the editor either (measured 2026-11-10: only
        the menu bar chosen by hand closes it): the way is said."""
        if field.label != "Tempo options":
            return False
        from . import tempo
        # (The mode read as the button was focused: read now, with Melodyne's
        # own list open, the menu bar closed that list, 2026-11-08.)
        title = title.split("	")[0].strip()
        if not title or title != tempo._mode["value"]:
            return False
        actuator.later(350, ui.message, "Tempo Editor already open, %s. To close it: Alt+O, Show Tempo Editor, %s"
                       % (title, title))
        return True

    def menu_command_chosen(self, field, title):
        """A command chosen from one of Melodyne's own menus on a panel (the
        Tempo options: Edit Tempo, Assign Tempo): what it did, said."""
        if field.label == "Tempo options":
            from . import tempo
            tempo.after_command(field.form.hwnd, title.split("	")[0].strip())

    def value_committed(self, field):
        # A tempo or time signature typed: the synced tempo map is old now
        # (the bars, the times and the tempo said by Alt+Shift+P / T).
        if field.label in ("Tempo", "Time signature") and getattr(self.app, "sync", None) is not None:
            self.app.sync.edited()
            self.tempo_changed()

    _typed = None        # (field, the number typed, the value before, when): a tempo not read back yet

    @staticmethod
    def _number(text):
        import re
        m = re.search(r"\d+(?:\.\d+)?", text or "")
        return float(m.group(0)) if m else None

    def value_typed(self, field, typed, old):
        # A tempo or time signature typed: one of the user's own undo steps, as
        # a tempo command is (Ctrl+Z said "no edit of yours" after it) - but
        # only once Melodyne is seen to have taken it (value_taken). Recorded
        # at once, a tempo Melodyne refused counted all the same: typed in
        # Assign Tempo it stayed 96.30, two "tempo 65" steps were recorded,
        # and three Edit > Undo then went past the user's edits into the
        # file's import - its tempo came back as detected (2026-11-16).
        # Named by what was typed, not by the field read back: while playing
        # the Tempo field changes by itself ("undo, Tempo about 95.00",
        # 2026-11-12).
        import re
        import time
        self._typed = None
        if field.form.id != "transport" or field.label not in ("Tempo", "Time signature"):
            return
        new = re.sub(r"[^\d./]", "", typed or "")
        before = re.sub(r"[^\d./]", "", old or "")
        if not new:
            return
        try:
            same = abs(float(new) - float(before)) < 0.005 if "/" not in new else new == before
        except ValueError:
            same = new == before
        if same:
            return
        self._typed = (field, new, old, time.time())
        actuator.later(2500, self._typed_not_taken, field)

    def value_taken(self, field, old):
        """The field read back changed: Melodyne took the typed value."""
        import time
        typed, self._typed = self._typed, None
        if typed is None or not self._same_field(typed[0], field) or time.time() - typed[3] > 5:
            return
        new = typed[1]
        if field.label == "Tempo" and self._assign_mode():
            # In Assign Tempo the field is the selection's average: taken only
            # if it now shows (about) what was typed.
            now, want = self._number(field.value), self._number(new)
            if now is None or want is None or abs(now - want) > 0.05 * want:
                devlog.trace("tempo typed %s, the field shows %r: not counted" % (new, field.value))
                return
        self.nav.step_edit_once("tempo", "%s %s" % (field.label.lower(), new))
        devlog.trace("%s typed %s, taken (%r): an undo step" % (field.label, new, field.value))

    def _typed_not_taken(self, field):
        """Still not taken a moment later: Melodyne kept its value."""
        typed = self._typed
        if typed is None or not self._same_field(typed[0], field):
            return
        self._typed = None
        devlog.trace("%s typed %s, Melodyne kept %r: no undo step" % (field.label, typed[1], field.value))
        if field.label == "Tempo" and self._assign_mode():
            ui.message("not taken: in Assign Tempo the Tempo field is the average of the bars selected; "
                       "select bars first with Alt+Shift+S and Alt+Shift+E")

    @staticmethod
    def _same_field(a, b):
        """The same field of the same panel (its object may be made anew)."""
        return a is b or (a.label == b.label and getattr(a.form, "id", None) == getattr(b.form, "id", None))

    def _assign_mode(self):
        from . import tempo
        hwnd = winapi.find_window("GNWindowDoc")
        try:
            return bool(hwnd) and tempo.editor_open(hwnd) is True and tempo.read_mode(hwnd) == "Assign Tempo"
        except Exception:
            return False

    def say_tempo_info(self, hwnd, what):
        """Alt+Shift+P: the tempo at the playhead; Alt+Shift+T: the song's
        tempo in a sentence - from Melodyne's own tempo map (the synced
        export: exact, nothing read off the screen)."""
        from . import tempomap
        sync = getattr(self.app, "sync", None)
        if sync is None:
            return

        def go(song, what=what):
            if winapi.foreground() != hwnd:
                return
            if sync.finding():
                ui.message("Melodyne is still finding the notes")
                return
            if song is None:
                ui.message("the tempo could not be read; Alt+M reads the notes, then try again")
                return
            known = self._bars_known(hwnd)
            offset = sync.offset if known and sync.offset is not None else None
            if what == "summary":
                # (Bars not known: numbered as the export counts them, said so.)
                words = tempomap.summary(song, offset if offset is not None else 0)
                import re
                ui.message(words if offset is not None or not re.search(r"bars? \d", words)
                           else words + " (bars as the file counts them)")
                return
            layout = Layout(hwnd)
            now = self.read_position(layout) if layout.ok else None
            if now is None or offset is None:
                ui.message("tempo here not known: the position or the bars were not read")
                return
            tick = song.tick_at(now[0] - offset, now[1], (now[2] - 1) / 4.0)
            if tick is None or tick < 0:
                ui.message("before the song: no tempo here")
                return
            words = tempomap.here(song, tick, offset)
            devlog.trace("tempo here: %s at %s (tick %d)" % (words, now, tick))
            ui.message(words)

        if sync.song is not None and (not sync.stale or sync.song is not self._tempo_dirty):
            # (Notes edited since: the tempo map is still Melodyne's.)
            go(sync.song)
            return
        if self.playing:
            # No export while it plays ("the tempo could not be read" was said
            # each time, 2026-11-12): read once it stops.
            waiting = self._tempo_wait
            waiting["what"] = what
            if waiting.get("for_stop"):
                return
            waiting["for_stop"] = True
            ui.message("the tempo changed; it is read when playback stops")

            def stopped():
                waiting["for_stop"] = False
                self.say_tempo_info(hwnd, waiting["what"])

            self._after_playback(hwnd, stopped, lambda: waiting.update(for_stop=False))
            return
        # Pressed again while the notes are read: only the last key's answer,
        # once (each press had queued its own read and its own answer).
        waiting = self._tempo_wait
        waiting["what"] = what
        if waiting["busy"] and time.time() - waiting["since"] < 25:
            return
        waiting.update(busy=True, since=time.time())
        ui.message("reading the tempo first")

        tries = [3]

        def read(song):
            if song is None and tries[0] > 0 and not sync.finding():
                # Stopped by a key (the Alt of the next Alt+Shift+P stopped the
                # export, and "the tempo could not be read" was said four times,
                # 2026-11-12): read again once the keys rest.
                tries[0] -= 1
                sync.check_now(read, anywhere=True)
                return
            waiting["busy"] = False
            go(song, waiting["what"])       # (the last key pressed meanwhile)

        sync.check_now(read, anywhere=True)

    _tempo_wait = {"busy": False, "since": 0.0, "what": None}
    _tempo_dirty = False       # the synced song whose tempo map a tempo edit made old
    _stop_watch = {"gen": 0}

    def tempo_changed(self):
        """A tempo command, a typed tempo or time signature, an undo: the
        synced tempo map is old (until the next export)."""
        sync = getattr(self.app, "sync", None)
        if sync is not None and sync.song is not None:
            self._tempo_dirty = sync.song

    def _after_playback(self, hwnd, then, give_up=None, tries=150):
        """then() once playback has stopped (looked at every 0.4 s, 60 s at
        most); one watch at a time - the newest wish. give_up() otherwise."""
        self._stop_watch["gen"] += 1
        gen = self._stop_watch["gen"]

        def look(left):
            if gen != self._stop_watch["gen"] or left <= 0 or winapi.foreground() != hwnd:
                if give_up:
                    give_up()
                return
            if self.playing:
                actuator.later(400, look, left - 1)
                return
            then()

        actuator.later(400, look, tries)

    # The Master Volume (mastervol.py) and the Sound Editor's sliders
    # (soundeditor.py: dragged a pixel a step, their tool tip read).
    def turn_volume(self, field, notches=0, end=None):
        if field.form.id == "sound":
            from . import soundeditor
            # A horizontal slider stays put within 3 px of where it was
            # pressed (measured 2026-11-10): its step is the smallest move it
            # takes; the Gain knob moves by the pixel.
            kind = getattr(field, "sound", "")
            if kind == "envelope":
                # Up / Down its level; Page Up / Page Down (5 notches) its time;
                # Home / End the first and last point.
                if end is not None:
                    soundeditor.choose_point(self, field, end=end)
                elif abs(notches) >= 5:
                    soundeditor.env_move(self, field, dx=(notches // 5) * soundeditor.ENV_TIME_STEP)
                else:
                    soundeditor.env_move(self, field, dy=-notches * soundeditor.ENV_STEP)
                return
            if kind == "bars" and end is not None:
                # Home / End: the first and last bar (a level dragged to an
                # end would be a jump of tens of dB).
                soundeditor.choose_bar(self, field, end=end)
                return
            if kind == "formant" and end is not None:
                ui.message("formants have no ends; 0 puts them back")
                return
            if kind == "formant" and abs(notches) >= 5:
                # (The formant drag accelerates: Page Up is its own size.)
                soundeditor.turn(self, field, soundeditor.FORMANT_PAGE * (1 if notches > 0 else -1))
                return
            if kind == "vertical" and end is not None:
                soundeditor.to_end(self, field, 400 if end == "top" else -400)
                return
            unit = {"horizontal": soundeditor.DRAG_START, "bars": soundeditor.BAR_STEP,
                    "formant": soundeditor.FORMANT_STEP}.get(kind, 1)
            px = notches * unit if end is None else (400 if end == "top" else -400)
            soundeditor.turn(self, field, px)
            return
        from . import mastervol
        mastervol.turn(self, field.form.hwnd, notches, end, field=field)

    def volume_key(self, field, key):
        """Fine steps, choosing bars, the envelope ruler: the Sound Editor's
        sliders only (False elsewhere: the key goes on to Melodyne)."""
        if field.form.id != "sound":
            return False
        from . import soundeditor
        return soundeditor.volume_key(self, field, key)

    def volume_side(self, field, step):
        """Left / Right on a slider: another bar of the Sound Editor's bars;
        False elsewhere (the arrows then do what they did)."""
        if field.form.id == "sound" and getattr(field, "sound", "") in ("bars", "envelope"):
            from . import soundeditor
            if field.sound == "bars":
                soundeditor.choose_bar(self, field, step)
            else:
                soundeditor.choose_point(self, field, step)
            return True
        return False

    def reset_volume(self, field):
        if field.form.id == "sound":
            from . import soundeditor
            soundeditor.reset(self, field)
            return
        from . import mastervol
        mastervol.reset(self, field.form.hwnd, field=field)

    def volume_focused(self, field):
        if field.form.id == "sound":
            from . import soundeditor
            actuator.later(300, soundeditor.read_now, self, field)
            return
        from . import mastervol
        actuator.later(300, mastervol.read_now, self, field.form.hwnd, field)

    def dial_focused(self, field):
        from . import metronome
        words = metronome.level_words()
        if words:
            field.value = words
        else:
            # Read once, so the first step is said at once.
            actuator.later(300, metronome.read_now, self, field.form.hwnd, field)

    def escape(self, form):
        self.to_work_area(form.hwnd)

    FOLLOW_MS = 600       # a value that follows the playhead: read again this often while focused
    TEMPO_GAP = 1.5       # s at least between two tempos said while it changes
    _follow_gen = 0
    _tempo_said = ("", 0.0)   # the tempo said last, and when

    def remember(self, field):
        self._last[field.form.id] = field.key
        if field.label == "Tempo options":
            from . import tempo
            tempo.read_mode(field.form.hwnd)     # for "checked" in its list
            self._tempo_options_words(field)
        if field.kind in (forms.EDIT, forms.TEXT) and not field.editing and field.form.id == "transport":
            # Position moves while playing: read it again; a newer value is said.
            old = field.value
            if field.label == "Tempo":
                self._tempo_said = (old, time.time())

            def done():
                if field.value != old and not field.editing:
                    if field.label == "Tempo":
                        self._tempo_said = (field.value, time.time())
                    eventHandler.queueEvent("valueChange", field.obj)

            actuator.later(50, self.read_values, field.form, [field], done)
            if field.volatile:
                # Kept read while focused: the tempo changed with the playhead
                # and was said only once - NVDA+Tab too said the old one
                # (2026-11-08). A new tempo is said (not more often than
                # TEMPO_GAP); the position is only kept fresh.
                self._follow_gen += 1
                actuator.later(self.FOLLOW_MS, self._follow, field, self._follow_gen)

    def _follow(self, field, gen):
        import api
        if gen != self._follow_gen:
            return
        if getattr(api.getFocusObject(), "field", None) is not field or field.editing or                 not actuator.melodyne_in_front(self.pid):
            return

        def done():
            if gen != self._follow_gen:
                return
            said, at = self._tempo_said
            if field.label == "Tempo" and field.value and field.value != said and                     time.time() - at >= self.TEMPO_GAP and not field.editing:
                self._tempo_said = (field.value, time.time())
                eventHandler.queueEvent("valueChange", field.obj)
            actuator.later(self.FOLLOW_MS, self._follow, field, gen)

        self.read_values(field.form, [field], done)

    def after_press(self, field):
        # A pane shown or hidden moves everything: read the panel again.
        if field.label in PANES:
            actuator.later(250, self._after_pane, field, self._pane_shape(field.form.hwnd), 12)
            return
        if field.label in ("Start", "Stop"):
            actuator.later(300, self.say_transport, field.form.hwnd, field.label.lower())
            return
        if field.label == "Record":
            self._after_record(field.form.hwnd)
            return
        if field.form.id == "inspector" and field.label.endswith(" tab"):
            actuator.later(300, self._reopen_inspector, field.form.hwnd, field.key)
            return
        if field.form.id == "sound" and getattr(field, "comb", None):
            from . import soundeditor
            actuator.later(400, soundeditor.say_comb, self, field)
            return
        if field.form.id == "sound" and field.label.endswith(" tab"):
            # Another working area: its sliders replace the old ones.
            actuator.later(400, self._reopen_sound, field.form.hwnd, field.key)
            return
        actuator.later(500, self.read_values, field.form, None, None)

    RECORD_HINT = ("Recording needs a track with Record Enable on and an audio input "
                   "(Preferences, Audio, Default input)")

    @staticmethod
    def no_play_reason():
        """Why nothing plays, when Melodyne uses an ASIO driver that wants the
        sound card for itself (Realtek ASIO: one program at a time - NVDA's
        speech and TeamTalk hold the card), else ""."""
        from . import settingsfile
        device = settingsfile.audio_device().strip()
        if not device or device.lower() == "directx" or "flexasio" in device.lower().replace(" ", ""):
            return ""
        return ("Not playing: %s may be unable to share the sound card with NVDA and other programs. "
                "In Preferences, Audio, choose DirectX, or FlexASIO, which shares it" % device)

    @classmethod
    def record_hint(cls):
        """The hint, with the reason when the audio device has no inputs: with
        DirectX Melodyne offers none (verified 2026-10-21), so Record Enable
        cannot go on (2026-11-11)."""
        from . import settingsfile
        if settingsfile.audio_device().strip().lower() == "directx":
            return ("The DirectX audio device has no inputs, so Record Enable cannot go on. "
                    "In Preferences, Audio, choose FlexASIO (free; it shares the sound card with NVDA), "
                    "then a Default input")
        return cls.RECORD_HINT

    def _after_record(self, hwnd, before=None):
        """Record: recording runs (the playhead moves) or nothing happened -
        as with the DirectX device, which has no inputs (verified 2026-10-21).
        Watched like Space (one look after 400 ms said "Nothing happened" for
        a start that came later, and the add-on did not know it then played,
        2026-11-11); an earlier key's watch says nothing over it."""
        was_playing = self.playing
        MainController._transport_gen += 1
        gen = MainController._transport_gen

        def seen(moving):
            if gen != MainController._transport_gen:
                return
            if moving:
                ui.message("Recording")
            elif was_playing:
                self._say_still_position(hwnd, "Stopped", 4)
            else:
                ui.message("Nothing happened. " + self.record_hint())

        self.watch_motion(hwnd, seen, before, span=1500, longest=1800)

    def _reopen_sound(self, hwnd, key):
        form = self.build(hwnd, "sound")
        if form is None:
            return
        self.form = form
        self.read_values(form, done=lambda: form.focus(form.field(key) or form.fields[0]))

    def _reopen_inspector(self, hwnd, key):
        """Another Inspector tab: its controls replace the old ones."""
        def rebuilt():
            form = self.build(hwnd, "inspector")
            if form is None:
                return
            self.form = form
            self.read_values(form, done=lambda: form.focus(form.field(key) or form.fields[0]))

        self.read_inspector(hwnd, rebuilt)

    def _pane_shape(self, hwnd):
        """A fingerprint of the window's layout (where the tool bar is, and the
        tracks area), to see when a pane has finished sliding in or out."""
        layout = Layout(hwnd)
        if not layout.ok:
            return None
        return (layout.editor_bar(), ocr.signature(layout.origin[0], layout.origin[1] + 60,
                                                   int(210 * layout.scale), layout.size[1] - 60, step=6))

    def _after_pane(self, field, before, tries, last=None):
        """A pane was shown or hidden: wait until the layout has changed and
        settled (Melodyne slides panes in, about a second), then say which."""
        hwnd = field.form.hwnd
        shape = self._pane_shape(hwnd)
        if tries > 0 and (shape == before or shape != last):
            actuator.later(200, self._after_pane, field, before, tries - 1, shape)
            return
        label = field.label
        layout = Layout(hwnd)
        if label == "Note Editor":
            ui.message("Note Editor shown" if layout.editor_bar() else "Note Editor hidden")
        elif label == "Info Pane Left":
            bar = layout.editor_bar()
            if bar is not None:
                shown = bar[0] - layout.origin[0] > 100 * layout.scale
                ui.message("Inspector shown" if shown else "Inspector hidden")
        elif label == "Tracks":
            self.read_track_names(hwnd, lambda: ui.message(
                "Tracks shown" if self._track_rows else "Tracks hidden"))
        elif label == "Info Pane Right":
            def said():
                right = self._inspector is not None and self._inspector[0] > layout.origin[0] + layout.size[0] // 2
                ui.message("Inspector shown on the right" if right else "Inspector on the right hidden")
            self.read_inspector(hwnd, said)
        elif label == "Sound Editor":
            # Melodyne's own tick (Options > Show Sound Editor): OCR of its
            # "Harmonics" tab missed now and then - "hidden" was said three
            # times running, then "shown" five times (2026-11-11) - and said
            # nothing while OCR was busy.
            from . import soundeditor
            ui.message("Sound Editor shown" if soundeditor.shown(hwnd) else "Sound Editor hidden")

    # -- panels ---------------------------------------------------------

    def owns(self, hwnd):
        return self.form is not None and self.form.hwnd == hwnd

    def to_work_area(self, hwnd):
        self.form = None
        obj = self.app.main_window_object(hwnd)
        if obj is not None:
            eventHandler.queueEvent("gainFocus", obj)

    def next_panel(self, hwnd, step):
        """F6: the next panel there is; after the last one, the work area."""
        self.hwnd = hwnd
        # Panel buttons are clicked: Melodyne's focus may leave the editor.
        self.editor_focused = False
        order = list(self.PANELS)
        current = self.form.id if self.form is not None else None
        if current is None:
            candidates = order if step > 0 else list(reversed(order))
        else:
            i = order.index(current)
            candidates = order[i + 1:] if step > 0 else list(reversed(order[:i]))
        self._try(hwnd, candidates)

    def _try(self, hwnd, candidates):
        if not candidates:
            self.to_work_area(hwnd)
            return
        panel, rest = candidates[0], candidates[1:]
        if panel == "tracks":
            # The track names are read first: the controls sit around them.
            self.read_track_names(hwnd, lambda: self._open(hwnd, panel, rest))
        elif panel == "inspector":
            # Where the Inspector is; the track names help read its name box.
            self.read_track_names(hwnd, lambda: self.read_inspector(hwnd, lambda: self._open(hwnd, panel, rest)))
        elif panel in ("editor", "sound"):
            # Whether the Inspector on the right narrows the editor (and the
            # Sound Editor under it: Gain, Bypass and its menu are placed from
            # the right edge - an Inspector moved since was not seen).
            self.read_inspector(hwnd, lambda: self._open(hwnd, panel, rest))
        else:
            self._open(hwnd, panel, rest)

    def _open(self, hwnd, panel, rest):
        form = self.build(hwnd, panel)
        if form is None or not form.fields:
            self._try(hwnd, rest)
            return
        self.form = form
        self.read_values(form, done=lambda: self._show(form))

    def _show(self, form):
        if self.form is not form:
            return
        key = self._last.get(form.id)
        form.focus(form.field(key) or form.fields[0])

    def build(self, hwnd, panel):
        layout = Layout(hwnd)
        if not layout.ok:
            return None
        if panel == "transport":
            fields = self._transport(layout)
        elif panel == "tracks":
            fields = self._tracks(layout)
        elif panel == "inspector":
            fields = self._inspector_fields(layout)
        elif panel == "sound":
            from . import soundeditor
            try:
                fields = soundeditor.fields(self, layout, hwnd)
            except Exception:
                from logHandler import log
                log.error("Melodyne Access: Sound Editor panel not built", exc_info=True)
                fields = []
        else:
            fields = self._editor(layout)
        if not fields:
            return None
        form = forms.Form(self, hwnd, panel, self.NAMES[panel], "", fields)
        form.role = controlTypes.Role.TOOLBAR
        form.identity = "main:" + panel
        form.arrows_move = True
        return form

    def _field(self, kind, label, rect, probe=None, description="", key=None):
        field = forms.Field(kind, label, rect, description, key=key)
        # Icon buttons are greyed out when they cannot be used (the macros
        # in Melodyne player); the tabs and pane buttons never are.
        # Buttons that show "on" in colour have a grey icon while off, so
        # grey says nothing about them.
        # Record's dot is grey whether recording is possible or not (seen
        # 2026-10-21), so grey says nothing about the record buttons either.
        field.greyable = kind in (forms.BUTTON, forms.TOGGLE, forms.RADIO) and not label.endswith(" tab") \
            and probe != "coloured" \
            and label not in PANES + ("Record", "Record Enable", "Tempo options")
        if label in ("Input", "Output"):
            field.bang = "marked ! (not available with this audio device)"
        if label == "Record Enable":
            # (Asked when said: the device may be changed meanwhile.)
            field.why_no_change = self.record_hint
        if label in ("Tempo", "Position"):
            field.volatile = True
        if label == "Tempo":
            # "~ 120.79": a free (changing) tempo. OCR drops the "~".
            def tempo(text, field=field):
                if text and text[:1] == "=":
                    # "= 120.00": a constant tempo (Melodyne's manual): the number.
                    return text[1:].strip() or text
                if not text or not tilde_first(ocr.luminance(*field.rect)):
                    return text
                # OCR now and then reads the "~" as a letter ("about N 77.66",
                # 2026-11-08): what stands before the number is left out.
                number = text.lstrip("~-=NnwW ").strip() if text[:1] not in "0123456789" else text
                return "about " + (number or text)
            field.correct = tempo
        if probe:
            field.probe = PROBES[probe]
        if label == "Track name":
            # OCR of the small box reads "ring05" as "ringOS"; the track list
            # has the name larger: use the closest name read there.
            def from_track_list(text):
                names = [name for name, _x, _y in self._track_rows]
                near = screen.closest(text, names) if names else None
                # Only a near-identical name (a misread), never a renamed track.
                if near and len(near) == len(text):
                    return near
                # The box shows only the name's start ("Billie Eilish -
                # vVILDFLOWER", OCR's "vV" for "W", 2026-11-11): the whole
                # name of the track whose name begins so.
                return self._whole_name_starting(text) or text
            field.correct = from_track_list
        if label in ("Selected Note", "Offset in cents from the specified pitch",
                     "Pitch", "Pitch deviation", "Formants", "Time signature"):
            # Read by letter shapes; values with letters not learnt ("Hz",
            # ".") give None and are read by OCR instead.
            def by_shapes(field):
                lum = ocr.luminance(*field.rect)
                return glyphs.read(lum, glyphdata.TOOLBAR) if lum else None
            field.reader = by_shapes
        if label == "Algorithm":
            field.correct = algorithm_name
        if label == "File":
            # The note's file, shortened in the middle ("Amir T...Roo To") and
            # OCR'd with its first letters lost ("ir T...Roo To", 2026-10-22):
            # the file Melodyne opened last that fits is said whole.
            def file_name(text):
                import os
                from . import settingsfile
                path = settingsfile.file_for_track(text, settingsfile.recent_files()) if "..." in text else None
                return os.path.basename(path) if path else text
            field.correct = file_name
        if label == "Files in the project":
            # Imported files give their names to the tracks: a file name OCR
            # got slightly wrong ("ringOS.wav") is put right from the track list.
            def file_names(text):
                names = [name for name, _x, _y in self._track_rows]
                out = []
                for word in text.split():
                    stem, dot, ext = word.rpartition(".")
                    near = screen.closest(stem, names) if dot and names else None
                    out.append(near + dot + ext if near and len(near) == len(stem) else word)
                return " ".join(out)
            field.correct = file_names
        if label in NUMERIC:
            field.numeric = True
            field.digits = label in ("Position", "Tempo", "Time signature", "Pan")
        return field

    # -- Inspector ------------------------------------------------------

    _inspector = None     # (anchor x, anchor y, chosen tab) on screen, or None

    def read_inspector(self, hwnd, then):
        """Finds the Inspector by its tab captions (OCR of both window edges)."""
        layout = Layout(hwnd)
        self._inspector = None
        if not layout.ok:
            then()
            return
        s = layout.scale
        strips = [
            (layout.origin[0] + layout.size[0] - int(215 * s), layout.origin[1] + int(40 * s),
             int(215 * s), layout.size[1] - int(40 * s)),
            (layout.origin[0], layout.origin[1] + int(40 * s), int(225 * s), layout.size[1] - int(40 * s)),
        ]

        def look(rest):
            if not rest:
                # OCR missed the small captions (2026-10-22, a narrow window):
                # the row of tabs is found by its one white tab instead.
                found = self._tabs_by_pixels(layout)
                if found:
                    self._inspector = found
                    devlog.trace("inspector at %s, tab %s (by pixels)" % (found[:2], found[2]))
                then()
                return
            area = rest[0]

            def got(lines):
                # The chosen tab is drawn white, and OCR may then split the
                # row of captions into several lines: match them by height.
                every = [w for line in lines or [] for w in line]
                devlog.trace("inspector search %s: %s" % (area, [w.text for w in every][:30]))
                offsets = {name.lower(): dx for name, dx in INSPECTOR_TABS}
                # "Track" first: the caption of the chosen (white) tab is
                # placed less exactly (10 px off for "Note", 2026-10-21).
                every.sort(key=lambda w: (w.text.strip().lower() != "track"))
                for w in every:
                    word = w.text.strip().lower()
                    if word not in offsets:
                        continue
                    # Two captions on one height: the tab row. Any one of them
                    # gives the place of "Track" (the others are at fixed distances).
                    same_row = {v.text.strip().lower() for v in every
                                if v is not w and abs(v.cy - w.cy) <= 8 * s} & set(offsets)
                    if not same_row:
                        continue
                    ax, ay = w.cx - int(offsets[word] * s), w.cy
                    # OCR places captions only to about 10 px; the pane has a
                    # fixed width, so "Track" is at a fixed distance from the
                    # window's edge (measured 2026-10-21: 175 px from the
                    # right edge, 38 px from the left one).
                    if ax > layout.origin[0] + layout.size[0] // 2:
                        ax = layout.origin[0] + layout.size[0] - int(175 * s)
                    else:
                        ax = layout.origin[0] + int(38 * s)
                    tab = "Track"
                    for name, dx in INSPECTOR_TABS:
                        if screen.is_lit(ocr.luminance(ax + int(dx * s) - 4, ay - 4, 9, 9)):
                            tab = name
                    self._inspector = (ax, ay, tab)
                    devlog.trace("inspector at %s, tab %s" % ((ax, ay), tab))
                    then()
                    return
                look(rest[1:])

            if not ocr.recognize(*area, got, factor=2):
                actuator.later(200, look, rest)

        look(strips)

    def _tabs_by_pixels(self, layout):
        """(anchor x, y, chosen tab) of an Inspector found by its tabs: at the
        tabs' places one is lit (the chosen one, drawn white) and the other
        three are not; or None."""
        s = layout.scale
        for ax in (layout.origin[0] + int(38 * s), layout.origin[0] + layout.size[0] - int(175 * s)):
            top = layout.origin[1] + int(40 * s)
            bottom = layout.origin[1] + layout.size[1] - int(20 * s)
            columns = []
            for _name, dx in INSPECTOR_TABS:
                col = ocr.luminance(ax + int(dx * s) - 4, top, 9, bottom - top)
                if not col:
                    return None
                columns.append(col)
            def one_lit(y):
                lit = [screen.is_lit([row for row in col[y - 4:y + 5]]) for col in columns]
                if lit.count(True) != 1:
                    return None
                # A tab button: the unlit ones are mid grey there, not the
                # notes' white.
                others = [col for col, on in zip(columns, lit) if not on]
                greys = [sorted(v for row in col[y - 2:y + 3] for v in row)[12] for col in others]
                return lit.index(True) if all(150 <= g <= 225 for g in greys) else None

            y = 4
            while y < bottom - top - 5:
                which = one_lit(y)
                if which is None:
                    y += 1
                    continue
                # The caption's height is the middle of the tab, between the
                # lines drawn across all four tabs above and below it (248
                # and 267 for a caption at 258, 2026-10-22; the white part's
                # middle was 8 px too high, and every box read the line above).
                def across(yy):
                    vals = [col[yy][4] for col in columns]
                    return max(vals) < 165 and max(vals) - min(vals) < 12
                # From the middle of the lit stretch: its first lines still
                # reach above the tab.
                first = y
                while y + 1 < bottom - top - 5 and one_lit(y + 1) == which:
                    y += 1
                y = (first + y) // 2
                upper = y
                while upper > 0 and not across(upper):
                    upper -= 1
                lower = y + 1
                while lower < bottom - top - 1 and not across(lower):
                    lower += 1
                return ax, top + (upper + lower + 1) // 2, INSPECTOR_TABS[which][0]
        return None

    def _inspector_fields(self, layout):
        if self._inspector is None:
            return []
        ax, ay, tab = self._inspector
        s = layout.scale
        fields = []
        for name, dx in INSPECTOR_TABS:
            field = self._field(forms.RADIO, "%s tab" % name,
                                (ax + int((dx - 20) * s), ay - int(8 * s), int(40 * s), int(16 * s)), "lit")
            field.group = "tabs"
            field.checked = name == tab
            fields.append(field)
        for kind, label, (x, y, w, h), probe in INSPECTOR.get(tab, ()):
            # 2 px taller each way: the tab row's height comes from OCR,
            # which is off by a pixel or two (113 instead of 115).
            rect = (ax + int(x * s), ay + int(y * s) - 2, int(w * s), int(h * s) + 4)
            fields.append(self._field(kind, label, rect, probe))
        return fields

    def _transport(self, layout):
        from . import mastervol, metronome
        fields = []
        for kind, label, anchor, x, y, w, h, probe, description in TRANSPORT:
            field = self._field(kind, label, layout.at(anchor, x, y, w, h), probe, description)
            field.menu = label == "Tempo options"
            # Volumes known already: said with the control as it is focused
            # (they were set only after, so focus said none, 2026-11-08).
            if kind == forms.VOLUME and mastervol._state["last"] is not None:
                field.value = mastervol.spoken(mastervol._state["last"])
            elif kind == forms.DIAL:
                field.value = metronome.level_words()
            fields.append(field)
        return fields

    def _editor(self, layout):
        bar = layout.editor_bar()
        if bar is None:
            return []
        left, cy = bar
        s = layout.scale
        fields = []
        for kind, label, x, w, probe, group in EDITOR:
            h = 18 if kind != forms.TEXT else 18
            rect = (left + int(x * s), cy - int(h * s) // 2, int(w * s), int(h * s))
            field = self._field(kind, label, rect, probe)
            field.group = group
            fields.append(field)
        right = layout.origin[0] + layout.size[0]
        if self._inspector is not None and self._inspector[0] > layout.origin[0] + layout.size[0] // 2:
            right -= int(206 * s)     # the Inspector on the right narrows the editor
        for kind, label, x, w, menu in EDITOR_RIGHT:
            rect = (right + int(x * s), cy - int(9 * s), int(w * s), int(18 * s))
            field = self._field(kind, label, rect)
            field.menu = menu
            fields.append(field)
        return fields

    # -- notes in the work area ----------------------------------------

    editor_focused = False   # the add-on gave the Note Editor Melodyne's keyboard focus

    def _note_rects(self, layout, bar):
        left, cy = bar
        s = layout.scale
        return ((left + int(220 * s), cy - int(9 * s), int(69 * s), int(18 * s)),
                (left + int(299 * s), cy - int(9 * s), int(70 * s), int(18 * s)))

    def selected_note(self, layout, bar):
        """(note, cents) the Note Editor's tool bar shows, read by letter
        shapes; None for a field that could not be read."""
        out = []
        for rect in self._note_rects(layout, bar):
            lum = ocr.luminance(*rect)
            out.append(glyphs.read(lum, glyphdata.TOOLBAR) if lum else None)
        return tuple(out)

    def focus_editor(self, hwnd, then):
        """Melodyne sends the arrow keys to the pane that has its focus: a
        click on an empty part of the Note Editor's tool bar gives it to the
        editor (verified 2026-10-21; it selects and moves nothing)."""
        layout = Layout(hwnd)
        bar = layout.editor_bar() if layout.ok else None
        if bar is None:
            then()
            return
        x = bar[0] + int(600 * layout.scale)

        def settled():
            # Focused once settled: a key meanwhile clicks and waits too, so
            # the keys stay in their order.
            self.editor_focused = True
            then()

        def done():
            # (80 ms after the click a Ctrl+Z was lost now and then, 2026-10-29.)
            actuator.later(250, settled)

        if not actuator.click(self.pid, x, bar[1], on_done=done):
            then()

    def note_key(self, hwnd, gesture, focused=False):
        """A note command in the work area (arrows select and move notes in
        Melodyne): the key goes to Melodyne, then the selected note is said."""
        layout = Layout(hwnd)
        bar = layout.editor_bar() if layout.ok else None
        if bar is None:
            gesture.send()
            return

        cutter = self.nav.cutter
        params = self.nav.params
        key = (getattr(gesture, "mainKeyName", "") or "").lower()
        names = {n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ())}
        if not (key == "s" and names == {"alt"}):
            self.nav.picker.stop_again()     # (notes being chosen again after a zoom: enough)
        if self.nav.occupied(arrows_go_on=True):
            # The Note Separation Tool chosen for a moment (notecut): a click
            # for this key now would not be the Main Tool's. It waits.
            actuator.later(100, self.note_key, hwnd, gesture, focused)
            return
        if ("control" in names or key in ("delete", "numpaddelete")) and (
                self.nav.choosing() or not actuator.ready_for_key()):
            # Its note is not chosen yet: said at once it may be, edited it must be.
            actuator.later(30, self.note_key, hwnd, gesture, focused)
            return
        params.refresh(layout, bar)
        if cutter._back is not None:
            # (Melodyne was not in front for it.) First the tool, then the key.
            cutter.busy = True
            cutter.give_tool_back(then=lambda: setattr(cutter, "busy", False))
            actuator.later(100, self.note_key, hwnd, gesture, focused)
            return
        self._note_gen += 1       # a search for the last note's place stops
        if key == "escape":
            self.nav.deselect(hwnd)
            return
        if key == "s" and names == {"alt"}:
            self.nav.say_selection(hwnd)
            return
        if key == "a" and names == {"control"}:
            gesture.send()
            self.nav.selected_all(hwnd)
            return
        if not focused and not self.editor_focused and (
                ("control" in names and key in ("uparrow", "downarrow", "leftarrow", "rightarrow")) or
                key in ("delete", "numpaddelete")):
            # An edit key after an export (or after leaving Melodyne): its
            # keyboard focus had left the Note Editor, and Ctrl+Up went
            # elsewhere - "up a semitone" said, nothing moved (2026-10-29).
            # The editor is given it first (a click on its tool bar).
            self.focus_editor(hwnd, lambda: self.note_key(hwnd, gesture, focused=True))
            return
        blind = False             # a move in time said by the export (time_blind)
        if key in ("leftarrow", "rightarrow") and names in (set(), {"shift"}):
            # By the synced export when it can (notenav); else Melodyne's own.
            if self.nav.move(hwnd, 1 if key == "rightarrow" else -1, bool(names)):
                return
        elif key in ("home", "end") and not names:
            # The first / last note of the song.
            if self.nav.edge(hwnd, key == "end"):
                return
        elif names in (set(), {"shift"}) and key in ("uparrow", "downarrow"):
            # From the list too: its click puts Melodyne's keys on the notes.
            # With Shift the note above (below) joins the choice.
            if self.nav.vertical(hwnd, key == "uparrow", extend=bool(names)):
                return
            if names:
                # Melodyne's own Shift+Up / Shift+Down move the chosen notes'
                # pitch (to the next note of the scale): sent while the notes
                # were not synced, it changed a note - A# 3 to C 4,
                # 2026-10-28. Not sent; said why.
                ui.message("notes not synced, press Alt+M")
                return
            self.nav.forget()
        elif params.mode and "control" in names and key in ("leftarrow", "rightarrow"):
            # (Melodyne's moves in time, with another tool than they are made for.)
            ui.message("moves in time need the Main Tool: Alt+1")
            return
        elif params.mode and names in ({"control"}, {"control", "shift"}) and key in ("uparrow", "downarrow"):
            # The tool's value, by 1 dB or 100 cents, with Shift 0.1 dB or 1 cent.
            self._cents_key(layout, bar, gesture, key == "uparrow")
            return
        elif names == {"control"} and key in ("uparrow", "downarrow"):
            if self.nav.pitch_key(hwnd, gesture, 1 if key == "uparrow" else -1):
                return
            self.nav.edited_pitch(1 if key == "uparrow" else -1)    # a semitone, chosen notes stay chosen
        elif names in ({"control"}, {"control", "shift"}) and key in ("leftarrow", "rightarrow") and \
                self.nav.time_key(hwnd, gesture, key == "rightarrow"):
            # (With Shift Melodyne's nudge: said the same way, by the export.)
            return
        elif names == {"control", "shift"} and key in ("uparrow", "downarrow"):
            # Cents: tapped, each press is said; held, the presses go at a
            # steady pace and the last value is said once let go.
            self._cents_key(layout, bar, gesture, key == "uparrow")
            return
        elif "control" in names and key in ("leftarrow", "rightarrow", "uparrow", "downarrow"):
            self.nav.nudged(cents=key in ("uparrow", "downarrow"))  # in time, or by cents: still chosen
            if names in ({"control"}, {"control", "shift"}) and key in ("leftarrow", "rightarrow"):
                self.nav.step_edit("time")          # one undo run with the presses next to it
            else:
                self.nav.other_edit()
            if names in ({"control"}, {"control", "shift"}) and key in ("leftarrow", "rightarrow"):
                # A move in time the list could not follow: said by the export
                # (not by the pictures below - "nothing moved" only when the
                # export shows it).
                blind = self.nav.time_blind(key == "rightarrow")
        elif key in ("delete", "numpaddelete"):
            self._deleted_words = self.nav.deleted()          # (its own undo step)
        elif key == "z" and "control" in names:
            redo = "shift" in names
            cutter.cancel_check()
            # Edit > Undo / Redo, as Melodyne's menu shows them. Found by name:
            # the commands' numbers differ from run to run (Undo was 9592, then
            # 9602 - and 9592 was Export, 2026-11-03).
            owner = winapi.root(hwnd) or hwnd
            _menu, command = winapi.menu_path_item(owner, ("Edit", "Redo" if redo else "Undo"))
            ready = winapi.menu_enabled(owner, 1, command) if command else None
            if ready is False:
                ui.message("nothing to redo" if redo else "nothing to undo")
                return
            if not redo and not self.nav.has_edits():
                # No edit the add-on knows of: Melodyne's last undo step may be
                # the detection of the file itself - undone, its notes were gone,
                # the title lost "modified" and Alt+F4 closed without asking
                # (2026-11-08, twice; a second Ctrl+Z let through did it again).
                # Not sent; an edit made otherwise is undone by the Edit menu.
                ui.message("no edit of yours to undo")
                return
            kind = self.nav.step_kind(redo)
            if kind and kind[0] == "tempo":
                from . import tempo
                if tempo.editor_open(hwnd) is False:
                    # A tempo change is taken back only with the Tempo Editor
                    # open: closed, Edit > Undo left the tempo as it was and
                    # took back another step (bar 1 became 3/16 after Make
                    # Tempo Constant; a typed 36 stayed, 2026-11-12). Not sent.
                    ui.message("a tempo change is undone with the Tempo Editor open: "
                               "Tempo options, Edit Tempo, then Ctrl+Z")
                    return
            # A run of Ctrl+Up / Down goes back as one: as many of Melodyne's
            # steps as it had presses.
            steps = self.nav.undo_steps(redo)
            words = self.nav.undo_words(redo)
            run = self.nav.step_kind(redo)
            # A run of cents: said once all its steps are taken back, with the
            # value it comes back to ("A 3, +6 cents" was read after the first
            # of four, and the +3 it came to was never said, 2026-10-29).
            total = self.nav.undo_total(redo)
            # (Several notes chosen: the tool bar names none - said at once,
            # as before; waited for, it came after the next key, 2026-10-29.)
            one = run and run[0] in ("cents", "amplitude", "formant") and self._pitch_value(run[1]) is not None
            label = {"cents": "nudge%s of cents", "amplitude": "step%s of amplitude", "formant": "step%s of formants"}
            cents = (run[1], run[2], ("%d " + label[run[0]]) % (steps, "" if steps == 1 else "s")) if one else None
            readings = self.nav.run_readings(redo)
            if cents is None and readings is not None and steps > 1:
                # One note's semitones in a row: the same, by its name.
                amount = ("up" if total > 0 else "down") + (" a semitone" if abs(total) == 1 else " %d semitones" % abs(total)) \
                    if total else "%d semitone moves" % steps
                cents = readings + (amount,)
            # (A cut or a join: its label says it; the export after it only
            # gives the list the notes back.)
            structure = bool(run) and run[0] in ("cut", "join", "tempo")
            self._undo_check = (self.nav.snapshot(), redo, steps, total, cents, structure)   # checked after it
            self.nav.undone(redo=redo)
            if cents is None:
                ui.message("%s, %s" % ("redo" if redo else "undo", words) if words else ("redo" if redo else "undo"))
        else:
            self.nav.forget()
        # Which way a note out of view is looked for (Right: later in time).
        self._note_dir = 1 if key == "rightarrow" else (-1 if key == "leftarrow" else 0)
        # An edit the old way: what to say if the tool bar shows "-" after it
        # (several chosen - "no note selected" was said, and they moved).
        self._edit_words = None
        if "control" in names and key in ("uparrow", "downarrow", "leftarrow", "rightarrow") and not blind:
            if key in ("leftarrow", "rightarrow"):
                self._edit_words = "selected notes, moved %s" % ("later" if key == "rightarrow" else "earlier")
            elif "shift" in names:
                self._edit_words = "selected notes, nudged %s" % ("up" if key == "uparrow" else "down")
            else:
                self._edit_words = "selected notes moved %s" % ("up" if key == "uparrow" else "down")

        def go(recovered=False):
            before = self.selected_note(layout, bar)
            self._before_grid = self._grid_picture(layout, bar)
            self._before_position = self.read_position(layout)
            check, self._undo_check = self._undo_check, None
            if check is None:
                winapi.send_gesture(gesture)
            else:
                self._send_undo(gesture, check[1])
            if check is not None:
                snap, redo, steps, total, cents, structure = check
                more = lambda count, then: self._more_undo(gesture, count, then)

                def undone():
                    # (A run said by the tool bar is checked and made whole
                    # there - not twice: after_undo would send steps too.)
                    self.nav.after_undo(snap, redo, said=total, more=None if cents else more,
                                        quiet=bool(cents) or structure)
                    if cents is not None:
                        # (Up to as many again as the run has: Melodyne dropped
                        # two of three once, 2026-10-29.)
                        self._undo_serial = self._note_gen
                        actuator.later(500, self._cents_undone, layout, bar, gesture, redo, steps, cents, steps, None, 8)

                if total and cents is None:
                    # A run of semitones: one step now, the rest only as the
                    # export shows them missing (nav.after_undo sends them).
                    # All sent at once, the second undid an edit from before -
                    # the add-on had not seen the last one, a join (2026-11-08).
                    undone()
                else:
                    self._more_undo(gesture, steps - 1, undone)
                if cents is not None or self.nav.params.mode:
                    # (Said once all steps are back: _cents_undone. With the
                    # Amplitude or Formant Tool the tool bar has no note to say.)
                    return
            # An arrow that changes nothing in the notes went elsewhere in
            # Melodyne (to the chord track after a click there, 2026-10-22):
            # then the last note found is clicked and the key sent again.
            retry = None
            if not recovered and key in ("leftarrow", "rightarrow", "uparrow", "downarrow") and \
                    not (getattr(gesture, "modifierNames", ()) or ()):
                retry = lambda: self._click_last_note(layout, bar, lambda: go(True))
            actuator.later(60, self._say_note, layout, bar, before, 10, retry)

        if self.editor_focused or key == "z":
            # (Undo and Redo go by Melodyne's menu: no click first.)
            go()
        else:
            self.focus_editor(hwnd, go)

    # Ctrl+Shift+Up / Down. Held, Windows repeats the key every ~0.16 s and
    # Melodyne then speeds up: 18 presses moved a note 335 cents, and each
    # was said after the key was let go - "A 3, -14 cents" eighteen times
    # (2026-10-29). Now a held key's repeats go to Melodyne at most every
    # NUDGE_GAP s (taps that far apart moved a cent each), and only its last
    # value is said, once let go; taps are said each.
    NUDGE_GAP = 0.35
    _nudge = None       # the press under way: {"vk", "released", "at", "sent", "serial", "said"}
    _refused_at = 0.0   # when a press with nothing chosen last came

    def _cents_key(self, layout, bar, gesture, up):
        vk = 0x26 if up else 0x28
        now = time.time()
        st = self._nudge
        held = st is not None and st["vk"] == vk and not st["released"] and now - st["at"] < 1.5
        if not held:
            st = self._nudge = {"vk": vk, "released": False, "at": now, "sent": 0.0, "serial": 0, "said": None}
        st["at"] = now
        st["serial"] += 1
        serial = st["serial"]
        if held and now - st["sent"] < self.NUDGE_GAP:
            devlog.trace("cents: a held key's repeat left out (too soon)")
        else:
            st["sent"] = now
            nav = self.nav
            if not nav.selection.chosen and not nav._all_chosen and not nav._extra and \
                    self._pitch_value(self._reading(layout, bar)) is None:
                # Nothing chosen: Melodyne does nothing, and no undo step may
                # be counted for it - the next Ctrl+Z would take back a real
                # edit. (Said once for a held key.)
                self._nudge = None
                if now - self._refused_at > 1.0:
                    ui.message("select a note first")
                self._refused_at = now
                return
            # The reading before a run begins: what its undo comes back to.
            kind = self.nav.params.mode or "cents"
            start = self._reading(layout, bar) if self.nav.starts_run(kind) else None
            self.nav.nudged(cents=True)
            self.nav.step_edit(kind, start=start)        # one of Melodyne's undo steps, in one run with the rest
            winapi.send_gesture(gesture)
        actuator.later(30, self._cents_watch, layout, bar, st, serial, up)

    def _cents_watch(self, layout, bar, st, serial, up):
        if st is not self._nudge or serial != st["serial"]:
            return                               # a newer press says it
        if self._key_held(st["vk"]):
            actuator.later(30, self._cents_watch, layout, bar, st, serial, up)
            return
        st["released"] = True
        # Melodyne draws the new value a moment later.
        actuator.later(150, self._cents_say, layout, bar, st, serial, up, 6, None)

    @staticmethod
    def _key_held(vk):
        """Whether the key is still down. NVDA takes the key it runs a script
        for, so Windows reports it up while held (held, it was taken as let
        go and said at once, 2026-10-29); NVDA keeps it in its trapped keys
        until it is let go."""
        try:
            import keyboardHandler
            if any(k[0] == vk for k in list(keyboardHandler.trappedKeys)):
                return True
        except Exception:
            pass
        return winapi.key_down(vk)

    def param_text(self, layout, bar):
        """The value the tool bar shows with the Amplitude or Formant Tool on
        ("+1.20 dB", "+101 ct", "-" for several notes that differ), or None."""
        rect = self._note_rects(layout, bar)[0]
        lum = ocr.luminance(*rect)
        return glyphs.read(lum, LEVEL_SHAPES) if lum else None

    def _reading(self, layout, bar):
        """What the tool bar shows for the chosen notes: (name, cents), or
        (value, None) with the Amplitude or Formant Tool on."""
        if self.nav.params.mode:
            return (self.param_text(layout, bar), None)
        return self.selected_note(layout, bar)

    def _param_say(self, layout, bar, st, serial, up, tries, last):
        """The new value, once drawn: read twice the same; several notes that
        differ show "-", and which way they went is said."""
        if st is not self._nudge or serial != st["serial"]:
            return
        params = self.nav.params
        now = self.param_text(layout, bar)
        if now != last and tries > 0:
            actuator.later(80, self._param_say, layout, bar, st, serial, up, tries - 1, now)
            return
        if len(self.nav.selection.chosen) > 1 or self.nav._all_chosen or self.nav._extra or now == "-":
            ui.message(params.several_words(up))
            return
        if not now:
            ui.message("value not read")
            return
        if now == st["said"]:
            return
        st["said"] = now
        self.nav.step_ends((now, None))
        ui.message(params.spoken(now))

    def _cents_say(self, layout, bar, st, serial, up, tries, last):
        if st is not self._nudge or serial != st["serial"]:
            return
        if self.nav.params.mode:
            self._param_say(layout, bar, st, serial, up, tries, last)
            return
        now = self.selected_note(layout, bar)
        text, cents = now
        if text in ("", "-", None):
            # Several chosen: the tool bar names none, so no number.
            words = self.nav.cents_words(up) or ("selected notes, nudged %s" % ("up" if up else "down"))
            ui.message(words)
            return
        if screen.note_number(text) is None:
            if tries > 0:
                actuator.later(80, self._cents_say, layout, bar, st, serial, up, tries - 1, last)
                return
            ui.message("note not read")
            return
        # The same reading twice in a row: drawn (not read mid-redraw).
        if now != last and tries > 0:
            actuator.later(80, self._cents_say, layout, bar, st, serial, up, tries - 1, now)
            return
        if now == st["said"]:
            return                               # (said already: an unchanged repeat)
        st["said"] = now
        self.nav.step_ends(now)                  # where the run's redo comes back to
        ui.message(screen.spoken_note(text, cents))
        self.nav.edit_tone(text, cents)

    _undo_serial = None     # the key (_note_gen) a run's undo is being said for

    @staticmethod
    def _pitch_value(reading):
        """Cents from C -1 of a tool bar reading (name, "+6 ct"), or the number
        of a tool's value ("+1.20 dB", None) in hundredths; or None."""
        if not reading:
            return None
        if reading[1] is None:
            try:
                return int(round(float((reading[0] or "").split()[0]) * 100))
            except (ValueError, IndexError):
                return None
        number = screen.note_number(reading[0])
        try:
            cents = int((reading[1] or "").replace("ct", "").strip())
        except ValueError:
            return None
        return None if number is None else number * 100 + cents

    def _cents_undone(self, layout, bar, gesture, redo, steps, ends, resend, last, tries):
        """A run of cents taken back (redone): its value said once, as the
        tool bar shows it when still - "undo, 4 nudges of cents, A 3, +3
        cents". A step Melodyne dropped (it came to +4 of +3, 2026-10-29) is
        sent again - only while the value stands between the run's two ends,
        so no earlier edit is ever taken back. Given up when another key
        comes (nothing sent, nothing said after it)."""
        if self._note_gen != self._undo_serial:
            return
        now = self._reading(layout, bar)
        if (self._pitch_value(now) is None or now != last) and tries > 0:
            # (Read twice the same, 150 ms apart: drawn, not mid-redraw - a
            # value read late must not send one step too many.)
            actuator.later(150, self._cents_undone, layout, bar, gesture, redo, steps, ends, resend, now, tries - 1)
            return
        want, left_at = (self._pitch_value(e) for e in ends[:2])
        value = self._pitch_value(now)
        # (Of one kind only: another tool chosen since shows another kind of
        # reading, and comparing them would send a step too many.)
        same_kind = all(e is not None and (e[1] is None) == (now[1] is None) for e in ends[:2])
        if resend > 0 and same_kind and None not in (want, left_at, value) and value != want and \
                min(want, left_at) < value < max(want, left_at) and actuator.melodyne_in_front(self.pid):
            devlog.trace("cents: %s came to %s of %s: one step more" % ("redo" if redo else "undo", now, ends[0]))
            self._send_undo(gesture, redo)
            actuator.later(450, self._cents_undone, layout, bar, gesture, redo, steps, ends, resend - 1, None, 8)
            return
        what = ends[2]
        if self._pitch_value(now) is None:
            ui.message("%s, %s" % ("redo" if redo else "undo", what))
            return
        said = self.nav.params.spoken(now[0]) if now[1] is None else screen.spoken_note(now[0], now[1])
        ui.message("%s, %s, %s" % ("redo" if redo else "undo", what, said))

    def _send_undo(self, gesture, redo):
        """One undo (redo) step, by Melodyne's Edit menu. The key Ctrl+Z goes to
        whichever pane has Melodyne's own focus: right after an export it was
        lost in 5 of 14 presses - "undo" said, the deleted notes still gone, and
        Redo stayed grey (2026-11-04). The menu's command needs no focus."""
        if not actuator.melodyne_in_front(self.pid):
            return
        owner = winapi.root(winapi.foreground())
        if winapi.post_fresh_command(owner, ("Edit", "Redo" if redo else "Undo")) is None:
            gesture.send()      # (no such item in this Melodyne's menu: the key)

    def _more_undo(self, gesture, left, then):
        """The rest of a run's undo (redo) steps, one by one into Melodyne."""
        if left <= 0 or not actuator.melodyne_in_front(self.pid):
            then()
            return
        redo = "shift" in {n.lower() for n in gesture.modifierNames}

        def press():
            if not actuator.melodyne_in_front(self.pid):
                then()
                return
            self._send_undo(gesture, redo)
            self._more_undo(gesture, left - 1, then)

        # (150 ms apart, Melodyne - busy with 526 notes - dropped the second.)
        actuator.later(450, press)

    _last_note_xy = None    # (x, y, ruler fingerprint) on screen of the note found last

    def _click_last_note(self, layout, bar, then):
        """Melodyne's keys back on the notes: a click on the note found last,
        if the editor still shows the same part (the click selects that note,
        which was selected anyway). False if it cannot be done."""
        spot = self._last_note_xy
        if not spot or spot[2] != self._ruler_sig(layout, bar):
            return False
        devlog.trace("arrow changed nothing: clicking the last note at %s" % (spot[:2],))
        return bool(actuator.click(self.pid, spot[0], spot[1], on_done=lambda: actuator.later(120, then)))

    _before_grid = None     # ((x, y, w, h), BGRA) of the notes just before a note key
    _deleted_words = None   # what to say once Delete has taken the chosen notes
    _undo_check = None      # (the notes before, redo) of a Ctrl+Z / Ctrl+Shift+Z under way
    _edit_words = None      # what an edit key the old way did, if the tool bar shows "-"
    _not_read = 0           # times the tool bar's note was not read (a hint at the third)
    _last_note = None       # (note number, screen x) of the note said last

    def _grid_picture(self, layout, bar):
        s = layout.scale
        x0 = bar[0] + int(55 * s)
        width = self._editor_right(layout) - x0 - int(25 * s)
        upper, lower = self._grid_span(layout, bar)
        top = upper if upper is not None else bar[1] + int(50 * s)
        bottom = lower if lower is not None else layout.origin[1] + layout.size[1] - int(20 * s)
        if width <= 0 or bottom <= top:
            return None
        rect = (x0, top, width, bottom - top)
        raw = ocr.raw_capture(*rect)
        return (rect, raw, self._ruler_sig(layout, bar)) if raw else None

    def _ruler_sig(self, layout, bar):
        return ocr.signature(*self._ruler_strip(layout, bar), step=2)

    def _changed_x(self, layout, bar, rect, raw, number):
        """screen.changed_left() for a strip of the editor, against the
        picture taken just before the key - if the view has not moved since
        (Melodyne scrolls by itself a moment after a selection, 2026-10-22)."""
        if not self._before_grid:
            return None
        (bx, by, bw, bh), before, sig = self._before_grid
        if sig is None or sig != self._ruler_sig(layout, bar):
            return None
        x, y, w, h = rect
        if x != bx or w != bw or y < by or y + h > by + bh:
            return None
        part = before[(y - by) * bw * 4:(y - by + h) * bw * 4]
        avoid = None
        if self._last_note and self._last_note[0] == number:
            avoid = self._last_note[1] - x
        found = screen.changed_left(part, raw, w, h, avoid)
        return found

    def _click_nearest_note(self, layout, bar):
        """The keys are on the chord track: a click on the note nearest the
        playhead (in view) puts them back on the notes; that note is then
        selected and said. False if no note is in view."""
        grid = self._grid_picture(layout, bar)
        if not grid:
            return False
        (x0, y0, w, h), raw, _sig = grid
        s = layout.scale
        view = (bar[0] + int(54 * s), self._editor_right(layout) - int(30 * s))
        head = self._playhead_x(layout, bar, view, None)
        target = head if head is not None else x0 + w // 2
        best = None
        step = 3
        for y in range(2, h - 2, step):
            row = y * w * 4
            for x in range(0, w, step):
                i = row + x * 4
                # A note's red edge with red around it: inside a note.
                if raw[i + 2] > 130 and raw[i + 1] < 110 and x + 4 < w and raw[i + 18] > 130 and raw[i + 17] < 110:
                    d = abs(x0 + x - target) + abs(y - h // 2) // 4
                    if best is None or d < best[0]:
                        best = (d, x0 + x + 2, y0 + y)
        if best is None:
            return False
        devlog.trace("keys on the chord track: clicking the note at %s" % (best[1:],))

        def said():
            ui.message("Keys back on the notes")
            self.editor_focused = True
            self.say_selected_note(self.app._main_hwnd_in_front() or winapi.foreground())

        return bool(actuator.click(self.pid, best[1], best[2], on_done=lambda: actuator.later(150, said)))

    def _notes_unchanged(self, layout, bar):
        """True if the editor's notes look exactly as before the key (the
        selection moved nowhere; two notes alike in name and cents still
        redraw when one is selected after the other)."""
        if not self._before_grid:
            return False
        (x, y, w, h), before, sig = self._before_grid
        if sig != self._ruler_sig(layout, bar):
            return False
        now = ocr.raw_capture(x, y, w, h)
        return bool(now) and now == before

    def say_selected_note(self, hwnd):
        """Says the selected note as it is now (after a macro, for instance)."""
        layout = Layout(hwnd)
        bar = layout.editor_bar() if layout.ok else None
        if bar is not None:
            self._say_note(layout, bar, None, 1)

    def _say_note(self, layout, bar, before, tries, retry=None):
        now = self.selected_note(layout, bar)
        if now == before and tries > 1:
            actuator.later(40, self._say_note, layout, bar, before, tries - 1, retry)
            return
        if now == before and retry is not None:
            moved = self.read_position(layout) != getattr(self, "_before_position", None)
            if moved and not self.playing:
                # The arrow moved the playhead, not the selection: the chord
                # track has Melodyne's keys (after a click on it, 2026-10-22).
                if self._click_nearest_note(layout, bar):
                    return
            elif self._notes_unchanged(layout, bar):
                # Not even a note redrawn: the key did not reach the notes.
                if retry():
                    return
        note, cents = now
        devlog.trace("note: %r %r" % (note, cents))
        if note is None:
            left, top, _w, _h = self._note_rects(layout, bar)[0]
            devlog.picture("note-not-read", left - 10, top - 4, 180, 26)
            self._not_read += 1
            if self._not_read == 3:
                # Read again and again in vain: most likely Melodyne shows its
                # names another way than the add-on knows (on a friend's PC,
                # 2026-10-28) - said once.
                ui.message("note not read. If this keeps happening: in Melodyne's Preferences, User Interface, "
                           "set Pitch labels to English and Look to Default")
            else:
                ui.message("note not read")
            return
        words = screen.spoken_note(note, cents or "")
        edit, self._edit_words = self._edit_words, None
        if edit and note == "-" and "nudged" in edit:
            # A cent or two: nothing to see on the screen (it said "nothing
            # moved" for a nudge made); the key went to Melodyne. Said by the
            # last note chosen and its cents as known (the tool bar shows "-"
            # for several), then how many more.
            ui.message(self.nav.cents_words("nudged up" in edit) or edit)
            return
        if edit and note == "-":
            # ("" is the tool bar not read: not taken for "-", which said
            # "nothing moved" on a PC whose tool bar the add-on could not
            # read, 2026-10-28.)
            # Said as seen: the notes on the screen changed, or not - looked
            # at for up to a second more (many notes are redrawn late).
            def seen(left):
                if self._notes_unchanged(layout, bar) and left > 0:
                    actuator.later(100, seen, left - 1)
                    return
                ui.message("nothing moved" if self._notes_unchanged(layout, bar) else edit)

            seen(8)
            return
        if edit and note not in ("", "-") and ("later" in edit or "earlier" in edit) \
                and not self._notes_unchanged(layout, bar):
            # Ctrl+Shift+Right / Left on one note: only its name and the same
            # beat were said, as if nothing happened (2026-10-28).
            words = "nudged %s, %s" % ("later" if "later" in edit else "earlier", words)
        deleted, self._deleted_words = self._deleted_words, None
        if deleted and note in ("", "-"):
            # Said only if seen: the note's name gave way to "-", or the
            # notes on the screen changed (several were chosen: "-" before).
            if (before is not None and before[0] not in ("", "-", None)) or not self._notes_unchanged(layout, bar):
                if deleted == "deleted":
                    # (A note the list did not know of: its undo is no other's.)
                    self.nav.other_edit()
                ui.message(deleted)
                return
        if (note in ("", "-") or (cents or "").strip() == "-") and self.nav.chosen_words():
            # Several chosen with the arrows or Ctrl+A: the list knows how many.
            # (All of one name show that name, and "-" for cents: "B flat 3, bar
            # 20 beat 2" was said for 71 notes after an undo, 2026-11-03.)
            ui.message(self.nav.chosen_words())
            return
        if note in ("", "-"):
            # "-" also when several notes are selected (after Ctrl+A).
            # Selected notes are crimson all through; in the melodic look
            # every note has some crimson, so "several" needs a note with no
            # pale core (said for nothing selected before, 2026-10-22).
            grid = self._grid_picture(layout, bar)
            several = bool(grid) and screen.coreless_left(grid[1], grid[0][2], grid[0][3]) is not None
            # (The list keeping its place with nothing chosen knows there is
            # none: a thin note has no pale core either, and "several notes
            # selected" was said after each undo of a Delete, 2026-11-03.)
            nav = self.nav
            if nav.selection.active is not None and not nav.selection.chosen and not nav._extra:
                several = False
            ui.message("several notes selected" if several else words)
            return

        state = {"v": 0, "h": 0, "said": False, "marks": None}
        gen = self._note_gen

        def with_place(marks):
            if gen != self._note_gen:
                return     # another key came: that note is said instead
            sync = getattr(self.app, "sync", None)
            if sync is not None and sync.hushed():
                # The export's windows cover the notes: looked for after it
                # (it was found under the Export window, 2026-10-22).
                actuator.later(150, lambda: self.with_ruler(layout, bar, with_place))
                return
            place = self.note_place(layout, bar, marks, note, cents or "", state["v"], state["h"] > 0)
            if place == "moved":
                state["moved"] = state.get("moved", 0) + 1
                if state["moved"] <= 5:
                    actuator.later(120, lambda: self.with_ruler(layout, bar, with_place))
                    return
                place = None
            number = screen.note_number(note)
            if isinstance(place, tuple) and sync is not None:
                # Melodyne's own export says exactly where the note the screen
                # saw starts (and teaches how the bars are counted).
                exact = sync.place(number, place[0], place[1], self.beats_per_bar(layout))
                if exact:
                    devlog.trace("note %s: screen %s, export %s" % (note, place, exact))
                    place = exact
            elif place is None and sync is not None and not state["h"]:
                # The screen did not find it: the export's next note of that
                # pitch after the last one placed, without turning pages.
                exact = sync.follow(number, self._note_dir)
                if exact:
                    devlog.trace("note %s: from the export %s" % (note, exact))
                    place = exact
            if place == "scrolled":
                # The note was out of view: Melodyne has scrolled; look again.
                state["v"] += 1
                if state["v"] == 2 and not state["said"]:
                    # A second turn of the wheel: the name first, the place after.
                    ui.message(words)
                    state["said"] = True
                turned = abs(self._scroll_from[2]) if self._scroll_from else 6
                actuator.later(200 + turned * self.WHEEL_SPACING,
                               lambda: self.with_ruler(layout, bar, with_place))
                return
            if place is None and self._note_x_missing and not state.get("waited"):
                # Melodyne itself scrolls to a note chosen past the edge,
                # a moment later (seen 2026-10-22): once the view is still,
                # look again before turning pages.
                state["waited"] = True
                # The name now, the place when found (nothing was said for
                # 1.5 s while the view settled, 2026-10-22).
                ui.message(words)
                state["said"] = True
                self._when_still(layout, bar, lambda: self.with_ruler(layout, bar, with_place))
                return
            if place is None and self._note_x_missing and state["h"] < 8:
                # Melodyne does not scroll after a note chosen with the keys
                # (A 3 notes two bars right of the view, 2026-10-22): the
                # editor is paged that way until the note shows. The name is
                # said at once; the place follows.
                if not state["said"]:
                    ui.message(words)
                    state["said"] = True
                since = time.time() - self._last_page
                if since < 0.65:
                    actuator.later(int((0.65 - since) * 1000) + 10, lambda: with_place(marks))
                    return
                self._last_page = time.time()
                if self._page_editor(layout, bar, marks, state):
                    state["h"] += 1
                    state["v"] = 0
                    # Two clicks on the scroll bar within Melodyne's
                    # double-click time jumped the view elsewhere
                    # (2026-10-22): the next one comes after 650 ms.
                    actuator.later(650, lambda: self.with_ruler(layout, bar, with_place))
                    return
            if place:
                self._last_place = place
            where = "bar %d beat %d" % place if place else ""
            if state["said"]:
                ui.message(where or "place not found")
            else:
                ui.message(words + (", " + where if where else ""))

        self.with_ruler(layout, bar, with_place)

    def _when_still(self, layout, bar, then, last=None, tries=10):
        """then() once the editor's ruler looks the same twice 120 ms apart."""
        sig = self._ruler_sig(layout, bar)
        if tries <= 0 or (last is not None and sig == last):
            then()
            return
        actuator.later(120, self._when_still, layout, bar, then, sig, tries - 1)

    _note_dir = 0
    _last_place = None          # (bar, beat) of the note placed last
    _note_gen = 0
    _last_page = 0.0            # time of the last click on the editor's scroll bar
    _note_x_missing = False     # note_place found the row in view but not the note

    def _page_editor(self, layout, bar, marks, state):
        """Shows the next part of the file in the editor, three quarters of
        its width on in the direction the selection went (Up / Down: right
        first, then left). A click on the scroll bar centres the view there
        and changes nothing else (verified 2026-10-22: the thumb's centre
        went to the click, the playhead and the selection stayed); turning
        the wheel fast was not reliable (Melodyne drops notches)."""
        s = layout.scale
        view = (bar[0] + int(54 * s), self._editor_right(layout) - int(30 * s))
        strip = self._overview_strip(layout, bar, view)
        if strip is None:
            devlog.trace("page editor: scroll bar not found")
            return False
        hl, hr = strip["thumb"]
        tl, tr = strip["track"]
        if self._note_dir:
            direction = self._note_dir
        else:
            direction = 1 if state["h"] < 4 else -1
        bars = [b for b, _x in marks[1:-1]] if len(marks) > 2 else [b for b, _x in marks]
        if self._last_place and bars and not state.get("passed"):
            # The next note is near the last one: towards it first (paging
            # with the key's direction went past it, and Melodyne scrolled
            # back, again and again, 2026-10-22).
            if self._last_place[0] < bars[0]:
                direction = -1
            elif self._last_place[0] > bars[-1]:
                direction = 1
        if state.get("dir") is not None and direction != state["dir"]:
            state["passed"] = True       # turned once: keep that way now
        state["dir"] = direction
        if "start" not in state:
            state["start"] = (hl + hr) / 2.0
        centre = (hl + hr) / 2.0
        if direction < 0 and not self._note_dir and state["h"] == 4:
            centre = state["start"]      # back to where the search began
        target = centre + direction * 0.75 * (hr - hl)
        if not tl + (hr - hl) / 2.0 - 1 <= target <= tr - (hr - hl) / 2.0 + 1:
            # The view is at the file's end that way already.
            if direction > 0 and target > tr - (hr - hl) / 2.0 + 1 and centre >= tr - (hr - hl) / 2.0 - 1:
                return False
            if direction < 0 and target < tl + (hr - hl) / 2.0 - 1 and centre <= tl + (hr - hl) / 2.0 + 1:
                return False
            target = min(max(target, tl + (hr - hl) / 2.0), tr - (hr - hl) / 2.0)
        devlog.trace("page editor: thumb %s -> centre %d" % ((hl, hr), target))
        return actuator.click(self.pid, int(target), strip["y"])

    # Where the selected note is: its crimson shape on the editor, measured
    # against the bar numbers of the editor's ruler.

    _ruler = (None, [])     # (fingerprint of the ruler, [(bar, x of its line)])

    def _editor_right(self, layout):
        right = layout.origin[0] + layout.size[0]
        if self._inspector is not None and self._inspector[0] > layout.origin[0] + layout.size[0] // 2:
            right -= int(206 * layout.scale)
        return right

    def _ruler_strip(self, layout, bar):
        """The row of bar numbers of the editor's ruler (the numbers only: the
        line under them and the ticks are left out). Measured 2026-10-21:
        numbers 27 to 38 px below the tool bar's centre line."""
        left, cy = bar
        s = layout.scale
        x = left + int(50 * s)
        return (x, cy + int(27 * s), self._editor_right(layout) - x - int(30 * s), int(12 * s))

    def with_ruler(self, layout, bar, then):
        """then(marks) with the bar lines of the editor's ruler, [(bar, x)].
        The numbers are read by their shapes (Windows OCR skips lone digits);
        read again only when the ruler looks different (scrolled, zoomed)."""
        strip = self._ruler_strip(layout, bar)
        sig = ocr.signature(*strip, step=2)
        if sig is None or sig != self._ruler[0]:
            lum = ocr.luminance(*strip)
            marks = []
            for text, x in glyphs.read_words(lum or [], glyphdata.TOOLBAR):
                if text.lstrip("-").isdigit():
                    # The number stands 6 px right of its bar line.
                    marks.append((int(text), strip[0] + x - int(6 * layout.scale)))
            marks = screen.clean_marks(marks)
            # Nothing read (mid-redraw, right after a sync) is not kept: kept,
            # the same ruler gave nothing until it scrolled (2026-10-28).
            self._ruler = (sig if marks else None, marks)
            devlog.trace("ruler: %s%s" % (marks, "" if marks else " (strip %s, bar %s)" % (strip, bar)))
        then(self._ruler[1])

    def _selection_span(self, layout, bar):
        """(left, right) on screen of the selected notes in the editor, or None."""
        left, cy = bar
        s = layout.scale
        x = left + int(55 * s)
        top = cy + int(50 * s)
        width = self._editor_right(layout) - x - int(25 * s)
        height = layout.origin[1] + layout.size[1] - top - int(20 * s)
        if width <= 0 or height <= 0:
            return None
        raw = ocr.raw_capture(x, top, width, height)
        span = screen.selected_span_raw(raw, width, height) if raw else None
        return (x + span[0], x + span[1]) if span else None

    _visible = (0, 0)     # first and last pitch row on screen (y), from pitch_rows

    def pitch_rows(self, layout, bar):
        """Where each pitch is in the editor, from the names left of the notes."""
        left, cy = bar
        s = layout.scale
        top = cy + int(56 * s)
        # With the Tempo Editor open the notes begin far lower: the names are
        # read from there only (the BPM numbers above them cost a third of
        # the time of every first note after the editor opened, 2026-11-14).
        covered, _floor = self._grid_span(layout, bar)
        if covered is not None and covered - int(6 * s) > top + int(100 * s):
            top = covered - int(6 * s)
        height = layout.origin[1] + layout.size[1] - top - int(20 * s)
        rect = (left + int(8 * s), top, int(36 * s), height)
        # Read again only when the names have moved (scrolled up or down):
        # reading them took most of a note key's time (2026-10-28).
        lum = ocr.luminance(*rect)
        if not lum:
            return None
        # The letters as ink or not: the chosen note's name is drawn darker
        # (its pixels alone changed with every note), and the lines between
        # the names alone repeat every row (a scroll by whole rows looked
        # the same, and every click missed, 2026-10-28).
        sig = hash(bytes(bytearray(1 if v < 160 else 0 for row in lum for v in row)))
        cached = self._rows_cache
        if cached[0] == (sig, rect) and time.time() - cached[3] < 60.0:
            self._visible = cached[2]
            return cached[1]
        lines = [(text, top + y) for text, y in glyphs.read_lines(lum, PITCH_LETTERS)]
        # The names stop at the editor's bottom edge; below it (the Sound
        # Editor, 2026-10-21) other text follows after a larger gap.
        steps = sorted(b[1] - a[1] for a, b in zip(lines, lines[1:]))
        if steps:
            row = steps[len(steps) // 2]
            # Groups of lines apart by more than two rows; the one with the
            # most pitch names is the notes'. (Above them the Tempo Editor's
            # BPM numbers - 160, 120, 90 - came first, the names were cut
            # off after them and every arrow said "no pitch names in view",
            # 2026-11-12. Below them the Sound Editor's text.)
            groups, start = [], 0
            for i in range(1, len(lines) + 1):
                if i == len(lines) or lines[i][1] - lines[i - 1][1] > 2 * row:
                    groups.append(lines[start:i])
                    start = i

            def names(group):
                return sum(1 for text, _y in group if text and _PITCH_NAME.match(text.strip()))
            lines = max(groups, key=names) if any(names(g) for g in groups) else groups[0]
        full = [y for _t, y in lines]
        if full:
            # The key and chord lanes cover the first rows of notes while
            # their names stay visible beside them (E 3 hidden under "Am",
            # 2026-10-22): those rows count as out of view.
            # So do the scroll bar at the bottom (A 3 under it, 2026-10-22).
            covered, floor = self._grid_span(layout, bar)
            shown = [y for y in full if (covered is None or y > covered + int(4 * s))
                     and (floor is None or y < floor - int(4 * s))]
            self._visible = (shown[0], shown[-1]) if shown else (full[-1], full[-1])
        # Without a name with an octave in view the octave is unknown (a D
        # in view is not the selected D 3 when the view shows octave 4;
        # taking it so was wrong, 2026-10-22): note_place scrolls instead.
        rows = screen.pitch_rows(lines)
        self._rows_cache = ((sig, rect), rows, self._visible, time.time())
        return rows

    _rows_cache = (None, None, (0, 0), 0.0)     # ((names fingerprint, rect), rows, visible, when)

    def _grid_span(self, layout, bar):
        """(top, bottom) on screen of the part of the editor where notes are
        seen: below the lowest line across it above the notes (the ruler's,
        or the key and chord lanes' when shown) and above the scroll bar.
        None for a side not found."""
        left, cy = bar
        s = layout.scale
        x = left + int(60 * s)
        # Seven columns spread all across: a line crosses them all at one
        # height, a long note does not reach that far.
        width = self._editor_right(layout) - x - int(40 * s)
        top = cy + int(20 * s)
        height = layout.origin[1] + layout.size[1] - top
        if width <= 0 or height <= 0:
            return None, None
        columns = []
        for i in range(7):
            col = ocr.luminance(x + width * i // 6, top, 1, height)
            if not col:
                return None, None
            columns.append([r[0] for r in col])
        lines = [y for y in range(height) if all(c[y] < 200 for c in columns)]
        runs = []
        for y in lines:
            if runs and y == runs[-1][1] + 1:
                runs[-1][1] = y
            else:
                runs.append([y, y])
        # The grid is the widest light gap below a line in the editor's top
        # 150 px (the ruler's, or the key and chord lanes'); the line under it
        # is the scroll bar's edge. (The last line in those 150 px was taken
        # as the grid's top: with the Note Editor only 130 px tall that was
        # the scroll bar itself, the Sound Editor's tabs were "the scroll
        # bar", and every note "could not be brought into view", 2026-11-11.)
        # The Tempo Editor open above the notes (its time signature strip and
        # white area right under the ruler): its own lines - the curve, its
        # bottom edge - came first, the tempo area was taken for the notes'
        # and its edge for the scroll bar, and every note "could not be
        # brought into view" (2026-11-12). Its area is 199 px tall (measured
        # twice): the notes' part is looked for below its bottom edge.
        base = 0
        from . import tempoedit
        area = next((a for a in (tempoedit.white_area(c, s) for c in columns) if a), None)
        if area is not None:
            # Its bottom edge: the first line across below the white area
            # with the curve's fill just above it (grey in Edit Tempo, beige
            # in Assign Tempo); the curve itself, straight at a constant
            # tempo, has white above it. Measured, so any screen and any
            # height of the Tempo Editor (its dividing line can be moved) -
            # without reading letters (reading the pitch names for it cost a
            # third of a second a step, 2026-11-12). Not found: 199 px, its
            # height at 100 % on this PC.
            edge = None
            for r in runs:
                if r[0] <= area[1] or r[0] < int(3 * s):
                    continue
                over = [c[r[0] - int(3 * s)] for c in columns]
                if sum(over) / float(len(over)) < 240:
                    edge = r[1]
                    break
            if edge is not None:
                base = edge
            else:
                want = area[0] + int(199 * s)
                edges = [r[1] for r in runs if abs(r[1] - want) <= int(25 * s)]
                base = min(edges, key=lambda e: abs(e - want)) if edges else want
        best = None
        for (_a, a_end), (b_start, _b) in zip(runs, runs[1:] + [[None, None]]):
            if a_end < base:
                continue
            if a_end >= base + int(150 * s):
                break
            gap = (b_start if b_start is not None else height) - a_end
            if gap > int(20 * s) and (best is None or gap > best[2]):
                best = (a_end, b_start, gap)
        if best is None:
            return None, None
        return top + best[0], (top + best[1]) if best[1] is not None else None

    WHEEL_SPACING = 30        # ms between notches (Melodyne drops notches sent at once)

    def _scroll_to_row(self, layout, bar, y, height, number=None):
        """Turns the wheel over the editor so row y comes into view. True if
        it scrolled."""
        first, last = self._visible
        # Well inside: a row half under the chord lane or the scroll bar
        # hides the note (A 2 at the top edge, 2026-10-22).
        if not height or first + height // 2 <= y <= last - height // 2:
            return False
        middle = (first + last) // 2
        # A notch moves the notes a distance that depends on the zoom (one
        # row once, 20 px for 14 px rows another time, 2026-10-22): it is
        # measured from where the note's row is before and after a turn.
        # Until measured: 20 px (measured 2026-11-12, Tempo Editor open in
        # both modes, 12 px rows: every notch exactly 20 px, none lost at 30 or
        # 60 ms). A row's height was taken before - 1.7 times too many
        # notches, the notes ran past the view and the note "is out of view".
        per_notch = self._notch_px or float(max(height, 20 * layout.scale))
        notches = int(round((middle - y) / per_notch))
        notches = max(-30, min(30, notches))
        if not notches:
            return False
        x = (bar[0] + self._editor_right(layout)) // 2
        devlog.trace("scroll %d notches (%.1f px each) to row y %d" % (notches, per_notch, y))
        self._scroll_from = (number, y, notches, per_notch)
        return actuator.wheel(self.pid, x, middle, notches, spacing=self.WHEEL_SPACING)

    _notch_px = None          # pixels a wheel notch moves the notes, as measured
    _scroll_from = None       # (note number, its row y, notches) of the last turn

    def _measure_wheel(self, number, y):
        """After a turn: the same note's row moved this far for that many notches."""
        last, self._scroll_from = self._scroll_from, None
        if not last or last[0] != number:
            return
        _n, before, notches = last[:3]
        moved = y - before          # the wheel turned up: the notes go down
        if moved and (moved > 0) == (notches > 0):
            expected = abs(notches) * (last[3] if len(last) > 3 else abs(moved) / float(abs(notches)))
            if abs(moved) < 0.4 * expected:
                # Stopped short: the top or bottom of the range was met (22
                # notches moved the notes 81 px at the top, 2026-11-12) - not a
                # notch's size; learnt from it, the next turn was far too long.
                devlog.trace("wheel: %d notches moved %d px (the range's end): not learnt" % (notches, moved))
                return
            size = abs(moved) / float(abs(notches))
            if self._notch_px and size < 0.9 * self._notch_px:
                # Shorter than learnt: the range's end cut it short (10 notches
                # moved 139 px at the bottom, 20 px a notch elsewhere,
                # 2026-11-13) - a turn never moves more than its notches, so a
                # learnt size is never lowered by one.
                devlog.trace("wheel: %d notches moved %d px (cut short): kept %.1f" % (notches, moved, self._notch_px))
                return
            self._notch_px = size
            devlog.trace("wheel: %d notches moved %d px" % (notches, moved))

    _meter = (None, 4)     # (fingerprint of the time signature box, beats per bar)

    def beats_per_bar(self, layout):
        """Beats in a bar from the Transport's time signature ("3/4" -> 3,
        read by letter shapes); 4 if it cannot be read. A song in 3/4 was
        counted in fours before (2026-10-21)."""
        spec = next(t for t in TRANSPORT if t[1] == "Time signature")
        rect = layout.at(*spec[2:7])
        sig = ocr.signature(*rect, step=1)
        if sig is not None and sig == self._meter[0]:
            return self._meter[1]
        lum = ocr.luminance(*rect)
        text = glyphs.read(lum, glyphdata.TOOLBAR) if lum else None
        beats = 4
        if text and "/" in text and text.split("/")[0].strip().isdigit():
            beats = max(1, int(text.split("/")[0].strip()))
        devlog.trace("time signature %r -> %d beats" % (text, beats))
        self._meter = (sig, beats)
        return beats

    def note_place(self, layout, bar, marks, note="", cents="", scrolled=0, state_paged=False):
        """(bar, beat) of the selected note's start, or None.

        The note is looked for in its own pitch row only (from the pitch
        names): in dense music the crimson edges of many notes together
        looked like a selection elsewhere (bar 10 for a note in bar 2,
        2026-10-21). Without the names, the whole editor is searched."""
        self._note_x_missing = False
        if len(marks) < 2:
            return None
        number = screen.note_number(note)
        rows = self.pitch_rows(layout, bar) if number is not None else None
        beats = self.beats_per_bar(layout)
        if rows is None:
            # Without the pitch rows the note cannot be told from the edges
            # of others: better no place than a wrong one ("bar 3 beat 2"
            # for ten different notes, 2026-10-21). In a short editor no name
            # with an octave may be in view: a few rows up, then down, bring
            # one.
            devlog.trace("note %s: pitch rows not read" % note)
            if number is not None and scrolled < 2:
                x = (bar[0] + self._editor_right(layout)) // 2
                first, last = self._visible
                # About six rows up, then twelve down: a name with an
                # octave stands every twelfth row.
                row_px = 14 * layout.scale
                notches = max(2, int(round(6 * row_px / (self._notch_px or row_px))))
                notches = notches if scrolled == 0 else -2 * notches
                self._scroll_from = (None, 0, notches)
                if actuator.wheel(self.pid, x, (first + last) // 2 or bar[1] + int(150 * layout.scale),
                                  notches, spacing=self.WHEEL_SPACING):
                    return "scrolled"
            return None
        try:
            offset = int(cents.replace("ct", "").strip() or 0)
        except ValueError:
            offset = 0
        _anchor, _y, height = rows
        y = screen.row_of(number, rows) - int(offset * height / 100.0)
        if scrolled:
            self._measure_wheel(number, y)
        # The row is brought into view in up to four goes.
        if scrolled < 4 and self._scroll_to_row(layout, bar, y, height, number):
            return "scrolled"
        left, cy = bar
        s = layout.scale
        x0 = left + int(55 * s)
        width = self._editor_right(layout) - x0 - int(25 * s)
        top = y - int(height * 0.8)
        strip_h = int(height * 1.6)
        first, last = self._visible
        if width <= 0 or top < cy + int(50 * s) or not first - height // 3 <= y <= last + height // 3:
            devlog.trace("note %s at row y %d: out of view (rows %s)" % (note, y, self._visible))
            return None
        raw = ocr.raw_capture(x0, top, width, strip_h)
        # First what Melodyne redrew for the key (any look, thin notes too);
        # after a scroll that cannot be compared: the crimson fill then.
        x = self._changed_x(layout, bar, (x0, top, width, strip_h), raw, number) if raw and not scrolled else None
        how = "changed"
        if x is None:
            x = screen.crimson_left(raw, width, strip_h) if raw else None
            how = "crimson"
        if x is None and raw and not state_paged:
            # A quiet note in the melodic look is a thin line: no crimson
            # inside, but no pale core either. Not after turning pages: a
            # tiny note has no core either and was taken for the selection
            # far away (bar 12 for a note in bar 5, 2026-10-22).
            x = screen.coreless_left(raw, width, strip_h)
            how = "coreless"
        if self._ruler_sig(layout, bar) != self._ruler[0]:
            # The view moved between reading the ruler and the note: again.
            devlog.trace("note %s: the view moved, looking again" % note)
            return "moved"
        self._note_x_missing = x is None
        if x is not None:
            self._last_note = (number, x0 + x)
            # Inside the note, a little right of its start, on its row.
            self._last_note_xy = (x0 + x + int(4 * s), y, self._ruler[0])
        devlog.trace("note %s at row y %d (rows %s): x %s (%s)" % (note, y, rows, x, how))
        return screen.bar_position(x0 + x, marks, beats) if x is not None else None

    # -- transport keys in the work area -------------------------------

    # Whether Melodyne plays is seen from what moves: the playhead line across
    # the notes moves every frame (the position display changes only every
    # sixteenth, 260 ms at 57 bpm). Waiting fixed times made "Playing" come a
    # second after Space (measured 2026-10-22: 990-1070 ms, 11 presses), and
    # the OCR'd position said "Paused, 20406.1.4".

    playing = False          # as last seen

    def motion_sig(self, hwnd):
        """A fingerprint of what moves while Melodyne plays: one line across
        the Note Editor's notes (the playhead crosses it) and the position."""
        layout = Layout(hwnd)
        if not layout.ok:
            return None
        parts = [ocr.signature(*self._position_rect(layout), step=1)]
        bar = layout.editor_bar()
        if bar is not None:
            s = layout.scale
            x = bar[0] + int(55 * s)
            width = self._editor_right(layout) - x - int(25 * s)
            if width > 0:
                parts.append(ocr.signature(x, bar[1] + int(120 * s), width, 1, step=1))
        return tuple(parts)

    def watch_motion(self, hwnd, then, before=None, span=360, longest=700, every=40):
        """then(True) as soon as three changes are seen (it plays); then(False)
        when nothing changed for `span` ms. A stop makes the playhead jump
        once or twice (the line and the display apart), so one or two changes
        are watched longer, up to `longest` ms (zoomed far out the line moves
        less than a pixel between looks)."""
        # Times are read from the clock: a look takes 50-90 ms itself, so
        # counting `every` per look made 360 ms last 800 (2026-10-22).
        start = time.monotonic()
        # Pausing, the last frame is drawn 100-400 ms after the key and the
        # line moves every frame while it plays: 200 ms of quiet is enough.
        settle = 200 if self.playing else 300
        # Just back in Melodyne (Alt+Tab), its window is drawn anew for a moment,
        # and that passed for playback: Space paused and "Playing" was said, and
        # each Space after it was said the wrong way round (2026-11-08). Then
        # only the Position display's own changes count: two (a sixteenth each).
        fresh = time.time() - self.activated_at < 2.0
        if fresh:
            longest = max(longest, 1300)
        state = {"last": before if before is not None else self.motion_sig(hwnd), "changes": 0, "time": 0,
                 "changed_at": 0, "shown": 0}

        def look():
            now = self.motion_sig(hwnd)
            state["time"] = int((time.monotonic() - start) * 1000)
            if now != state["last"]:
                if now and state["last"] and now[0] != state["last"][0]:
                    state["shown"] += 1          # (the Position display itself)
                state["changes"] += 1
                state["changed_at"] = state["time"]
                state["last"] = now
                if state["changes"] >= 3 and (not fresh or state["shown"] >= 2):
                    self.playing = True
                    then(True)
                    return
            # Nothing at all for `span`, or quiet for 300 ms after a jump (a
            # pause may draw one last frame): it stands still.
            quiet = state["time"] - state["changed_at"]
            if fresh and state["time"] >= longest and state["changes"] >= 3 and quiet < settle:
                # (Still moving all along, the display slow to change - a slow
                # song: it plays.)
                self.playing = True
                then(True)
                return
            if (state["changes"] == 0 and state["time"] >= span) or \
                    (state["changes"] and quiet >= settle) or state["time"] >= longest:
                devlog.trace("still: %d changes, last at %d ms, %d ms" % (
                    state["changes"], state["changed_at"], state["time"]))
                self.motion_changes = state["changes"]
                self.playing = False
                then(False)
                return
            actuator.later(every, look)

        actuator.later(every, look)

    motion_changes = 0       # changes the last watch_motion saw before it stood still
    activated_at = 0.0       # when Melodyne's main window last got the focus (Alt+Tab back)

    _transport_gen = 0

    def say_transport(self, hwnd, what, before=None, again=True):
        """After Space, Num 0 or Num Enter: playing, or where it stopped."""
        was_playing = self.playing
        # Only the last key's result is said: with Space pressed quickly the
        # watches of the earlier presses ended later and said their old
        # "Paused" / "Playing" over the new one (2026-11-11).
        if again:
            MainController._transport_gen += 1
        gen = MainController._transport_gen

        def seen(moving):
            if gen != MainController._transport_gen:
                devlog.trace("transport: an earlier key's result, not said")
                return
            if moving and what == "pause" and was_playing and again and                     time.time() - self.activated_at < 2.0:
                # Playing, Space just after coming back, and it still plays:
                # Melodyne did not get the key (the other half of the case
                # below - "Playing" was said and it went on, 2026-11-11). Once more.
                devlog.trace("Space did not stop it: pressed again")
                self._space(lambda: self.say_transport(hwnd, what, self.motion_sig(hwnd), again=False))
                return
            if moving:
                ui.message("Playing")
                return
            if what == "pause" and not was_playing and again and self.motion_changes == 0 and \
                    time.time() - self.activated_at < 2.0:
                # (Only just after coming back to Melodyne: at other times a
                # second Space undid the user's, 2026-10-28.)
                # Paused, Space, and nothing moved at all: Melodyne did not
                # get the key (the first Space after coming back with
                # Alt+Tab was lost, and "Paused" said, 2026-10-28). Once more.
                devlog.trace("Space changed nothing: pressed again")
                self._space(lambda: self.say_transport(hwnd, what, self.motion_sig(hwnd), again=False))
                return
            if what in ("pause", "play") and not was_playing and self.motion_changes == 0                     and self.no_play_reason():
                # Not a pause: it never started. With Realtek ASIO Space was
                # said "Paused" each time (2026-11-12) - that driver takes the
                # sound card for itself alone, and NVDA and TeamTalk use it.
                devlog.trace("transport: nothing played with an ASIO device")
                ui.message(self.no_play_reason())
                return
            word = "Stopped" if what == "stop" else "Paused"
            self._say_still_position(hwnd, word, 4)

        if what == "play":
            # Ctrl+Space begins to play only after a moment ("Paused" was
            # said, and then it played, 2026-10-28).
            self.watch_motion(hwnd, seen, before, span=1500, longest=1800)
        else:
            self.watch_motion(hwnd, seen, before)

    def _say_still_position(self, hwnd, word, tries):
        layout = Layout(hwnd)
        now = self.read_position(layout) if layout.ok else None
        if now is None and tries > 1:
            # Read in the middle of a redraw: a moment later.
            actuator.later(40, self._say_still_position, hwnd, word, tries - 1)
            return
        text = "%d.%d.%d" % now if now else ""
        ui.message("%s, %s" % (word, text) if text else word)
        if text:
            self._refresh_position(text)

    # -- moving the playhead: Alt+arrows in the work area ----------------
    #
    # Melodyne has no keys for this; its Position field takes a typed
    # "bar.beat" (verified 2026-10-22: "21.3" + Enter -> 21.3.1). The step is
    # chosen with Alt+Up / Alt+Down.

    STEPS = (("1 beat", 0, 1), ("1 bar", 1, 0), ("2 bars", 2, 0), ("4 bars", 4, 0),
             ("8 bars", 8, 0), ("16 bars", 16, 0))
    SECOND_STEPS = (1, 2, 5, 10, 15, 30, 60)

    @property
    def _bar_step(self):
        from . import options
        return max(0, min(len(self.STEPS) - 1, options.get("scrub_bars")))

    def change_step(self, direction):
        """Alt+Up / Alt+Down: a bigger / smaller step (kept in the settings)."""
        from . import options
        if options.get("scrub_unit") == "seconds":
            now = options.get("scrub_seconds")
            steps = self.SECOND_STEPS
            # The next one bigger (smaller) than now, also for a number typed
            # in the settings that is not one of them (7: up to 10, down to 5).
            if direction > 0:
                new = next((v for v in steps if v > now), steps[-1])
            else:
                new = next((v for v in reversed(steps) if v < now), steps[0])
            options.put("scrub_seconds", new)
            ui.message("step %d second%s" % (new, "" if new == 1 else "s"))
            return
        options.put("scrub_bars", max(0, min(len(self.STEPS) - 1, self._bar_step + direction)))
        ui.message("step %s" % self.STEPS[self._bar_step][0])

    # -- the playhead by the synced export: Melodyne's own tempo map says
    # which bar, beat and sixteenth any second is, so the position typed is
    # worked out, not read off the display between keys (keys pressed fast
    # overlapped: 35.3 was asked for and the playhead went to 2.1; the
    # display read mid-redraw said "position not read", 2026-10-28).

    _scrub = {"busy": False, "more": 0, "last": None, "began": 0.0}

    def _song_end(self, song):
        return max((song.seconds(n.end) for n in song.notes), default=0.0)

    def _bars_known(self, hwnd):
        """True if the export's bars are known as Melodyne counts them (from
        the ruler, as for the note keys: right after a sync they were not,
        and Alt+Home took the old way, 2026-10-28)."""
        sync = getattr(self.app, "sync", None)
        if sync is None or sync.song is None:
            return False
        if sync.offset is not None:
            return True
        layout = Layout(hwnd)
        bar = layout.editor_bar() if layout.ok else None
        if bar is None or not self.nav.notes():
            return False
        marks = []
        self.with_ruler(layout, bar, marks.extend)
        return self.nav._know_bars(marks, layout, bar)

    def scrub(self, hwnd, direction):
        """Alt+Right / Alt+Left: the playhead one step on or back."""
        state = self._scrub
        if state.get("reading") and time.time() - state["began"] < 25.0:
            state["more"] += direction     # done with the move it waits for, as one
            return
        sync = getattr(self.app, "sync", None)
        if sync is not None and sync.finding():
            # A position typed now went astray: 4.1 asked for, bar 414 came
            # out, as Melodyne changed its tempo map (2026-11-03).
            ui.message("Melodyne is still finding the notes")
            return
        if sync is not None and sync.song is None:
            # No notes read yet (NVDA restarted, and Space pressed before the
            # first sync). The step in seconds needs them: without them "step 60
            # seconds" moved a bar, and played on it looked like no move at
            # all (2026-11-04). Read now, once; the move follows.
            state.update(busy=True, reading=True, more=direction, began=time.time())
            self._paused_then(hwnd, lambda resume: self._read_then_scrub(hwnd, direction, resume))
            return
        if not self._bars_known(hwnd):
            # The old way (no synced export yet): one move at a time; keys
            # while one types are left (they went over it).
            if state["busy"] and time.time() - state["began"] < 4.0:
                return
            state.update(busy=True, more=0, began=time.time())
            self._scrub_by_display(hwnd, direction)
            return
        if state["busy"] and time.time() - state["began"] < 8.0:
            state["more"] += direction     # done with the move under way, as one
            return
        state.update(busy=True, more=direction, began=time.time())
        self._paused_then(hwnd, lambda resume: self._scrub_go(hwnd, resume))

    def _read_then_scrub(self, hwnd, direction, resume):
        state = self._scrub
        sync = self.app.sync
        ui.message("reading the notes first")
        tries = [3]

        def got(song):
            if winapi.foreground() != hwnd:
                state.update(reading=False, busy=False)
                return
            if song is None and tries[0] > 0 and not sync.finding():
                # Stopped by a key - the next Alt+arrow, say: that one is
                # counted, and it is read again once the keys rest.
                tries[0] -= 1
                sync.check_now(got, anywhere=True)
                return
            state["reading"] = False
            if sync.finding():
                # (A song being analysed has next to no notes yet, and its
                # bars and its end are not what they will be.)
                state["busy"] = False
                ui.message("Melodyne is still finding the notes")
                return
            if song is not None and self._bars_known(hwnd):
                self._scrub_go(hwnd, resume)
                return
            state["more"] = 0
            self._scrub_paused(hwnd, direction, resume=resume)

        sync.check_now(got, anywhere=True)

    def _beats_of_seconds(self, layout, now):
        """How many beats the step in seconds is around bar `now` by the export,
        the bars being counted as the ruler best fits; or None without notes.
        (With a steady tempo the ruler cannot tell how they are counted, and
        needs not: every count gives the same seconds a beat.)"""
        from . import options
        from .notesync import OFFSETS
        sync = getattr(self.app, "sync", None)
        song = sync.song if sync is not None else None
        if song is None or not song.notes:
            return None
        offset = sync.offset
        if offset is None:
            bar = layout.editor_bar() if layout.ok else None
            marks = []
            if bar is not None:
                self.with_ruler(layout, bar, marks.extend)
            offset = navmodel.best_offset(marks[1:-1] if len(marks) >= 4 else marks, song, OFFSETS)
            if offset is None:
                return None
        first, second = (song.tick_at(now[0] - offset, now[1] + i) for i in (0, 1))
        if first is None or second is None or first < 0:
            return None
        beat = song.seconds(second) - song.seconds(first)
        return max(1, int(round(options.get("scrub_seconds") / beat))) if beat > 0 else None

    _bars_said_at = 0.0     # when "moving by a bar" was said last

    def _say_step_by_bars(self):
        """The step in seconds cannot be kept: it is said, not left to be
        found out (Alt+Up had just said "step 60 seconds")."""
        if time.time() - self._bars_said_at > 60:
            self._bars_said_at = time.time()
            ui.message("notes not read: moving by %s, Alt+M reads them" % self.STEPS[self._bar_step][0])

    def _paused_then(self, hwnd, then):
        """then(resume) with Melodyne standing still: Melodyne takes no typed
        position while it plays, so it is paused first and resume is True.
        Whether it plays is looked at, not remembered (Ctrl+Space had set it
        playing unseen, and every typed position was lost, 2026-10-28)."""
        def seen(moving):
            if not moving:
                then(False)
                return
            self.playing = False
            self._space(lambda: self._when_position_still(hwnd, lambda: then(True)))

        self.watch_motion(hwnd, seen, span=260, longest=450)

    def go_to_start(self, hwnd):
        """Alt+Home: the start of the song."""
        self._jump(hwnd, 0.0, "start of song", lambda: self._go_to_start_by_stop(hwnd))

    def go_to_end(self, hwnd):
        """Alt+End: the end of the song (where its last note ends)."""
        sync = getattr(self.app, "sync", None)
        song = sync.song if sync is not None else None
        self._jump(hwnd, self._song_end(song) if song else None, "end of song",
                   lambda: self._go_to_end_by_time(hwnd))

    def _jump(self, hwnd, seconds, words, otherwise):
        if seconds is None or not self._bars_known(hwnd):
            otherwise()
            return
        state = self._scrub
        state.update(busy=True, more=0, began=time.time())
        # (Home / End stop there: not played on.)
        self._paused_then(hwnd, lambda _resume: self._move_to(hwnd, seconds, words, False))

    def _scrub_go(self, hwnd, resume, tries=4):
        from . import options
        sync = self.app.sync
        song = sync.song
        layout = Layout(hwnd)
        now = self.read_position(layout) if layout.ok else None
        if now is None and tries > 1:
            actuator.later(60, self._scrub_go, hwnd, resume, tries - 1)
            return
        state = self._scrub
        last = state["last"]
        if last is not None and now is not None and now == last[1]:
            here = last[0]                 # exactly where it was put
        elif now is not None:
            tick = song.tick_at(now[0] - sync.offset, now[1], (now[2] - 1) / 4.0)
            here = max(0.0, song.seconds(tick)) if tick is not None else 0.0
            if tick is not None and tick < 0:
                here = 0.0
        else:
            state["busy"] = False
            ui.message(self._unread())
            return
        count, state["more"] = state["more"], 0
        if options.get("scrub_unit") == "seconds":
            target = here + count * options.get("scrub_seconds")
        else:
            bars, beats = self.STEPS[self._bar_step][1:]
            bar, beat = now[0], now[1]
            for _i in range(abs(count)):
                bar, beat = screen.step_position(bar, beat, self.beats_per_bar(layout), bars, beats,
                                                 1 if count > 0 else -1)
            tick = song.tick_at(bar - sync.offset, beat)
            target = song.seconds(tick) if tick is not None and tick >= 0 else 0.0
        end = self._song_end(song)
        words = ""
        if target <= 0.0:
            target, words = 0.0, "start of song"
        elif target >= end:
            target, words = end, "end of song"
        self._move_to(hwnd, target, words, resume)

    def _position_of(self, song, offset, seconds):
        """(bar, beat, sixteenth) as Melodyne counts them at `seconds`."""
        tick = song.tick_at_seconds(seconds)
        bar, beat, frac = song.bar_beat(tick)
        return bar + offset, beat, min(4, int(frac * 4) + 1)

    def _move_to(self, hwnd, seconds, words, resume, tries=2):
        sync = self.app.sync
        song = sync.song
        want = self._position_of(song, sync.offset, seconds)
        layout = Layout(hwnd)
        text = "%d.%d.%d" % want
        devlog.trace("playhead: to %.2f s = %s" % (seconds, text))
        state = self._scrub

        def check(left):
            now = self.read_position(Layout(hwnd))
            if now != want and left > 0:
                actuator.later(80, check, left - 1)
                return
            if now and now != want and self._dot_lost(want, now):
                # The "." lost (49.3 became bar 493, 2026-11-12): the bar alone.
                devlog.trace("playhead: asked for %s, at %s: the '.' was lost - the bar alone" % (want, now))
                state["busy"] = False
                self.go_to(hwnd, layout, "%d" % want[0], resume=resume)
                return
            if now != want and tries > 1:
                devlog.trace("playhead: asked for %s, at %s: typed again" % (want, now))
                self._move_to(hwnd, seconds, words, resume, tries - 1)
                return
            state["busy"] = False
            if now == want:
                state["last"] = (seconds, want, time.time())
                end = self._song_end(song)
                parts = [words] if words else []
                parts.append("bar %d beat %d" % want[:2])
                parts.append("%s, %s left" % (screen.clock(seconds), screen.clock(max(0.0, end - seconds))))
                ui.message(", ".join(parts))
                if self.form is not None and self.form.id == "transport":
                    self._refresh_position(text)
            else:
                # Not quite there: where it is, as it is (it had moved, and
                # "could not move" was said, 2026-10-28).
                state["last"] = None
                tick = song.tick_at(now[0] - sync.offset, now[1], (now[2] - 1) / 4.0) if now else None
                if tick is None:
                    ui.message(self._unread())
                else:
                    here = max(0.0, song.seconds(max(0, tick)))
                    end = self._song_end(song)
                    ui.message("bar %d beat %d, %s, %s left" % (
                        now[0], now[1], screen.clock(here), screen.clock(max(0.0, end - here))))
            if resume:
                self._resume(hwnd)
            if state["more"] and not state["busy"]:
                # Keys pressed meanwhile: one more move for all of them.
                more = state["more"]
                state["more"] = 0
                self.scrub(hwnd, more)

        self.go_to(hwnd, layout, text, quiet=True, then=lambda: check(6))

    def _position_rect(self, layout):
        spec = next(t for t in TRANSPORT if t[1] == "Position")
        return layout.at(*spec[2:7])

    def read_position(self, layout):
        """(bar, beat, sixteenth) the Transport shows, read by letter shapes;
        None if it cannot be read."""
        rect = self._position_rect(layout)
        lum = ocr.luminance(*rect)
        text = glyphs.read(lum, glyphdata.POSITION) if lum else None
        now = screen.parse_position(text)
        if now is None:
            devlog.trace("position: %r at %s not read" % (text, rect))
            if time.time() - self._position_pictured > 30:
                # What it showed, for later (a friend's display was not read
                # until the song had played once, 2026-10-29).
                self._position_pictured = time.time()
                devlog.picture("position", *rect)
        return now

    _position_pictured = 0.0

    def _unread(self, words="position not read"):
        """What to say when the Position display was not read. With Options >
        Time Grid > Seconds, Melodyne shows the time ("00:00:48.51") and its
        ruler seconds, not bars (a friend's PC, 2026-11-06; and an undo past
        the first edit had set it so, 2026-11-04): said, with the way back."""
        try:
            owner = winapi.root(winapi.foreground())
            menu, command = winapi.menu_path_item(owner, ("Options", "Time Grid", "Seconds"))
            if menu and winapi.menu_checked(owner, menu, command):
                return "%s: the Time Grid is set to Seconds, choose a note value in Options, Time Grid" % words
        except Exception:
            pass
        return words

    def position_by_playhead(self, layout):
        """(bar, beat, sixteenth) where the playhead's line is on the Note
        Editor's ruler, or None: for Alt+P when the Position display is not
        read (a friend's PC said "position not read" five times, 2026-10-29).
        The ruler's numbers are the display's."""
        bar = layout.editor_bar()
        if bar is None:
            return None
        s = layout.scale
        view = (bar[0] + int(54 * s), self._editor_right(layout) - int(30 * s))
        x = self._playhead_x(layout, bar, view, None)
        marks = []
        self.with_ruler(layout, bar, marks.extend)
        if x is None or len(marks) < 2:
            return None
        marks = sorted(marks, key=lambda m: m[1])
        for (b0, x0), (b1, x1) in zip(marks, marks[1:]):
            if x0 <= x < x1 and b1 == b0 + 1:
                beats = self.beats_per_bar(layout)
                part = (x - x0) / float(x1 - x0) * beats
                beat = min(beats, int(part) + 1)
                return b0, beat, min(4, int((part - int(part)) * 4) + 1)
        return None

    def _scrub_by_display(self, hwnd, direction):
        """Alt+Right / Alt+Left without a synced export: the step from the
        position the display shows."""
        layout = Layout(hwnd)
        if not layout.ok:
            return
        if self.playing:
            # Melodyne takes no typed position while it plays (the playhead
            # stayed, 2026-10-22): paused, moved, played on. (The display
            # is read once still: mid-redraw it was not, twice in three.)
            self.playing = False
            self._space(lambda: self._when_position_still(hwnd, lambda: self._scrub_paused(hwnd, direction)))
            return
        # (Read a few times: once, in a redraw - a menu closing, a song being
        # analysed - it said "position not read" for a move that could be made.)
        self._scrub_paused(hwnd, direction, resume=False)

    def _display_done(self):
        """A move the old way is over (said a moment later): the next key
        may type (keys while it typed went over it: "could not move" five
        times, 2026-10-28)."""
        actuator.later(500, self._scrub.update, {"busy": False})

    def _when_position_still(self, hwnd, then, last=None, tries=15):
        """then() once the position reads the same twice 100 ms apart (it has
        stopped moving), or after 1.5 s."""
        layout = Layout(hwnd)
        now = self.read_position(layout) if layout.ok else None
        if tries <= 0 or (now is not None and now == last):
            then()
            return
        actuator.later(100, self._when_position_still, hwnd, then, now, tries - 1)

    def _resume(self, hwnd):
        if winapi.foreground() == hwnd:
            self._space()
            self.playing = True

    def _space(self, then=None, waits=160):
        """Melodyne's Space (play / pause), once Alt, Ctrl and Shift are let
        go: pressed while the user still held the Alt of Alt+Right it was
        Alt+Space, and Windows opened Gemini (2026-10-28). Only into
        Melodyne (the user may have left it meanwhile)."""
        if waits > 0 and any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10, 0x5B, 0x5C)):
            actuator.later(25, self._space, then, waits - 1)
            return
        if waits > 0 and actuator.melodyne_in_front(self.pid):
            winapi.press_key(0x20)
        if then is not None:
            then()

    def _scrub_paused(self, hwnd, direction, tries=6, resume=True):
        from . import options
        layout = Layout(hwnd)
        now = self.read_position(layout) if layout.ok else None
        if now is None:
            if tries > 1:
                actuator.later(60, self._scrub_paused, hwnd, direction, tries - 1, resume)
            else:
                self._scrub["busy"] = False
                ui.message(self._unread())
            return
        bars, beats = self.STEPS[self._bar_step][1:]
        if options.get("scrub_unit") == "seconds":
            many = self._beats_of_seconds(layout, now)
            if many:
                bars, beats = 0, many
            else:
                self._say_step_by_bars()
        bar, beat = screen.step_position(now[0], now[1], self.beats_per_bar(layout), bars, beats, direction)
        self.go_to(hwnd, layout, "%d.%d" % (bar, beat), back="%d.%d" % now[:2], resume=resume,
                   then=self._display_done)

    def _go_to_start_by_stop(self, hwnd, tries=2, last=None):
        """Alt+Home without a synced export: the start of the file - Melodyne's Stop pressed twice,
        the second time once the first has taken effect (sent 120 ms apart,
        the second was lost while playing and the playhead stayed where
        playback had begun, 2026-10-22). Said only as it is."""
        def stop_key(waits=160):
            # A real key press: Melodyne ignores a posted Num 0 (the playhead
            # stayed where it was, 2026-10-22). Not with the Alt of Alt+Home
            # still down (Alt+Num 0 is something else to Windows).
            if waits > 0 and any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10)):
                actuator.later(25, stop_key, waits - 1)
                return
            if actuator.melodyne_in_front(self.pid):
                winapi.press_key(0x60)

        # Each press makes the playhead jump, but up to 250 ms later: a still
        # screen is waited for 600 ms (after 200 ms the second press came
        # before the first had taken and was lost, 2026-10-22).
        waits = [3]

        def stopped(moving):
            if moving and waits[0] > 0:
                # Still the last frames of playback (the first press takes up
                # to 250 ms): a second press now was lost (2026-10-22).
                waits[0] -= 1
                self.watch_motion(hwnd, stopped, span=600)
                return
            stop_key()
            self.watch_motion(hwnd, lambda _m: actuator.later(60, said), span=600)

        def said(checked=False):
            layout = Layout(hwnd)
            now = self.read_position(layout) if layout.ok else None
            words = "bar %d beat %d" % now[:2] if now else self._unread()
            sync = getattr(self.app, "sync", None)
            if sync is not None and sync.song is not None and now and now[1:] == (1, 1) and \
                    (sync.offset is None or now == last) and not checked:
                # Melodyne's start is the export's first tick (bar -1 beat 1
                # there was the file's bar 1, 2026-10-22). Whether it is the
                # start is tried with one more Stop: there it does not move
                # (a lost press had left it where playback began, on a bar).
                stop_key()
                self.watch_motion(hwnd, lambda _m: actuator.later(60, check, now), span=600)
                return

            def timed(times):
                if times and times[0] > 0.5 and tries > 1:
                    devlog.trace("start: still at %.2f s, again" % times[0])
                    self._go_to_start_by_stop(hwnd, tries - 1, now)
                    return
                if times and times[0] != float("-inf"):
                    elapsed, total = times
                    if elapsed <= 0.5:
                        # (Melodyne's start may lie a little before the audio.)
                        ui.message("start of file, %s, 0:00, %s left" % (words, screen.clock(total)))
                    else:
                        ui.message("%s, %s, %s left" % (words, screen.clock(elapsed), screen.clock(total - elapsed)))
                elif now and now[1:] == (1, 1) and now[0] <= 1:
                    # No time to check it by: Melodyne's Stop pressed twice
                    # goes to the start (verified 2026-10-22: bar -1 beat 1).
                    ui.message("start of file, " + words)
                elif tries > 1:
                    self._go_to_start_by_stop(hwnd, tries - 1)
                else:
                    ui.message(words)

            self.with_times(hwnd, layout, now, timed)

        def check(was):
            layout = Layout(hwnd)
            now = self.read_position(layout) if layout.ok else None
            sync = getattr(self.app, "sync", None)
            if now == was and sync is not None:
                sync.calibrate_start(now[0], again=True)
            said(checked=True)

        if winapi.foreground() != hwnd:
            return
        before = self.motion_sig(hwnd)
        stop_key()
        self.watch_motion(hwnd, stopped, before, span=600)

    def _go_to_end_by_time(self, hwnd, tries=8):
        """Alt+End without a synced export: the last bar of the file. Melodyne has no such command and
        takes any bar typed: the bars left are worked out from the time left
        and the length of a bar here, the playhead put there, and the time
        checked again (the tempo may change) until it is in the last bar."""
        if self.playing and tries == 8:
            # A typed position is not taken while playing: paused first.
            self.playing = False
            self._space(lambda: self._when_position_still(hwnd, lambda: self._go_to_end_by_time(hwnd, tries - 1)))
            return
        layout = Layout(hwnd)
        if tries >= 7 and self.midi_end(1.0) is not None:
            # With the synced export the end is known exactly: one move.
            def known(duration):
                end = self.midi_end(duration) if duration else None
                if end is None:
                    self._go_to_end_by_time(hwnd, 6)
                    return
                self.go_to(hwnd, layout, "%d.%d" % end, quiet=True)
                actuator.later(600, self._say_end, hwnd)
            self.with_duration(hwnd, layout, known)
            return
        now = self.read_position(layout) if layout.ok else None
        if now is None:
            ui.message(self._unread())
            return

        def timed(times):
            if not times and tries > 5:
                # The playhead is out of view, and Melodyne does not scroll to
                # a typed position either (2026-10-22): it is put on a bar in
                # view, where it can be timed, and goes on from there.
                bar = layout.editor_bar()
                marks = []
                if bar is not None:
                    self.with_ruler(layout, bar, marks.extend)
                s = layout.scale
                view = (bar[0] + int(54 * s), self._editor_right(layout) - int(30 * s)) if bar else (0, 0)
                inside = [b for b, mx in marks if view[0] <= mx <= view[1]]
                if inside:
                    devlog.trace("end: the playhead is out of view, to bar %d" % inside[len(inside) // 2])
                    self.go_to(hwnd, layout, "%d.1" % inside[len(inside) // 2], quiet=True)
                    actuator.later(700, self.go_to_end, hwnd, 5)
                    return
            if not times:
                ui.message("end of file not found")
                return
            elapsed, total = times
            end = self.midi_end(total)
            if end is not None and tries >= 5 and (now[0], now[1]) != end:
                # Timing it taught the export Melodyne's bars: one move.
                self.go_to(hwnd, layout, "%d.%d" % end, quiet=True)
                actuator.later(600, self._say_end, hwnd)
                return
            per_bar = self._seconds_per_bar(layout, total) or 2.0
            if elapsed > total + 0.5:
                # Past the end (the editor shows no playhead there).
                behind = (elapsed - total) if elapsed != float("inf") else 2 * per_bar
                step = -max(1, int(behind / per_bar + 0.999))
            elif total - elapsed > per_bar:
                step = max(1, int((total - elapsed) / per_bar))
            else:
                ui.message("end of file, bar %d beat %d, %s, %s left" % (
                    now[0], now[1], screen.clock(max(0.0, elapsed)), screen.clock(max(0.0, total - elapsed))))
                return
            if tries <= 1:
                ui.message("end of file not reached, bar %d beat %d" % now[:2])
                return
            devlog.trace("end: at %s, %.1f of %.1f s, %.2f s a bar: %+d bars" % (now, elapsed, total, per_bar, step))
            self.go_to(hwnd, layout, "%d.1" % (now[0] + step), quiet=True)
            actuator.later(700, self.go_to_end, hwnd, tries - 1)

        self.with_times(hwnd, layout, now, timed)

    def _say_end(self, hwnd):
        layout = Layout(hwnd)
        now = self.read_position(layout) if layout.ok else None
        if now is None:
            ui.message(self._unread("end of file, position not read"))
            return

        def timed(times):
            if times and times[0] not in (float("inf"), float("-inf")):
                elapsed, total = times
                ui.message("end of file, bar %d beat %d, %s, %s left" % (
                    now[0], now[1], screen.clock(min(elapsed, total)), screen.clock(max(0.0, total - elapsed))))
            else:
                ui.message("end of file, bar %d beat %d" % now[:2])

        self.with_times(hwnd, layout, now, timed)

    def _seconds_per_bar(self, layout, duration):
        """The length of a bar in seconds where the editor is, from two bar
        lines of its ruler and the scroll bar's time scale; None if unknown."""
        bar = layout.editor_bar()
        if bar is None:
            return None
        marks = []
        self.with_ruler(layout, bar, marks.extend)
        s = layout.scale
        view = (bar[0] + int(54 * s), self._editor_right(layout) - int(30 * s))
        strip = self._overview_strip(layout, bar, view, duration)
        inside = [(b, x) for b, x in marks if view[0] <= x <= view[1]]
        if strip is None or len(inside) < 2:
            return None
        (b0, x0), (b1, x1) = inside[0], inside[-1]
        t0 = screen.time_at(x0, view, strip, duration)
        t1 = screen.time_at(x1, view, strip, duration)
        return (t1 - t0) / float(b1 - b0) if t0 is not None and t1 is not None and b1 > b0 else None

    _TYPE_VK = dict([(str(d), 0x60 + d) for d in range(10)] + [(".", 0xBE), ("-", 0x6D)])

    def go_to(self, hwnd, layout, text, back=None, quiet=False, tries=120, resume=False, then=None):
        """Types `text` into the Transport's Position field. then() once the
        last key has gone (a check started before - while the typing still
        waited for Alt to be let go - typed again over it, and the playhead
        went to 2.1 for 6.1.3, 2026-10-28)."""
        # The "." typed while Alt (of Alt+Right) is still down became Alt+.
        # and was lost: "48.1" went to bar 481 (2026-10-22). Typing waits
        # for the modifiers to be let go.
        if tries > 0 and any(winapi.key_down(vk) for vk in (0x12, 0x10, 0x11)):
            actuator.later(25, self.go_to, hwnd, layout, text, back, quiet, tries - 1, resume, then)
            return
        rect = self._position_rect(layout)
        x, y = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2
        want = tuple(int(v) for v in text.split("."))

        keys = [self._TYPE_VK[ch] for ch in text] + [0x0D]

        def type_from(i, waits=80):
            # One key every 20 ms, each after the one before: one timer per
            # key let them come out of order ("127" went to bar 217), and all
            # at once Melodyne took "11.1" as "11111" (2026-10-22).
            if i < len(keys):
                if waits > 0 and any(winapi.key_down(vk) for vk in (0x12, 0x10, 0x11)):
                    # Alt down again (the next Alt+Right) while typing: the
                    # "." became Alt+. and "16.1.2" went to bar 161
                    # (2026-10-28). Each key waits for it to be let go.
                    actuator.later(25, type_from, i, waits - 1)
                    return
                winapi.post_key(hwnd, keys[i])
                actuator.later(20, type_from, i + 1)
            elif then is not None:
                actuator.later(250, then)

        def typed():
            type_from(0)
            if not quiet:
                actuator.later(20 * len(text) + 300, self.say_position, hwnd, want, back)
            if resume:
                # Playing on from the new place, once it is said.
                actuator.later(20 * len(text) + 450, self._resume, hwnd)

        # A double click starts editing with the text selected (as for every
        # field); the typed position replaces it.
        if not actuator.click(self.pid, x, y, double=True, on_done=lambda: actuator.later(60, typed)):
            ui.message("Melodyne is not in front")

    _typed_again = None     # the position typed a second time

    @staticmethod
    def _dot_lost(want, now):
        """True if Melodyne's bar is the typed digits run together - the "."
        lost: (49, 3) asked for, bar 493 (or 4931) came out."""
        if len(want) < 2 or now[0] == want[0]:
            return False
        joined = "".join(str(v) for v in want)
        return any(str(now[0]) == joined[:n] for n in range(len(str(want[0])) + 1, len(joined) + 1))

    def say_position(self, hwnd, want=None, back=None):
        """Alt+P (and after a move): the position, the time gone and the
        time left. `want`: the (bar, beat) a move asked for; `back`: where
        it came from. Melodyne takes any bar, even far past the file's end
        (489 in a song of 67 bars, 2026-10-22): a move past an end goes back
        and says so."""
        layout = Layout(hwnd)
        if not layout.ok:
            return
        now = self.read_position(layout)
        if now is None:
            # Read in the middle of a redraw: once more a moment later.
            time.sleep(0.08)
            now = self.read_position(layout)
        if now is None and want is None and back is None:
            now = self.position_by_playhead(layout)
            devlog.trace("position: by the playhead on the ruler: %s" % (now,))
        sync = getattr(self.app, "sync", None)
        if now and want is None and back is None and self._bars_known(hwnd):
            # Alt+P with the notes synced: the times by Melodyne's own tempo
            # map (from the audio file and the track list it said only "bar
            # 34 beat 1" when the track's name was not read, 2026-10-28).
            song = sync.song
            tick = song.tick_at(now[0] - sync.offset, now[1], (now[2] - 1) / 4.0)
            if tick is not None:
                here = max(0.0, song.seconds(max(0, tick)))
                end = self._song_end(song)
                ui.message("bar %d beat %d, %s, %s left" % (
                    now[0], now[1], screen.clock(min(here, end)), screen.clock(max(0.0, end - here))))
                if self.form is not None and self.form.id == "transport":
                    self._refresh_position("%d.%d.%d" % now)
                return
        words = "bar %d beat %d" % now[:2] if now else self._unread()
        if want and now and self._dot_lost(want, now) and self._typed_again != ("bar", want[:1]):
            # The "." of the typed position did not reach Melodyne: 49.3 asked
            # for, bar 493 came out - twice, typed again too, with nothing held
            # down (2026-11-12, just after Bypass). The bar alone, which has no
            # "." to lose: there at its beat 1 rather than 450 bars away.
            devlog.trace("asked for %s, at %s: the '.' was lost - the bar alone" % (want, now))
            self._typed_again = ("bar", want[:1])
            self.go_to(hwnd, layout, "%d" % want[0], back=back)
            return
        if want and len(want) == 1:
            want = (want[0], 1)              # (the bar alone was typed: its beat 1)
        if want and now and now[:2] != want[:2]:
            # While playing, the playhead goes on from where it was put
            # ("could not move" was said for every move, 2026-10-22): a
            # position a little after the one asked for is right.
            ahead = (now[0] - want[0]) * 16 + (now[1] - want[1])
            if not (self.playing and 0 <= ahead <= 16):
                devlog.trace("asked for %s, at %s" % (want, now))
                if not self.playing and self._typed_again != want:
                    # Typed while Melodyne was busy with the song just opened:
                    # 4.1 asked for, bar 414 came out, and the next Alt+arrows
                    # went on from there (2026-11-03). Once more.
                    self._typed_again = want
                    self.go_to(hwnd, layout, "%d.%d" % want[:2], back=back)
                    return
                words = "could not move, " + words
        self._typed_again = None

        def timed(times):
            if times:
                elapsed, total = times
                if not -0.5 <= elapsed <= total + 0.5:
                    if back and want:
                        # Past an end: back to where it was.
                        ui.message("end of file" if elapsed > total else "start of file")
                        self.go_to(hwnd, layout, back, quiet=True)
                    else:
                        ui.message("%s, %s" % (words, "past the end of the file" if elapsed > total
                                                else "before the start of the file"))
                    return
                elapsed = min(max(elapsed, 0.0), total)
                ui.message("%s, %s, %s left" % (words, screen.clock(elapsed), screen.clock(total - elapsed)))
            else:
                ui.message(words)

        self.with_times(hwnd, layout, now, timed)
        if self.form is not None and self.form.id == "transport" and now:
            self._refresh_position("%d.%d.%d" % now)

    # Time from the file's start: the Note Editor's scroll bar shows the
    # whole file; its thumb tells which part of it the editor shows, and the
    # file's length (from the file itself) makes that seconds
    # (screen.overview, screen.time_at).

    _durations = {}      # path -> seconds

    def file_duration(self, path):
        if path not in self._durations:
            from . import audiofile
            self._durations[path] = audiofile.duration(path)
            devlog.trace("duration of %s: %s" % (path, self._durations[path]))
        return self._durations[path]

    _names_sig = None

    def with_duration(self, hwnd, layout, then):
        """then(seconds) with the length of the file of the (only) track, or
        then(None) - several tracks, or the file not known."""
        import os
        from . import settingsfile

        def known():
            if len(self._track_rows) != 1:
                devlog.trace("time: tracks %s" % [r[0] for r in self._track_rows])
                then(None)
                return
            path = settingsfile.file_for_track(self._track_rows[0][0], settingsfile.recent_files())
            devlog.trace("time: track %r -> %s" % (self._track_rows[0][0], path))
            then(self.file_duration(path) if path and os.path.exists(path) else None)

        # The names are read again only when the track list looks different.
        area = self._track_names_area(layout)
        sig = ocr.signature(*area, step=2) if area else None
        if self._track_rows and sig is not None and sig == self._names_sig:
            known()
            return
        self._names_sig = sig
        self.read_track_names(hwnd, known)

    def midi_seconds(self, position):
        """Seconds from the file's start at Melodyne's position (bar, beat,
        sixteenth) by the synced export's tempo map, or None."""
        sync = getattr(self.app, "sync", None)
        song = sync.song if sync is not None else None
        if song is None or sync.offset is None or position is None:
            return None
        tick = song.tick_at(position[0] - sync.offset, position[1], (position[2] - 1) / 4.0)
        if tick is None:
            return None
        return song.seconds(tick) if tick >= 0 else tick / float(song.division)   # before it: negative

    def midi_end(self, duration):
        """(bar, beat) where the file ends, by the synced export, or None."""
        sync = getattr(self.app, "sync", None)
        song = sync.song if sync is not None else None
        if song is None or sync.offset is None:
            return None
        bar, beat, _frac = song.bar_beat(song.tick_at_seconds(duration))
        return bar + sync.offset, beat

    def with_times(self, hwnd, layout, position, then):
        """then((elapsed, total)) in seconds at the playhead, or then(None).
        With a synced export the time comes from Melodyne's own tempo map
        (exact anywhere, also where the editor shows no playhead); else from
        the editor's scroll bar."""
        exact = self.midi_seconds(position)
        if exact is not None:
            self.with_duration(hwnd, layout, lambda d: then((exact, d) if d else None))
            return
        bar = layout.editor_bar()
        if bar is None:
            then(None)
            return

        def got(duration):
            if not duration:
                then(None)
                return
            s = layout.scale
            view = (bar[0] + int(54 * s), self._editor_right(layout) - int(30 * s))
            strip = self._overview_strip(layout, bar, view, duration)
            x = self._playhead_x(layout, bar, view, position)
            if strip is not None and x is None and position is not None:
                # Past the file's end Melodyne does not scroll after the
                # playhead (bar 80 of a song ending in bar 69, 2026-10-22):
                # the editor shows the file's last part and the position
                # lies beyond its last bar (or before its first).
                marks = []
                self.with_ruler(layout, bar, marks.extend)
                bars = [b for b, _x in marks]
                # (The thumb does not reach the bar's end there: 889 of 911.)
                first = screen.time_at(view[0], view, strip, duration)
                last = screen.time_at(view[1], view, strip, duration)
                # Only with the scroll bar's thumb really at that end: the
                # editor also stays put when it does not follow the playhead
                # (bars 1-13 shown, the playhead at bar 35: "past the end of
                # the file" was said in the middle of the song, 2026-11-12).
                (al, ar), (hl, hr) = strip["audio"], strip["thumb"]
                at_end = hr >= ar - 6
                at_start = hl <= al + 6
                if bars and at_end and last is not None and last >= duration - 10 and position[0] > max(bars):
                    then((float("inf"), duration))
                    return
                if bars and at_start and first is not None and first <= 10 and position[0] < min(bars):
                    then((float("-inf"), duration))
                    return
            sync = getattr(self.app, "sync", None)
            if strip is not None and x is None and sync is not None and sync.song is not None \
                    and sync.offset is None:
                # The playhead is off screen (Stop does not scroll to it), but
                # a bar line in view has its time by the scroll bar too: that
                # teaches the export how Melodyne counts bars, and the export
                # then times the playhead wherever it is.
                marks = []
                self.with_ruler(layout, bar, marks.extend)
                inside = [(b, mx) for b, mx in marks if view[0] <= mx <= view[1]]
                # Under the thumb only the loud waveform is seen, not a quiet
                # start or tail: with the thumb at an end of the file the time
                # scale is off by seconds (bar offset -4 for -2, 2026-10-22).
                (al, ar), (hl, hr) = strip["audio"], strip["thumb"]
                if marks and hl <= strip["track"][0] + 2:
                    # Scrolled all the way left: the view begins at Melodyne's
                    # start, the export's first tick.
                    first = min(marks, key=lambda m: abs(m[1] - view[0]))
                    devlog.trace("time: scrolled to the start, bar %d at %d (view %d)" % (first[0], first[1], view[0]))
                    if abs(first[1] - view[0]) <= 3 * s:
                        sync.calibrate_start(first[0])
                elif inside and hl > al + 2 and hr < ar - 2:
                    b, mx = inside[len(inside) // 2]
                    sync.calibrate_time((b, 1, 1), screen.time_at(mx, view, strip, duration))
                exact = self.midi_seconds(position)
                if exact is not None:
                    then((exact, duration))
                    return
            if strip is None or x is None:
                devlog.trace("time: overview %s playhead %s" % (strip, x))
                then(None)
                return
            t = screen.time_at(x, view, strip, duration)
            devlog.trace("time: x %d view %s overview %s -> %.2f of %.2f" % (x, view, strip, t, duration))
            (al, ar), (hl, hr) = strip["audio"], strip["thumb"]
            if sync is not None and t is not None and hl > al + 2 and hr < ar - 2:
                # The synced export learns Melodyne's bar numbers from it
                # (not with the thumb at an end of the file, see above).
                sync.calibrate_time(position, t)
                exact = self.midi_seconds(position)
                if exact is not None:
                    t = exact
            then((t, duration) if t is not None else None)

        self.with_duration(hwnd, layout, got)

    _audio_ends = {}    # (window size, file length) -> x of the file's end on the bar

    def _overview_strip(self, layout, bar, view, duration=None, loose=False):
        """The scroll bar under the notes, read along its middle (overview()).

        Looked for down a column across it. The column was 60 px into the
        editor: with Melodyne's Inspector shown that is inside the bar, with
        it hidden (a friend's PC) the bar starts further right - past the
        tool icons at its left - and the window's frame was found instead:
        "the note could not be brought into view" for every note (2026-10-29).
        Now columns across the editor are tried; one whose thumb is narrower
        than the bar is taken at once, else the first found (the whole song in
        view fills the bar with its thumb too)."""
        s = layout.scale
        width_view = max(1, view[1] - view[0])
        first = None
        for part in (0.5, 0.7, 0.3, None):
            x = view[0] + int(60 * s) if part is None else view[0] + int(part * width_view)
            found = self._overview_at(layout, bar, x, duration)
            if found:
                (hl, hr), (tl, tr) = found["thumb"], found["track"]
                if hr - hl <= 0.9 * (tr - tl):
                    return found
                first = first or found
        if loose:
            # For paging only (loose): the bar read by its thumb, row by row
            # just under the notes (its empty part not drawn on a friend's
            # PC; a line further down was taken instead, 2026-10-29).
            _upper, floor = self._grid_span(layout, bar)
            if floor is not None:
                left = bar[0]
                width = self._editor_right(layout) - left
                rows = []
                for dy in range(2, int(24 * s), 2):
                    row = ocr.luminance(left, floor + dy, width, 1)
                    found = screen.overview_thumb(row[0], left, view) if row else None
                    if found:
                        found["y"] = floor + dy
                        rows.append(found)
                    elif rows:
                        break                       # past the thumb
                if rows:
                    found = rows[len(rows) // 2]    # through the thumb's middle
                    devlog.trace("nav: the scroll bar read by its thumb: %s" % (found,))
                    return found
        return first

    def _overview_at(self, layout, bar, x, duration=None):
        s = layout.scale
        top = bar[1] + int(60 * s)
        bottom = layout.origin[1] + layout.size[1]
        _upper, floor = self._grid_span(layout, bar)
        if floor is not None:
            # It lies just under the notes; further down are the Sound
            # Editor's bars, and a "scroll bar" found there was clicked
            # (2026-10-28).
            top = max(top, floor - int(8 * s))
            bottom = min(bottom, floor + int(40 * s))
        column = ocr.luminance(x, top, 1, bottom - top)
        if not column:
            return None
        values = [r[0] for r in column]
        left = bar[0]
        width = self._editor_right(layout) - left
        # Down the column, every band 6 to 20 px high darker than the ground
        # is tried (a note is one too); the bar is the one overview() takes.
        i = 1
        while i < len(values):
            if values[i] < 185 and values[i - 1] >= 185:
                end = i
                while end + 1 < len(values) and values[end + 1] < 185:
                    end += 1
                # (Where the bar holds no waveform only a 2 px line through
                # its middle is darker than the ground: 180 against 191.)
                if (2 if floor is not None else 6 * s) <= end - i + 1 <= 20 * s:
                    row = ocr.luminance(left, top + (i + end) // 2, width, 1)
                    found = screen.overview(row[0], left) if row else None
                    if found:
                        found["y"] = top + (i + end) // 2
                        # The file fills the whole bar (inside its 4 px frame),
                        # not just the drawn waveform, whose quiet start and end
                        # look like the empty bar: timed against the export's
                        # tempo map, bar ends 297 and 1837 put two playhead
                        # places within 0.05 s, the waveform's 310 and 1814
                        # 1 s and 5.7 s off (2026-10-22). With the view at the
                        # file's end the bar grows past it: then the end seen
                        # before is kept (or the quiet end under the thumb).
                        if duration:
                            key = (tuple(layout.size), round(duration, 2))
                            (bl, br), (_hl, hr) = found["bar"], found["thumb"]
                            if hr - 4 < br - 2:
                                self._audio_ends[key] = br
                            far = self._audio_ends.get(key, found["audio"][1])
                            found["audio"] = (bl, far)
                        return found
                i = end + 1
            else:
                i += 1
        return None

    def _playhead_x(self, layout, bar, view, position):
        """x of the playhead: its dark line across the notes; else where the
        position is on the ruler."""
        s = layout.scale
        top = bar[1] + int(70 * s)
        rows = [top + int(i * 25 * s) for i in range(8)]
        # Melodyne scrolls a moved playhead to the editor's left edge, a
        # pixel or two from the grid's frame (x 63 for a grid from 62).
        x0 = view[0] - int(3 * s)
        width = view[1] - x0
        counts = [0] * width
        for y in rows:
            line = ocr.luminance(x0, y, width, 1)
            if not line:
                return None
            for i, v in enumerate(line[0]):
                if v < 80:
                    counts[i] += 1
        best = max(range(width), key=lambda i: counts[i]) if width > 0 else None
        if best is not None and counts[best] >= 7:
            return x0 + best
        if position is None:
            return None
        marks = []
        self.with_ruler(layout, bar, marks.extend)
        beats = self.beats_per_bar(layout)
        here = dict(marks)
        if position[0] in here and position[0] + 1 in here:
            a, b = here[position[0]], here[position[0] + 1]
            return int(a + (b - a) * ((position[1] - 1) + (position[2] - 1) / 4.0) / beats)
        return None

    def _refresh_position(self, value):
        """The Transport panel's Position field shows what was just read."""
        if self.form is not None and self.form.id == "transport":
            field = self.form.field("Position")
            if field is not None:
                field.value = value

    # -- tracks ---------------------------------------------------------

    def _track_names_area(self, layout):
        s = layout.scale
        x, top, width = TRACK_HEADER
        bar = layout.editor_bar()
        bottom = (bar[1] - layout.origin[1] - int(40 * s)) if bar else layout.size[1]
        if bottom <= top * s:
            return None
        return (layout.origin[0] + int(x * s), layout.origin[1] + int(top * s), int(width * s),
                bottom - int(top * s))

    _track_rows = ()

    def _tracks(self, layout):
        """One group of controls per track, from the names OCR read before
        (read_track_names); the controls sit at fixed places around a name."""
        fields = []
        s = layout.scale
        for n, (name, cx, cy) in enumerate(self._track_rows, 1):
            base_x = layout.origin[0]
            name_rect = (base_x + int(20 * s), cy - int(8 * s), int(130 * s), int(16 * s))
            head = self._field(forms.TEXT, "Track %d" % n, name_rect, key="track%d" % n)
            head.fixed_value = self._whole_track_name(name)
            fields.append(head)
            for kind, label, x, dy, w, probe in TRACK_ROW:
                rect = (base_x + int((x - w / 2) * s), cy + int((dy - 8) * s), int(w * s), int(16 * s))
                fields.append(self._field(kind, label, rect, probe, key="%s %d" % (label, n)))
        return fields

    def _whole_name_starting(self, text):
        """The whole name of the one track whose name begins as `text` does
        (letters and digits only; OCR's "vV" taken as "W"), or None."""
        import re

        def key(t):
            t = re.sub(r"[^a-z0-9]", "", t.lower().replace("vv", "w"))
            return t.replace("0", "o").replace("1", "l")

        start = key(text)
        if len(start) < 6:
            return None
        whole = {self._whole_track_name(name) for name, _x, _y in self._track_rows}
        hits = [w for w in whole if key(w).startswith(start[:max(6, len(start) - 2)])]
        return hits[0] if len(hits) == 1 else None

    @staticmethod
    def _whole_track_name(name):
        """A track name Melodyne shortens in the middle ("Billie Eilis...
        kOEgia0uT2c]"), and OCR reads worse ("Eilis...kOEgiaOuT2c)",
        2026-11-08), said whole: the name of the file it was made from, if
        exactly one file Melodyne opened lately fits."""
        if "..." not in name:
            return name
        import os
        from . import settingsfile
        try:
            path = settingsfile.file_for_track(name, settingsfile.recent_files())
        except Exception:
            path = None
        return os.path.splitext(os.path.basename(path))[0] if path else name

    def read_track_names(self, hwnd, then):
        """OCR of the track names; then() once they are known."""
        layout = Layout(hwnd)
        area = self._track_names_area(layout) if layout.ok else None
        if not area:
            self._track_rows = ()
            then()
            return

        def got(lines):
            rows = []
            for line in lines or []:
                words = [w for w in line if w.cx < area[0] + int(150 * layout.scale)]
                text = " ".join(w.text for w in words).strip()
                # (With the Note Editor not seen the list was read down into the
                # Inspector: "Track 2: Pitch:", "Track 6: Note Off", 2026-11-11.)
                if text.endswith(":") or text in INSPECTOR_WORDS:
                    continue
                if text and text not in ("M", "S", "M S") and words:
                    cy = sum(w.cy for w in words) // len(words)
                    rows.append((text, words[0].left, cy))
            self._track_rows = tuple(rows)
            devlog.trace("tracks: %s" % [r[0] for r in rows])
            then()

        if not ocr.recognize(*area, got, factor=2, margin=6):
            then()
