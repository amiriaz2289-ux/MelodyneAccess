"""Smart selection: Melodyne's Select Special commands by keys, and notes chosen
one by one that do not lie next to each other.

Alt+N the same note, Alt+Shift+N in all octaves, Alt+Shift+F with its fifths,
Shift+P the same beat in all bars, Shift+F this note and all after it, I the
others, Alt+L the last selection (the last four are Melodyne's own keys).
Alt+Shift+Left / Right walk the notes without choosing, Alt+Shift+Enter adds the
note walked to, or takes it off.

What each command chooses was measured on a song of 997 notes, by deleting what
it chose and comparing Melodyne's MIDI exports (2026-11-03): the same MIDI note
number; every octave of it; it and the notes a fifth above and below, in every
octave; all notes from it on; the rest. With several notes chosen, what each one
would choose together. The same beat could not be worked out from the export (a
band about a tenth of a beat wide took 18 notes of 32), so no number is said for
it; nor for a selection the list does not know. None of them is an undo step.
"""

import time

import ui

from . import actuator, devlog, navmodel, ocr, screen, winapi

SPECIAL = ("Edit", "Select Special")
COMMANDS = {
    "same": "Select Same Note",
    "octaves": "Select Same Note in All Octaves",
    "fifths": "Select Fifth in All Octaves",
    "beat": "Select Same Beat in All Bars",
    "following": "Select Following Notes",
    "invert": "Invert Note Selection",
    "restore": "Restore Last Selection",
    "locators": "Select Notes Between Locators",
    "hidden": "Rotate and Select Hidden Notes",
}
NEED_NOTE = ("same", "octaves", "fifths", "beat", "following")
ITEM_LIMIT = 25.0     # seconds one note's turn may take (an export first, the view paged)


def picked_notes(what, notes, chosen):
    """The notes a command chooses (`notes`: the whole export), or None if that
    cannot be known."""
    if what in NEED_NOTE and not chosen:
        return None      # (from the menu, with a note the list does not know of)
    if what == "same":
        return navmodel.same_pitch(notes, chosen)
    if what == "octaves":
        return navmodel.same_pitch_class(notes, chosen)
    if what == "fifths":
        return navmodel.with_fifths(notes, chosen)
    if what == "following" and len(chosen) == 1:
        return navmodel.from_note_on(notes, chosen[0])
    if what == "invert":
        return navmodel.all_but(notes, chosen)
    return None


