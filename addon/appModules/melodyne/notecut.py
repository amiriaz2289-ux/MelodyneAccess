"""Alt+X cuts the chosen note in two, Alt+J joins it to the note right after it.

Melodyne does both with its Note Separation Tool, by mouse only: a double click
inside a note cuts it there, one on the line between two notes joins them, even
of different pitches: Melodyne then finds the whole note's pitch anew, between
the two (C 4 and B flat 3 became B 3, -49 cents), and the note is said as it is
(verified 2026-11-03, by MIDI: only those notes changed, and one Ctrl+Z brought
all back).

So the tool is chosen for a moment, the double click made, the tool chosen
before given back - keys pressed meanwhile wait (`busy`). What came of it is
said by Melodyne's export; anything else than the one cut or join is undone.
"""

import time
from types import SimpleNamespace

import ui

from . import actuator, devlog, navmodel, ocr, screen, winapi

TOOLS = ("Main Tool", "Pitch Tool", "Formant Tool", "Amplitude Tool", "Time Tool", "Note Separation Tool")
CUTTER = "Note Separation Tool"
MARGIN = 8         # px from a note's ends and other lines: a double click nearer one joins, not cuts
BUSY_LIMIT = 12.0  # seconds a cut or join may keep other keys waiting


class NoteCut:
    _busy_at = 0.0     # since when the view or the tool is being changed for it: keys wait
    _key_waits = False # a key is waiting for Alt to be let go
    unchecked = False  # a cut or join not checked by an export yet
    _back = None       # (tool, its place, all places): the tool to give back
    _op = None         # the cut or join being done
    _reading_at = 0.0  # when a key began waiting for the notes to be read

    def __init__(self, nav):
        self.nav = nav
        self.main = nav.main

    @property
    def busy(self):
        # (By the clock: a click Melodyne refuses never says it is over, and
        # keys must not wait for ever.)
        return time.time() - self._busy_at < BUSY_LIMIT

    @busy.setter
    def busy(self, on):
        self._busy_at = time.time() if on else 0.0

    # -- the keys -----------------------------------------------------------

    def key(self, hwnd, join):
        """Alt+X (join False), Alt+J (join True): done once Alt is let go - a
        double click with it down is not the tool's. Pressed again with Alt
        still down: once. (The note would be cut where the first cut has just
        made a line - a double click there joins.)"""
        if self._key_waits:
            return
        self._key_waits = True
        self._when_let_go(hwnd, join)

    def _when_let_go(self, hwnd, join):
        if any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10)):
            actuator.later(25, self._when_let_go, hwnd, join)
            return
        if self.nav.choosing():
            actuator.later(30, self._when_let_go, hwnd, join)      # (its note first)
            return
        self._key_waits = False
        if winapi.foreground() != hwnd:
            return
        if self.nav.occupied() or self.unchecked or time.time() - self._reading_at < 15:
            # Pressed again before the last one is known: the list still has
            # the note whole, and the double click for its middle would land
            # on the line just made - and join it again. (Pressed twice while
            # the notes were read, both started at once, each clicking its
            # tool: Melodyne's tool menu stayed open, 2026-11-03.)
            ui.message("still reading the notes" if time.time() - self._reading_at < 15
                       else "wait, the last one is not finished")
            return
        note = self._chosen()
        if note is None:
            return
        sync = self.nav.sync
        if sync.stale or self.nav._time_unchecked:
            # Edits not read yet: the list's places would be off.
            ui.message("reading the notes first")
            self._reading_at = time.time()
            tries = [2]

            def read(song):
                if song is None and tries[0] > 0 and not sync.finding():
                    # Stopped by a key (this key pressed again, say): read
                    # again once the keys rest. ("the notes could not be read"
                    # twice for Alt+X pressed while they were, 2026-11-16.)
                    tries[0] -= 1
                    self._reading_at = time.time()
                    sync.check_now(read)
                    return
                self._reading_at = 0.0
                if song is None:
                    ui.message("the notes could not be read")
                elif winapi.foreground() == hwnd:
                    self._start(hwnd, join)

            sync.check_now(read)
            return
        self._start(hwnd, join)

    def _chosen(self):
        nav = self.nav
        if not nav.notes():
            ui.message("notes not synced, press Alt+M")
            return None
        if self.main.playing:
            ui.message("stop playback first")
            return None
        chosen = nav.selection.chosen
        if len(chosen) != 1 or nav._extra:
            ui.message("select one note first")
            return None
        return chosen[0]

    def _start(self, hwnd, join):
        note = self._chosen()
        if note is None:
            return
        nav = self.nav
        nav._paged = None
        following = None
        if join:
            following = self._following(note)
            if following is None:
                ui.message("%s has no note right after it to join" % nav._name(note, cents=False))
                return
            silence = self._silence(note, following)
            if silence > self.JOIN_GAP:
                # (Melodyne joins notes that meet: with 138 ms between them it
                # pulled the next note's start back instead, 2026-11-08.)
                ui.message("%s not joined: %d ms of silence before %s" % (
                    nav._name(note, cents=False), int(round(silence * 1000)), nav._name(following, cents=False)))
                return
        # From here on no other key clicks: the view is being turned for it.
        self.busy = True
        free = lambda: setattr(self, "busy", False)
        if join:
            self._place(hwnd, following.start, note, lambda *p: self._join_at(hwnd, note, following, *p), failed=free)
        else:
            self._place(hwnd, note.start, note, lambda *p: self._cut_at(hwnd, note, *p), failed=free)

    JOIN_GAP = 0.05     # seconds of silence between two notes that Alt+J still joins
    NEXT_GAP = 0.6      # ... up to which the next note is named when it is not joined

    def _silence(self, note, following):
        song = self.nav._song
        if song is None:
            return 0.0
        return max(0.0, song.seconds(following.start) - song.seconds(note.end))

    def _following(self, note):
        """The note starting where this one ends, or soon after it (up to
        NEXT_GAP); of several starting first, the nearest in pitch. Melodyne's
        double click on the next note's start joins the two across a short gap
        (32 and 45 ms measured; Alt+J had said "no note right after it"), not a
        longer one (138 ms: the next note's start was pulled back instead) -
        JOIN_GAP, 2026-11-08."""
        song = self.nav._song
        end = song.seconds(note.end) if song is not None else None
        near = []
        for n in self.nav._all:
            if n is note or n.start < note.end - 3:
                continue
            if abs(n.start - note.end) <= 3 or (end is not None and song.seconds(n.start) - end <= self.NEXT_GAP):
                near.append(n)
        if not near:
            return None
        first = min(n.start for n in near)
        return min((n for n in near if n.start == first), key=lambda n: abs(n.key - note.key))

    # -- where on the screen ------------------------------------------------

    def _place(self, hwnd, tick, note, then, tries=0, failed=None):
        """then(layout, bar, axis, y, height) with `tick` in view and the
        note's row: paged and scrolled to as the arrows do; failed() when it
        cannot be, said."""
        from .mainwin import Layout
        nav, main = self.nav, self.main

        def fail(words):
            ui.message(words)
            if failed:
                failed()

        layout = Layout(hwnd)
        bar = nav._editor_bar(layout)
        if bar is None:
            fail("the note editor was not found")
            return
        marks = []
        main.with_ruler(layout, bar, marks.extend)
        inner = marks[1:-1] if len(marks) >= 4 else marks
        axis = navmodel.time_axis(inner, nav._song, nav.sync.offset)
        if axis is None:
            if tries < 2:
                main._ruler = (None, [])
                actuator.later(150, self._place, hwnd, tick, note, then, tries + 1, failed)
                return
            fail("zoomed in too far, Alt+Shift+Z zooms out" if len(marks) == 1 else main._unread("the ruler was not read"))
            return
        view = nav._view(layout, bar)
        nav._learn_drag(axis, view)
        s = layout.scale
        x = navmodel.x_of(tick, nav._song, axis)
        if not view[0] + 6 * s <= x <= view[1] - 24 * s:
            if tries >= 4 or not nav._page_to(layout, bar, axis, view, SimpleNamespace(start=tick)):
                fail("the note could not be brought into view")
                return
            main._when_still(layout, bar, lambda: self._place(hwnd, tick, note, then, tries + 1, failed))
            return
        rows = main.pitch_rows(layout, bar)
        if rows is None:
            if tries >= 4 or not nav._wheel_for_names(layout, bar, tries):
                fail("no pitch names in view")
                return
            actuator.later(nav._after_wheel(), self._place, hwnd, tick, note, then, tries + 1, failed)
            return
        height = rows[2]
        y = screen.row_of(note.key, rows)
        if tries < 4 and main._scroll_to_row(layout, bar, y, height, note.key):
            actuator.later(nav._after_wheel(), self._place, hwnd, tick, note, then, tries + 1, failed)
            return
        first, last = main._visible
        if not first <= y <= last:
            fail("the note's row is out of view")
            return
        then(layout, bar, axis, y, height)

    def _too_narrow(self, note, what):
        self.busy = False
        self.nav._short = note
        ui.message("%s is too short to %s at this zoom, Alt+Z zooms in" % (self.nav._name(note, cents=False), what))

    # -- cutting ------------------------------------------------------------

    def _cut_at(self, hwnd, note, layout, bar, axis, y, height):
        """At the playhead if it stands inside the note, else in its middle."""
        nav, main = self.nav, self.main
        song = nav._song
        xs = navmodel.x_of(note.start, song, axis)
        xe = navmodel.x_of(note.end, song, axis)
        margin = MARGIN * layout.scale
        if xe - xs < 2 * margin:
            self._too_narrow(note, "cut")
            return
        tick = None
        where = "in the middle"
        position = main.read_position(layout)
        if position is not None and nav.sync.offset is not None:
            at = song.tick_at(position[0] - nav.sync.offset, position[1], (position[2] - 1) / 4.0)
            if at is not None and xs + margin <= navmodel.x_of(at, song, axis) <= xe - margin:
                tick = at
                where = "at the playhead"
        if tick is None:
            tick = (note.start + note.end) // 2
        x = navmodel.x_of(tick, song, axis)
        y = self._on_note(x, xs, xe, y, height)
        # A px is this many ticks: how near the cut must come to where it was asked.
        ticks_per_px = (note.end - note.start) / float(max(1, xe - xs))
        reach = int(4 * ticks_per_px) + 8
        name = nav._name(note, cents=False)
        before = self._print_of(nav.sync.song.notes)
        devlog.trace("cut: %s at tick %d, x %.1f y %d" % (nav._describe(note), tick, x, y))
        nav._gen += 1
        gen = nav._gen

        def check(song_now):
            outcome = navmodel.cut_outcome(note, tick, before, song_now.notes, reach)
            if outcome is None:
                self._wrong(song_now, before, "cut", name)
                return
            first, second, cut = outcome
            ends = (song_now.seconds(note.start), song_now.seconds(cut), song_now.seconds(note.end))
            ms = [int(round((ends[i + 1] - ends[i]) * 1000)) for i in (0, 1)]
            # Where and how, then how long each part is: what to cut next by.
            at_bar, beat, _f = song_now.bar_beat(cut)
            words = "%s cut %s, bar %d beat %d, %d ms and %d ms" % (
                name, where, at_bar + (nav.sync.offset or 0), beat, ms[0], ms[1])
            if second is None:
                # (Only a sibilant: no note in the export, so none in the list.)
                words += ", one part is a sibilant, the arrows skip it"
            ui.message(words)
            self._choose(hwnd, first, gen)

        self._do(hwnd, layout, bar, x, y, "cut", "%s cut in two" % name, "cutting %s" % name, check)

    def _on_note(self, x, xs, xe, y, height):
        """The line through the note as it is drawn at x, or the row's middle."""
        left = int(xs) - 14
        width = max(8, int(xe) - left + 15)
        top = y - height
        raw = ocr.raw_capture(left, top, width, 2 * height + 1)
        if not raw:
            return y
        centre = navmodel.note_centre_at(raw, left, top, width, 2 * height + 1, int(round(x)), y, height)
        return y if centre is None else centre

    # -- joining ------------------------------------------------------------

    def _join_at(self, hwnd, note, following, layout, bar, axis, y, height):
        nav = self.nav
        song = nav._song
        xs = navmodel.x_of(note.start, song, axis)
        xe = navmodel.x_of(note.end, song, axis)
        xn = navmodel.x_of(following.end, song, axis)
        margin = MARGIN * layout.scale
        if xe - xs < margin or xn - xe < margin:
            self._too_narrow(note, "join")
            return
        x = navmodel.x_of(following.start, song, axis)
        name, other = nav._name(note, cents=False), nav._name(following, cents=False)
        count = len(nav.sync.song.notes)
        before = self._print_of(nav.sync.song.notes)
        devlog.trace("join: %s to %s, x %.1f y %d" % (nav._describe(note), nav._describe(following), x, y))
        nav._gen += 1
        gen = nav._gen

        def check(song_now):
            whole = navmodel.joined_note(note.start, note.end, song_now.notes)
            if whole is None or len(song_now.notes) != count - 1:
                self._wrong(song_now, before, "join", name)
                return
            ms = int(round((song_now.seconds(whole.end) - song_now.seconds(whole.start)) * 1000))
            ui.message("%s joined with %s, %d ms" % (name, other, ms))
            self._choose(hwnd, whole, gen)

        self._do(hwnd, layout, bar, x, y, "join", "%s joined with %s" % (name, other), "joining %s" % name, check)

    # -- the tool, the double click, the check -------------------------------

    def _tool_places(self, layout, bar):
        """{tool: (x, y)} on the Note Editor's tool bar."""
        from .mainwin import EDITOR
        left, cy = bar
        s = layout.scale
        return {label: (left + int(x * s) + int(w * s) // 2, cy) for _k, label, x, w, _p, _g in EDITOR if label in TOOLS}

    @staticmethod
    def _lit(place):
        x, y = place
        return screen.is_lit(ocr.luminance(x - 6, y - 6, 13, 13))

    def _tool_now(self, places):
        lit = [t for t, place in places.items() if self._lit(place)]
        return lit[0] if len(lit) == 1 else None

    def _do(self, hwnd, layout, bar, x, y, kind, label, saying, check):
        main, nav = self.main, self.nav
        places = self._tool_places(layout, bar)
        before = self._tool_now(places)
        if before is None:
            self.busy = False
            ui.message("Melodyne's tool could not be read")
            return
        self.busy = True
        self._serial += 1
        serial = self._serial
        state = {"back": False}
        op = self._op = object()

        def give_back():
            if state["back"]:
                return
            state["back"] = True
            if before == CUTTER:
                self.busy = False
                return
            self._back = (before, places[before], places)
            self.give_tool_back(then=lambda: setattr(self, "busy", False))

        def watchdog():
            # Melodyne left the front mid-way (a click refused has no
            # on_done): keys must not wait for ever; the tool at the next key.
            if self._op is not op or not self.busy:
                return
            devlog.trace("cut: not finished in time")
            give_back()
            actuator.later(2000, setattr, self, "busy", False)

        actuator.later(5000, watchdog)

        def clicked():
            main.editor_focused = True
            nav.step_edit_once(kind, label)
            self.unchecked = True
            nav.sync.edited()
            # (Melodyne lost a click 100 to 200 ms after the one before.)
            actuator.later(400, give_back)
            self._check(serial, check)

        def press():
            if self._tool_now(places) != CUTTER or winapi.foreground() != hwnd:
                devlog.trace("cut: the tool was not chosen")
                give_back()
                ui.message("not done: Melodyne's tool could not be chosen")
                return
            if not actuator.double_click(main.pid, x, y, on_done=clicked):
                give_back()
                ui.message("not done: Melodyne is not in front")

        ui.message(saying)
        if before == CUTTER:
            press()
        elif not actuator.click(main.pid, *places[CUTTER], on_done=lambda: actuator.later(350, press)):
            self.busy = False
            state["back"] = True
            ui.message("not done: Melodyne is not in front")

    def give_tool_back(self, then=None, tries=5):
        """The tool chosen before is chosen again, and seen to be: a click 200
        ms after the double click was lost, and the Note Separation Tool stayed
        (2026-11-03) - a note clicked with it next could be anything. If
        Melodyne is not in front now, at the next key (mainwin.note_key)."""
        back = self._back
        if back is None:
            if then:
                then()
            return
        tool, place, places = back

        def look():
            if self._tool_now(places) == tool:
                self._back = None
                devlog.trace("cut: back to the %s" % tool)
                if then:
                    then()
            elif tries > 1:
                self.give_tool_back(then, tries - 1)
            else:
                devlog.trace("cut: the %s could not be chosen again" % tool)
                ui.message("Melodyne's tool is still the Note Separation Tool")
                self._back = None
                if then:
                    then()

        if not actuator.click(self.main.pid, *place, on_done=lambda: actuator.later(200, look)):
            if then:
                then()                 # (kept in _back: tried at the next key)

    _serial = 0        # the cut or join under way

    def cancel_check(self):
        """Ctrl+Z / Ctrl+Shift+Z before its check: the export then shows the
        notes as they were, and that is no "not cut"."""
        self._serial += 1
        self.unchecked = False

    def _check(self, serial, check, tries=12):
        """check(song) by an export once the keys rest - also after arrows
        pressed meanwhile (the list must learn the new notes). Not while the
        tool is being given back: the export's window would take its click."""
        sync = self.nav.sync
        if self.busy:
            actuator.later(100, self._check, serial, check, tries)
            return

        def got(song):
            if self._serial != serial:
                return
            if song is None:
                if tries > 1:
                    actuator.later(300, self._check, serial, check, tries - 1)
                    return
                self.unchecked = False
                ui.message("not checked")
                return
            self.unchecked = False
            check(song)

        sync.check_now(got)

    @staticmethod
    def _print_of(notes):
        return set((n.start, n.end, n.key, n.velocity) for n in notes)

    def _algorithm(self):
        """The algorithm ticked in Melodyne's Algorithm menu ("Melodic"), or None.
        (The default one is listed with " (Standard)" after its name.)"""
        try:
            name = winapi.checked_item(winapi.root(winapi.foreground()), ("Algorithm",))
        except Exception:
            name = None
        return name.split(" (")[0] if name else None

    def _wrong(self, song, before, kind, name):
        """Not the one cut or join: back with one Ctrl+Z if the notes changed,
        said either way. By all they are, not their number: a double click on
        a note's first sounds left 997 notes for 997, one of them changed - "not
        cut", the note stayed changed and its undo step uncounted (2026-11-03)."""
        done = {"cut": "cut", "join": "joined"}[kind]
        if self._print_of(song.notes) == before:
            self.nav.step_taken_back()
            algorithm = self._algorithm() if kind == "join" else None
            devlog.trace("%s: nothing changed in the export (algorithm %s)" % (kind, algorithm))
            if algorithm and algorithm != "Melodic":
                # (With Polyphonic Sustain the double click joined nothing, twice;
                # with Melodic it joined every time, 2026-11-08.)
                ui.message("%s not joined: the algorithm is %s, notes are joined with Melodic, in the Algorithm menu"
                           % (name, algorithm))
                return
            ui.message("%s not %s" % (name, done))
            return
        self.nav.step_taken_back()
        now = self._print_of(song.notes)
        # (What changed, for the log: a cut of a joined note was undone this way
        # and the log could not tell why, 2026-11-06.)
        devlog.trace("%s: %d notes, others changed: undone; gone %s, new %s" % (
            kind, len(song.notes), sorted(before - now)[:6], sorted(now - before)[:6]))
        if actuator.melodyne_in_front(self.main.pid):
            winapi.post_fresh_command(winapi.root(winapi.foreground()), ("Edit", "Undo"))
            self.nav.sync.edited()
            ui.message("%s not %s here, Melodyne changed it otherwise: undone" % (name, done))
            # The list must not stay with the notes as they were for a moment.
            actuator.later(400, self.nav.sync.check_now, lambda song: None)
        else:
            ui.message("%s not %s, other notes changed: press Ctrl+Z" % (name, done))

    def _choose(self, hwnd, note, gen):
        """The note (a part, or the whole) chosen: the list and Melodyne agree
        again, and the next keys go on from it - unless a key came since (the
        list is fresh by now anyway, and the user has moved on)."""
        nav = self.nav
        notes = nav.notes() or []
        if nav._gen != gen:
            return
        found = next((n for n in notes if n.start == note.start and n.key == note.key), None)
        if found is None:
            nav.forget()
            return
        nav.selection.clear()
        # The note said last was this very note, under another name in the
        # list: its name and cents again are no sign of a hidden note ("D 4 is
        # hidden under another note: left out", and F 4 chosen, 2026-11-03).
        nav._last_said = None
        nav._hidden.discard((found.start, found.key))
        nav._queue(hwnd, ("select", found), time.time())
