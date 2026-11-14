"""
The Shortcuts page of Preferences as a real tree view.

Melodyne draws the list of commands itself: categories with a disclosure
triangle, commands under them with their key on the right. This module reads
the visible rows (OCR for the text, pixels for the triangles), gives every
row an NVDA tree view item and drives the list like a Windows tree view:

    Up / Down        previous / next row (the list scrolls when needed)
    Right            open a category, or go to its first command
    Left             close a category, or go to the command's category
    Home / End       first / last row

Measured on Melodyne 5.4.2.006 (2026-10-20, 96 DPI, client coordinates):
rows every 19 px, the first row centred at y 89.5 when the list is at its top;
category text from x 24 (triangle at x 16), command text from x 42, keys from
x 236; the visible list runs from y 80 to y 365.
"""

import time

import controlTypes
import eventHandler
import winUser
from locationHelper import RectLTWH

from . import actuator, devlog, forms, lexicon, ocr, screen, treedata, winapi

ROW = 19
AREA = (10, 80, 352, 285)          # x, y, width, height of the list (client, 96 DPI)
KEY_X = 236
PRINT_NAME_X, PRINT_KEY_X = 22, 234     # columns fingerprinted (tools/build_treedata.py)
INDENT_X = 35                      # text left of this is a category
TRIANGLE_X = 16

CATEGORIES = (
    "Transport Bar", "View Configuration", "File", "Note Assignment", "Tracks",
    "Select Notes", "Editing Tools", "Edit", "Editing Options", "Scale Settings",
    "Restore Original", "Add Random Deviations", "Tempo Editing", "Chord Editing",
)

# The commands as Melodyne 5.4.2 lists them (read from the expanded list,
# 2026-10-22): OCR's reading of a row is put right against these ("Fade Tonl"
# -> "Fade Tool"). Long names are shortened by Melodyne itself ("...").
COMMANDS = (
    # Transport Bar
    "Pause", "Stop", "Start", "Record", "Toggle Cycle Mode", "Toggle Click",
    "Playback Selection", "Set Cycle to Selection",
    # View Configuration
    "Show Tracks", "Show Note Editor", "Show Sound Editor", "Show Chords", "Show Keys",
    "Open Tempo Editor in Edit Mode", "Open Tempo Editor in Assign Mode",
    "Show Info Pane Left", "Show Info Pane Right", "Show Info Pane Top Right",
    "Show Info Pane Bottom Right", "Auto-Scroll Tracks", "Auto-Scroll Note Editor",
    "Zoom In", "Zoom Out", "Zoom In Horizontally", "Zoom Out Horizontally",
    "Zoom In Vertically", "Zoom Out Vertically",
    # File
    "New", "Open...", "Close", "Save", "Save As...", "Save and Replace Audio",
    "Revert to Saved", "Export ...", "Import Audio...", "Quit",
    # Note Assignment
    "Note Assignment Mode", "Toggle Preview Synthesizer",
    "Reseparate Notes a...arting-Point Lines", "Paste Attack at Cursor and Split Note",
    "Activation Tool", "Note Separation Tool", "Starting Point Tool", "Energy Share Tool",
    "Sibilant Range Tool",
    # Tracks
    "New Track", "Duplicate Track", "Delete Track", "Merge Tracks",
    "Split Track by Source Files", "Split Track by Selection", "Clear Mute Buttons",
    "Clear Solo Buttons", "Clear Record-Enable Buttons", "Clear Track-Reference Buttons",
    "Clear Track-Editing Buttons", "Toggle Reference S...f Selected Tracks",
    "Toggle Edit Status of Selected Tracks", "Toggle Muting of Selected Tracks",
    "Toggle Soloing of Selected Tracks", "Toggle Record-Ena...f Selected Tracks",
    # Select Notes
    "Select to the Left", "Select to the Right", "Select Upwards", "Select Downwards",
    "Extend Selection to the Left", "Extend Selection to the Right",
    "Extend Selection Upwards", "Extend Selection Downwards", "Restore Last Selection",
    "Invert Note Selection", "Select Following Notes", "Select Same Note",
    "Select Same Note in All Octaves", "Select Fifth in All Octaves",
    "Select Same Beat in All Bars", "Select Notes Between Locators",
    "Rotate and Select Hidden Notes",
    # Editing Tools
    "Main/Scroll/Zoom Tool", "Main Tool", "Scroll Tool", "Zoom Tool", "Switch Pitch Tools",
    "Pitch Tool", "Pitch Modulation Tool", "Pitch Drift Tool", "Formant Tool",
    "Amplitude Tool", "Fade Tool", "Sibilant Balance Tool", "Switch Timing Tools",
    "Time Tool", "Time Handle Tool", "Attack Speed Tool", "Switch Note Separation Tools",
    "Separation Type Tool", "Switch to Last-Used Tool",
    # Edit
    "Repeat Last Menu Action", "Undo", "Redo", "Redo (alternative)", "Cut", "Copy",
    "Paste", "Delete", "Delete (alternative)", "Select All", "Move Left", "Move Right",
    "Move Up", "Move Down", "Nudge Left", "Nudge Right", "Nudge Up", "Nudge Down",
    "Correct Pitch", "Quantize Time", "Note Leveling", "Separate Note", "Merge Note",
    "Separate Notes as Trills", "Begin Editing Text", "Copy Song Data To Note Assignment...",
    "Copy Note Assignment Data to Song...",
    # Editing Options
    "Show Pitch Curve", "Show Note Separations", "Show Tails", "Show Sibilants",
    "Show Blob Info", "Show Intended Notes", "Highlight Notes During Playback",
    "Highlight Track Affiliation", "Monitor When Editing Blobs",
    "Activate/Deactivate Time Grid", "Spread Unison Tracks",
    # Scale Settings
    "Selection & Master Tuning", "Intervals & Degrees", "Scale Detective",
    # Restore Original
    "Undo All Changes", "Undo All Changes to Entire File", "Undo All Pitch Changes",
    "Pitch Centers", "Pitch Modulation", "Pitch Drift", "Pitch Transitions", "Formants",
    "Formant Transitions", "Amplitude", "Amplitude Transitions", "Unmute All", "Timing",
    "Remove Time Handles", "Attack Speeds", "Discard Fades", "Sibilant Balance",
    # Add Random Deviations
    "Pitch: Drastic", "Pitch: Moderate", "Pitch: Subtle",
    "Timing: Drastic", "Timing: Moderate", "Timing: Subtle",
)

