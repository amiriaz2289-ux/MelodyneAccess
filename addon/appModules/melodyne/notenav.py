"""
Left / Right and Shift+Left / Shift+Right on the notes, by Melodyne's own MIDI
export (navmodel): the add-on knows which note comes next in time, finds where
it is drawn, clicks it there (Shift+click to add or take off one, verified
2026-10-28: Shift+click on a chosen note un-chooses it) and checks on the
Note Editor's tool bar that Melodyne chose that note before saying it.

Without a synced export (or before its bar numbering is known) the keys go to
Melodyne as before (mainwin.note_key).
"""

import time

import ui

from . import actuator, devlog, navmodel, ocr, options, screen, winapi
from .notesync import OFFSETS


class NoteNav:
    def __init__(self, main):
        self.main = main
        self._hidden = set()
        self._undo = []            # our pitch moves ((notes, semitones)) or None for others
        self._redo = []
        self.selection = navmodel.Selection()
        self._song = None          # the export the selection belongs to
        self._gen = 0
        self._cents = {}           # (start, key) -> cents as last read ("+19 ct")
        self.flats = False         # Melodyne writes the names with flats here
        self._back = []
        self._passed = set()       # id() of notes passed over for the key under way
        self._kept_undo()

    def _kept_undo(self):
        """The add-on reloaded (NVDA+Ctrl+F3) with the same Melodyne running:
        its edits are still Melodyne's undo steps. Lost, Ctrl+Z said "no edit
        of yours" for edits made a minute before (2026-11-12, after a reload).
        Kept by keep() on the way out; only for the same Melodyne process."""
        try:
            import globalVars
            kept = getattr(globalVars, "melodyneAccessUndo", None)
            globalVars.melodyneAccessUndo = None
            if kept and kept[0] == self.main.pid:
                self._undo, self._redo = list(kept[1]), list(kept[2])
                devlog.trace("nav: %d undo steps kept from before the reload" % len(self._undo))
        except Exception:
            pass

    def new_document(self, why):
        """Another file or project comes in (New, Open, Open Recent, Close,
        Revert, Import Audio / Tempo): Melodyne's undo steps from here on are
        its own - the import first. The edits known before are not on top
        any more: a Ctrl+Z let through by them undid the import, the notes
        were gone (2026-11-12). Forgotten."""
        if self._undo or self._redo:
            devlog.trace("nav: %d undo steps forgotten (%s)" % (len(self._undo), why))
        self._undo = []
        self._redo = []
        self._burst = None

    def keep(self):
        """On the way out (a reload): the undo steps kept for the next load.
        Notes in them belong to the old list: only their count and the kind
        of a step are kept (a "steps" entry holds no notes)."""
        try:
            import globalVars

            def plain(stack):
                out = []
                for e in stack:
                    if e is not None and e[0] == "steps":
                        out.append(e)
                    elif e is not None and e[0] == "run":
                        out.extend([None] * max(1, len(e[2])))    # (each press its own step)
                    else:
                        out.append(None)
                return out
            self.settle_burst()
            globalVars.melodyneAccessUndo = (self.main.pid, plain(self._undo), plain(self._redo))
        except Exception:
            pass

    @property
    def sync(self):
        return getattr(self.main.app, "sync", None)

    def forget(self):
        """Another key chose notes (Up, Down, a mouse click...): the next
        arrow starts from what Melodyne shows, not from the list's place."""
        self.selection.clear()
        self._all_chosen = False
        self._extra = False
        self._confirm()
        self._use_last = True

    _use_last = False       # the place search found Melodyne's own choice since
    _from_head = False      # the playhead moved since the last arrow

    def playhead_moved(self):
        """Played, stopped, Alt+arrows, Alt+Home: the next arrow starts from
        the note at the playhead, not from the note chosen before (which may
        be far away by now). Melodyne's choice stays as it is until then."""
        self._from_head = True

    def notes(self):
        sync = self.sync
        song = sync.song if sync is not None else None
        if song is None:
            return None
        if song is not self._song:
            # A new export: the same notes are looked up in it.
            self._skip_faint = options.get("skip_faint")
            fresh = [n for n in navmodel.playable(song.notes, self._skip_faint)
                     if (n.start, n.key) not in self._hidden]
            if self._song is not None:
                self.selection.remap(fresh)
                self._confirm()
            self._song = song
            if getattr(song, "flats", None) is not None:
                self.flats = song.flats     # (the tool bar's names teach it too)
            self._list = fresh
            # What Melodyne chooses with Shift+click, faint notes or not.
            self._all = navmodel.playable(song.notes)
            self._cents = {}
            # The edits still to undo, on the fresh export's notes: emptied
            # here, a run of six Ctrl+Up after a check's export came back one
            # Ctrl+Z at a time - "the notes I raised still play raised",
            # 2026-10-29.
            index = {}
            for n in self._all:
                index.setdefault((n.start, n.key), n)
            self._undo = [self._remap_edit(e, index) for e in self._undo]
            self._redo = [self._remap_edit(e, index) for e in self._redo]
            self._time_moved = False
        return self._list

    def _remap_edit(self, edit, index):
        """An undo entry with its notes looked up in a fresh export (by start
        and pitch, as the list had them); deleted notes stay as they were."""
        if edit is None or edit[0] in ("gone", "steps"):
            # (A run of moves in time or cents holds no notes, only how many
            # steps: a fresh export changes nothing in it.)
            return edit

        def fresh(notes):
            out = []
            for n in notes:
                new = index.get((n.start, n.key))
                if new is None:
                    near = [m for m in self._all if m.key == n.key and abs(m.start - n.start) <= 60]
                    new = min(near, key=lambda m: abs(m.start - n.start)) if near else n
                out.append(new)
            return out

        if edit[0] == "run":
            return ("run", fresh(edit[1]), edit[2]) + tuple(edit[3:])
        return (fresh(edit[0]), edit[1])

    def edited_pitch(self, semitones):
        """Ctrl+Up / Ctrl+Down moved the chosen notes: the list follows at
        once (the export is made again later, when all is quiet)."""
        if self._song is None:
            return
        notes = list(self.selection.chosen)
        self._shift(notes, semitones)
        self._undo.append((notes, semitones))
        self._redo = []

    def _pitch_step(self, notes, semitones, before, after):
        """A semitone of one note's, said by the tool bar: presses in a row on
        the same note are one run, as several notes' are - one Ctrl+Z took
        back one of two, the note left a semitone up (2026-10-29). `before`,
        `after`: the tool bar's readings at the run's two ends."""
        self.settle_burst()
        ids = tuple(sorted(id(n) for n in notes))
        top = self._undo[-1] if self._undo else None
        if top is not None and top[0] == "run" and len(top) > 3 and \
                tuple(sorted(id(n) for n in top[1])) == ids:
            self._undo[-1] = ("run", top[1], top[2] + [semitones], top[3], after)
        else:
            self._undo.append(("run", notes, [semitones], before, after))
        self._redo = []

    def run_readings(self, redo=False):
        """(the tool bar's reading Ctrl+Z (Ctrl+Shift+Z) should come to, the one
        it leaves) for a run of one note's semitones, or None."""
        stack = self._redo if redo else self._undo
        top = stack[-1] if stack else None
        if top is None or top[0] != "run" or len(top) < 5:
            return None
        return (top[4], top[3]) if redo else (top[3], top[4])

    def _shift(self, notes, semitones):
        for note in notes:
            note.key += semitones
        self._list.sort(key=lambda n: (n.start, n.key))
        self._all.sort(key=lambda n: (n.start, n.key))
        self._cents = {}

    def other_edit(self):
        """An edit the list cannot follow (a macro...): an undo after it is
        not one of ours."""
        self.settle_burst()
        self._undo.append(None)
        self._redo = []

    def step_kind(self, redo=False):
        """("time" / "cents", the reading the run's undo (redo) should come to,
        the one it leaves - the tool bar's before the run and after it, each
        or None) for the run Ctrl+Z (Ctrl+Shift+Z) takes back now; None if it
        is not such a run."""
        stack = self._redo if redo else self._undo
        top = stack[-1] if stack else None
        if top is None or top[0] != "steps":
            return None
        return (top[1], top[6], top[5]) if redo else (top[1], top[5], top[6])

    def step_ends(self, value):
        """The tool bar's reading after the last press of the run under way."""
        top = self._undo[-1] if self._undo else None
        if top is not None and top[0] == "steps":
            self._undo[-1] = top[:6] + (value,)

    def step_edit(self, kind, notes=None, start=None):
        """One of Melodyne's undo steps for a move in time ("time") or a
        nudge of cents ("cents"): presses in a row on the same notes are one
        run, which Ctrl+Z takes back as one, as a run of semitones is - one
        Ctrl+Z took back one of six moves in time, "undo did nothing"
        (2026-10-29)."""
        self.settle_burst()
        chosen = list(self.selection.chosen) if notes is None else notes
        ids = tuple(sorted(id(n) for n in chosen))
        top = self._undo[-1] if self._undo else None
        if top is not None and top[0] == "steps" and top[1] == kind and top[2] == ids:
            self._undo[-1] = ("steps", kind, ids, top[3] + 1) + top[4:]
        else:
            # (kind, the notes, presses, how many notes, the reading before, after)
            self._undo.append(("steps", kind, ids, 1, len(chosen), start, None))
        self._redo = []

    def macro_scope(self, title):
        """What a macro's window will act on, said as it opens: with no note
        chosen Melodyne applies it to the whole song, an easy thing not to see.
        By Melodyne's tool bar first (the list forgets the choice when NVDA
        restarts, Melodyne does not). One note: Note Leveling's sliders are
        greyed, it levels notes against each other."""
        from .mainwin import Layout
        chosen = self.selection.chosen
        owner = winapi.find_window("GNWindowDoc")
        layout = Layout(owner) if owner else None
        bar = self._editor_bar(layout) if layout is not None else None
        text, cents = self.main.selected_note(layout, bar) if bar else (None, None)
        one = screen.note_number(text) is not None and (cents or "").strip() != "-"
        if one:
            if title == "Note Leveling":
                return "on 1 selected note: it needs two or more, or none for all notes"
            return "on 1 selected note"
        if self._all_chosen:
            return "on all notes"
        if self._extra:
            return "on the selected notes"
        if len(chosen) > 1:
            return "on %d selected notes" % len(chosen)
        if self.selection.active is None:
            # Nothing done with the list since NVDA started: several notes may
            # be chosen in Melodyne (its tool bar shows "-" for none too).
            return "on the selected notes, or all notes if none is selected"
        return "on all notes, none is selected"

    def macro_done(self, title):
        """OK in Quantize Time or Note Leveling: one undo step, and what came
        of it said by the export, as for every edit."""
        base = self.sync.song
        self.nudged()
        self.other_edit()
        self.sync.edited()
        if base is None:
            return

        def got(song, tries=12):
            if song is None:
                if tries > 1:
                    actuator.later(300, lambda: self.sync.check_now(lambda s: got(s, tries - 1)))
                else:
                    ui.message("%s done, not checked" % title)
                return
            if title == "Quantize Time":
                count = navmodel.notes_moved(base.notes, song.notes)
                what = "moved"
            else:
                count = navmodel.notes_levelled(base.notes, song.notes)
                what = "changed"
            devlog.trace("macro: %s: %d notes %s" % (title, count, what))
            ui.message("%s: %s" % (title, "1 note %s" % what if count == 1 else "%d notes %s" % (count, what))
                       if count else "%s: nothing changed" % title)

        self.sync.check_now(got)

    def step_edit_once(self, kind, label):
        """One of Melodyne's undo steps that goes back alone (a cut, a join):
        `label` is what its undo says. (Its list comes from the next export.)"""
        self.settle_burst()
        self._undo.append(("steps", kind, (object(),), 1, 1, label, None))
        self._redo = []

    def step_taken_back(self):
        """The last step did not come about (notecut): not one to undo."""
        if self._undo and self._undo[-1] is not None and self._undo[-1][0] == "steps":
            self._undo.pop()

    @property
    def cutter(self):
        if self._cutter is None:
            from .notecut import NoteCut
            self._cutter = NoteCut(self)
        return self._cutter

    _cutter = None

    @property
    def params(self):
        if self._params is None:
            from .noteparams import NoteParams
            self._params = NoteParams(self)
        return self._params

    _params = None

    @property
    def picker(self):
        if self._picker is None:
            from .notepick import NotePick
            self._picker = NotePick(self)
        return self._picker

    _picker = None

    def occupied(self, but=None, arrows_go_on=False):
        """A cut, a tool being chosen, notes being chosen one by one, a zoom or
        an arrow's note is under way (other than `but`). Each of them turns the
        view and clicks, by what it has seen on the screen: one at a time, or
        they click where things no longer are - Melodyne crashed on it,
        2026-11-03. Keys that click wait for it (each gives up by the clock, so
        nothing waits for ever). Arrows do not wait for an arrow before them
        (`arrows_go_on`): the list moves at once, the last note is clicked."""
        if any(part is not but and part.busy for part in (self.cutter, self.params, self.picker)):
            return True
        run = getattr(self, "_zoom_run", None)
        if but is not self and run is not None and time.time() - run["at"] < 8:
            return True
        return not arrows_go_on and self.choosing()

    def choosing(self):
        """An arrow's note is not chosen in Melodyne yet. An edit key now goes
        to the note before: Right, then at once Delete, said the new note and
        deleted the old one; at once Ctrl+Up moved it (2026-11-03)."""
        return self._pending is not None or (self._working and time.time() - self._work_began < 5.0)

    def starts_run(self, kind):
        """True if a press of `kind` now begins a new run (another kind, other
        notes or another edit came last): its reading before is kept then."""
        ids = tuple(sorted(id(n) for n in self.selection.chosen))
        top = self._undo[-1] if self._undo else None
        return self._burst is not None or not (top is not None and top[0] == "steps"
                                               and top[1] == kind and top[2] == ids)

    _time_unchecked = False  # a move in time not checked by an export yet (the list may be behind)

    def has_edits(self):
        """Whether an edit made since NVDA started is still to be undone, as the
        list knows (edits of its keys, deletes, cuts, joins, macros)."""
        self.settle_burst()
        return bool(self._undo)

    def undone(self, redo=False):
        """Ctrl+Z / Ctrl+Shift+Z: Melodyne's own undo. A pitch move of ours
        is put back in the list too (after an undo the list still had the
        moved pitch, and the note was taken for a hidden one, 2026-10-28)."""
        stack, other = (self._redo, self._undo) if redo else (self._undo, self._redo)
        if not stack:
            return
        edit = stack.pop()
        other.append(edit)
        if edit is not None and edit[0] == "gone":
            notes = edit[1]
            if redo:
                gone = set(id(n) for n in notes)
                self._list = [n for n in self._list if id(n) not in gone]
                self._all = [n for n in self._all if id(n) not in gone]
            else:
                skip = options.get("skip_faint")
                self._all.extend(notes)
                self._list.extend(n for n in navmodel.playable(notes, skip)
                                  if (n.start, n.key) not in self._hidden)
                self._list.sort(key=lambda n: (n.start, n.key))
                self._all.sort(key=lambda n: (n.start, n.key))
        elif edit is not None and edit[0] == "run":
            notes, presses = edit[1], edit[2]
            self._shift(notes, sum(presses) if redo else -sum(presses))
        elif edit is not None and edit[0] == "steps":
            pass                 # (the export after it tells the list where they went: after_undo)
        elif edit is not None:
            notes, semitones = edit
            self._shift(notes, semitones if redo else -semitones)

    def undo_steps(self, redo=False):
        """How many of Melodyne's undo steps Ctrl+Z (Ctrl+Shift+Z) takes back
        now: a run of Ctrl+Up / Down presses goes back as one ("I undo, and
        the notes I raised still play raised": one Ctrl+Z took back one
        press of six, 2026-10-29); else one."""
        self.settle_burst()
        stack = self._redo if redo else self._undo
        if stack and stack[-1] is not None and stack[-1][0] == "run":
            return len(stack[-1][2])
        if stack and stack[-1] is not None and stack[-1][0] == "steps":
            return stack[-1][3]
        return 1

    def undo_total(self, redo=False):
        """The semitones Ctrl+Z (Ctrl+Shift+Z) moves a run by, or None."""
        stack = self._redo if redo else self._undo
        if not stack or stack[-1] is None or stack[-1][0] != "run":
            return None
        total = sum(stack[-1][2])
        return (total if redo else -total) or None

    def undo_words(self, redo=False):
        """What Ctrl+Z (Ctrl+Shift+Z) will take back, by the list: "32 notes,
        down 5 semitones" - or None. (Said at once; the export checks it.)"""
        stack = self._redo if redo else self._undo
        if stack and stack[-1] is not None and stack[-1][0] == "steps":
            # "undo, 10 notes, 6 moves in time": how far, by the export after it.
            _s, kind, _ids, count, many = stack[-1][:5]
            if kind in ("cut", "join", "tempo"):
                return stack[-1][5]         # "D 4 cut in two", "Make Tempo Constant"
            what = {"time": "move in time" if count == 1 else "moves in time",
                    "cents": "nudge of cents" if count == 1 else "nudges of cents",
                    "amplitude": "step of amplitude" if count == 1 else "steps of amplitude",
                    "formant": "step of formants" if count == 1 else "steps of formants"}[kind]
            return "%s, %d %s" % (self._count(many) if many else "selected notes", count, what)
        total = self.undo_total(redo)
        if not total:
            return None
        notes = (self._redo if redo else self._undo)[-1][1]
        amount = "a semitone" if abs(total) == 1 else "%d semitones" % abs(total)
        return "%s, %s %s" % (self._count(len(notes)), "up" if total > 0 else "down", amount)

    def settle_burst(self):
        """Ctrl+Up / Down presses not checked yet (Ctrl+Z came first): taken as
        made - with the chromatic grid a semitone each - and kept as one run."""
        burst, self._burst = self._burst, None
        if burst is None:
            return
        burst["gen"] = None             # its check is not wanted any more
        if burst["semitone"]:
            self._shift(burst["chosen"], sum(burst["presses"]))
            self._undo.append(("run", burst["chosen"], list(burst["presses"])))
        else:
            self._undo.append(None)
        self._redo = []

    def _follow_times(self, found):
        """The list's notes at the times changes() found them in the export
        (an undo or redo of moves in time): later moves and undos go on from
        there, not from where the list had them."""
        moved = [c for c in found if c[0] == "time"]
        if moved:
            by_place = {(n.start, n.key): n for n in self._all}
            for _kind, new, ticks in moved:
                was = new.start - ticks
                for d in (0, -1, 1):
                    n = by_place.get((was + d, new.key))
                    if n is not None:
                        n.start, n.end = new.start, new.end
                        break
            self._list.sort(key=lambda n: (n.start, n.key))
            self._all.sort(key=lambda n: (n.start, n.key))
        self._time_unchecked = False

    def snapshot(self):
        """The notes as the list has them now [(start, end, key)] (before an
        undo, to tell what it changed), or None."""
        if self._song is None:
            return None
        return [(n.start, n.end, n.key) for n in self._all]

    def after_undo(self, before, redo, said=None, more=None, rounds=2, quiet=False):
        """Ctrl+Z / Ctrl+Shift+Z sent: Melodyne's own export says what came
        back - "C 4, down 3 semitones, and 3 more notes", "A flat 3, earlier
        1 ms, now bar 1 beat 3" ("undo" alone told nothing, 2026-10-29).
        Nothing more is said when the notes did not change (cents: the tool
        bar's name says them)."""
        if before is None:
            return
        self._gen += 1
        gen = self._gen

        def checked(song, tries=12):
            if gen != self._gen:
                return
            if song is None:
                # (Again once the keys rest: given up, the list stayed behind.)
                if tries > 1:
                    actuator.later(300, lambda: self.sync.check_now(lambda s: checked(s, tries - 1))
                                   if gen == self._gen else None)
                return
            if not redo and len(before) > 10 and len(song.notes) <= 1:
                # The detection of the file undone (from the Edit menu, or an
                # edit the add-on had not seen): said so, with the way back.
                devlog.trace("nav: undo took back the detection of the file")
                ui.message("the detection of the file was undone: Ctrl+Shift+Z brings the notes back")
                return
            found = navmodel.changes(before, navmodel.playable(song.notes))   # (as the list holds them)
            devlog.trace("nav: %s checked by the export: %d changes" % ("redo" if redo else "undo", len(found)))
            # The list follows the notes Melodyne moved in time back (or on):
            # where they are now is the export's.
            self._follow_times(found)
            # A run's steps that Melodyne dropped (busy with many notes, the
            # second of two Ctrl+Z was lost, 2026-10-29) are sent again: as
            # many as semitones are still missing, then checked once more.
            # (By the great majority: a note or two the run had not moved show
            # as changes of their own - "and 526 more notes" was said for
            # 526 notes, 2026-10-29.)
            from collections import Counter
            pitches = Counter(c[2] for c in found if c[0] == "pitch")
            main_delta, main_count = pitches.most_common(1)[0] if pitches else (None, 0)
            mostly = bool(found) and main_count >= 0.9 * len(found)
            done_so_far = 0 if not found else (main_delta if mostly else None)
            if said and more is not None and rounds > 0 and done_so_far is not None and \
                    done_so_far != said and (done_so_far == 0 or (done_so_far > 0) == (said > 0)) and \
                    abs(done_so_far) < abs(said):
                missing = abs(said - done_so_far)
                devlog.trace("nav: %s came to %d of %d semitones: %d more" % (
                    "redo" if redo else "undo", done_so_far, said, missing))
                more(missing, lambda: self.after_undo(before, redo, said, more, rounds - 1))
                return
            if quiet:
                return            # (said by the tool bar: mainwin._cents_undone)
            if not found:
                if said:
                    # What was said at once did not come about.
                    ui.message("nothing changed in the notes")
                return
            if len(found) > 2000:
                return
            if said and mostly and main_delta == said:
                return            # as said at once ("32 notes, down 5 semitones")
            if mostly:
                # Said by the majority: the latest of them, and how many.
                latest = [c for c in found if c[0] == "pitch" and c[2] == main_delta][-1][1]
                words = "%s, %s %s" % (screen.spoken_note(navmodel.key_name(latest.key, self.flats), ""),
                                       "up" if main_delta > 0 else "down",
                                       "a semitone" if abs(main_delta) == 1 else "%d semitones" % abs(main_delta))
                if main_count > 1:
                    words += ", and %d more note%s" % (main_count - 1, "" if main_count == 2 else "s")
                ui.message(words)
                return
            # The one latest in time, then how many more.
            kind, note = found[-1][0], found[-1][1]
            if kind == "gone":
                start, _end, key = note
                bar, beat, _f = song.bar_beat(start)
                words = "%s removed, bar %d beat %d" % (
                    screen.spoken_note(navmodel.key_name(key, self.flats), ""), bar + self.sync.offset, beat)
            else:
                name = screen.spoken_note(navmodel.key_name(note.key, self.flats), "")
                bar, beat, _f = song.bar_beat(note.start)
                place = "bar %d beat %d" % (bar + self.sync.offset, beat)
                if kind == "pitch":
                    amount = found[-1][2]
                    words = "%s, %s %s" % (name, "up" if amount > 0 else "down",
                                           "a semitone" if abs(amount) == 1 else "%d semitones" % abs(amount))
                elif kind == "time":
                    ticks = found[-1][2]
                    ms = int(round(abs(song.seconds(note.start) - song.seconds(note.start - ticks)) * 1000))
                    words = "%s, %s %d ms, now %s" % (name, "later" if ticks > 0 else "earlier", ms, place)
                else:
                    words = "%s back, %s" % (name, place)
            rest = len(found) - 1
            if rest:
                words += ", and %d more note%s" % (rest, "" if rest == 1 else "s")
            ui.message(words)

        actuator.later(500, lambda: self.sync.check_now(checked) if gen == self._gen else None)

    def nudged(self, cents=False):
        """Ctrl+Left / Ctrl+Right, Ctrl+Shift+Up / Down: the chosen notes moved
        a little; their cents are read again when next said. (By cents with
        several chosen, cents_words counts them on instead.)"""
        if cents and len(self.selection.chosen) > 1:
            return
        for note in self.selection.chosen:
            self._cents.pop((note.start, note.key), None)

    def deleted(self):
        """Delete took the chosen notes away. What to say once the tool bar
        shows nothing chosen ("deleted, C 3", "deleted, 3 notes"), or None."""
        if self._song is None:
            return None
        chosen = self.selection.chosen
        if not chosen and not self._all_chosen and not self._extra:
            # Nothing chosen by the list: nothing to take out of it, and the
            # arrows keep their place (they had none after it: "several notes
            # selected" said for none, 2026-11-03). Said only if seen (mainwin):
            # Melodyne may have one the list does not know of (Alt+L).
            return "deleted"
        if self._all_chosen:
            words = "deleted, all notes"
        elif self._extra:
            words = "deleted, the selected notes"
        elif len(chosen) == 1:
            words = "deleted, %s" % self._name(chosen[0], cents=False)
        else:
            words = "deleted, %s" % self._count(len(chosen)) if chosen else None
        self._all_chosen = False
        gone = set(id(n) for n in self.selection.chosen)
        last = max(chosen, key=lambda n: (n.start, n.key)) if chosen else None
        sel = self.selection
        if len(chosen) > 1 and sel.anchor is sel.active and sel.active is not None:
            # (Scattered notes, chosen by notepick: from the note the keys were
            # at, not the song's end - the last C 4 is far from there.)
            last = sel.active
        self._list =[n for n in self._list if id(n) not in gone]
        self._all = [n for n in self._all if id(n) not in gone]
        # Ctrl+Z brings them back into the list at once.
        self._undo.append(("gone", list(chosen)))
        self._redo = []
        self.selection.clear()
        # Melodyne chooses nothing after a delete; the next arrow goes on
        # from the place of the deleted notes (a note out of the list:
        # Selection.plan finds its neighbours by time; Left went to the
        # note after it before, 2026-10-28).
        self.selection.active = last
        self._confirm()
        return words

    _calibrated = None      # (ruler fingerprint, export) last calibrated from
    _cleared = None         # the key (generation) a "let go of all" was tried for
    _retried = None         # ... a second click was tried for
    _dir = 1                # the way the last arrow went
    _paged = None           # the thumb as it was at the last page turn
    _skips = 0              # hidden notes passed over for one key
    _hidden = set()         # (start, key) of notes the export lists but no click reaches
    _last_said = None       # (note, name, cents) said last for a plain move
    _short = None           # the note said "too short to select" last (Alt+Z widens it)
    _spot = (None, 0, 0, 0)  # (generation, x start, x end, row y) of the note clicked
    _boxed = (None, None)    # (generation, where the box began) of the note chosen with a box

    _pre_pic = (None, None, b"")

    def _changed_at(self, gen):
        """True if the note clicked for key `gen` looks other than before."""
        g, rect, raw = self._pre_pic
        return g == gen and bool(raw) and navmodel.pixels_changed(raw, ocr.raw_capture(*rect), least=6)

    @staticmethod
    def _crimson(point):
        """True if the note drawn at `point` shows a selected note's crimson."""
        raw = ocr.raw_capture(int(point[0]) - 4, int(point[1]) - 3, 9, 7)
        return bool(raw) and navmodel.looks_chosen(raw, 9, 7)

    # -- the keys -------------------------------------------------------

    def move(self, hwnd, direction, extend):
        """True if the key was taken (the list knows the notes); False: the
        caller lets Melodyne do it."""
        from .mainwin import Layout
        began = time.time()
        notes = self.notes()
        if not notes:
            devlog.trace("nav: no synced export: Melodyne's own arrow")
            if not self._told_sync:
                # Said once: why the arrows are Melodyne's own now.
                self._told_sync = True
                ui.message("notes not synced, press Alt+M")
            return False
        dirty = getattr(self.main, "_tempo_dirty", None)
        if dirty is not None and dirty is getattr(self.sync, "song", None):
            # The tempo grid changed since the notes were read (a tempo region
            # chosen in Assign Tempo, a tempo command): every note's bar and
            # place on the screen are different now. Read again first - with
            # the old reading every arrow missed ("nothing drawn", "too short",
            # zooms) after a region's tempo was doubled, 2026-11-14.
            if not getattr(self, "_resync", False):
                self._resync = True
                ui.message("reading the notes first")

                def again(song):
                    self._resync = False
                    if song is not None:
                        self.move(hwnd, direction, extend)
                self.sync.check_now(again, anywhere=True)
            return True
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            return False
        marks = []
        self.main.with_ruler(layout, bar, marks.extend)
        if not self._know_bars(marks, layout, bar):
            devlog.trace("nav: the bar numbering is not known yet: Melodyne's own arrow")
            return False
        song = self._song
        from_head, self._from_head = self._from_head and not extend, False
        if from_head:
            # (The notes chosen stay known: a click on one of several
            # chosen ones lets go of the others first, in _queue.)
            self._use_last = False
            step = None
        else:
            step = self.selection.plan(notes, direction, extend)
        if step is None:
            step = self._first_step(layout, notes, direction)
            if step is None:
                ui.message("no notes" if not notes else ("last note" if direction > 0 else "first note"))
                return True
        if step[0] == "edge":
            ui.message("last note" if direction > 0 else "first note")
            return True
        self._dir = direction
        self._skips = 0
        self._all_chosen = False
        self._back = []
        self._vertical = None
        self._passed = set()
        devlog.trace("nav: %s %s" % (step[0], self._describe(step[1])))
        self._queue(hwnd, step, began)
        return True

    def edge(self, hwnd, last):
        """Home / End: the first / last note of the song. False if the list
        cannot help (Melodyne's own key)."""
        from .mainwin import Layout
        began = time.time()
        notes = self.notes()
        if not notes:
            return False
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            return False
        marks = []
        self.main.with_ruler(layout, bar, marks.extend)
        if not self._know_bars(marks, layout, bar):
            return False
        # (A hidden one is passed over inwards.)
        self._dir = -1 if last else 1
        self._skips = 0
        self._all_chosen = False
        self._back = []
        self._vertical = None
        self._passed = set()
        self._from_head = False
        step = ("select", notes[-1] if last else notes[0])
        devlog.trace("nav: %s %s" % ("end" if last else "home", self._describe(step[1])))
        self._queue(hwnd, step, began)
        return True

    # Keys pressed faster than Melodyne can show their notes (held down) are
    # not each clicked: the list's place moves at once with every key, and
    # only the note where the keys stop is clicked, when the click before has
    # been checked. (Clicks and wheel turns of many keys at once went over
    # each other: notes were clicked while the view still moved, some at
    # their ends, and Melodyne changed them, 2026-10-28.) Melodyne's
    # Shift+click chooses all from the anchor, so one click at the end gives
    # the same choice as clicks on every note on the way.
    _working = False
    _work_began = 0.0
    _pending = None

    def _queue(self, hwnd, step, began, vertical=False):
        note = self.selection.click_target(step)
        crowd = step[0] == "select" and ((len(self.selection.chosen) > 1 and note in self.selection.chosen)
                                         or self._extra)
        if self._pending is not None and self._pending[0][0] == "select" and step[0] == "select":
            crowd = crowd or self._pending[3]
        self.selection.done(step, self._all)
        self._gen += 1
        self._mark(self._gen)
        self._hops = 0
        self._pending = (step, self._gen, began, crowd)
        self._pump(hwnd)

    # The list's choice moves at once with every key; what Melodyne has
    # really chosen is the choice as it was after the last key whose note
    # was seen chosen. A key that fails puts that back (the notes of keys
    # that failed - "the ruler was not read" - were counted as chosen, and
    # Ctrl+Up said "38 notes" for the one Melodyne had, 2026-10-28).
    _confirmed = (None, None, [])
    _after = {}

    def _snap(self):
        sel = self.selection
        return (sel.anchor, sel.active, list(sel.chosen))

    def _mark(self, gen):
        """The choice as it will be once key `gen` has done its work."""
        self._after = {gen: self._snap()}

    def _confirm(self, gen=None):
        """Melodyne shows the choice of key `gen` (None: the choice as it is now)."""
        self._confirmed = self._after.get(gen) if gen in self._after else self._snap()

    def _restore(self):
        sel = self.selection
        sel.anchor, sel.active, chosen = self._confirmed
        sel.chosen = list(chosen)

    def _pump(self, hwnd):
        if self._working and time.time() - self._work_began > 5.0:
            # A key's work that never ended (an error on the way): not
            # waited for any longer.
            devlog.trace("nav: the work before took too long: given up")
            self._working = False
        if self._working or self._pending is None:
            return
        step, gen, began, crowd = self._pending
        self._pending = None
        if gen != self._gen:
            return
        self._working = True
        self._work_began = time.time()
        self._paged = None
        self._go(hwnd, step, gen, 0, began, crowd)

    def _finished(self, hwnd):
        """One key's work is over (said, failed or overtaken): the next."""
        self._working = False
        self._pump(hwnd)

    def _first_step(self, layout, notes, direction):
        """Nothing chosen with the list yet: the note Melodyne shows chosen
        (found by the place search), else the first note from the playhead."""
        sync = self.sync
        last = getattr(sync, "last", None)
        if last is not None and self._use_last:
            i = navmodel.index_of(notes, last) if last in notes else None
            if i is None:
                near = navmodel.nearest(notes, last.start, last.key)
                i = navmodel.index_of(notes, near) if near is not None else None
            if i is not None:
                self.selection.done(("select", notes[i]))
                return self.selection.plan(notes, direction, False)
        position = self.main.read_position(layout)
        tick = 0
        if position is not None:
            t = self._song.tick_at(position[0] - sync.offset, position[1], (position[2] - 1) / 4.0)
            tick = t if t is not None and t >= 0 else 0
        i = navmodel.first_from(notes, tick, direction)
        return ("select", notes[i]) if i is not None else None

    def _know_bars(self, marks, layout=None, bar=None):
        """Melodyne's bar numbers against the export's: from the ruler when
        the tempo changes (checked on every key: a wrong count is caught),
        else as calibrated before (Alt+Home, the place search)."""
        sync = self.sync
        seen = (self.main._ruler[0], id(self._song))
        if seen == self._calibrated:
            # The same ruler as checked before. (If it could not tell, it will
            # not now: a steady tempo fits every count, and looking again took
            # over a second on every arrow, 2026-11-03.)
            return sync.offset is not None
        self._calibrated = seen
        inner = marks[1:-1] if len(marks) >= 4 else marks   # the outer two are guessed
        found = navmodel.calibrate(inner, self._song)
        how = "the ruler"
        key = navmodel.tempo_key(self._song)
        try:
            from . import settingsfile
            project = (settingsfile.recent_files() or [""])[0]
        except Exception:
            project = ""
        # (A project known: also by its file and time signatures - its tempo
        # may have been changed since; without a project, the tempo alone.)
        numbering = navmodel.numbering_key(self._song, project) if project else None
        if found is None and not sync.sure:
            # As it was for this song before: known at once after a restart of
            # NVDA, in a steady tempo too (the ruler above corrects it if ever).
            known = options.get("bar_offsets")
            found = known.get(key)
            how = "this song's last time"
            if found is None and numbering is not None:
                found = known.get(numbering)
                how = "this project's last time"
        if found is None and not sync.sure and layout is not None:
            found = self._by_notes(layout, bar, inner)
            how = "the notes in view"
        if found is not None:
            if found != sync.offset:
                devlog.trace("nav: bars are file bars %+d (by %s)" % (found, how))
            sync.offset = found
            sync.sure = True
            known = options.get("bar_offsets")
            keys = [k for k in (key, numbering) if k]
            if any(known.get(k) != found for k in keys):
                # (The latest 30 entries, the oldest let go of.)
                kept = dict(list(known.items())[-28:])
                for k in keys:
                    kept.pop(k, None)
                    kept[k] = found
                options.put("bar_offsets", kept)
        return sync.offset is not None

    def _by_notes(self, layout, bar, marks):
        """The bar numbering from where the export's notes are drawn (a
        steady tempo: the ruler fits every count, 2026-10-28 in a chorus)."""
        main = self.main
        rows = main.pitch_rows(layout, bar)
        grid = main._grid_picture(layout, bar)
        if rows is None or not grid:
            return None
        (gx, gy, gw, gh), raw, _sig = grid
        first, last = main._visible

        def row_y(key):
            y = screen.row_of(key, rows)
            return y if first <= y <= last else None

        def is_note_at(x, y):
            for yy in range(int(y) - 4, int(y) + 5):
                for xx in range(int(x), int(x) + 5):
                    px, py = xx - gx, yy - gy
                    if 0 <= px < gw and 0 <= py < gh:
                        i = (py * gw + px) * 4
                        if navmodel.is_note_colour(raw[i + 2], raw[i + 1], raw[i]):
                            return True
            return False

        return navmodel.calibrate_by_notes(marks, self._song, self._list, row_y, self._view(layout, bar),
                                           is_note_at, offsets=OFFSETS)

    # -- going to a note --------------------------------------------------

    _bar = (None, 0.0, None)

    def _editor_bar(self, layout):
        """layout.editor_bar(), kept for two seconds while the window stays
        put (looking for it takes 50 ms or so)."""
        if not layout.ok:
            return None
        key = (layout.origin, layout.size)
        if self._bar[0] == key and time.time() - self._bar[1] < 2.0 and self._bar[2] is not None:
            return self._bar[2]
        bar = layout.editor_bar()
        self._bar = (key, time.time(), bar)
        return bar

    def _view(self, layout, bar):
        s = layout.scale
        return (bar[0] + int(54 * s), self.main._editor_right(layout) - int(30 * s))

    def _go(self, hwnd, step, gen, tries, began, crowd=False):
        """Brings the step's note into view and clicks it (the list's place
        has moved already, in _queue)."""
        from .mainwin import Layout
        if gen != self._gen:
            self._finished(hwnd)       # overtaken by a later key
            return
        main = self.main
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            self._finished(hwnd)
            return
        note = self.selection.click_target(step)
        marks = []
        main.with_ruler(layout, bar, marks.extend)
        ruler = main._ruler[0]
        t_ruler = time.time()
        inner = marks[1:-1] if len(marks) >= 4 else marks
        axis = navmodel.time_axis(inner, self._song, self.sync.offset)
        if axis is None:
            if tries < 2:
                # Once more after a moment (covered for a moment by a menu
                # or the view redrawn?); a picture of it for later.
                strip = main._ruler_strip(layout, bar)
                devlog.picture("ruler", strip[0], strip[1] - 4, strip[2], strip[3] + 8)
                main._ruler = (None, [])
                actuator.later(150, self._go, hwnd, step, gen, tries + 1, began, crowd)
                return
            # One bar line in view: zoomed in further than the ruler can be
            # read by (said what helps, 2026-10-29).
            self._fail(hwnd, step, "zoomed in too far, Alt+Shift+Z zooms out" if len(marks) == 1
                       else self.main._unread("the ruler was not read"))
            return
        view = self._view(layout, bar)
        self._learn_drag(axis, view)
        xs = navmodel.x_of(note.start, self._song, axis)
        xe = navmodel.x_of(note.end, self._song, axis)
        s = layout.scale
        if not view[0] + 6 * s <= xs <= view[1] - 24 * s:
            wait = 0.66 - (time.time() - main._last_page)
            if wait > 0:
                # Two clicks on the scroll bar within 650 ms are a double
                # click (the view jumped elsewhere, 2026-10-22).
                actuator.later(int(wait * 1000) + 10, self._go, hwnd, step, gen, tries, began, crowd)
                return
            if tries >= 4 or not self._page_to(layout, bar, axis, view, note):
                self._fail(hwnd, step, "the note could not be brought into view")
                return
            main._when_still(layout, bar, lambda: self._go(hwnd, step, gen, tries + 1, began, crowd))
            return
        rows = main.pitch_rows(layout, bar)
        t_rows = time.time()
        if rows is None:
            if tries >= 4 or not self._wheel_for_names(layout, bar, tries):
                self._fail(hwnd, step, "no pitch names in view")
                return
            actuator.later(self._after_wheel(), self._go, hwnd, step, gen, tries + 1, began, crowd)
            return
        _anchor, _y, height = rows
        y = screen.row_of(note.key, rows)
        devlog.trace("nav: %s row y %s by rows %s, in view %s" % (self._describe(note), y, rows, main._visible))
        if main._scroll_from is not None:
            main._measure_wheel(note.key, y)
        if tries < 4 and main._scroll_to_row(layout, bar, y, height, note.key):
            actuator.later(self._after_wheel(), self._go, hwnd, step, gen, tries + 1, began, crowd)
            return
        first, last = main._visible
        if not first - height // 2 <= y <= last + height // 2:
            self._fail(hwnd, step, "the note's row is out of view")
            return
        left = int(xs) - 14
        width = max(8, int(xe) - left + 15)
        top = y - height
        raw = ocr.raw_capture(left, top, width, 2 * height + 1)
        drawn = navmodel.drawn_note(raw, left, top, width, 2 * height + 1, xs, xe, y, height) if raw else None
        if drawn is None and raw:
            # Half a row was too little with small rows (12 px, the Tempo and
            # Sound Editors open): a note 50 cents or more off its row, or a
            # quiet one drawn as a thin line, was "nothing drawn", and with
            # Alt+Z too "too short to select" (2026-11-15). Three quarters of
            # a row, the nearest still first.
            drawn = navmodel.drawn_note(raw, left, top, width, 2 * height + 1, xs, xe, y, height * 1.5)
            if drawn is not None:
                devlog.trace("nav: %s drawn %d px off its row" % (self._describe(note), drawn[2] - y))
        again = getattr(self, "_rows_again", (None, None))
        if drawn is None and tries < 4 and not (again[0] == gen and again[1] == rows):
            # Nothing drawn where the note should be: the rows are read
            # again (Melodyne may have scrolled up or down by itself). Once:
            # read the same again they were read four times, half a second
            # each - 2 s on one faint note (2026-10-29).
            self._rows_again = (gen, rows)
            main._rows_cache = (None, None, (0, 0), 0.0)
            devlog.trace("nav: %s: nothing drawn at row %d, the rows read again" % (self._describe(note), y))
            actuator.later(120, self._go, hwnd, step, gen, tries + 1, began, crowd)
            return
        if drawn is None:
            devlog.picture("undrawn", left, top, width, 2 * height + 1)
        # Within about 6 px of a note's drawn ends Melodyne's pointer is the
        # length tool, and a click there is an edit (even in the middle of a
        # 10 px note, with Ctrl too; 2026-10-28). A note long enough is
        # clicked in its middle; a shorter one is chosen with a selection
        # box drawn from bare grid into it, which never edits.
        box = None
        if drawn is not None:
            x0, x1, dy = drawn
            mid = (max(x0, xs) + min(x1, xe)) / 2.0
        else:
            mid, dy = (xs + xe) / 2.0, y
        if drawn is not None and x1 - x0 >= 15 * s and step[0] != "join":
            # (A note joined with Shift+Up / Down is boxed: a Shift+click
            # would choose all notes back to the anchor in time.)
            # 15 px (one px above the narrowest measured): a click in the very
            # middle of 11 notes 14 to 19 px wide
            # edited none (2026-11-08); boxed, they had no sound.
            if x1 - x0 < 16 * s:
                point = (int(round((x0 + x1) / 2.0)), dy)
            else:
                point = (int(round(min(max(mid, x0 + 8 * s), x1 - 8 * s))), dy)
            if step[0] == "select" and self._hold_for(note):
                # Heard: at its loudest part, not its middle (navmodel.loudest_x).
                lx = navmodel.loudest_x(raw, left, top, width, 2 * height + 1, x0, x1, dy, height, 8 * s)
                if lx is not None:
                    ly = navmodel.note_centre_at(raw, left, top, width, 2 * height + 1, lx, dy, height)
                    point = (lx, ly if ly is not None and abs(ly - dy) <= height // 2 else dy)
        else:
            if step[0] == "remove":
                # Shift+Left onto a note too narrow for a Shift+click: a Shift+box
                # only adds (the note stayed, "not selected" said each time,
                # 2026-11-03). All let go of, those left chosen again.
                sel = self.selection
                wanted, at = list(sel.chosen), sel.active
                said = "%s, %s" % (self._name(at, cents=False), self._place(at))
                self._pending = None
                if self.picker.choose_only(hwnd, wanted, at, said):
                    self._finished(hwnd)
                    return
                self._restore()
                self._gen += 1
                self._finished(hwnd)
                ui.message("%s is too short at this zoom, Alt+Z zooms in" % self._name(at, cents=False))
                return
            point = (int(round(mid)), dy)
            box, point = self._box_start(note, point, drawn, axis, y, height, first, last,
                                         shift=step[0] in ("add", "join"))
            if box is None and step[0] == "select":
                # No bare grid next to it: Melodyne's own arrow from a
                # longer note before it.
                self._tiny(hwnd, layout, bar, axis, view, rows, step, gen, began, crowd)
                return
            if box is None and step[0] == "add" and self._hops < 6:
                # Too short to Shift+click (that would be an edit too): the
                # next note on is Shift+clicked instead - Melodyne's
                # Shift+click chooses every note from the anchor to it, this
                # one too (Shift+Right stuck on it, said "too short" again and
                # again, 2026-10-28).
                i = navmodel.index_of(self._list, note)
                j = i + self._dir if i is not None else None
                if j is not None and 0 <= j < len(self._list):
                    nxt = self._list[j]
                    devlog.trace("nav: %s too short to Shift+click: on to %s" % (
                        self._describe(note), self._describe(nxt)))
                    step = ("add", nxt)
                    self._hops += 1
                    self.selection.done(step, self._all)
                    self._mark(gen)
                    actuator.later(0, self._go, hwnd, step, gen, 0, began, crowd)
                    return
            if box is None and step[0] == "remove" and self._hops < 6:
                # Shift+Left back over a note too short to Shift+click: the
                # one beyond it (still on the anchor's side) is clicked, and
                # both come off.
                i = navmodel.index_of(self._list, step[2])
                a = navmodel.index_of(self._list, self.selection.anchor)
                k = i + self._dir if i is not None else None
                if k is not None and a is not None and 0 <= k < len(self._list) and \
                        (k >= a if self._dir < 0 else k <= a):
                    step = ("remove", step[2], self._list[k])
                    self._hops += 1
                    self.selection.done(step, self._all)
                    self._mark(gen)
                    actuator.later(0, self._go, hwnd, step, gen, 0, began, crowd)
                    return
            if box is None:
                # (A Shift+click on it would be an edit too.)
                self._short = note
                self._fail(hwnd, step, "too short to select at this zoom")
                return
        devlog.trace("nav: %s at x %.1f-%.1f row %d, drawn %s: %s %s (%d ms; ruler %d, rows %d)" % (
            self._describe(note), xs, xe, y, drawn, "box from %s to" % (box,) if box else "click", point,
            int((time.time() - began) * 1000),
            int((t_ruler - began) * 1000), int((t_rows - began) * 1000)))
        before = 0
        # (A second click on it - see _check - only on a note long enough.)
        lo_x, hi_x = (x0 + 8 * s, x1 - 8 * s) if drawn is not None else (xs, xe)
        self._spot = (gen, max(xs, lo_x), min(xe, hi_x), y) if box is None else (None, xs, xe, y)
        self._boxed = (gen, box) if box is not None else (None, None)
        self._box_rest = (gen, list(self._box_others)) if box is not None else (None, [])
        kind = step[0]
        shift = kind in ("add", "remove", "join")
        main.editor_focused = True
        self._use_last = False
        self.sync.last = note

        def click():
            # (A plain click on one of several chosen notes keeps them all
            # chosen - Melodyne lets a group be dragged - so crowd: first a
            # click on bare grid, 2026-10-28.)
            if gen != self._gen:
                self._finished(hwnd)
                return
            if main._ruler_sig(layout, bar) != ruler:
                # The view moved since the place was worked out (Melodyne
                # follows the playhead while it plays): worked out again -
                # a click where the note was could land on another's end.
                if tries >= 4:
                    self._fail(hwnd, step, "the view keeps moving")
                    return
                devlog.trace("nav: %s: the view moved, its place again" % self._describe(note))
                actuator.later(60, self._go, hwnd, step, gen, tries + 1, began, False)
                return
            then = lambda: self._check(hwnd, step, gen, before, point, 8, began)
            # The note as it looks before: a note chosen now changes, in any
            # song's colours (crimson alone missed some, and Shift+Right said
            # "not selected" on one short note again and again, 2026-10-28).
            rect = (int(point[0]) - 4, int(point[1]) - 3, 9, 7)
            self._pre_pic = (gen, rect, ocr.raw_capture(*rect))
            hold = self._hold_for(note) if kind == "select" and box is None else 0
            if not self._click(point, shift=shift, on_done=then, box=box, hold=hold):
                self._fail(hwnd, step, "Melodyne is not in front")

        if crowd:
            # (A box keeps the notes chosen before it too, 2026-10-28.)
            self._clear_then(layout, point, click)
        else:
            click()

    def _box_start(self, note, point, drawn, axis, y, height, first, last, shift=False):
        """Where the selection box for a short note begins (navmodel.box_starts),
        bare on the screen all the way to the note's row, and where it ends:
        (start, end), or (None, point) if nowhere."""
        song = self._song
        i = navmodel.index_of(self._all, note)
        if i is None:
            return None, point
        near = self._all[max(0, i - 40):i + 40]
        x, dy = point
        x0, x1 = (drawn[0], drawn[1]) if drawn is not None else (x - 2, x + 2)
        half = height // 2
        found = []
        # With Shift the notes chosen already may be touched by the box (a
        # Shift+box adds them again: no harm); the others must not be.
        inside = [id(n) for n in self.selection.chosen if n is not note] if shift else ()
        for sx, sy in navmodel.box_starts(note, near, lambda t: navmodel.x_of(t, song, axis),
                                          x, x0, x1, y, dy, height, first, last, inside):
            # Bare all along the way, 2 px to each side too: a box drawn 1 px
            # from another note's pitch line (Melodyne draws one down from a
            # note to the next) chose that note as well, and the list knew
            # only the one wanted (8 times in one session, 2026-10-28).
            if sy != dy:
                # Down (up) the column to the note's own row.
                top, count = (sy, dy - half - sy) if sy < dy else (dy + half + 1, sy - dy - half)
                pixels = ocr.colours(sx - 2, top, 5, max(1, count))
            else:
                lo, count = (sx, x0 - sx) if sx < x0 else (x1 + 1, sx - x1)
                pixels = ocr.colours(lo, dy - 2, max(1, count), 5)
            if count >= 3 and navmodel.bare_run(pixels, len(pixels)):
                # Straight down (up) its column, or along its row to `point`.
                found.append(((sx, sy), (sx, dy) if sy != dy else point))
                if len(found) == 4:
                    break
        # The others are tried if the first box takes another note too.
        self._box_others = found[1:]
        return found[0] if found else (None, point)

    def _tiny(self, hwnd, layout, bar, axis, view, rows, step, gen, began, crowd):
        """A note only a few px wide: anywhere on it Melodyne's pointer is
        the length tool, and a click there - in its middle too, with Ctrl
        too - was an edit (an undo step each time, 2026-10-28). Instead a
        longer note shortly before it is clicked in its middle, and
        Melodyne's own Right arrow (which never edits) goes on from there
        until the tool bar shows this note's pitch."""
        note = step[1]
        song, s = self._song, layout.scale
        first, last = self.main._visible
        i = navmodel.index_of(self._all, note)
        helper = None

        def usable(n):
            hx0, hx1 = navmodel.x_of(n.start, song, axis), navmodel.x_of(n.end, song, axis)
            hy = screen.row_of(n.key, rows)
            # (Not one of the same pitch: its name would pass for this note's.)
            if n.key != note.key and hx1 - hx0 >= 20 * s and view[0] + 6 * s <= hx0 and hx1 <= view[1] - 6 * s \
                    and first + 4 <= hy <= last - 4 and abs(note.start - n.start) <= self._song.division * 4:
                return (n, hx0, hx1, hy)
            return None

        # A longer note before it, Melodyne's Right from there; else one after
        # it and Melodyne's Left (none before: "too short to select" was said
        # for a C# 4 with longer notes just after it, 2026-10-28).
        arrow = 0x27
        away = 0                 # how many notes from it to this one
        for j in range(i - 1 if i is not None else -1, max(-1, (i or 0) - 16), -1):
            helper = usable(self._all[j])
            if helper:
                away = i - j
                break
        if helper is None and i is not None:
            arrow = 0x25
            for j in range(i + 1, min(len(self._all), i + 16)):
                helper = usable(self._all[j])
                if helper:
                    away = j - i
                    break
        if helper is None:
            text, cents = self.main.selected_note(layout, bar)
            last = getattr(self.sync, "last", None)
            if cents and navmodel.same_note(screen.note_number(text), cents, note.key) and \
                    last is not None and (last.start, last.key) == (note.start, note.key):
                # (Only the note chosen last: other notes of that pitch passed
                # for it while one of them was chosen.)
                # Chosen already (Melodyne draws marks around a chosen note,
                # so no box found bare grid): "too short to select" was said
                # for the note the edits then changed, 2026-10-28.
                self._learn(note, text, cents)
                self._last_said, self._short = (note, text, cents), None
                self._confirm(gen)
                ui.message("%s, %s" % (screen.spoken_note(text, cents), self._place(note)))
                self._finished(hwnd)
                return
            devlog.trace("nav: %s is too short to click, and no longer note near it" % self._describe(note))
            self._too_short_left(hwnd, note, gen)
            return
        n, hx0, hx1, hy = helper
        point = (navmodel.safe_x(hx0, hx1, 0.5), hy)
        # On its drawn body, as a note clicked for itself: at its row's middle
        # the click fell beside a thin A 2 drawn 5 px lower and chose nothing,
        # and Melodyne's Right from nothing chose the song's first note - the
        # view went to the song's start, "too short" (5 times, 2026-11-16).
        row_px = rows[2]
        left = int(hx0) - 14
        width = max(8, int(hx1) - left + 15)
        raw = ocr.raw_capture(left, hy - row_px, width, 2 * row_px + 1)
        body = navmodel.click_point(raw, left, hy - row_px, width, 2 * row_px + 1, hx0, hx1, hy, row_px) \
            if raw else None
        if body is not None:
            point = body
        devlog.trace("nav: %s is too short to click: from %s at %s with Melodyne's %s" % (
            self._describe(note), self._describe(n), point, "Right" if arrow == 0x27 else "Left"))
        main = self.main
        main.editor_focused = True
        self._use_last = False
        self.sync.last = note
        # (All the way, not to the first note of its pitch: "C 4, bar 13 beat 2"
        # was said with the C 4 before it chosen - its edits would have gone to
        # that one, 2026-11-03.)
        tries = [max(6, away + 2)]
        pressed = [0]
        waited = [0]
        seen = [0]          # looks at the tool bar for the note clicked first
        lists_before = set(winapi.find_windows(main.pid, "GNWindowMenu"))

        def other_open():
            """A list, menu or field opened since this began (Alt+Shift+R...)."""
            from . import temporegion, tempoedit
            if set(winapi.find_windows(main.pid, "GNWindowMenu")) - lists_before:
                return True
            menu = getattr(getattr(main, "app", None), "menu", None)
            return bool(temporegion.state.get("open") or time.time() < tempoedit.typing.get("until", 0.0)
                        or getattr(menu, "is_open", False))

        def look():
            if gen != self._gen:
                self._finished(hwnd)
                return
            text, cents = main.selected_note(layout, bar)
            arrived = pressed[0] >= away and navmodel.same_note(screen.note_number(text), cents, note.key)
            if not arrived and any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10)):
                # Melodyne's Right with the next key's Ctrl down is a move in
                # time: never sent so. Waited for a moment, then given up.
                if waited[0] < 80:
                    waited[0] += 1
                    actuator.later(25, look)
                else:
                    self._too_short_left(hwnd, note, gen)
                return
            if arrived:
                self._learn(note, text, cents)
                self._last_said, self._short = (note, text, cents), None
                words = "%s, %s" % (screen.spoken_note(text, cents), self._place(note))
                if note.velocity < navmodel.FAINT_VELOCITY:
                    words += ", faint"
                self._note_tone(note, cents, sounded=False)   # (Melodyne's own arrow: no sound)
                devlog.trace("nav: said after %d ms" % int((time.time() - began) * 1000))
                self._confirm(gen)
                ui.message(words)
                self._finished(hwnd)
                return
            if winapi.foreground() != hwnd or other_open():
                # Another window, a list or a menu opened meanwhile (Alt+Shift+R,
                # a menu): no arrow may go to it - the arrows went on into the
                # tempo region list, 2026-11-16.
                devlog.trace("nav: %s: Melodyne's arrows stopped, another window is open" % self._describe(note))
                # (Nothing chosen as far as the list knows: an edit key now must
                # not go to the note clicked on the way.)
                self._nothing_chosen(note, gen)
                self._finished(hwnd)
                return
            if pressed[0] == 0 and not navmodel.same_note(screen.note_number(text), cents, n.key):
                # The note clicked first is not chosen (yet): Melodyne's arrow
                # would start from nothing - the song's first note.
                if seen[0] < 3:
                    seen[0] += 1
                    actuator.later(80, look)
                    return
                devlog.trace("nav: %s: %s not chosen first (tool bar %r %r): no arrows of Melodyne's" % (
                    self._describe(note), self._describe(n), text, cents))
                self._too_short_left(hwnd, note, gen)
                return
            if tries[0] <= 0:
                # Melodyne has chosen some other note on the way.
                self._too_short_left(hwnd, note, gen)
                return
            tries[0] -= 1
            pressed[0] += 1
            winapi.press_key(arrow, True)       # Melodyne's Right (Left): the next note in its order
            devlog.trace("nav: %s: Melodyne's %s %d (tool bar before it %r %r)" % (
                self._describe(note), "Right" if arrow == 0x27 else "Left", pressed[0], text, cents))
            actuator.later(110, look)

        def clicked():
            actuator.later(60, look)

        def click():
            if gen != self._gen:
                self._finished(hwnd)
                return
            if not self._click(point, on_done=clicked):
                self._fail(hwnd, step, "Melodyne is not in front")

        if crowd:
            self._clear_then(layout, point, click)
        else:
            click()

    def _after_wheel(self):
        """ms until the wheel just turned has done its work: its notches go
        one by one (30 ms apart) and the editor redraws after the last
        (rows read after 260 ms lay where 30 notches had not yet taken the
        notes, and every click then missed, 2026-10-28)."""
        last = self.main._scroll_from
        notches = abs(last[2]) if last else 6
        return notches * self.main.WHEEL_SPACING + 180

    _last_click = (0.0, -100, -100)

    def _hold_for(self, note):
        """ms a click on the note stays down so that it is heard: Melodyne
        sounds a note while the button is held on it (with its Monitor When
        Editing Blobs on), and the 30 ms of a quick click were too short -
        Left / Right went silent, a note was heard only after a Ctrl+Up and
        a Ctrl+Down (2026-10-29). As long as the note, 250 to 600 ms; 0 with
        "Hear notes when editing" off. The next key lets go at once."""
        from . import options
        if not options.get("note_monitoring") or self._song is None:
            return 0
        seconds = self._song.seconds(note.end) - self._song.seconds(note.start)
        return int(min(600, max(250, seconds * 1000)))

    def _click(self, point, shift=False, on_done=None, box=None, hold=0, waits=0):
        """A quick click on a note (or bare grid), or with `box` (where the
        button goes down) a selection box from there to `point`. Two clicks
        within the double-click time and a few pixels of each other are a
        double click to Windows, which set Melodyne playing (2026-10-28):
        the second one waits until it cannot be."""
        main = self.main
        # The Ctrl of the next key already down: with it the click would be a
        # Ctrl+click, not this choice (a moment's wait, then as it is).
        held = (0x12, 0x11) if shift else (0x12, 0x11, 0x10)
        if waits < 120 and any(winapi.key_down(vk) for vk in held):
            actuator.later(25, self._click, point, shift, on_done, box, hold, waits + 1)
            return True
        when, x, y = self._last_click
        down = box or point
        # Melodyne counts two clicks as a double click (which can split a
        # note) longer and wider apart than Windows' 500 ms and 4 px: a
        # second click 3 px and 570 ms after the first changed something
        # (an undo step appeared), one 10 px from it chose nothing
        # (2026-10-28).
        near = abs(down[0] - x) <= 12 and abs(down[1] - y) <= 12
        wait = 1.0 - (time.time() - when)
        if near and wait > 0:
            actuator.later(int(wait * 1000) + 5, self._click, point, shift, on_done, box, hold)
            return True
        self._last_click = (time.time(), down[0], down[1])
        if box is not None:
            return bool(actuator.sweep(main.pid, box[0], box[1], point[0], point[1], on_done=on_done, shift=shift))
        return bool(actuator.click(main.pid, point[0], point[1], shift=shift, quick=True, on_done=on_done, hold=hold))

    def _clear_then(self, layout, point, then):
        """A click on bare grid near `point` (no note chosen after it), then
        then()."""
        main = self.main
        first, last = main._visible
        # Never above the notes' part: with the Tempo Editor open its area is
        # there, and a click in it changes the tempo map.
        bar = self._editor_bar(layout)
        if bar is None:
            then()
            return
        grid = main._grid_span(layout, bar)
        if grid[0] is not None:
            first = max(first, grid[0] + 4)
        if grid[1] is not None:
            last = min(last, grid[1] - 4)
        view = self._view(layout, bar)
        top = max(first, point[1] - 60)
        bottom = min(last, point[1] + 60)
        left = max(view[0], point[0] - 120)
        width = 240
        spot = None
        if bottom - top > 12:
            raw = ocr.raw_capture(left, top, width, bottom - top)
            # Not right next to the note: the click on it after this one
            # was taken for a double click (10 px away; nothing chosen,
            # 2026-10-28).
            spot = navmodel.empty_spot(raw, left, top, width, bottom - top, point, away=30) if raw else None
        if spot is None and last - first > 12 and view[1] - view[0] > 40:
            # None near it (the Tempo Editor open: the notes' part is short
            # and full - "E 4, still selected" for every Escape, 2026-11-15):
            # anywhere in the notes' part in view.
            width = view[1] - view[0]
            raw = ocr.raw_capture(view[0], first, width, last - first)
            spot = navmodel.empty_spot(raw, view[0], first, width, last - first, point, away=30) if raw else None
        devlog.trace("nav: letting go of the chosen notes: click on bare grid at %s (rows %s-%s, grid %s)"
                     % (spot, first, last, grid))
        # A press 100 ms after it was lost (nothing chosen) - 300 ms after,
        # it chose (2026-10-28).
        if spot is None or not self._click(spot, on_done=lambda: actuator.later(350, then)):
            then()

    _drag = None             # the last drag of the thumb: (view centre s before, px, px per second of the view)
    _drag_scale = None       # (px per second of the view, seconds the view moves per px of the thumb), learnt

    def _learn_drag(self, axis, view):
        """After a drag of the thumb (_page_to): how far the view moved for
        it, kept for the next drag at this zoom."""
        drag, self._drag = self._drag, None
        if drag is None or axis is None:
            return
        a, k, _w = axis
        before, px, k_then = drag
        now = ((view[0] + view[1]) / 2.0 - a) / k
        if abs(px) >= 3 and abs(k - k_then) < 0.02 * k_then and abs(now - before) > 0.01:
            self._drag_scale = (k_then, (now - before) / px)
            devlog.trace("nav: the thumb moved the view %.3f s per px" % self._drag_scale[1])

    def _page_to(self, layout, bar, axis, view, note):
        """The editor's scroll bar's thumb dragged as far as the note is from
        the view's middle. (A click beside the thumb centres the view there -
        but zoomed in Melodyne keeps the thumb 47 px wide for 3 bars of 60, so
        places on the bar are not times; the view overshot the note to bar 23,
        9, 27, 4, and a click just beside the thumb moved nothing: "could not
        be brought into view", 2026-10-29.) How far a px of the thumb moves the
        view is learnt from each drag (_learn_drag); the first one at a zoom
        goes by the bar's size."""
        main = self.main
        strip = main._overview_strip(layout, bar, view, loose=True)
        if strip is None:
            return False
        a, k, _w = axis
        hl, hr = strip["thumb"]
        tl, tr = strip["track"]
        _top, floor = main._grid_span(layout, bar)
        # Only the editor's own scroll bar, just under the notes: a thumb as
        # wide as the bar, or a bar elsewhere, is something else (clicks
        # there once ended with Melodyne playing, 2026-10-28).
        if hr - hl > 0.9 * (tr - tl) or floor is None or not floor - 4 <= strip["y"] <= floor + 30:
            devlog.trace("nav: no scroll bar to page with: thumb %s of %s at y %d (grid ends %s)" % (
                (hl, hr), (tl, tr), strip["y"], floor))
            return False
        t_left, t_right = (view[0] - a) / k, (view[1] - a) / k
        if t_right <= t_left:
            return False
        middle = (t_left + t_right) / 2.0
        want = self._song.seconds(note.start)
        # The thumb's free way along the bar is the song less the view.
        length = self._song.seconds(max(n.end for n in self._song.notes)) if self._song.notes else 0.0
        room = (tr - tl) - (hr - hl)
        per_px = max(length - (t_right - t_left), t_right - t_left) / float(max(room, 1))
        learnt = self._drag_scale
        # (Learnt only when near what the bar's size says: a drag that met
        # the song's end taught 0.043 for 0.171, 2026-10-29.)
        if learnt is not None and abs(learnt[0] - k) < 0.02 * k and 0.5 * per_px <= learnt[1] <= 2 * per_px:
            per_px = learnt[1]
        px = (want - middle) / per_px
        px = max(tl + 2 - hl, min(tr - 2 - hr, px))      # the thumb stays on the bar
        if abs(px) < 1:
            devlog.trace("nav: paging: the thumb cannot go further")
            return False
        if self._paged == (hl, hr, int(round(px))):
            devlog.trace("nav: paging changed nothing")
            return False
        self._paged = (hl, hr, int(round(px)))
        x0 = int(round((hl + hr) / 2.0))
        x1 = int(round(x0 + px))
        y = strip["y"]
        self._drag = (middle, x1 - x0, k)
        main._last_page = time.time()
        devlog.trace("nav: paging, thumb %s dragged %+d px (%.3f s per px)" % ((hl, hr), x1 - x0, per_px))
        return bool(actuator.sweep(main.pid, x0, y, x1, y))

    def _wheel_for_names(self, layout, bar, tries):
        """No pitch name with an octave in view: a few rows up, then down."""
        main = self.main
        x = (bar[0] + main._editor_right(layout)) // 2
        first, last = main._visible
        row_px = 14 * layout.scale
        notches = max(2, int(round(6 * row_px / (main._notch_px or row_px))))
        notches = notches if tries % 2 == 0 else -2 * notches
        main._scroll_from = (None, 0, notches)
        return bool(actuator.wheel(main.pid, x, (first + last) // 2 or bar[1] + int(150 * layout.scale),
                                   notches, spacing=main.WHEEL_SPACING))

    # -- checking and saying ----------------------------------------------

    def _check(self, hwnd, step, gen, before, point, tries, began):
        from .mainwin import Layout
        if gen != self._gen:
            self._finished(hwnd)       # a later key: its note is clicked next
            return
        main = self.main
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            self._finished(hwnd)
            return
        kind, note = step[0], step[1]
        text, cents = main.selected_note(layout, bar)
        mode = self.params.mode
        if kind == "select" and mode:
            # The Amplitude or Formant Tool on: the tool bar shows its value,
            # not the note's name (noteparams). The note is the list's.
            value = main.param_text(layout, bar)
            if value in (None, "", "-") and tries > 1:
                actuator.later(30, self._check, hwnd, step, gen, before, point, tries - 1, began)
                return
            self._skips = 0
            self._last_said, self._short = None, None
            words = "%s, %s" % (self._name(note, cents=False), self._place(note))
            if value and value != "-":
                words += ", " + self.params.spoken(value)
        elif kind == "select":
            # Several notes of one pitch show their name and cents "-".
            several = (text or "").strip() == "-" or (cents or "").strip() == "-"
            number = screen.note_number(text)
            right = not several and navmodel.same_note(number, cents, note.key)
            if not right and tries > 1:
                actuator.later(30, self._check, hwnd, step, gen, before, point, tries - 1, began)
                return
            # (Another note, by its place: after an export the same note is a new
            # object - chosen again after a zoom, D 4 was taken for one under
            # itself and left out of the arrows for good, 2026-11-06.)
            said_note = self._last_said[0] if self._last_said is not None else None
            echo = right and said_note is not None and \
                (said_note.start, said_note.key) != (note.start, note.key) \
                and self._last_said[1:] == (text, cents)
            if echo and self._retried == gen:
                # Clicked twice, Melodyne still gives the note before: this
                # one is hidden under it.
                self._hidden_note(hwnd, note, gen)
                return
            if echo and self._retried != gen and self._spot[0] == gen:
                # The very name and cents of the note before, for another
                # note: two notes drawn on one spot, and the click took the
                # other one (A 3 +57 twice, 2026-10-28). Once more, further in.
                self._retried = gen
                _g, xs, xe, y = self._spot
                again = (int(round(xs + 0.7 * (xe - xs))), point[1])
                devlog.trace("nav: %s: the same as the note before, clicking again at %s" % (
                    self._describe(note), again))
                self._click(again, on_done=lambda: self._check(hwnd, step, gen, before, again, 8, began))
                return
            if not right and not several and number is None and self._retried != gen and self._spot[0] == gen:
                # Nothing chosen: the click missed the note's body. Once
                # more, in the middle of its start.
                self._retried = gen
                _g, xs, xe, y = self._spot
                again = (int(round(xs + 0.3 * (xe - xs))), y)
                devlog.trace("nav: %s: nothing chosen, clicking again at %s" % (self._describe(note), again))
                self._click(again, on_done=lambda: self._check(hwnd, step, gen, before, again, 8, began))
                return
            if several and self._spot[0] != gen and not self._crimson(point):
                # "-" is also the tool bar's "nothing chosen": the box chose
                # nothing (its note shows no selected crimson).
                several = False
            if not right and not several and number is None and self._retried != gen and self._boxed[0] == gen:
                # The box chose nothing: drawn once more (after the double
                # click time, by _click).
                self._retried = gen
                rest = self._box_rest[1] if self._box_rest[0] == gen else []
                if rest:
                    # Another way into it, not the same box once more: that
                    # one waited out the double click time and chose nothing
                    # again - the note never said (2026-10-29).
                    box, point = rest.pop(0)
                    self._boxed = (gen, box)
                else:
                    box = self._boxed[1]
                devlog.trace("nav: %s: nothing chosen, the box again from %s" % (self._describe(note), box))
                self._click(point, box=box, on_done=lambda: self._check(hwnd, step, gen, before, point, 8, began))
                return
            if several and self._spot[0] != gen and self._looked_again != gen:
                # A box's "-" may be Melodyne not done yet: read once more.
                # ("F 4, with other notes selected", and Delete took F 4 alone,
                # 2026-11-03.)
                self._looked_again = gen
                actuator.later(250, self._check, hwnd, step, gen, before, point, 4, began)
                return
            rest = self._box_rest[1] if self._box_rest[0] == gen and self._spot[0] != gen else []
            if several and rest:
                # The box took another note too (Melodyne counts a note's
                # tail and pitch line past its drawn end, 2026-10-28): all let
                # go, and a box from another side of it.
                nbox, npoint = rest.pop(0)
                devlog.trace("nav: %s: the box took more notes, again from %s" % (self._describe(note), nbox))
                self._boxed = (gen, nbox)
                self._clear_then(layout, npoint, lambda: self._click(
                    npoint, box=nbox, on_done=lambda: self._check(hwnd, step, gen, before, npoint, 8, began)))
                return
            if several and self._cleared != gen:
                devlog.trace("nav: %s: several chosen after a plain click (%r %r) at %s" % (
                    self._describe(note), text, cents, point))
                devlog.picture("several", int(point[0]) - 60, int(point[1]) - 40, 120, 80)
                # Still several chosen (chosen another way, Ctrl+A...): let
                # go of all, then the note again.
                self._cleared = gen
                if self._spot[0] != gen:
                    # A short note (chosen with a box): never clicked - the
                    # note itself is said, with the others chosen too.
                    words = "%s, %s, with other notes selected" % (
                        self._name(note, cents=False), self._place(note))
                    # Kept in mind: edits now go to more notes than the list
                    # holds chosen ("no note selected" was said for Ctrl+Up,
                    # and they moved, 2026-10-28).
                    self._extra = True
                    self._confirm(gen)
                    ui.message(words)
                    self._finished(hwnd)
                    return
                self._clear_then(layout, point, lambda: self._click(
                    point,
                    on_done=lambda: self._check(hwnd, step, gen, before, point, 8, began)))
                return
            if not right:
                self._mismatch(hwnd, layout, bar, step, text, cents, gen)
                return
            self._skips = 0
            self._learn(note, text, cents)
            self._last_said, self._short = (note, text, cents), None
            words = "%s, %s" % (screen.spoken_note(text, cents), self._place(note))
            # (Clicked: Melodyne sounds it while the button is held; a box does not.)
            self._note_tone(note, cents, sounded=self._spot[0] == gen)
            if note.velocity < navmodel.FAINT_VELOCITY:
                words += ", faint"
            if options.get("skip_faint") != self._skip_faint:
                self._song = None       # the list is made again with the new choice next time
            if options.get("say_number"):
                i = navmodel.index_of(self._list, note)
                if i is not None:
                    words += ", note %d of %d" % (i + 1, len(self._list))
        else:
            # The tool bar shows "-" for several notes and the name for one
            # (a thin note has no crimson body to see the choice by).
            count = len(self.selection.chosen)
            shown = screen.note_number(text)
            several = (text or "").strip() == "-" or (cents or "").strip() == "-"
            if several and shown is not None:
                shown = None     # notes of one pitch: their name, cents "-" (2026-10-28)
            if count > 1:
                # (The note added must show chosen itself too: "-" was there
                # before it, with several chosen already.)
                right = several and (kind == "remove" or self._crimson(point) or self._changed_at(gen))
            else:
                only = self.selection.chosen[0] if self.selection.chosen else None
                right = only is not None and shown == only.key
            if mode:
                # (The tool bar has no names, and notes of one value show it,
                # no "-".)
                right, shown = True, None
            if not right and tries > 1:
                actuator.later(30, self._check, hwnd, step, gen, before, point, tries - 1, began)
                return
            if not right:
                devlog.trace("nav: %s not seen: the tool bar shows %r" % (kind, text))
                if shown is not None:
                    # Melodyne has one note chosen: that is said, and the
                    # list starts again from it.
                    self._mismatch(hwnd, layout, bar, ("select", self.selection.active or note), text, cents, gen)
                    return
            if shown is not None:
                # One note left chosen: the tool bar names it again.
                self._learn(self.selection.active, text, cents)
            if not right and kind == "add" and self._hops < 6 and gen == self._gen:
                # Not seen chosen: on to the note after it - its Shift+click
                # takes this one in too (Shift+Right stuck on one short note,
                # 2026-10-28).
                i = navmodel.index_of(self._list, note)
                j = i + self._dir if i is not None else None
                if j is not None and 0 <= j < len(self._list):
                    nxt = self._list[j]
                    devlog.trace("nav: %s not seen chosen: on to %s" % (self._describe(note), self._describe(nxt)))
                    self._hops += 1
                    self.selection.done(("add", nxt), self._all)
                    self._mark(gen)
                    actuator.later(0, self._go, hwnd, ("add", nxt), gen, 0, began, False)
                    return
            if not right:
                # (Shift+box or Shift+click not seen done: the choice before.)
                self._restore()
                self._pending = None
                self._gen += 1
                ui.message("%s, %s, not selected" % (self._name(note, cents=False), self._place(note)))
                self._finished(hwnd)
                return
            if kind in ("add", "join"):
                words = "%s, %s, selected, %s" % (self._name(note), self._place(note), self._count(count))
            else:
                words = "unselected %s, %s" % (self._name(note), self._count(count))
                span = self.selection.span()
                if count > 1 and span:
                    words += ", %s to %s" % (self._name(span[0], cents=False), self._name(span[1], cents=False))
        devlog.trace("nav: said after %d ms" % int((time.time() - began) * 1000))
        self._confirm(gen)
        self._extra = False
        if self._quiet != gen:
            ui.message(words)
        self._finished(hwnd)

    def _hidden_note(self, hwnd, note, gen, lasting=True):
        """`note` cannot be chosen: Melodyne's export lists it, but on the
        screen it lies under another note, and a click there takes that one
        (a G 3 with a "G# 3" under it, Shift+H did not reach it either,
        2026-10-28; Melodyne's own arrows pass over such notes too). It is
        left out of the list from now on and the key goes on to the next
        note, so the arrows never go round in a circle."""
        devlog.trace("nav: %s is hidden under another note: %s" % (
            self._describe(note), "left out" if lasting else "passed over this time"))
        if lasting:
            if not self.sync.stale:
                # (With an export out of date the miss may be the list's
                # own: passed over this once, not forever.)
                self._hidden.add((note.start, note.key))
            self._list = [n for n in self._list if n is not note]
        # (A note a box missed stays: the box may have touched the other
        # one, 2026-10-28.)
        self._passed.add(id(note))
        if gen != self._gen:
            self._finished(hwnd)       # a later key goes on from its own place
            return
        self._skips += 1
        if self._skips > 6:
            self._skips = 0
            ui.message("notes here cannot be selected")
            self._finished(hwnd)
            return
        if self._vertical is not None and self._vertical[0] is not None:
            # Up / Down: the next note above (below) instead; with none, the
            # note it came from is chosen again, without a word.
            origin, up = self._vertical
            if self._back and self._back[-1][1] is note:
                self._back.pop()
            rest = [n for n in self._list if id(n) not in self._passed]
            target = navmodel.neighbour(rest, origin, up, self._song.division * 2)
            if target is not None:
                self._back.append((origin, target, up))
                step = ("select", target)
            else:
                ui.message("no note above" if up else "no note below")
                step = ("select", origin)
            self.selection.done(step, self._all)
            self._gen += 1
            if target is None:
                self._quiet = self._gen
            self._go(hwnd, step, self._gen, 0, time.time())
            return
        # On from the hidden note's place: the next one in the same direction
        # (notes starting at the same moment too: a jump by start time alone
        # passed over them, 2026-10-28).
        self.selection.done(("select", note))
        step = self.selection.plan(self._list, self._dir, False)
        if step is None or step[0] == "edge":
            ui.message("last note" if self._dir > 0 else "first note")
            self._finished(hwnd)
            return
        self.selection.done(step, self._all)
        self._gen += 1
        self._go(hwnd, step, self._gen, 0, time.time())

    _looked_again = None     # the key whose "several" was read a second time

    def _too_short_left(self, hwnd, note, gen):
        """The note could not be chosen: said, and nothing left chosen in
        Melodyne. (The note its arrows came to stayed chosen, unsaid: Delete
        after "too short to select" took a note at the song's end, 2026-11-03.)
        The arrows go on from this note's place. `gen`: the key it was for."""
        self._short = note          # for Alt+Z
        ui.message("%s, %s, too short to select at this zoom" % (self._name(note, cents=False), self._place(note)))

        def done(*_args):
            self._nothing_chosen(note, gen)
            self._finished(hwnd)

        # (With the list's choice as it is, the note: always a click on bare
        # grid, whatever Melodyne has chosen.)
        self.let_go_quietly(hwnd, done, done)

    def _nothing_chosen(self, note, gen):
        """Key `gen` chose nothing (its `note` was not got)."""
        self._drop_choice([note], gen)

    def _drop_choice(self, notes, gen):
        """Nothing chosen in Melodyne now, as of key `gen`. The list's choice
        moves with every key as it is pressed: if keys came meanwhile (arrows
        pressed fast), their choice stands, only without `notes`. (Cleared, the
        next note was said chosen and Alt+J said "select one note first",
        2026-11-06.)"""
        sel = self.selection
        if gen == self._gen:
            sel.chosen = []
            sel.kept = []
            self._all_chosen = False
            self._extra = False
            self._confirm()
            return
        gone = set(id(n) for n in notes)
        keep = lambda ns: [n for n in (ns or []) if id(n) not in gone]
        sel.chosen = keep(sel.chosen)
        sel.kept = keep(sel.kept)
        self._after = {g: (a, b, keep(c)) for g, (a, b, c) in self._after.items()}
        anchor, active, chosen = self._confirmed
        self._confirmed = (anchor, active, keep(chosen))

    def _by_arrows(self, hwnd, layout, bar, step, gen):
        """_tiny for a note the mouse did not get. False if the view is not read."""
        marks = []
        self.main.with_ruler(layout, bar, marks.extend)
        inner = marks[1:-1] if len(marks) >= 4 else marks
        axis = navmodel.time_axis(inner, self._song, self.sync.offset)
        rows = self.main.pitch_rows(layout, bar)
        if axis is None or rows is None:
            return False
        devlog.trace("nav: %s: not by the mouse, by Melodyne's arrows" % self._describe(step[1]))
        self._tiny(hwnd, layout, bar, axis, self._view(layout, bar), rows, step, gen, time.time(), False)
        return True

    def _mismatch(self, hwnd, layout, bar, step, text, cents, gen):
        """Melodyne chose another note than the one clicked (two notes drawn
        on one spot): the wanted one is hidden under the one Melodyne shows."""
        note = step[1]
        number = screen.note_number(text)
        devlog.trace("nav: wanted %s, the tool bar shows %r %r" % (self._describe(note), text, cents))
        if number is None:
            # A click and a box that chose nothing, on a note 20 px wide with
            # little sound at that spot ("A 3, not selected", each time it was
            # come to, 2026-11-03): Melodyne's own arrow still reaches it.
            if step[0] == "select" and self._by_arrows(hwnd, layout, bar, step, gen):
                return
            # Nothing chosen (or the tool bar not read): the place in the
            # list stays, so the next arrow goes on from this note.
            left, top, _w, _h = self.main._note_rects(layout, bar)[0]
            devlog.picture("toolbar", left - 10, top - 4, 180, 26)
            if step[0] == "select":
                self._nothing_chosen(note, gen)  # nothing chosen counts
            else:
                self._restore()                 # Shift: the choice before
                self._pending = None
                self._gen += 1
            ui.message("%s, %s, not selected" % (self._name(note, cents=False), self._place(note)))
            self._finished(hwnd)
            return
        window = self._song.division * 2
        near = [n for n in self._list if navmodel.same_note(number, cents, n.key)
                and abs(n.start - note.start) <= window]
        if near and step[0] == "select":
            # Another note took the click: the wanted one lies under it. On
            # to the next one in the list (taking the other note's place
            # instead went round in a circle when it was behind - G 3 again
            # and again - and passed over notes when it was ahead,
            # 2026-10-28).
            self._hidden_note(hwnd, note, gen, lasting=self._spot[0] == gen)
            return
        if near:
            other = min(near, key=lambda n: abs(n.start - note.start))
            self.selection.done(("select", other))
            self._confirm()
            self.sync.last = other
            self._learn(other, text, cents)
            ui.message("%s, %s" % (screen.spoken_note(text, cents), self._place(other)))
            self._finished(hwnd)
            return
        self.selection.clear()
        self._confirm()
        ui.message(screen.spoken_note(text, cents))
        self._finished(hwnd)

    def _fail(self, hwnd, step, why):
        devlog.trace("nav: %s: %s" % (self._describe(step[1]), why))
        if step[0] == "select":
            # The arrows go on past it (put back on the note before, the
            # next Right came to this one again and again, 2026-10-28);
            # nothing counts as chosen by the list (Melodyne's choice is
            # what it was - edits go Melodyne's own way, by its tool bar).
            self.selection.done(("select", step[1]))
            self.selection.chosen = []
            self._extra = False
            self._confirm()
        else:
            # Melodyne's choice is as after the last key seen done; keys
            # pressed since are dropped (they went on from a note never
            # chosen).
            self._restore()
        self._pending = None
        self._gen += 1
        self._finished(hwnd)
        # Said from the list, plainly marked: Melodyne's choice is unchanged.
        if "into view" in why:
            # The Tempo Editor open above the notes leaves them too little
            # room (a Down said only this, 2026-11-08): said what to do.
            from . import tempo
            if tempo.editor_open(hwnd):
                why += ". The Tempo Editor is open: close it (Tempo options, Edit Tempo) to move by notes"
        ui.message("%s, %s, not selected: %s" % (self._name(step[1], cents=False), self._place(step[1]), why))

    def edit_tone(self, text, cents):
        """After Ctrl+Up / Down or Ctrl+Shift+Up / Down on one note: its new
        pitch as the tool bar shows it, as the tone setting says (Melodyne
        sounds the edit with note monitoring on). None for several notes
        (2026-11-08)."""
        if len(self.selection.chosen) > 1 or self._extra or self._all_chosen:
            return
        key = screen.note_number(text)
        if key is None:
            return
        chosen = self.selection.chosen
        self._note_tone(chosen[0] if chosen else None, cents, True, key=key)

    def _note_tone(self, note, cents, sounded, key=None):
        """A short tone of the note's pitch (with its cents), as chosen in the
        settings: for every note, or only for a note Melodyne did not sound -
        too short at this zoom to be clicked (chosen with a box or Melodyne's
        own arrow; only a held click sounds a note), or any note with note
        monitoring off (Alt+Shift+A), so that the tone alone is heard
        (2026-11-08). `sounded`: chosen by a click, or edited. `key`: the
        pitch the tool bar shows (else the note's in the list)."""
        if note is None and key is None:
            return
        mode = options.tone_mode()
        if mode == "off":
            return
        if mode == "silent" and sounded and options.get("note_monitoring"):
            return
        import re
        import tones
        found = re.search(r"[-+]?\d+", cents or "")
        if found is None:
            # (Cents not read: a tone without them would sound in tune when the
            # note is not - none at all, for tuning by ear.)
            devlog.trace("tone: %s, cents not read: none" % (self._describe(note) if note else key))
            return
        offset = int(found.group())
        if key is None:
            key = note.key
        hz = 440.0 * 2 ** ((key - 69 + offset / 100.0) / 12.0)
        ms = 200
        if self._song is not None and note is not None:
            ms = int(min(400, max(120, (self._song.seconds(note.end) - self._song.seconds(note.start)) * 1000)))
        devlog.trace("tone: %s at %.1f Hz, %d ms" % (self._describe(note) if note else key, hz, ms))
        try:
            tones.beep(hz, ms)
        except Exception:
            devlog.trace("tone: not played")

    def _learn(self, note, text, cents):
        if note is None:
            return
        if "b" in (text or "")[1:2]:
            self.flats = self.flats or True     # (a count from the song's key kept)
        elif "#" in (text or ""):
            self.flats = False
        if cents and cents != "-":
            self._cents[(note.start, note.key)] = cents

    def _name(self, note, cents=True):
        words = screen.spoken_note(navmodel.key_name(note.key, self.flats), "")
        known = self._cents.get((note.start, note.key)) if cents else None
        if known:
            words += ", " + known.replace("ct", "cents").strip()
        return words

    def cents_words(self, up):
        """Ctrl+Shift+Up / Down with several chosen: "E flat 4 and 4 more
        notes, nudged up". No number: the tool bar shows none for several, and
        Melodyne's step is not a cent - held, 18 presses moved a note 335
        cents (2026-10-29); "up 1 cent" was made up. One note chosen alone
        says its cents. None if the list does not know what is chosen."""
        chosen = list(self.selection.chosen)
        if len(chosen) < 2 and not self._extra:
            return None
        for note in chosen:
            self._cents.pop((note.start, note.key), None)       # not known any more
        way = "nudged up" if up else "nudged down"
        if self._all_chosen:
            return "all notes, %s" % way
        if self._extra or not chosen:
            return "the selected notes, %s" % way
        last = self.selection.active if self.selection.active in chosen else chosen[-1]
        name = screen.spoken_note(navmodel.key_name(last.key, self.flats), "")
        rest = len(chosen) - 1
        return "%s and %d more note%s, %s" % (name, rest, "" if rest == 1 else "s", way)

    def _place(self, note):
        bar, beat = self._song.bar_beat_heard(note.start)
        words = "bar %d beat %d" % (bar + self.sync.offset, beat)
        if options.get("say_time"):
            # Which part of the song: its time from the start ("1:23").
            words += ", " + screen.clock(self._song.seconds(note.start))
        return words

    @staticmethod
    def _count(count):
        return "1 note" if count == 1 else "%d notes" % count

    def _describe(self, note):
        return "%s@%d" % (navmodel.key_name(note.key), note.start)

    ZOOM_CHOOSE_AGAIN = 40  # notes chosen again after a zoom, one by one, at most
    ZOOM_WIDE = 18          # px a note needs to be chosen with a click (14 measured safe, 2026-11-08)
    ZOOM_STEPS = 12
    ZOOM_FLOOR = 3.0        # bars in view under which Alt+Z takes no further step

    def zoom(self, hwnd, wider):
        """Alt+Z: Melodyne's Zoom In Horizontally (Ctrl+Alt+Right) until the
        note said "too short to select" (else the last note said) is wide
        enough to choose; Alt+Shift+Z: one step out (Ctrl+Alt+Left). Said:
        how many bars the editor shows, and whether the note can be chosen."""
        from .mainwin import Layout
        from . import mshortcuts
        if self.occupied(but=self):
            # (The Note Separation Tool chosen for a moment: notecut.)
            actuator.later(100, self.zoom, hwnd, wider)
            return
        run = getattr(self, "_zoom_run", None)
        if run is not None and time.time() - run["at"] < 8:
            # One zoom at a time: pressed again while one runs, several ran at
            # once - six "zoomed out, 22 bars in view" for one look, the
            # zoom's own checks taking each other's steps for lost keys
            # (2026-10-29). Alt+Shift+Z again is one more step of it, the
            # other way round it comes after it.
            if not wider and not run["wider"]:
                run["more"] += 1
            elif wider != run["wider"]:
                run["next"] = wider
            devlog.trace("zoom: under way, %s" % ("one step more" if not wider and not run["wider"] else "after it"))
            return
        if mshortcuts.state() != "ready":
            # Ctrl+Alt+Right is a fine move in Melodyne's own set - sent, it
            # would have moved notes, not zoomed (a friend's PC, 2026-10-29).
            ui.message("zoom needs Melodyne's zoom keys: close Melodyne once, Melodyne Access sets them up")
            return
        layout = Layout(hwnd)
        bar = self._editor_bar(layout) if layout.ok else None
        if not self.notes() or bar is None:
            ui.message("notes not synced, press Alt+M")
            return
        target = getattr(self, "_short", None)
        if target is None and self._last_said:
            target = self._last_said[0]
        seconds = None
        if target is not None:
            seconds = self._song.seconds(target.end) - self._song.seconds(target.start)

        few = [False]              # under two bar lines in view

        def measure():
            layout = Layout(hwnd)
            bar = self._editor_bar(layout) if layout.ok else None
            if bar is None:
                return None
            marks = []
            self.main.with_ruler(layout, bar, marks.extend)
            if len(marks) < 2:
                few[0] = True
                return None
            if self.sync.offset is None:
                # (Right after a sync the bars are matched to the ruler first.
                # In a steady tempo it cannot tell, and needs not: every count
                # gives the same px a second - "zoom not read" was said, and
                # Alt+Shift+Z advised for nothing, 2026-11-03.)
                self._know_bars(marks, layout, bar)
            inner = marks[1:-1] if len(marks) >= 4 else marks
            offset = self.sync.offset
            if offset is None:
                offset = navmodel.best_offset(inner, self._song, OFFSETS)
            axis = navmodel.time_axis(inner, self._song, offset or 0)
            if axis is None or axis[1] <= 0:
                return None
            view = self._view(layout, bar)
            per_bar = (marks[-1][1] - marks[0][1]) / float(marks[-1][0] - marks[0][0])
            exact = (view[1] - view[0]) / per_bar
            return axis[1], max(1, int(round(exact))), exact

        def wide_enough(k):
            return seconds is not None and k * seconds >= self.ZOOM_WIDE * self.main_scale(hwnd)

        run = {"at": time.time(), "wider": wider, "more": 0, "next": None}
        # A zoom lets go of the chosen notes (let_go_quietly); they are chosen
        # again after it: "too short to cut, Alt+Z zooms in", and Alt+X then had
        # no note; 22 notes chosen one by one were gone, for one short one
        # (2026-11-03). What the list does not know, or too many to be quick
        # with (a note takes about half a second), is let go of, and said.
        chosen_before = list(self.selection.chosen)
        all_before = self._all_chosen
        extra_before = self._extra
        active_before = self.selection.active
        gen_before = self._gen
        short_before = getattr(self, "_short", None)

        def finish():
            if getattr(self, "_zoom_run", None) is not run:
                return
            self._zoom_run = None
            if run["next"] is not None:
                actuator.later(100, self.zoom, hwnd, run["next"])

        def say(found, steps, changed=True):
            finish()
            if found is None:
                # (Let go of all the same: chosen again as they were, or said.)
                ui.message("zoom not read")
                if run.get("let_go") and self._gen == gen_before:
                    if len(chosen_before) == 1 and not (all_before or extra_before):
                        self._queue(hwnd, ("select", chosen_before[0]), time.time())
                    elif chosen_before and not extra_before and not all_before and len(chosen_before) <= self.ZOOM_CHOOSE_AGAIN:
                        self.picker.choose_again(hwnd, chosen_before, active_before)
                    elif all_before or chosen_before or extra_before:
                        ui.message("the selected notes were let go of")
                return
            k, bars = found[:2]
            words = "%s, %d bar%s in view" % ("zoomed in" if wider else "zoomed out", bars, "" if bars == 1 else "s")
            if not changed:
                # Melodyne's view did not change (the key did not reach the
                # Note Editor, or it zooms no further): not "zoomed in"
                # (said so while nothing changed, 2026-10-29).
                words = "zoom unchanged, %d bar%s in view" % (bars, "" if bars == 1 else "s")
            elif wider and steps == 0:
                words = "%d bar%s in view" % (bars, "" if bars == 1 else "s")
            if target is not None:
                ok = wide_enough(k)
                words += ", %s %s" % (self._name(target, cents=False), "can be selected" if ok else "still too short")
            several = all_before or extra_before or len(chosen_before) > 1
            again = run.get("let_go") and several and not extra_before and (
                all_before or len(chosen_before) <= self.ZOOM_CHOOSE_AGAIN)
            if run.get("let_go") and several:
                words += ", choosing them again" if again and not all_before else (
                    "" if again else ", the selected notes were let go of")
            one = chosen_before[0] if run.get("let_go") and len(chosen_before) == 1 and not several else None
            if one is not None and k * (self._song.seconds(one.end) - self._song.seconds(one.start)) < self.ZOOM_WIDE * self.main_scale(hwnd):
                words += ", no note selected now"     # (too short to be chosen again at this zoom)
            ui.message(words)
            if self._gen != gen_before:
                return                 # (a key since: its choice is the one that counts)
            if again:
                if all_before:
                    if winapi.post_fresh_command(hwnd, ("Edit", "Select All")):
                        self.selected_all(hwnd)
                else:
                    self.picker.choose_again(hwnd, chosen_before, active_before)
                return
            # (Or the note said too short: what the zoom was for.)
            # (Only if the keys are still at it: one said long ago is no reason to go back there.)
            note = one or (short_before if wider and not chosen_before and short_before is active_before else None)
            if note is not None:
                wide = k * (self._song.seconds(note.end) - self._song.seconds(note.start)) >= self.ZOOM_WIDE * self.main_scale(hwnd)
                if wide and navmodel.index_of(self._list, note) is not None:
                    self._dir = 1
                    self._skips = 0
                    self._back = []
                    self._vertical = None
                    self._passed = set()
                    self._queue(hwnd, ("select", note), time.time())

        still = [None, 0]          # the ruler's bar lines as last read before a step, times in a row

        def step(left, steps, before, settle=8):
            # Sent once Alt, Ctrl and Shift of Alt+Z are let go, only into Melodyne.
            if any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10)):
                actuator.later(25, step, left, steps, before, settle)
                return
            if winapi.foreground() != hwnd:
                finish()
                return
            if before is not None and settle > 0:
                # Only once the view stands still: the next step sent while
                # Melodyne still drew the last one changed nothing ("no change at
                # step 2", twice, 2026-11-06). Still = the ruler's bar lines where
                # they were 120 ms before (the scale alone was the same while the
                # view still moved, and the step was lost once more).
                layout = Layout(hwnd)
                bar = self._editor_bar(layout) if layout.ok else None
                marks = []
                if bar is not None:
                    self.main.with_ruler(layout, bar, marks.extend)
                # (Twice the same, 240 ms: after a zoom step Melodyne may scroll a
                # little more half a second later, and the next step was lost.)
                same = bool(marks) and marks == still[0]
                still[1] = still[1] + 1 if same else 0
                still[0] = marks
                if still[1] < 2:
                    actuator.later(120, step, left, steps, before, settle - 1)
                    return
            run["at"] = time.time()
            winapi.press_chord((0x11, 0x12), 0x27 if wider else 0x25, extended=True)   # (Ctrl+Alt+Right / Left)
            actuator.later(350, check, left - 1, steps + 1, before)

        def check(left, steps, before, waits=10):
            found = measure()
            if found is None and waits > 0:
                # Mid-redraw, or the ruler shows fewer than two bar lines.
                actuator.later(150, check, left, steps, before, waits - 1)
                return
            if found is None and not wider and steps < 8:
                # Out from too far in: on until the ruler shows two bar lines.
                step(1, steps, None)
                return
            if found is None and wider and steps > 0:
                # Too far in to read the ruler (one bar line in view - a key
                # sent twice did it, 2026-10-28): one step back out.
                devlog.trace("zoom: ruler not read after %d steps, one step out" % steps)
                winapi.press_chord((0x11, 0x12), 0x25, extended=True)
                actuator.later(600, lambda: say(measure(), steps))
                return
            if found is not None and before is not None and abs(found[0] - before[0]) < 0.01 * before[0]:
                if waits > 0:
                    # Not redrawn yet (Alt+Shift+Z said the old "2 bars in
                    # view", 2026-10-28): looked at again.
                    actuator.later(150, check, left, steps, before, waits - 1)
                    return
                if again[0] < 2:
                    # The first key after Alt+M / Alt+Shift+Z was lost now
                    # and then (2026-10-28): sent again - twice, two in a row
                    # were lost after the chosen notes were let go of
                    # ("zoom unchanged", 2026-10-29).
                    again[0] += 1
                    devlog.trace("zoom: no change at step %d, once more" % steps)
                    step(left + 1, steps - 1, before)
                    return
                devlog.trace("zoom: no change at step %d" % steps)
                say(found, steps, changed=first is None or abs(found[0] - first[0]) >= 0.01 * first[0])  # as far as Melodyne goes
                return
            if not wider and found is not None and run["more"] > 0:
                # Alt+Shift+Z pressed again meanwhile: one step further out.
                run["more"] -= 1
                again[0] = 0
                step(1, steps, found)
                return
            if not wider or found is None or wide_enough(found[0]) or left <= 0 or found[2] < self.ZOOM_FLOOR:
                # (Never past two bars in view: the ruler must show two bar
                # lines wherever the view is. "2 bars in view" was 1.4 bars,
                # and scrolled on only bar 22's line was in view - "the ruler
                # was not read" for the notes there, 2026-10-29. A step zooms
                # about 1.5 times: not taken under 3 bars.)
                devlog.trace("zoom: %s after %d steps" % (found, steps))
                say(found, steps)
                return
            step(left, steps, found)

        from keyboardHandler import KeyboardInputGesture
        again = [0]                # zoom keys sent again for one that changed nothing
        first = measure()
        if wider and first is None:
            # Not zoomed further in blind (one bar line in view already?).
            ui.message("zoom not read, Alt+Shift+Z zooms out" if few[0] else "zoom not read")
            return
        if wider and first is not None and (wide_enough(first[0]) or first[2] < self.ZOOM_FLOOR):
            say(first, 0)          # (as far in as is safe: see ZOOM_FLOOR)
            return
        self._zoom_run = run
        main = self.main

        def refused(words):
            finish()
            ui.message(words)

        def go():
            # (A moment after the click that let go of the notes: the key
            # right after it was lost, 2026-10-29.)
            actuator.later(150, step, self.ZOOM_STEPS if wider else 1, 0, first)

        def focused_then_go():
            # Right after Alt+M Melodyne's keys were not on the Note Editor:
            # its zoom keys did nothing, eight times (2026-10-29).
            if main.editor_focused:
                go()
            else:
                main.focus_editor(hwnd, go)

        def start():
            # Nothing chosen first: a zoom key that came without its Alt moved
            # the chosen note (Ctrl+Left is Melodyne's Move Left, 2026-10-29).
            # Clicked once Alt, Ctrl and Shift are let go: a click with the
            # Shift of Alt+Shift+Z still down kept the note chosen, and every
            # Alt+Shift+Z was refused (2026-10-29).
            if getattr(self, "_zoom_run", None) is not run:
                return
            if any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10)):
                run["at"] = time.time()
                actuator.later(25, start)
                return
            if winapi.foreground() != hwnd:
                finish()
                return
            run["let_go"] = True
            self.let_go_quietly(hwnd, focused_then_go, refused)

        start()

    def main_scale(self, hwnd):
        return winapi.dpi_scale(hwnd)

    def vertical(self, hwnd, up, extend=False):
        """Up / Down: the note above or below, chosen from the list as Left /
        Right are (Melodyne's own Up / Down, read off the tool bar, said "no
        note selected" when the keys were not on the notes - after Alt+Tab -
        or several were chosen, 2026-10-28). Up and then Down come back to
        the same note. False if the list cannot help (the old way)."""
        from .mainwin import Layout
        began = time.time()
        notes = self.notes()
        if not notes:
            return False
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            return False
        marks = []
        self.main.with_ruler(layout, bar, marks.extend)
        if not self._know_bars(marks, layout, bar):
            return False
        origin = self.selection.active
        if origin is not None and navmodel.index_of(notes, origin) is None:
            origin = None
        if self._from_head and not extend:
            self._from_head = False
            self._use_last = False
            origin = None
        if extend and origin is not None and origin in self.selection.chosen:
            # Shift+Up / Shift+Down: the note above (below) joins the choice.
            others = [n for n in notes if n not in self.selection.chosen or n is origin]
            target = navmodel.neighbour(others, origin, up, self._song.division * 2)
            if target is None:
                ui.message("no note above" if up else "no note below")
                return True
            self._vertical = None
            self._passed = set()
            self._all_chosen = False
            devlog.trace("nav: join %s" % self._describe(target))
            self._queue(hwnd, ("join", target), began)
            return True
        last = getattr(self.sync, "last", None)
        if origin is None and last is not None and self._use_last:
            # Melodyne's choice as the place search found it (a mouse click...).
            origin = last if navmodel.index_of(notes, last) is not None \
                else navmodel.nearest(notes, last.start, last.key)
            self._back = []
        if origin is None:
            # Nothing chosen with the list: the note at the playhead first.
            step = self._first_step(layout, notes, 1)
            if step is None:
                ui.message("no notes")
                return True
            if step[0] != "select":
                step = ("select", step[1])
            self._back = []
        else:
            back = self._back
            if back and back[-1][1] is origin and back[-1][2] != up:
                target = back.pop()[0]           # Up, then Down: back where it was
            else:
                target = navmodel.neighbour(notes, origin, up, self._song.division * 2)
                if target is None:
                    ui.message("no note above" if up else "no note below")
                    return True
                back.append((origin, target, up))
            step = ("select", target)
        self._vertical = (origin, up)
        self._passed = set()
        self._skips = 0
        self._all_chosen = False
        devlog.trace("nav: %s %s" % ("up" if up else "down", self._describe(step[1])))
        self._queue(hwnd, step, began, vertical=True)
        return True

    _back = []               # [(from, to, up)] the Up / Down moves since the last Left / Right
    _vertical = None         # (origin, up) while an Up / Down is under way
    _quiet = None            # the key (generation) whose note is chosen without a word

    def pitch_key(self, hwnd, gesture, semitones):
        """Ctrl+Up / Ctrl+Down: Melodyne moves the chosen notes a semitone; the
        list follows and the result is said - the note's new name for one,
        how many moved for several (the tool bar's "-" was said as "no note
        selected", 2026-10-28). Said only once the editor shows the change.
        False if the list does not know what is chosen (the old way)."""
        from .mainwin import Layout
        chosen = list(self.selection.chosen)
        if self._song is None or not chosen:
            return False
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            return False
        main = self.main
        everything = self._all_chosen
        old = main.selected_note(layout, bar)
        places = []
        # (One listed, more chosen in Melodyne: as several, count unknown.)
        several = len(chosen) > 1 or self._extra
        who_words = "all notes" if everything else (
            "the selected notes" if self._extra else self._count(len(chosen)))
        if several:
            # Several listed, the tool bar names one: Melodyne has one note
            # chosen - the list is wrong, Melodyne's own way. ("-" agrees
            # with several; the colours of chosen notes differ from song to
            # song, and short notes crowded together showed none, so they
            # are not what decides, 2026-10-28.)
            if screen.note_number(old[0]) is not None and (old[1] or "").strip() != "-":
                devlog.trace("nav: several listed, the tool bar shows one note: the tool bar instead")
                self.forget()
                return False
            return self._pitch_several(hwnd, gesture, semitones, chosen, everything, who_words)
        elif screen.note_number(old[0]) is None:
            self.forget()          # one listed, none shown: Melodyne's own way
            return False
        self._gen += 1
        gen = self._gen
        winapi.send_gesture(gesture)
        way = "up" if semitones > 0 else "down"

        def look(tries):
            if gen != self._gen:
                return
            # Its new name, whatever Melodyne's step was (a semitone, or the
            # next note of the scale with its pitch snap).
            text, cents = main.selected_note(layout, bar)
            number, before = screen.note_number(text), screen.note_number(old[0])
            # Moved when the name or the cents changed: "G 3, -78 cents" went
            # to "G 3, +22 cents" (a semitone up, the name kept) and "nothing
            # moved" was said (2026-10-29).
            done = number is not None and before is not None and (text, cents) != old
            if not done and tries > 1:
                actuator.later(30, look, tries - 1)
                return
            if done:
                semis = navmodel.semitones_between(before, old[1], number, cents)
                self._shift(chosen, semis)
                self._pitch_step(chosen, semis, old, (text, cents))
                self._learn(chosen[0], text, cents)
                self._last_said = (chosen[0], text, cents)
                ui.message(screen.spoken_note(text, cents))
                self.edit_tone(text, cents)
                return
            devlog.trace("nav: Ctrl+%s moved nothing (tool bar %r)" % (way, old))
            ui.message("nothing moved")

        actuator.later(50, look, 30)
        return True

    _burst = None            # Ctrl+Up / Down pressed one after another on the same chosen notes

    def _pitch_several(self, hwnd, gesture, semitones, chosen, everything, who_words):
        """Ctrl+Up / Ctrl+Down with several chosen. Each press is said at once
        ("4 notes, up a semitone": with the chromatic grid Melodyne's step is
        always one); once the keys rest, Melodyne's own export checks the
        whole run and says it when it was more than one press or not as said
        ("B flat 4, down 11 semitones, and 3 more notes"). "Nothing moved"
        only when the export shows so ("4 notes moved up" and a wrong
        "nothing moved" were said, 2026-10-29)."""
        ids = [id(n) for n in chosen]
        burst = self._burst
        if burst is None or burst["ids"] != ids:
            burst = self._burst = {"ids": ids, "chosen": chosen,
                                   "before": [(n.start, n.end, n.key) for n in chosen],
                                   "presses": [], "semitone": self._semitone_grid(hwnd), "hwnd": hwnd}
        self._gen += 1
        gen = burst["gen"] = self._gen
        burst["presses"].append(semitones)
        winapi.send_gesture(gesture)
        way = "up" if semitones > 0 else "down"
        ui.message("%s, %s a semitone" % (who_words, way) if burst["semitone"] else "%s, %s" % (who_words, way))
        actuator.later(700, self._burst_rest, burst, gen, everything, 60)
        return True

    def _semitone_grid(self, hwnd):
        """True if Melodyne moves the pitch a semitone a press: Options > Pitch
        Grid on Chromatic Snap or No Snap (Key Snap goes to the key's next note)."""
        try:
            owner = winapi.root(hwnd) or hwnd
            for name in ("Chromatic Snap", "No Snap"):
                menu, command = winapi.menu_path_item(owner, ("Options", "Pitch Grid", name))
                if menu and winapi.menu_checked(owner, menu, command):
                    return True
        except Exception:
            # (Never in the key's way: a fault here had swallowed Ctrl+Up, 2026-10-29.)
            devlog.trace("nav: the pitch grid not read")
        return False

    def _burst_rest(self, burst, gen, everything, tries):
        if burst.get("gen") != gen:
            return                # pressed again: the last press checks
        if tries > 0 and any(winapi.key_down(vk) for vk in (0x10, 0x11, 0x12)):
            actuator.later(50, self._burst_rest, burst, gen, everything, tries - 1)
            return
        self.sync.check_now(lambda song: self._burst_checked(burst, gen, everything, song))

    def _complete_burst(self, burst, gen, everything, deltas):
        """Melodyne dropped some presses of a run (busy with 526 notes, one of
        two was lost, 2026-10-29): with all presses one way, the export
        showing every moved note moved alike but short of the presses, and
        nothing else done since (no other key, the same notes chosen), the
        missing presses are sent again - once - and the run checked again.
        True if so."""
        presses = burst["presses"]
        if burst.get("resent") or not burst["semitone"] or not presses or \
                any(p != presses[0] for p in presses):
            return False
        if self._gen != gen or [id(n) for n in self.selection.chosen] != burst["ids"]:
            return False          # the user went on: not sent into another choice
        moved = set(d for d in deltas if d)
        if len(moved) > 1:
            return False
        done = moved.pop() if moved else 0
        missing = sum(presses) - done
        if not missing or (missing > 0) != (presses[0] > 0) or abs(missing) > len(presses):
            return False
        hwnd = burst.get("hwnd")
        if not hwnd or winapi.foreground() != (winapi.root(hwnd) or hwnd):
            return False
        burst["resent"] = True
        self._burst = burst
        devlog.trace("nav: Ctrl+Up/Down: %d of %d presses took effect, %d sent again" % (
            abs(done), len(presses), abs(missing)))
        from keyboardHandler import KeyboardInputGesture
        name = "control+%s" % ("upArrow" if presses[0] > 0 else "downArrow")
        left = [abs(missing)]

        def press():
            if burst.get("gen") != gen or self._gen != gen or winapi.foreground() != (winapi.root(hwnd) or hwnd):
                return            # the user went on meanwhile: what came about is checked by their key
            winapi.press_chord((0x11,), 0x26 if presses[0] > 0 else 0x28, extended=True, hold=150)
            left[0] -= 1
            if left[0] > 0:
                actuator.later(450, press)
            else:
                actuator.later(600, lambda: self.sync.check_now(
                    lambda song: self._burst_checked(burst, gen, everything, song)))

        # The Note Editor has Melodyne's keys back first (the check's export took them).
        self.main.focus_editor(hwnd, press)
        return True

    def _burst_checked(self, burst, gen, everything, song, tries=3):
        if burst.get("gen") != gen:
            return                # pressed again meanwhile (the export stopped): that press checks
        if song is None and tries > 1:
            # Stopped by another key (Shift+F12, 2026-10-29): once more.
            actuator.later(300, lambda: self.sync.check_now(
                lambda s: self._burst_checked(burst, gen, everything, s, tries - 1)))
            return
        chosen, before, presses = burst["chosen"], burst["before"], burst["presses"]
        deltas = navmodel.pitch_moves(before, song.notes) if song is not None else []
        if song is not None and self._complete_burst(burst, gen, everything, deltas):
            return                # the presses Melodyne dropped are sent again, then checked
        if self._burst is burst:
            self._burst = None
        known = [d for d in deltas if d is not None]
        from collections import Counter
        devlog.trace("nav: Ctrl+Up/Down %s checked by the export: %s" % (
            presses, dict(Counter(deltas)) if song is not None else "no export"))
        self._all_chosen = everything
        # (Checked: the export is the notes as they are - not stale; marked
        # so, an automatic sync ran again for nothing 3 s later.)
        if not known or len(known) * 2 < len(before):
            # Not checked (the export could not run): the list follows the
            # presses - a semitone each with the chromatic grid.
            self.sync.edited()
            if burst["semitone"]:
                self._shift(chosen, sum(presses))
                self._undo.append(("run", chosen, list(presses)))
                self._redo = []
            else:
                self.forget()
            return
        if not any(known):
            ui.message("nothing moved")
            return
        last = self.selection.active if self.selection.active in chosen else chosen[-1]
        mine = deltas[chosen.index(last)] if last in chosen else None
        moved = [(n, d) for n, d in zip(chosen, deltas) if d]
        if not mine:
            # (The last one stayed - "F 4, and 9 more notes" was said with no
            # amount, 2026-10-29): the latest one that moved is said.
            last, mine = moved[-1]
        moved_count = len(moved)
        cents = self._cents.get((last.start, last.key), "")
        # Each note by its own step (with the scale's snap they differ).
        for n, d in zip(chosen, deltas):
            n.key += mine if d is None else d
        self._list.sort(key=lambda n: (n.start, n.key))
        self._all.sort(key=lambda n: (n.start, n.key))
        self._cents = {(last.start, last.key): cents} if cents else {}
        # The run as one for Ctrl+Z: as many of Melodyne's undo steps as
        # presses that took effect (all of them, or - all one way - as many
        # as semitones moved; else unknown: one step at a time).
        if sum(presses) == mine:
            self._undo.append(("run", chosen, list(presses)))
        elif mine and all(p == presses[0] for p in presses) and abs(mine) <= len(presses):
            self._undo.append(("run", chosen, [presses[0]] * abs(mine)))
        else:
            self._undo.append(None)
        self._redo = []
        if len(presses) == 1 and burst["semitone"] and all(d in (None, presses[0]) for d in deltas):
            return                # said already, as it is
        amount = "a semitone" if abs(mine) == 1 else "%d semitones" % abs(mine)
        words = "%s, %s %s" % (screen.spoken_note(navmodel.key_name(last.key, self.flats), cents),
                               "up" if mine > 0 else "down", amount)
        # How many really moved, by the export ("and 31 more notes" was said
        # when 10 of 32 had moved, 2026-10-29).
        if moved_count < len(chosen):
            words += ", %d of %d notes moved" % (moved_count, len(chosen))
        elif self._extra:
            words += ", and more notes"
        elif moved_count > 1:
            words += ", and %d more note%s" % (moved_count - 1, "" if moved_count == 2 else "s")
        ui.message(words)

    def time_key(self, hwnd, gesture, later):
        """Ctrl+Left / Ctrl+Right: Melodyne moves the chosen notes in time.
        Said once seen: "C 3, moved later", "13 notes, moved earlier" (it was
        "13 notes selected", 2026-10-28). The list's times are out of date
        until the next sync (its places on the screen are still checked
        before every click). False if the list does not know the choice."""
        from .mainwin import Layout
        chosen = list(self.selection.chosen)
        if self._song is None or not chosen:
            return False
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            return False
        places = self._in_view(layout, bar, chosen)
        old = self.main.selected_note(layout, bar)
        if len(chosen) > 1 and screen.note_number(old[0]) is not None and (old[1] or "").strip() != "-":
            # Several listed, one chosen in Melodyne: its own way.
            self.forget()
            return False
        if len(chosen) == 1 and not self._extra and screen.note_number(old[0]) is None:
            self.forget()          # one listed, none shown
            return False
        if not places:
            # None in view: nothing to see the move by - Melodyne's own way.
            return False
        # Around each note, its row a little further each way.
        areas = self._areas(layout, places)
        before = [ocr.raw_capture(*a) for a in areas]
        everything = self._all_chosen
        extra = self._extra
        self._gen += 1
        gen = self._gen
        winapi.send_gesture(gesture)
        self.nudged()
        self.step_edit("time", chosen)
        self._time_unchecked = True
        self.sync.edited()
        way = "later" if later else "earlier"

        old = [(n.start, n.end, n.key) for n in chosen]
        last = self.selection.active if self.selection.active in chosen else chosen[-1]
        base = self.sync.song or self._song          # the song before the key
        count = len(base.notes)

        who = self._name(chosen[0], cents=False) if len(chosen) == 1 and not extra else (
            "all notes" if everything else ("the selected notes" if extra else self._count(len(chosen))))

        def exported(song, done, tries=12):
            # Melodyne's own export says whether and how far ("nothing moved"
            # and "moved later" by the pictures alone were not always so,
            # 2026-10-29).
            if gen != self._gen:
                return
            if song is None and tries > 1:
                # Stopped by a key (Shift+F12, 2026-10-29): again once the keys
                # rest - not given up after three (a key, then Space, and the
                # list kept the notes where they were: the undo after it was
                # said the wrong way round, 2026-10-29).
                actuator.later(300, lambda: self.sync.check_now(lambda s: exported(s, done, tries - 1))
                               if gen == self._gen else None)
                return
            # By the song before and after: a note Melodyne made shorter as it
            # moved it was not found by its length ("C sharp 4, not
            # checked", a friend's PC, 2026-10-29).
            found = navmodel.time_matches_by_song(old, base.notes, song.notes) if song is not None else None
            moves = navmodel.moves_of(old, found)
            devlog.trace("nav: Ctrl+%s checked by the export: %s" % (way, moves))
            unsure, self._time_unsure = self._time_unsure, moves is None
            if moves is None:
                # Not checked: never "nothing moved" unseen (the move itself
                # was said at once).
                ui.message("%s, not checked" % who)
                return
            # The list's times as the export has them (two nudges, right
            # then left: the second was said "nothing moved", 2026-10-29).
            for n, m in zip(chosen, found):
                if m is not None:
                    n.start, n.end = m.start, m.end
            self._list.sort(key=lambda n: (n.start, n.key))
            self._all.sort(key=lambda n: (n.start, n.key))
            self._time_unchecked = False
            known = [m for m in moves if m is not None]
            fewer = count - len(song.notes)
            # (A press that moved nothing is one of Melodyne's undo steps all
            # the same: two such and a nudge took three Ctrl+Z to undo, the
            # notes then exactly as before - 2026-10-29. So every press counts.)
            if not any(known) and not fewer:
                if unsure:
                    # The key before was not checked: as it was at the last check.
                    bar, beat, _f = song.bar_beat(last.start)
                    ui.message("%s, where it was, bar %d beat %d" % (who, bar + self.sync.offset, beat))
                else:
                    ui.message("nothing moved")
                return
            self._time_moved = True
            mine = moves[chosen.index(last)]
            name = self._name(last, cents=False)
            if mine:
                was = old[chosen.index(last)][0]          # (the list has the new start already)
                start = was + mine
                bar, beat, _f = song.bar_beat(start)
                ms = int(round(abs(song.seconds(start) - song.seconds(was)) * 1000))
                words = "%s, %s %d ms, now bar %d beat %d" % (
                    name, "later" if mine > 0 else "earlier", ms, bar + self.sync.offset, beat)
            else:
                words = "%s did not move" % name
            rest = len(chosen) - 1
            if extra:
                words += ", and more notes"
            elif rest:
                words += ", and %d more note%s" % (rest, "" if rest == 1 else "s")
            if fewer > 0:
                # Moved onto its neighbour, Melodyne joined them (seen with the
                # time grid off, 2026-10-29).
                words += ", %d note%s fewer: joined with the next, Ctrl+Z undoes" % (fewer, "" if fewer == 1 else "s")
            ui.message(words)

        def look(tries):
            if gen != self._gen:
                return
            # (A note moved in time changes many pixels; Ctrl+Right that
            # moved nothing - the export unchanged - changed 14 here and there
            # and "moved later" was said, 2026-10-28.)
            done = any(navmodel.pixels_changed(b, ocr.raw_capture(*a), least=60) for a, b in zip(areas, before))
            if not done and tries > 1:
                actuator.later(40, look, tries - 1)
                return
            if done:
                # At once, as a semitone is ("18 notes, up a semitone"): the
                # checked words need the keys to rest and an export - about
                # 4 s, and keys pressed sooner left every move unsaid
                # (2026-10-29). How far, and "nothing moved", only by the export.
                ui.message("%s, %s" % (who, way))
            actuator.later(300, lambda: self.sync.check_now(lambda song: exported(song, done))
                           if gen == self._gen else None)

        # (Up to 1.2 s: with 12 notes Melodyne redrew later than 0.5 s, and
        # "nothing moved" was said for a move made, 2026-10-28.)
        actuator.later(60, look, 30)
        return True

    def time_blind(self, later):
        """Ctrl+Left / Right (with Shift: the nudge) the list could not follow
        - the choice not known to it, the notes out of view: the key goes to
        Melodyne as it is (sent by the caller), and what moved is said by the
        export, the whole song against the one before. Ten such keys on a
        friend's PC were said nothing at all (2026-10-29). Said as time_key
        says it: "A flat 3, later 1 ms, now bar 1 beat 3", "... and 2 more
        notes", "nothing moved" only when the export shows it."""
        base = self.sync.song
        if base is None or self.sync.offset is None:
            return False
        self._gen += 1
        gen = self._gen
        self.sync.edited()
        way = "later" if later else "earlier"

        def exported(song, tries=3):
            if gen != self._gen:
                return
            if song is None and tries > 1:
                actuator.later(300, lambda: self.sync.check_now(lambda s: exported(s, tries - 1))
                               if gen == self._gen else None)
                return
            changes = navmodel.song_time_changes(base.notes, song.notes) if song is not None else None
            devlog.trace("nav: Ctrl+%s (not followed) checked by the export: %s" % (
                way, None if changes is None else [(self._describe(m), d) for m, d in changes[:8]]))
            if changes is None:
                ui.message("moved %s, not checked" % way)
                return
            if not changes:
                ui.message("nothing moved")
                return
            m, ticks = changes[-1] if later else changes[0]
            was = m.start - ticks
            bar, beat, _f = song.bar_beat(m.start)
            ms = int(round(abs(song.seconds(m.start) - song.seconds(max(0, was))) * 1000))
            words = "%s, %s %d ms, now bar %d beat %d" % (
                self._name(m, cents=False), "later" if ticks > 0 else "earlier", ms, bar + self.sync.offset, beat)
            if len(changes) > 1:
                words += ", and %d more note%s" % (len(changes) - 1, "" if len(changes) == 2 else "s")
            ui.message(words)

        actuator.later(360, lambda: self.sync.check_now(exported) if gen == self._gen else None)
        return True

    _time_moved = False      # chosen notes moved in time since the export: their places are near, not exact
    _time_unsure = False     # the last move in time could not be checked by the export
    _extra = False           # Melodyne has more notes chosen than the list holds (a box took one more)
    _hops = 0                # notes too short to Shift+click passed over for the key under way
    _told_sync = False       # "notes not synced" said already
    _box_others = []         # further ways to box the note _box_start found
    _box_rest = (None, [])   # (generation, ways not tried yet) for the note being boxed

    def _areas(self, layout, places):
        """Around each place, wide enough for notes moved in time since the
        export (their exact places are then not known)."""
        s = layout.scale
        grow = int((120 if self._time_moved else 40) * s)
        return [(l - grow, t, w + 2 * grow, h) for _n, (l, t, w, h) in places]

    def _in_view(self, layout, bar, notes, limit=6):
        """Up to `limit` of `notes` drawn in view, by the list's place for
        them: [(note, (left, top, width, height))] - the rectangle of the
        note's row from its start to its end."""
        main = self.main
        if self._song is None or self.sync.offset is None:
            return []
        marks = []
        main.with_ruler(layout, bar, marks.extend)
        inner = marks[1:-1] if len(marks) >= 4 else marks
        axis = navmodel.time_axis(inner, self._song, self.sync.offset)
        rows = main.pitch_rows(layout, bar)
        if axis is None or rows is None:
            return []
        view = self._view(layout, bar)
        first, last = main._visible
        height = rows[2]
        t0 = (view[0] - axis[0]) / axis[1]
        t1 = (view[1] - axis[0]) / axis[1]
        out = []
        for n in notes:
            if not t0 - 30 <= self._song.seconds(n.start) <= t1:
                continue
            xs, xe = navmodel.x_of(n.start, self._song, axis), navmodel.x_of(n.end, self._song, axis)
            y = screen.row_of(n.key, rows)
            if xe - xs < 3 or xs < view[0] or xe > view[1] or not first + height <= y <= last - height:
                continue
            out.append((n, (int(xs), y - height // 2, max(3, int(xe - xs)), height)))
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def _shows_chosen(rect):
        """True if the note in `rect` is drawn in a selected note's crimson."""
        left, top, width, height = rect
        raw = ocr.raw_capture(left, top, width, height)
        return bool(raw) and navmodel.looks_chosen(raw, width, height)

    def _seen_chosen(self, layout, bar, notes):
        """(how many of up to 6 of `notes` in view show as chosen, how many
        were looked at)."""
        places = self._in_view(layout, bar, notes)
        return sum(1 for _n, rect in places if self._shows_chosen(rect)), len(places)

    def chosen_words(self):
        """For the tool bar's "-" after an edit: what the list knows is
        chosen ("3 notes selected"), or None if it does not know."""
        if self._song is None:
            return None
        if self._all_chosen:
            return "all notes selected"
        if self._extra:
            return "several notes selected"
        count = len(self.selection.chosen)
        return "%d notes selected" % count if count > 1 else None

    def selected_all(self, hwnd):
        """Ctrl+A went to Melodyne (Select All): said once the tool bar shows
        that several notes are chosen."""
        from .mainwin import Layout
        self.notes()
        if self._song is not None:
            # The arrows go on from the note they were at (from the last
            # note "last note" was all a Right after Ctrl+A said, 2026-10-28).
            self.selection.chosen = list(self._all)
            self.selection.anchor = self.selection.active
            self._confirm()
        self._all_chosen = True
        count = len(self._song.notes) if self._song is not None else None

        def check(tries):
            layout = Layout(hwnd)
            bar = self._editor_bar(layout)
            text, _cents = self.main.selected_note(layout, bar) if bar else (None, None)
            if (text or "").strip() != "-" and tries > 1:
                actuator.later(40, check, tries - 1)
                return
            ui.message("all notes selected, %d" % count if count else "all notes selected")

        actuator.later(60, check, 8)

    def let_go_quietly(self, hwnd, then, refused):
        """No note chosen before a zoom key goes to Melodyne: its zoom keys
        are Ctrl+Alt+arrows, and one that came without its Alt was Move Left
        - the chosen note went a beat earlier (2026-10-29). then() once
        nothing is chosen (checked as deselect() does); refused(words) if a
        note stays chosen."""
        from .mainwin import Layout
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            refused("zoom not done: the note editor was not found")
            return
        main = self.main
        text, _cents = main.selected_note(layout, bar)
        listed = list(self.selection.chosen)
        gen = self._gen           # (keys pressed while it lets go keep their choice)
        if screen.note_number(text) is None and not listed:
            then()                                # nothing chosen
            return
        main.pitch_rows(layout, bar)
        first, last = main._visible
        view = self._view(layout, bar)
        width, height = view[1] - view[0], last - first
        # Bare grid near the middle; else near two other places: one spot
        # that did not let go was tried again and again - "the selected
        # notes could not be let go of" twice (2026-10-29).
        spots = [(int(view[0] + width * fx), int(first + height * fy)) for fx, fy in
                 ((0.5, 0.5), (0.25, 0.3), (0.75, 0.7))]
        places = self._in_view(layout, bar, listed) if len(listed) > 1 else []
        looks = [(rect, ocr.raw_capture(*rect)) for _n, rect in places]

        def check(attempt, again):
            now, _c = main.selected_note(layout, bar)
            unchanged = looks and not any(navmodel.pixels_changed(raw, ocr.raw_capture(*rect), least=6)
                                          for rect, raw in looks)
            if screen.note_number(now) is not None or (len(listed) > 1 and unchanged and
                                                        self._seen_chosen(layout, bar, listed)[0]):
                if again:
                    # (Melodyne's tool bar a moment behind: read once more.)
                    actuator.later(150, check, attempt, False)
                    return
                if attempt + 1 < len(spots):
                    devlog.trace("zoom: still chosen, bare grid tried elsewhere")
                    self._clear_then(layout, spots[attempt + 1], lambda: actuator.later(80, check, attempt + 1, True))
                    return
                refused("zoom not done: the selected notes could not be let go of")
                return
            active = self.selection.active
            if gen == self._gen:
                self.selection.clear()
                self.selection.active = active    # the arrows go on from there
            self._drop_choice(listed, gen)
            devlog.trace("zoom: the chosen notes let go of first")
            # The click on the grid put Melodyne's keys on the Note Editor.
            main.editor_focused = True
            then()

        self._clear_then(layout, spots[0], lambda: actuator.later(80, check, 0, True))

    def deselect(self, hwnd):
        """Escape in the work area: no note chosen (Melodyne's Escape leaves
        the choice as it is, 2026-10-28): a click on bare grid."""
        from .mainwin import Layout
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            return
        main = self.main
        main.pitch_rows(layout, bar)          # where the rows in view are
        first, last = main._visible
        view = self._view(layout, bar)
        near = (int((view[0] + view[1]) / 2), int((first + last) / 2))
        if self._spot[0] is not None and view[0] <= self._spot[1] <= view[1]:
            near = (int(self._spot[1]), int(self._spot[3]))

        listed = list(self.selection.chosen)
        # How they look before: let go of, they change (their look alone
        # misled in a dense part - "still selected" for notes let go of,
        # 2026-10-28).
        places = self._in_view(layout, bar, listed) if len(listed) > 1 else []
        looks = [(rect, ocr.raw_capture(*rect)) for _n, rect in places]
        gen = self._gen

        def said():
            if gen != self._gen:
                return        # (a key since: its choice and its words count, as in _drop_choice)
            text, _cents = main.selected_note(layout, bar)
            unchanged = looks and not any(navmodel.pixels_changed(raw, ocr.raw_capture(*rect), least=6)
                                          for rect, raw in looks)
            if screen.note_number(text) is None and len(listed) > 1 and unchanged and \
                    self._seen_chosen(layout, bar, listed)[0]:
                # "-" for several still chosen: the click let go of nothing.
                ui.message("%s still selected" % self._count(len(listed)))
                return
            if screen.note_number(text) is None:
                # "-" (or the dash too small to be read): nothing chosen.
                active = self.selection.active
                self.selection.clear()
                self.selection.active = active      # the arrows go on from there
                self._all_chosen = False
                self._extra = False
                self._confirm()
                ui.message("no notes selected")
            else:
                ui.message(screen.spoken_note(text, _cents) + ", still selected")

        self._clear_then(layout, near, lambda: actuator.later(80, said))

    def say_selection(self, hwnd):
        """Alt+S: what is chosen, without moving anything."""
        from .mainwin import Layout
        words = self.summary()
        if words:
            ui.message(words)
            return
        layout = Layout(hwnd)
        bar = self._editor_bar(layout)
        if bar is None:
            return
        text, cents = self.main.selected_note(layout, bar)
        if (text or "").strip() == "-" or (cents or "").strip() == "-":
            ui.message("several notes selected")
        else:
            ui.message(screen.spoken_note(text, cents))

    _all_chosen = False      # Ctrl+A was the last choice
    _skip_faint = False      # as the list was made

    def summary(self):
        """Alt+S: what is chosen, without moving."""
        if self._all_chosen and self._song is not None:
            return "all notes selected, %d" % len(self._song.notes)
        count = len(self.selection.chosen)
        if not count or self._song is None:
            return None
        if count == 1:
            note = self.selection.chosen[0]
            return "%s, %s" % (self._name(note), self._place(note))
        first, last = self.selection.span()
        return "%s, %s %s to %s %s" % (self._count(count), self._name(first, cents=False), self._place(first),
                                       self._name(last, cents=False), self._place(last))