class NotePick:
    _cursor = None        # the note walked to
    _cursor_gen = None    # ... good while no other key has moved the choice
    _reading_at = 0.0     # when a key began waiting for the notes to be read
    _clicking_at = 0.0    # when the note under way began: other keys wait for it
    _hinted = False       # "done when you let go of Alt" said once
    _walks = 0            # Alt+Shift+Left / Right pressed so far
    _again = None         # {"want", "got", "short", "active"}: the notes chosen again after a zoom

    def __init__(self, nav):
        self.nav = nav
        self.main = nav.main
        self._marks = []  # notes Alt+Shift+Enter was pressed on, in their turn: (start, key)

    @property
    def busy(self):
        # (Its own Ctrl is down a moment after the click: an arrow then would
        # be a move in time. By the clock: a refused click has no on_done.)
        return bool(self._marks) or self._under_way()

    def _under_way(self):
        return time.time() - self._clicking_at < ITEM_LIMIT

    # -- common -------------------------------------------------------------

    def _unready(self):
        """Why no key can act now (and it was said), or False."""
        nav = self.nav
        cutter = nav.cutter
        if nav.occupied() or cutter.unchecked or time.time() - self._reading_at < 15:
            ui.message("still reading the notes" if time.time() - self._reading_at < 15
                       else "wait, the last one is not finished")
            return True
        if not nav.notes():
            ui.message("notes not synced, press Alt+M")
            return True
        return False

    def _fresh(self, hwnd, then, failed=None):
        """then() with the list as Melodyne's notes are now."""
        nav = self.nav
        if not (nav.sync.stale or nav._time_unchecked):
            then()
            return
        ui.message("reading the notes first")
        self._reading_at = time.time()
        tries = [2]

        def read(song):
            if song is None and tries[0] > 0 and not nav.sync.finding():
                # Stopped by a key: read again once the keys rest.
                tries[0] -= 1
                self._reading_at = time.time()
                nav.sync.check_now(read)
                return
            self._reading_at = 0.0
            if song is not None and winapi.foreground() == hwnd:
                then()
                return
            if song is None:
                ui.message("the notes could not be read")
            if failed:
                failed()

        nav.sync.check_now(read)

    def _known(self):
        """What is chosen, as far as the list knows: a list, or None."""
        nav = self.nav
        sel = nav.selection
        if nav._extra or (not sel.chosen and sel.active is None):
            return None
        return list(sel.chosen)

    # -- Select Special -----------------------------------------------------

    def command(self, hwnd, what, waited=0):
        """A key for one of the commands."""
        nav = self.nav
        if nav._working and waited < 40:
            actuator.later(60, self.command, hwnd, what, waited + 1)   # (the click of a key before)
            return
        if self._unready():
            return
        self._fresh(hwnd, lambda: self._post(hwnd, what))

    def _post(self, hwnd, what):
        nav = self.nav
        if what in NEED_NOTE and not nav.selection.chosen and not nav._extra:
            ui.message("select a note first")
            return
        posted = winapi.post_fresh_command(hwnd, SPECIAL + (COMMANDS[what],))
        if not posted:
            devlog.trace("pick: %s: %s" % (what, "greyed" if posted is False else "not found"))
            # (Select Fifth stays grey with two different notes chosen.)
            ui.message("Melodyne does not offer this for these notes" if nav.selection.chosen or nav._extra
                       else "select a note first" if what in NEED_NOTE else "not available now")
            return
        self._follow(hwnd, what)

    def from_menu(self, hwnd, title):
        """The command was chosen in Melodyne's menu: the list follows too."""
        for what, name in COMMANDS.items():
            if name == title:
                self._follow(hwnd, what)
                return True
        return False

    def _follow(self, hwnd, what):
        nav = self.nav
        nav._gen += 1
        nav._pending = None
        known = self._known()
        picked = None
        if known is not None and nav._song is not None:
            picked = picked_notes(what, nav._all, known)
        devlog.trace("pick: %s: %s by the list" % (what, "?" if picked is None else len(picked)))
        self._pick_gen = nav._gen
        actuator.later(120, self._settled, hwnd, what, known, picked, 30)

    _pick_gen = None

    def _settled(self, hwnd, what, known, picked, tries):
        """Once Melodyne shows it: seen, then taken as chosen and said."""
        from .mainwin import Layout
        nav, main = self.nav, self.main
        if nav._gen != self._pick_gen or winapi.foreground() != hwnd:
            return              # (a key since: its choice is the one that counts)
        layout = Layout(hwnd)
        bar = nav._editor_bar(layout)
        if bar is None:
            ui.message("the note editor was not found")
            return
        text, cents = main.selected_note(layout, bar)
        devlog.trace("pick: %s: the tool bar shows %r %r" % (what, text, cents))
        if picked and not nav.params.mode and not (text or "").strip() and not (cents or "").strip():
            # Nothing at all in the tool bar: nothing chosen ("-" is several).
            # Said chosen all the same, Ctrl+Up then moved none of 105 notes,
            # "nothing moved" (a friend's PC, 2026-11-06).
            if tries > 0:
                actuator.later(60, self._settled, hwnd, what, known, picked, tries - 1)
                return
            ui.message("not done: Melodyne did not choose them")
            return
        # One note chosen, and several after it: the tool bar's cents give way
        # to "-", and its name too unless all have the same one (Select Same
        # Note: "C 4", "-"). From several to several it shows no change.
        one = screen.note_number(text) is not None and (cents or "").strip() != "-"
        if picked is not None and len(picked) > 1 and one:
            if tries > 0:
                actuator.later(60, self._settled, hwnd, what, known, picked, tries - 1)
                return
            # (All with the very same cents would look like this too.)
            others = [n for n in picked if not any(n is k for k in known or [])]
            seen, looked = nav._seen_chosen(layout, bar, others)
            if looked and not seen:
                devlog.trace("pick: %s: the tool bar still shows %s" % (what, text))
                ui.message("not done: Melodyne did not choose them")
                return
        sel = nav.selection
        first = known[0] if known else sel.active
        nav._all_chosen = False
        sel.kept = []
        if picked is None:
            nav._extra = True
            sel.chosen = [] if what in ("restore", "hidden", "locators") else list(known or [])
            if what in ("restore", "hidden") and one:
                nav._extra = False
        else:
            nav._extra = False
            sel.chosen = picked
            sel.kept = list(picked)     # (Melodyne's Shift+click adds to them too)
            if sel.active is None and picked:
                sel.active = picked[0]
        sel.anchor = sel.active
        nav._confirm()
        self._cursor = None
        words = self._words(what, known, picked, first, text, cents, one)
        devlog.trace("pick: %s" % words)
        ui.message(words)

    def _named(self, key):
        return screen.spoken_note(navmodel.key_name(key, self.nav.flats), "")

    def _pitches(self, known):
        """"C 4", "C 4 and A 3", "3 pitches" of the notes the command began from."""
        keys = sorted(set(n.key for n in known), reverse=True)
        if len(keys) > 2:
            return "%d pitches" % len(keys)
        return " and ".join(self._named(k) for k in keys)

    def _classes(self, known):
        """The same without their octaves: "C", "B flat"."""
        keys = sorted(set(n.key % 12 for n in known))
        if len(keys) > 2:
            return "%d pitches" % len(keys)
        return " and ".join(self._named(k + 60).rsplit(" ", 1)[0] for k in keys)

    def _words(self, what, known, picked, first, text, cents, one):
        count = "several notes selected" if picked is None else (
            "no notes selected" if not picked else
            "1 note selected" if len(picked) == 1 else "%d notes selected" % len(picked))
        if what in ("same", "octaves", "fifths") and not known:
            # (From a choice the list does not know, as after Shift+P.)
            return "%s, %s" % ({"same": "the same notes", "octaves": "the same notes in every octave",
                                "fifths": "the same notes and their fifths in every octave"}[what], count)
        if what == "same":
            return "all %s, %s" % (self._pitches(known), count)
        if what == "octaves":
            return "all %s in every octave, %s" % (self._classes(known), count)
        if what == "fifths":
            if len(set(n.key % 12 for n in known)) == 1:
                k = known[0].key
                return "%s and its fifths %s and %s in every octave, %s" % (
                    self._classes(known), self._classes_of(k + 7), self._classes_of(k + 5), count)
            return "%s and their fifths in every octave, %s" % (self._classes(known), count)
        if what == "following":
            if len(known or []) == 1:
                return "%s and all notes after it, %s" % (self._named(known[0].key), count)
            return "the notes after these, %s" % count
        if what == "beat":
            bar, beat, _f = self.nav._song.bar_beat(first.start) if first is not None and self.nav._song else (0, 0, 0)
            return "notes near beat %d in all bars selected" % beat if beat else "same beat in all bars selected"
        if what == "invert":
            return "selection inverted, %s" % count
        said = screen.spoken_note(text, cents) if one else "several notes selected, or none"
        return "%s, %s" % ({"restore": "last selection restored", "hidden": "hidden notes",
                            "locators": "notes between the locators"}[what], said)

    def _classes_of(self, key):
        return self._named(key % 12 + 60).rsplit(" ", 1)[0]

    # -- choosing one by one ------------------------------------------------

    def _at(self):
        """The note walked to, or the choice's active end."""
        nav = self.nav
        if self._cursor is not None and self._cursor_gen == nav._gen:
            return self._cursor
        return nav.selection.active

    def _bars_known(self, hwnd):
        """The song's bars matched to the ruler (only an arrow did it, and the
        first key after NVDA started could be this one)."""
        from .mainwin import Layout
        nav = self.nav
        if nav.sync.offset is not None:
            return True
        layout = Layout(hwnd)
        bar = nav._editor_bar(layout)
        marks = []
        if bar is not None:
            self.main.with_ruler(layout, bar, marks.extend)
        if bar is None or not nav._know_bars(marks, layout, bar):
            ui.message(self.main._unread("the ruler was not read"))
            return False
        return True

    def walk(self, hwnd, direction):
        """Alt+Shift+Left / Right: the note before or after, said; Melodyne's
        choice stays as it is."""
        nav = self.nav
        notes = nav.notes()
        if not notes:
            ui.message("notes not synced, press Alt+M")
            return
        if not self._bars_known(hwnd):
            return
        at = self._at()
        note = navmodel.step_from(notes, at, direction)
        if note is None:
            ui.message("last note" if direction > 0 else "first note")
            return
        self._cursor, self._cursor_gen = note, nav._gen
        self._walks += 1
        words = "%s, %s" % (nav._name(note), nav._place(note))
        if any(n is note for n in nav.selection.chosen):
            words += ", selected"
        ui.message(words)

    def toggle(self, hwnd):
        """Alt+Shift+Enter: the note's turn for a Ctrl+click. Alt on a note's
        click is no longer Melodyne's Ctrl+click, so it waits until Alt and
        Shift are let go; notes walked to and pressed on meanwhile take their
        turns one by one. (All at once, each turned the view for its note and
        clicked where its note had been: "Unhandled exception" in Melodyne,
        and it crashed, 2026-11-03.)"""
        if winapi.foreground() != hwnd or not self._bars_known(hwnd):
            return
        note = self._at()
        if note is None:
            ui.message("go to a note first: Alt+Shift+Right")
            return
        if self.main.playing:
            ui.message("stop playback first")
            return
        mark = (note.start, note.key)
        if mark in self._marks:
            self._marks.remove(mark)
            ui.message("%s no longer marked" % self.nav._name(note, cents=False))
            return
        self._marks.append(mark)
        # Said only if the keys stay down: else its result comes at once.
        actuator.later(300, self._say_marked, mark, self.nav._name(note, cents=False))
        self._drain(hwnd)

    def _say_marked(self, mark, name):
        if mark not in self._marks:
            return
        if self._hinted:
            ui.message("%s marked" % name)
        else:
            self._hinted = True
            ui.message("%s marked, done when you let go of Alt" % name)

    def _drain(self, hwnd):
        """The next note's turn, when nothing else is under way."""
        if not self._marks or self._under_way():
            if not self._marks and not self._under_way():
                self._finish_again()
            return
        if self._draining:
            return
        if any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10)) or self.nav.occupied(but=self):
            self._draining = True
            actuator.later(25, self._drain_on, hwnd)
            return
        if winapi.foreground() != hwnd or not self.nav.notes():
            devlog.trace("pick: %d marked notes dropped" % len(self._marks))
            self._marks = []
            return
        start, key = self._marks.pop(0)
        began = self._clicking_at = time.time()
        done = lambda: self._turn_over(hwnd)
        self._fresh(hwnd, lambda: self._toggle(hwnd, start, key, done), done)
        # (A click refused half way never comes back: the rest must not wait on
        # it, nor every other key on them.)
        actuator.later(int(ITEM_LIMIT * 1000) + 200, self._turn_lost, hwnd, began)

    def _turn_lost(self, hwnd, began):
        if self._clicking_at == began:
            devlog.trace("pick: a note's turn did not end: %d more marked dropped" % len(self._marks))
            self._marks = []
            self._turn_over(hwnd)

    _draining = False

    def _drain_on(self, hwnd):
        self._draining = False
        self._drain(hwnd)

    def _turn_over(self, hwnd):
        self._clicking_at = 0.0
        actuator.later(60, self._drain, hwnd)

    # -- the notes chosen again after a zoom ---------------------------------

    def choose_again(self, hwnd, notes, active, said=None):
        """A zoom had to let go of `notes` (nav.zoom): they are chosen again, the
        one the keys were at last, so the view ends there."""
        self._again = {"want": len(notes), "got": 0, "short": 0, "active": active, "said": said}
        at = active.start if active is not None else 0
        ordered = sorted(notes, key=lambda n: -abs(n.start - at))
        self._marks.extend((n.start, n.key) for n in ordered)
        self._drain(hwnd)

    def choose_only(self, hwnd, notes, active, said, failed=None):
        """Only `notes` chosen: what a click cannot take off (a note too narrow
        to be clicked: an edit) is let go of with all the rest, and the rest
        chosen again. False if they are too many to be quick with, or not known.
        `said`: the words, then how many are selected. failed(): not let go of."""
        nav = self.nav
        if nav._extra or len(notes) > nav.ZOOM_CHOOSE_AGAIN:
            return False
        self._clicking_at = time.time()
        devlog.trace("pick: only %d notes: let go of all, chosen again" % len(notes))

        def chosen_again():
            self._clicking_at = 0.0
            self.choose_again(hwnd, notes, active, said)

        def refused(_words):
            self._clicking_at = 0.0
            ui.message("not done: the selected notes could not be let go of")
            if failed:
                failed()

        nav.let_go_quietly(hwnd, chosen_again, refused)
        return True

    def stop_again(self):
        """Another key came: what was chosen by now stays, and it is said."""
        if self._again is not None and self._marks:
            self._marks = []
            self._finish_again()

    def _finish_again(self):
        again, self._again = self._again, None
        if again is None:
            return
        sel = self.nav.selection
        if again["active"] is not None and any(n is again["active"] for n in sel.chosen):
            sel.active = sel.anchor = again["active"]
            self.nav._confirm()
        words = "%d of %d notes selected again" % (again["got"], again["want"])
        if again["got"] == again["want"]:
            words = "%d notes selected again" % again["got"]
        if again["said"]:
            # (Something was taken off: said as any other taking off.)
            count = len(sel.chosen)
            words = "%s, %s" % (again["said"], "no notes selected" if not count else
                                "1 note selected" if count == 1 else "%d notes selected" % count)
            if again["active"] is not None:
                sel.active = sel.anchor = again["active"]
                sel.kept = [n for n in sel.chosen if n is not sel.active]
                self.nav._confirm()
        if again["short"]:
            words += ", %d too short at this zoom" % again["short"]
        devlog.trace("pick: %s" % words)
        ui.message(words)

    def _toggle(self, hwnd, start, key, done):
        from .mainwin import Layout
        nav = self.nav
        note = navmodel.nearest(nav._all, start, key)
        if note is None or abs(note.start - start) > 120:
            # (Gone since it was pressed on. No other of its pitch elsewhere.)
            ui.message("the note was not found")
            done()
            return
        layout = Layout(hwnd)
        bar = nav._editor_bar(layout)
        if bar is None:
            ui.message("the note editor was not found")
            done()
            return
        cutter = nav.cutter
        if cutter._tool_now(cutter._tool_places(layout, bar)) != "Main Tool":
            # (Melodyne's other tools do other things with a note clicked.)
            ui.message("choosing notes needs the Main Tool: Alt+1")
            self._marks = []
            done()
            return
        nav._paged = None
        cutter._place(hwnd, note.start, note, lambda *p: self._click(hwnd, note, done, *p), failed=done)

    def _click(self, hwnd, note, done, layout, bar, axis, y, height):
        nav, main = self.nav, self.main
        if any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10)):
            # (Alt pressed again meanwhile: not in this click.)
            self._clicking_at = time.time()
            actuator.later(25, self._click, hwnd, note, done, layout, bar, axis, y, height)
            return
        again = self._again
        song = nav._song
        s = layout.scale
        xs, xe = navmodel.x_of(note.start, song, axis), navmodel.x_of(note.end, song, axis)
        was = any(n is note for n in nav.selection.chosen)
        if nav._extra:
            # (Chosen by Shift+P, say: the list does not hold which. By its look.)
            was = nav._shows_chosen((int(xs), y - height // 2, max(3, int(xe - xs)), height))
        left = int(xs) - 14
        width = max(8, int(xe) - left + 15)
        raw = ocr.raw_capture(left, y - height, width, 2 * height + 1)
        drawn = navmodel.drawn_note(raw, left, y - height, width, 2 * height + 1, xs, xe, y, height) if raw else None
        # As for the arrows (nav._go): within about 6 px of a note's drawn ends
        # a click is Melodyne's length tool, an edit - with Ctrl too. So Ctrl+click
        # only in the middle of a note long enough; a shorter one is added with a
        # Shift+box, which edits nothing and chooses that note alone, the rest
        # staying. It takes nothing off: that needs the click.
        box = None
        if drawn is not None and drawn[1] - drawn[0] >= 20 * s:
            x0, x1, y = drawn
            point = (int(round(min(max((max(x0, xs) + min(x1, xe)) / 2.0, x0 + 8 * s), x1 - 8 * s))), y)
        else:
            if drawn is not None:
                y = drawn[2]
            if was and again is None:
                # A Shift+box adds only: all let go of, the others chosen again.
                others = [n for n in nav.selection.chosen if n is not note]
                said = "%s taken off, %s" % (nav._name(note, cents=False), nav._place(note))
                if self.choose_only(hwnd, others, note, said, failed=done):
                    return
            if not was:
                first, last = main._visible
                box, point = nav._box_start(note, (int(round((xs + xe) / 2.0)), y), drawn, axis, y, height, first, last, shift=True)
            if box is None:
                if again is not None:
                    again["short"] += 1
                else:
                    nav.cutter._too_narrow(note, "take off" if was else "select")
                done()
                return
        x, y = point
        rect = (int(xs), y - height // 2, max(3, int(xe - xs)), height)
        walked_here = self._cursor is not None and self._cursor_gen == nav._gen
        walks = self._walks
        nav._gen += 1
        if walked_here:
            self._cursor_gen = nav._gen      # (still good: this is no key of the user's)
        devlog.trace("pick: %s on %s at (%d, %d), %s" % ("Shift+box from %s" % (box,) if box else "Ctrl+click", nav._describe(note),
                                                         x, y, "chosen" if was else "not chosen"))

        def check(tries):
            if nav._shows_chosen(rect) == was:
                if tries > 0:
                    actuator.later(80, check, tries - 1)
                    return
                if again is None:
                    ui.message("%s could not be %s" % (nav._name(note, cents=False), "taken off" if was else "added"))
                done()
                return
            sel = nav.selection
            sel.chosen = [n for n in sel.chosen if n is not note] if was else sel.chosen + [note]
            sel.active = sel.anchor = note
            # Melodyne's Shift+click after a Ctrl+click keeps these and adds its
            # range (3 notes deleted for the 2 said, 2026-11-03).
            sel.kept = [n for n in sel.chosen if n is not note]
            nav._all_chosen = False
            nav._confirm()
            main.editor_focused = True
            if again is not None:
                again["got"] += 1
                done()
                return
            # (Walked on since it was pressed: the walk goes on from there.)
            if self._walks == walks:
                self._cursor = note
            if self._cursor is not None:
                self._cursor_gen = nav._gen
            if nav._extra:
                count = "several notes selected"
            elif not sel.chosen:
                count = "no notes selected"
            else:
                count = "1 note selected" if len(sel.chosen) == 1 else "%d notes selected" % len(sel.chosen)
            ui.message("%s %s, %s, %s" % (nav._name(note, cents=False), "taken off" if was else "added", nav._place(note), count))
            done()

        self._clicking_at = time.time()
        then = lambda: actuator.later(120, check, 8)
        if box is not None:
            sent = actuator.sweep(main.pid, box[0], box[1], x, y, on_done=then, shift=True)
        else:
            sent = actuator.click(main.pid, x, y, ctrl=True, on_done=then)
        if not sent:
            self._marks = []
            ui.message("Melodyne is not in front")
            done()