lexicon.add_phrases(CATEGORIES)
lexicon.add_phrases(COMMANDS)

_KNOWN = frozenset(CATEGORIES + COMMANDS + tuple(treedata.NAMES.values()))
lexicon.add_phrases(sorted(_KNOWN))


def known_name(name):
    """True if the name is one Melodyne lists (other versions may list
    more: those are read again on their own, then said as read)."""
    return name in _KNOWN


def command_name(text):
    """A row's name as read, put right: an exact command first (the lexicon
    alone made "Save" the menu item "Save...")."""
    text = text.strip()
    return text if text in _KNOWN else lexicon.correct(text)


_MODS = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "cmd": "Cmd", "command": "Ctrl"}


def key_name(text):
    """A key as Melodyne writes it, with OCR's letter case put right
    ("Ctrl-o" -> "Ctrl-O", "Ctrl-shift-S" -> "Ctrl-Shift-S")."""
    import difflib
    # OCR gives the minus key as a long dash ("Ctrl-Alt—").
    text = text.replace("—", "-").replace("–", "-")
    mods, last = _split_key(text)
    # Everything before the key itself is a modifier; OCR misreads them
    # ("At-Space Bar" for "Alt-Space Bar", seen 2026-10-21).
    fixed = []
    for p in mods:
        near = difflib.get_close_matches(p.lower(), ("ctrl", "shift", "alt", "cmd"), n=1, cutoff=0.5)
        fixed.append(_MODS[near[0]] if near else p)
    if last in ("l", "|"):
        # Keys are capitals: a lower-case l is OCR's reading of "I"
        # (Import Audio... Ctrl-Shift-I, seen 2026-10-22).
        last = "I"
    elif len(last) == 1:
        last = last.upper()
    elif last.title() in _KEY_WORDS:
        last = last.title()          # "Ctrl-up" -> "Ctrl-Up"
    return "-".join(fixed + [last])


def _split_key(text):
    """(modifiers, key) of "Ctrl-Alt-Up"; the minus key itself is "-" as in
    "Ctrl-Alt--" (Zoom Out, seen 2026-10-22) and "- (Num)"."""
    text = text.strip()
    for minus in ("-", "- (Num)", "-(Num)"):
        if text == minus:
            return [], text
        if text.endswith("-" + minus):
            return [p for p in text[:-len(minus) - 1].split("-")], minus
    parts = text.split("-")
    return parts[:-1], parts[-1]


UNREADABLE = "\0"     # a key is shown but could not be read

_KEY_WORDS = ("Space Bar", "Return", "Left", "Right", "Up", "Down", "Delete", "Backspace", "Tab",
              "Home", "End", "Page Up", "Page Down", "Insert", "Escape", "Enter", "Clear")


def valid_key(text):
    """True if the text is a key as Melodyne writes it: modifiers and one key
    ("Ctrl-Shift-Up", "F2", "0 (Num)", "Alt-Space Bar"); OCR gave "2 —l" and
    "—l" for short keys (2026-10-21), which must not be said."""
    import re
    if not text:
        return False
    mods, main = _split_key(text)
    if any(p not in ("Ctrl", "Shift", "Alt", "Cmd") for p in mods):
        return False
    main = main.strip()
    if main.endswith("(Num)"):
        main = main[:-5].strip()
        return bool(re.fullmatch(r"[0-9]|Return|Enter|[+*/.-]|,", main)) or main == ""
    return bool(re.fullmatch(r"[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4])|[,.;'/\\=\[\]`+*-]", main)) \
        or main.title() in _KEY_WORDS or main in _KEY_WORDS


_SYMBOL_NAMES = {"-": "minus", "+": "plus", "*": "star", "/": "slash", ".": "period", ",": "comma",
                 ";": "semicolon", "'": "apostrophe", "\\": "backslash", "=": "equals",
                 "[": "left bracket", "]": "right bracket", "`": "grave"}


def spoken_key(text):
    """A key as said: "Ctrl-Alt--" -> "Ctrl Alt minus", "Shift-/ (Num)" ->
    "Shift numpad slash". NVDA's default punctuation level drops "-", which
    made Zoom Out sound like "Ctrl Alt"."""
    mods, main = _split_key(text)
    main = main.strip()
    numpad = main.endswith("(Num)")
    if numpad:
        main = main[:-5].strip()
    main = _SYMBOL_NAMES.get(main, main)
    return " ".join(mods + (["numpad"] if numpad else []) + [main])


class Row:
    def __init__(self, name, key, level, state, cy):
        self.name = name
        self.key = key
        self.level = level        # 1 category, 2 command
        self.state = state        # "expanded" / "collapsed" / None
        self.cy = cy              # screen y of the row's centre
        self.key_known = False    # the key (or that there is none) told by the picture

    @property
    def ident(self):
        return (self.level, self.name)


class TreeItemObject(forms.MelodyneVirtual):
    role = controlTypes.Role.TREEVIEWITEM

    def __init__(self, tree, index):
        self.tree = tree
        self.index = index
        self.row = tree.rows[index]
        super().__init__(tree.field.form.hwnd)

    def _isEqual(self, other):
        return other.tree is self.tree and other.row.ident == self.row.ident

    def event_gainFocus(self):
        super().event_gainFocus()
        # Coming back to Preferences (after Melodyne's own dialog, Alt+Tab)
        # returns to the tree, on this row.
        self.tree.field.form.controller.remember(self.tree.field)

    def _get_name(self):
        return self.row.name

    def _get_value(self):
        if self.row.level != 2:
            return None
        if self.row.key == UNREADABLE:
            return "shortcut not readable"
        return ("shortcut " + spoken_key(self.row.key)) if self.row.key else "no shortcut"

    def _states(self):
        states = {controlTypes.State.FOCUSABLE}
        if self.row.state == "expanded":
            states.add(controlTypes.State.EXPANDED)
        elif self.row.state == "collapsed":
            states.add(controlTypes.State.COLLAPSED)
        return states

    def _get_positionInfo(self):
        info = {"level": self.row.level}
        search = next((f for f in self.tree.field.form.fields if f.label == "Search commands"), None)
        if self.row.level == 1 and self.row.name in CATEGORIES and not (search and search.value):
            # While a search filters the tree, only some categories are shown
            # and their count is unknown: no "1 of 14" then.
            info["indexInGroup"] = CATEGORIES.index(self.row.name) + 1
            info["similarItemsInGroup"] = len(CATEGORIES)
        return info

    def _get_parent(self):
        return self.tree.field.obj

    def _get_location(self):
        left, top, width, _h = self.tree.area
        return RectLTWH(left, self.row.cy - ROW // 2, width, ROW)

    def script_down(self, gesture):
        self.tree.move(self.index, 1)

    def script_up(self, gesture):
        self.tree.move(self.index, -1)

    def script_right(self, gesture):
        self.tree.right(self.index)

    def script_left(self, gesture):
        self.tree.left(self.index)

    def script_home(self, gesture):
        self.tree.home(-1)

    def script_end(self, gesture):
        self.tree.home(1)

    def script_next(self, gesture):
        self.tree.field.form.move(self.tree.field, 1)

    def script_previous(self, gesture):
        self.tree.field.form.move(self.tree.field, -1)

    def script_escape(self, gesture):
        if self.tree.capturing is not None:
            self.tree.cancel_capture()
            return
        self.tree.field.form.controller.escape(self.tree.field.form)

    def script_assign(self, gesture):
        if self.row.level == 2:
            self.tree.start_capture(self.index)
        else:
            self.tree.right(self.index) if self.row.state == "collapsed" else self.tree.left(self.index)

    def script_remove(self, gesture):
        if self.row.level == 2:
            self.tree.remove(self.index)

    def script_nextPage(self, gesture):
        self.tree.field.form.controller.switch_page(self.tree.field.form, 1)

    def script_previousPage(self, gesture):
        self.tree.field.form.controller.switch_page(self.tree.field.form, -1)

    __gestures = {
        "kb:downArrow": "down",
        "kb:upArrow": "up",
        "kb:rightArrow": "right",
        "kb:leftArrow": "left",
        "kb:home": "home",
        "kb:end": "end",
        "kb:tab": "next",
        "kb:shift+tab": "previous",
        "kb:escape": "escape",
        "kb:control+tab": "nextPage",
        "kb:control+shift+tab": "previousPage",
        "kb:enter": "assign",
        "kb:numpadEnter": "assign",
        "kb:delete": "remove",
    }


class TreeFieldObject(forms.FieldObject):
    """The tree view itself: focusing it puts the focus on its current row."""

    role = controlTypes.Role.TREEVIEW

    def _get_description(self):
        return "Enter sets a shortcut, Delete removes it"

    def event_gainFocus(self):
        tree = self.field.tree
        if tree is not None and tree.empty:
            tree.empty = False
            super().event_gainFocus()
            import ui
            ui.message("empty")
        elif tree is not None:
            tree.focus_current()
        else:
            super().event_gainFocus()


forms.OBJECT_CLASSES["tree"] = TreeFieldObject


class Tree:
    def __init__(self, field, origin, scale):
        self.field = field
        self.scale = scale
        self.origin = origin
        x, y, w, h = AREA
        self.area = (origin[0] + int(x * scale), origin[1] + int(y * scale), int(w * scale), int(h * scale))
        self.rows = []
        self.items = []
        self.current = None       # ident of the row with the focus
        self.busy = False
        self.capturing = None     # index of the row waiting for a new shortcut

    @property
    def pid(self):
        return self.field.form.controller.pid

    def _fit(self):
        """The list follows the size of Preferences: it ends 20 px above the
        client's bottom and 18 px left of its right edge (measured
        2026-10-22 with the client 380 x 373: list to y 353, not 365 - the
        row cut there was read as "Rhnw Tnfn Ton Pinhy")."""
        client = winapi.client_rect_on_screen(self.field.form.hwnd)
        if not client:
            return
        cl, ct, cw, ch = client
        s = self.scale
        left, top = self.area[0], self.area[1]
        width = cl + cw - int(18 * s) - left
        height = ct + ch - int(20 * s) - top
        if width > 100 * s and height > ROW * s:
            self.area = (left, top, width, height)

    # -- reading ----------------------------------------------------------

    def read(self, then):
        """Reads the visible rows, then calls then().

        The rows and, where their fingerprints are known (treedata), their
        names and keys come from the picture; OCR reads only the rest."""
        def done(rows):
            self.rows = rows
            self.items = [TreeItemObject(chooseBestAPI=False, tree=self, index=i) for i in range(len(self.rows))]
            devlog.trace("tree: %s" % [(r.name, r.key, r.state) for r in self.rows])
            then()

        def got(lines):
            read = self._rows(lines or [])
            if not seen:
                done(read)
                return
            for row in seen:
                near = [(abs(r.cy - row.cy), r) for r in read]
                match = min(near, key=lambda n: n[0])[1] if near and min(n[0] for n in near) <= ROW * self.scale / 2 else None
                if row.name is None:
                    row.name = match.name if match else ""
                if not row.key_known:
                    row.key = match.key if match else ""
            done(seen)

        # A pointer resting on the list makes Melodyne show the row's name in
        # a tooltip over the rows below it, which OCR then reads as part of
        # them ("Rhnw Tnfn Ton Pinhy", 2026-10-22): it is moved to the empty
        # strip above the list first.
        self._fit()
        x, y = winUser.getCursorPos()
        left, top, width, height = self.area
        if left <= x < left + width + int(20 * self.scale) and top <= y < top + height:
            winUser.setCursorPos(self.origin[0] + int(5 * self.scale), self.origin[1] + int(75 * self.scale))
            actuator.later(150, self.read, then)
            return

        seen = self._seen_rows()
        if seen and all(r.name is not None and r.key_known for r in seen):
            done(seen)       # every row known by its picture: no OCR at all
            return
        if not ocr.recognize(*self.area, got, factor=3, margin=6):
            actuator.later(200, self.read, then)

    def _rows(self, lines):
        s = self.scale
        key_x = self.origin[0] + KEY_X * s
        indent_x = self.origin[0] + INDENT_X * s
        rows = []
        # OCR may give one row as two lines (a long name split, seen
        # 2026-10-21: "in All" alone): words are grouped by height instead.
        words = sorted((w for line in lines for w in line), key=lambda w: w.cy)
        groups = []
        for w in words:
            if groups and abs(w.cy - groups[-1][-1].cy) <= ROW * s * 0.4:
                groups[-1].append(w)
            else:
                groups.append([w])
        for line in groups:
            line.sort(key=lambda w: w.left)
            # A word belongs to the key column if it starts there: the end of
            # a long name reaches past the column's left edge ("Extend
            # Selection Downwards" gave the key "Selection Downwards").
            names = [w for w in line if w.left < key_x - 4]
            keys = [w for w in line if w.left >= key_x - 4]
            if not names:
                continue
            cy = sum(w.cy for w in names) // len(names)
            left = min(w.left for w in names)
            name = command_name(" ".join(w.text for w in names))
            key = " ".join(w.text for w in keys)
            level = 1 if left < indent_x else 2
            state = self._triangle(cy) if level == 1 else None
            if level == 1:
                name = screen.closest(name, CATEGORIES) or name
            key = key_name(key) if key and screen.sane(key) else ""
            # A key that is not a real key name is read again, enlarged, when
            # the row gets the focus (focus_index).
            rows.append(Row(name, key if valid_key(key) else "", level, state, cy))
        rows.sort(key=lambda r: r.cy)
        # Rows cut by the edges of the list are left out.
        top, bottom = self.area[1] + 6 * s, self.area[1] + self.area[3] - 6 * s
        return [r for r in rows if top <= r.cy <= bottom]

    def _seen_rows(self):
        """The rows found in the picture of the list, named where their
        fingerprint is known (name None otherwise; key_known False when the
        key column shows a key not known)."""
        pic = self._picture()
        if not pic:
            return []
        s = self.scale
        rows = []
        for top, left, name_print, key_print in screen.list_rows(
                pic, int((PRINT_NAME_X - AREA[0]) * s), int((PRINT_KEY_X - AREA[0]) * s)):
            cy = self.area[1] + top + int(4 * s)
            level = 1 if self.area[0] + left < self.origin[0] + INDENT_X * s else 2
            name = treedata.NAMES.get(name_print)
            row = Row(name, "", level, self._triangle(cy) if level == 1 else None, cy)
            if not key_print:
                row.key_known = True
            elif key_print in treedata.KEYS:
                row.key, row.key_known = treedata.KEYS[key_print], True
            rows.append(row)
        if devlog.enabled() and any(r.name is None for r in rows):
            devlog.trace("unknown rows %s" % [(t, l, n, k) for t, l, n, k in screen.list_rows(
                pic, int((PRINT_NAME_X - AREA[0]) * s), int((PRINT_KEY_X - AREA[0]) * s))])
            try:
                import os
                with open(os.path.join(devlog._state["dir"], "tree-picture.txt"), "w") as f:
                    f.write("\n".join(" ".join(map(str, r)) for r in pic))
            except Exception:
                pass
        return rows

    def _triangle(self, cy):
        x = self.origin[0] + int((TRIANGLE_X - 7) * self.scale)
        lum = ocr.luminance(x, cy - int(9 * self.scale), int(15 * self.scale), int(19 * self.scale))
        return screen.triangle_state(lum) if lum else None

    # -- focus ----------------------------------------------------------

    def index_of(self, ident):
        for i, r in enumerate(self.rows):
            if r.ident == ident:
                return i
        return -1

    def focus_index(self, i):
        if not 0 <= i < len(self.rows):
            return
        self.current = self.rows[i].ident
        row = self.rows[i]
        devlog.trace("focus row %d %r key %r known %s" % (i, row.name, row.key, row.key_known))
        if (row.level == 2 and not row.key and not row.key_known) or not known_name(row.name):
            self._read_key(i, lambda: eventHandler.queueEvent("gainFocus", self.items[i]))
        else:
            eventHandler.queueEvent("gainFocus", self.items[i])

    # Ways to read one row again: OCR's result depends on the enlargement and
    # on where the text sits in the picture; a row misread one way is
    # usually read right another (2026-10-22).
    _ATTEMPTS = ((3, 0), (4, -2), (4, 2), (2, 0))

    def _read_key(self, i, then, attempt=0, seen_key=False):
        """A row read again on its own, enlarged: its key (short keys such as
        "F3" are missed otherwise, measured in 1.6) and, if the list's
        reading of the name is not a known command, the name ("Rhnw Tnfn Ton
        Pinhy" for "Show Info Pane Top Right", seen 2026-10-22)."""
        row = self.rows[i]
        factor, dy = self._ATTEMPTS[attempt]
        left = self.origin[0] + int((20 if row.level == 1 else 36) * self.scale)
        area = (left, row.cy - int((10 - dy) * self.scale),
                self.origin[0] + int(360 * self.scale) - left, int(20 * self.scale))
        key_x = self.origin[0] + KEY_X * self.scale
        last = attempt + 1 >= len(self._ATTEMPTS)

        def got(lines):
            words = sorted((w for l in lines or [] for w in l), key=lambda w: w.left)
            keys = [w for w in words if w.left >= key_x - 4]
            names = [w for w in words if w.left < key_x - 4]
            name = command_name(" ".join(w.text for w in names))
            if row.level == 1:
                name = screen.closest(name, CATEGORIES) or name
            if not known_name(row.name) and known_name(name):
                row.name = name
            key = " ".join(w.text for w in keys)
            found = bool(key)
            if row.level == 2 and not row.key and key and screen.sane(key) and valid_key(key_name(key)):
                row.key = key_name(key)
            need_name = not known_name(row.name)
            need_key = row.level == 2 and not row.key and (found or seen_key or attempt == 0)
            if (need_name or need_key) and not last:
                self._read_key(i, then, attempt + 1, seen_key or found)
                return
            if row.level == 2 and not row.key and (found or seen_key):
                # Something is there but cannot be read: said so - neither
                # guessed nor "no shortcut".
                row.key = UNREADABLE
            then()

        if not ocr.recognize(*area, got, factor=factor, margin=6):
            then()

    needs_park = False
    empty = False

    def focus_current(self):
        """Entering the tree: read it afresh (a search may have changed it)."""
        if self.needs_park:
            # Back from Melodyne's Delete dialog: the row is still recording.
            self.needs_park = False
            self.park()
            actuator.later(350, self.focus_current)
            return

        def go():
            if not self.rows:
                # Nothing matches the search: the empty tree view itself takes
                # the focus ("Commands tree view, empty"), as in Windows.
                self.empty = True
                eventHandler.queueEvent("gainFocus", self.field.obj)
                return
            i = self.index_of(self.current) if self.current else -1
            self.focus_index(i if i >= 0 else 0)
        self.read(go)

    # -- moving -----------------------------------------------------------

    def move(self, i, step):
        target = i + step
        if 0 <= target < len(self.rows):
            self.focus_index(target)
            return
        # Past the visible rows: scroll the list and look again.
        if 0 <= i < len(self.rows):
            self._scroll(step, self.rows[i].cy)

    # Scrolling. Melodyne moves the list 25 px a wheel notch (rows are 19 px)
    # and draws the move late, now and then several notches at once
    # (measured 2026-10-22): a row is followed by where it is drawn - the
    # shift measured on the picture (screen.scroll_shift) - never by its
    # OCR'd text, which may read differently after the move.

    def _picture(self):
        x, y, w, h = self.area
        return ocr.luminance(x, y, w, h)

    def _wheel(self, notches, then, tries=12):
        """Turns the wheel over the list; then(shift) once the list has
        stopped moving, with the shift in screen pixels (0: it could not move)."""
        before = self._picture()
        x = self.area[0] + self.area[2] // 2
        y = self.area[1] + self.area[3] // 2
        old = winUser.getCursorPos()
        winUser.setCursorPos(x, y)
        winUser.mouse_event(winUser.MOUSEEVENTF_WHEEL, 0, 0, (-120 * notches) & 0xFFFFFFFF, 0)
        actuator.later(150, winUser.setCursorPos, *old)
        state = {"last": before, "left": tries}

        def look():
            now = self._picture()
            if not before or not now:
                then(0)
                return
            state["left"] -= 1
            settled = now == state["last"] and now != before
            if not settled and state["left"] > 0:
                state["last"] = now
                actuator.later(60, look)
                return
            if now == before:
                then(0)      # the end of the list
                return
            shift = screen.scroll_shift(before, now, limit=self.area[3] - 40)
            then(shift if shift is not None else None)

        actuator.later(120, look)

    def _scroll(self, step, cy, tries=4):
        """Up / Down past the visible rows: the list scrolled until the row
        after (before) the one at `cy` is fully shown, then that row focused."""
        if self.busy:
            return
        self.busy = True

        def moved(shift):
            if shift == 0:
                self.busy = False
                return  # the end of the list: nothing happens, as in Windows
            if shift is None:
                # The move could not be measured: the nearest row to where
                # the next one should be is not trusted; start from the edge.
                def edge():
                    self.busy = False
                    self.focus_index(0 if step < 0 else len(self.rows) - 1)
                self.read(edge)
                return
            anchor = cy - shift

            def after():
                self.busy = False
                want = anchor + step * ROW * self.scale
                near = [(abs(r.cy - want), j) for j, r in enumerate(self.rows)]
                if near and min(near)[0] <= ROW * self.scale / 2:
                    self.focus_index(min(near)[1])
                elif tries > 1:
                    self._scroll(step, anchor, tries - 1)

            self.read(after)

        self._wheel(step, moved)

    def home(self, direction, tries=6):
        """Home / End: the list scrolled to its top / bottom, first / last row."""
        if self.busy:
            return
        self.busy = True

        def moved(shift):
            if shift != 0 and tries > 1:
                self.busy = False
                self.home(direction, tries - 1)
                return

            def after():
                self.busy = False
                self.focus_index(0 if direction < 0 else len(self.rows) - 1)
            self.read(after)

        self._wheel(40 * direction, moved)

    def _toggle(self, i, then):
        row = self.rows[i]
        x = self.origin[0] + int(TRIANGLE_X * self.scale)
        if not actuator.click(self.pid, x, row.cy):
            return
        ident = row.ident

        def after():
            j = self.index_of(ident)
            then(j)

        actuator.later(350, self.read, after)

    # -- shortcuts ------------------------------------------------------
    #
    # Measured 2026-10-20: in Melodyne a selected command row records the next
    # key pressed as its shortcut - Escape and Enter included. Clicking the
    # key column selects a row; clicking the search field ends recording. The
    # clear button at the right end of a selected row opens a standard
    # Windows dialog: Cancel / Reset to <set> / Delete.

    KEY_COLUMN_X = 290
    CLEAR_X = 350
    SEARCH = (117, 60)        # centre of the command search field (client)

    def _client_x(self, x):
        return self.origin[0] + int(x * self.scale)

    def park(self):
        """Ends recording: the keyboard goes to the command search field."""
        self.field.form.controller.park(self.field.form)

    def start_capture(self, i):
        import ui
        row = self.rows[i]
        if not actuator.click(self.pid, self._client_x(self.KEY_COLUMN_X), row.cy):
            return
        self.capturing = i
        devlog.trace("recording a shortcut for %s" % row.name)
        ui.message("Press the new shortcut for %s. Escape cancels." % row.name)

    def captured(self):
        """The key went to Melodyne: stop recording and say what it holds now."""
        i = self.capturing
        self.capturing = None
        row = self.rows[i] if i is not None and i < len(self.rows) else None
        if row is None:
            return
        old = row.key
        actuator.later(350, self.park)

        def after():
            j = self.index_of(row.ident)
            if j < 0:
                return
            new = self.rows[j]
            if not new.key_known:
                new.key = ""

            def say():
                import api
                item = self.items[j]
                self.current = new.ident
                api.setFocusObject(item)
                devlog.trace("shortcut %s: %r -> %r" % (new.name, old, new.key))
                eventHandler.queueEvent("valueChange", item)

            if new.key_known:
                say()
            else:
                self._read_key(j, say)

        actuator.later(800, self.read, after)

    def cancel_capture(self):
        i = self.capturing
        self.capturing = None
        self.park()
        if i is not None:
            actuator.later(400, self.focus_index, i)

    def remove(self, i):
        """Delete: Melodyne's own dialog asks whether to reset or delete the shortcut."""
        row = self.rows[i]
        if not actuator.click(self.pid, self._client_x(self.KEY_COLUMN_X), row.cy):
            return
        actuator.later(300, actuator.click, self.pid, self._client_x(self.CLEAR_X), row.cy)
        # The dialog is a standard Windows one: NVDA reads it. When it closes,
        # Preferences gets the focus back and the tree is read again.
        self.needs_park = True

    def _state_changed(self, j):
        """The same row, opened or closed: NVDA says "expanded" / "collapsed",
        as for a Windows tree view, not the whole row again."""
        if j < 0:
            return
        import api
        item = self.items[j]
        self.current = item.row.ident
        api.setFocusObject(item)
        eventHandler.queueEvent("stateChange", item)

    def right(self, i):
        row = self.rows[i]
        if row.level != 1:
            return
        if row.state == "collapsed":
            self._toggle(i, self._state_changed)
        elif i + 1 < len(self.rows) and self.rows[i + 1].level == 2:
            self.focus_index(i + 1)

    def left(self, i):
        row = self.rows[i]
        if row.level == 1 and row.state == "expanded":
            self._toggle(i, self._state_changed)
            return
        if row.level == 2:
            for j in range(i - 1, -1, -1):
                if self.rows[j].level == 1:
                    self.focus_index(j)
                    return
            # The category is above the visible rows: scroll up until it shows.
            self._scroll_to_parent(row.cy, 30)

    def _scroll_to_parent(self, cy, tries):
        if self.busy or tries <= 0:
            return
        self.busy = True

        def moved(shift):
            if not shift:
                self.busy = False
                return
            anchor = cy - shift

            def after():
                self.busy = False
                above = [j for j, r in enumerate(self.rows) if r.level == 1 and r.cy < anchor - ROW * self.scale / 2]
                if above:
                    self.focus_index(above[-1])
                else:
                    self._scroll_to_parent(anchor, tries - 1)

            self.read(after)

        self._wheel(-3, moved)
