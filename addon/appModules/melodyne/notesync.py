"""
The notes taken from Melodyne itself: its MIDI export, made by the add-on.

Pictures of the screen tell a note's place well, but not always (a small
window, notes covered, thin quiet notes). Melodyne studio exports every note
with its exact start, and the tempo map, as a MIDI file (File > Export,
Format MIDI). The add-on makes that export itself and reads it (midifile):

  * by itself (option "auto_sync", on by default) after a project is opened
    and after notes were edited - only when the user has paused (no key and
    NVDA silent for "sync_wait" seconds, longer after each interruption),
    nothing plays, and the work area has the focus;
  * at once with Alt+M; Alt+Shift+M turns the automatic sync on or off.

While it runs (about 2.5 s) NVDA says nothing of the windows it opens; any
key the user presses cancels it at once and is then carried out as usual.
The user's own choices in the Export window (format, range) are put back the
next time the user opens it.

Measured 2026-10-22: File > Export opens by its menu command (no menu shown)
in 400 ms; the Save As box takes the name by message (no clipboard, any
keyboard language) and the file is written 2 s after "Export ...".
"""

import os
import tempfile
import time

import ui
from logHandler import log

from . import actuator, devlog, forms, midifile, ocr, prefs, options, screen, winapi, windows

EXPORT_TITLE = "Export"
OFFSETS = range(-16, 17)    # Melodyne's bar numbers less the export's, as tried
FORMATS = ("WAV", "AIFF", "MIDI", "Tempo Map", "Lead Sheet")
RANGES = ("Entire Length", "Cycle Range Only", "Range of Reference Track",
          "Start of Reference Track to End", "Individual Range for Each Track")
MAIN_CLASS = "GNWindowDoc"


class NoteSync:
    def __init__(self, app):
        self.app = app
        self.song = None            # midifile.Song of the last export
        self.stale = True           # the notes changed (or none read yet)
        self.busy = False           # an export is running
        self._aborting = False      # ... and being stopped
        self._quiet_until = 0.0
        self.offset = None          # Melodyne's bar = MIDI bar + offset
        self.sure = False           # ... as the ruler or the start showed it
        self._votes = {}
        # (format, range) the user had chosen, kept across NVDA restarts
        self.restore = tuple(options.get("export_restore")) or None
        self.last_key = time.time()
        self.speech_end = 0.0
        self._backoff = 0
        self._failed_at = 0.0
        self._manual = False
        self._steps = []
        self._timer_alive = True
        self._path = os.path.join(tempfile.gettempdir(), "MelodyneAccess", "notes.mid")
        self._tempo_path = self._path + ".tempo"     # a tempo map written apart (_read_folder)
        self._project_sig = None
        self._register_speech()
        actuator.later(500, self._tick)

    def terminate(self):
        self._timer_alive = False
        try:
            from speech.extensions import filter_speechSequence
            filter_speechSequence.unregister(self._on_speech)
        except Exception:
            pass

    # -- knowing when the user pauses -----------------------------------

    def _register_speech(self):
        try:
            from speech.extensions import filter_speechSequence
            filter_speechSequence.register(self._on_speech)
        except Exception:
            log.debugWarning("Melodyne Access: speech timing unavailable", exc_info=True)

    def _on_speech(self, sequence, *args, **kwargs):
        # When NVDA will have finished speaking, roughly (about 14
        # characters a second at a usual rate).
        chars = sum(len(s) for s in sequence if isinstance(s, str))
        self.speech_end = max(self.speech_end, time.time()) + chars / 14.0
        return sequence

    def hushed(self):
        """True while what Windows says of the export's windows is not said:
        while it runs and a moment after (the main window's focus came after
        the end and was said twice, 2026-10-22)."""
        return self.busy or time.time() < self._quiet_until

    def key_pressed(self, modifier=False):
        """Every key (from the keyboard thread). True if it may go on; a
        modifier alone always may."""
        self.last_key = time.time()
        if self.busy and not modifier:
            actuator.later(0, self.abort, "a key was pressed")
            return False
        return True

    def edited(self):
        """Notes were changed (moved, deleted, a macro, undo)."""
        self.stale = True

    # -- the timer --------------------------------------------------------

    def _tick(self):
        if not self._timer_alive:
            return
        actuator.later(250, self._tick)
        try:
            self._check()
        except Exception:
            log.error("Melodyne Access: note sync check failed", exc_info=True)

    def _check(self):
        # With the automatic sync off the notes are still taken once when
        # there are none yet (after NVDA started, a project opened): without
        # them the note keys went Melodyne's own way, and "several notes
        # selected" came back (2026-10-28). Off means: not again after edits.
        if self.busy or (not options.get("auto_sync") and self.song is not None):
            return
        hwnd = self._main_in_front()
        if not hwnd:
            return
        self._watch_project(hwnd)
        if not self.stale:
            return
        wait = (options.get("sync_wait"), 6, 10)[min(self._backoff, 2)]
        if self.song is None and not self._backoff:
            # No notes yet (a song just opened, NVDA restarted): soon - waiting
            # the full quiet while keys came, the arrows went Melodyne's own
            # way and "place not found" was said (2026-10-29).
            wait = min(wait, self.CHECK_IDLE)
        # Quiet since the last key, NVDA's last words and the last failed try.
        # (With no notes yet other programs' speech is no reason to wait: chat and
        # games spoke all the time, and no sync came in six minutes, 2026-11-04.)
        spoken = self.speech_end if self.song is not None else 0.0
        quiet = time.time() - max(self.last_key, spoken, self._failed_at)
        if quiet < wait or not self._may_start(hwnd) or self.app.main.nav.occupied() or self._tempo_at_work():
            return                # (its windows would take the clicks under way)
        self.run(manual=False)

    def _watch_project(self, hwnd):
        """Another file opened or imported: the notes read before are not its.
        Melodyne lists it first among its recent files (its settings file);
        a picture of the track list changed all the time (meters, highlight)
        and made the add-on export again after every pause (2026-10-22)."""
        from . import settingsfile
        now = time.time()
        if now - getattr(self, "_project_checked", 0.0) < 1.0:
            return
        self._project_checked = now
        mtime = settingsfile.saved_at()
        if mtime == getattr(self, "_settings_mtime", None):
            return
        self._settings_mtime = mtime
        recent = tuple(settingsfile.recent_files()[:1])
        if recent != self._project_sig:
            if self._project_sig is not None:
                devlog.trace("sync: another file was opened: %s" % (recent,))
                self._opened_at = now
                # A project opened: Melodyne's panels as tested again (panels.py).
                actuator.later(2500, self.app.show_panels)
                self.stale = True
                self.song = None
                self.offset = None
                self.sure = False
                self._votes = {}
            self._project_sig = recent

    def _main_in_front(self):
        hwnd = winapi.foreground()
        if hwnd and winapi.class_name(hwnd) == MAIN_CLASS and winapi.thread_and_process(hwnd)[1] == self.app.processID:
            return hwnd
        return 0

    @staticmethod
    def _tempo_at_work():
        """Alt+Shift+B, S, E or R at work, the time signature field or a
        region's list open: an export now (the automatic one, an edit's
        check) would bring its window up in the middle - one began while
        Alt+Shift+B scrolled to its bar (2026-11-16). They wait; the tempo
        actions' own reads (`anywhere`) do not."""
        from . import tempoedit, temporegion
        return tempoedit.working() or bool(temporegion.state.get("open"))

    def _may_start(self, hwnd, manual=False):
        """Nothing else going on: no menu, dialog or Preferences, not playing,
        not typing in a box; automatic syncs only from the work area."""
        import api
        app = self.app
        if winapi.is_minimized(hwnd):
            # Minimized, it still counts as in front, but its Export window
            # does not come up (tried every 3 s, 2026-10-22).
            return False
        if app.menu.is_open or app.dialogs.form is not None or app.windows.form is not None:
            return False
        if app.main.playing:
            return False
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        if field is not None and field.editing:
            return False
        from . import MelodyneMainWindow    # (NVDA's objects are dynamic classes: isinstance)
        if not manual and (field is not None or not isinstance(focus, MelodyneMainWindow)):
            # In a panel - or on an item of one of its lists (the Tempo
            # options' Edit Tempo has no field: an automatic sync began there
            # and its Export window took the focus, 2026-11-08): only Alt+M.
            return False
        return True

    # -- the export -------------------------------------------------------

    _then = None             # told the new song (None if the export failed)

    CHECK_IDLE = 1.5         # seconds without a key before a check's export begins

    _finished_at = 0.0       # when the last export was read

    def finding(self):
        """Melodyne is still finding the notes of a file just opened."""
        if self._few_tries:
            return True
        if self.song is not None or not self._opened_at or time.time() - self._opened_at >= 90:
            return False
        hwnd = self._main_in_front()
        return bool(hwnd) and "*" not in winapi.window_text(winapi.root(hwnd) or hwnd)

    def check_now(self, then, tries=400, asked=None, anywhere=False):
        """A quiet export once the user rests; then(song) after it, then(None)
        if it could not run or was stopped (edits are said by it). Begun only
        after CHECK_IDLE seconds without a key, with Ctrl, Shift and Alt let
        go and no other export running: begun 0.7 s after a key, the export's
        window took the next key - lost, and "nothing moved" said for keys
        that never reached the notes (2026-10-29). Up to 20 s of waiting.
        `anywhere`: also with a panel in focus, as Alt+M."""
        asked = asked or time.time()
        if self._finished_at > asked and not self.stale and self.song is not None and not self.busy:
            # An export read since it was asked for (an automatic one, or
            # another check's) shows the notes as they are: no second export.
            then(self.song)
            return
        if tries > 0 and (self.busy or time.time() - self.last_key < self.CHECK_IDLE or
                          any(winapi.key_down(vk) for vk in (0x12, 0x10, 0x11)) or
                          (not anywhere and self._tempo_at_work())):
            actuator.later(50, self.check_now, then, tries - 1, asked, anywhere)
            return
        if self.busy:
            then(None)
            return
        if self._then is not None:
            self._tell(None)      # (left over from an export that ended another way)
        self._then = then
        self.run(False, anywhere=anywhere)
        if not self.busy and self._then is then:
            self._then = None
            then(None)

    def _tell(self, song):
        then, self._then = self._then, None
        if then is not None:
            then(song)

    def run(self, manual, tries=40, anywhere=False):
        if tries > 0 and any(winapi.key_down(vk) for vk in (0x12, 0x10, 0x11)):
            # Alt of Alt+M let go inside the Export window took the Save
            # box's place (it did not open, 2026-10-22): first let go.
            actuator.later(25, self.run, manual, tries - 1, anywhere)
            return
        hwnd = self._main_in_front()
        if not hwnd:
            if manual:
                ui.message("Melodyne's main window must be in front")
            return
        if self.busy:
            return
        rect = winapi.window_rect(hwnd)
        # (left, top, width, height): off screen, or next to no size.
        off = rect is not None and (rect[0] <= -20000 or rect[2] < 200 or rect[3] < 150)
        if manual and (winapi.is_minimized(hwnd) or off) and tries > 0:
            # Alt+M with Melodyne minimized (it can open so): brought back,
            # then the sync (its Export window cannot be read off screen).
            winapi.maximize_window(hwnd)
            actuator.later(600, self.run, manual, 0)
            return
        if not self._may_start(hwnd, manual or anywhere):
            if manual:
                ui.message("Note sync not possible now: stop playback or close the open window first")
            return
        command = winapi.menu_command(hwnd, 0, "Export")
        if not command:
            if manual:
                ui.message("Note sync failed: no Export command")
            return
        import api
        self._focus_before = api.getFocusObject()
        self.busy = True
        self._manual = manual
        self._main = hwnd
        self._started = time.time()
        if manual:
            ui.message("Syncing notes")
        devlog.trace("sync: start (%s)" % ("Alt+M" if manual else "automatic"))
        try:
            for old in (self._path, self._tempo_path):
                if os.path.exists(old):
                    os.remove(old)
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
        except OSError:
            pass
        winapi.post_command(hwnd, command)
        self._wait(self._export_window, self._configure, 3000, "the Export window did not open")

    def _wait(self, probe, then, ms, failure, every=40):
        """then(result) once probe() gives something, or abort(failure)."""
        deadline = time.time() + ms / 1000.0

        def look():
            if not self.busy or self._aborting:
                return
            found = probe()
            if found:
                then(found)
            elif time.time() > deadline:
                self.abort(failure)
            else:
                actuator.later(every, look)

        actuator.later(every, look)

    def _export_window(self):
        hwnd = winapi.foreground()
        if hwnd and winapi.class_name(hwnd) == "GNWindow" and \
                screen.bare_title(winapi.window_text(hwnd)) == EXPORT_TITLE:
            return hwnd
        return 0

    def export_fields(self, hwnd):
        """Format, Range and Export... of the Export window (windows.WINDOWS)."""
        rect = winapi.client_rect_on_screen(hwnd)
        if not rect:
            return None
        scale = winapi.dpi_scale(hwnd)
        specs = {spec[1]: spec for spec in windows.WINDOWS["Export"][0]}
        fields = {}
        for label in ("Format", "Range", "Export..."):
            kind, _label, r = specs[label][:3]
            fields[label] = forms.Field(kind, label, prefs.to_screen(r, rect[:2], scale))
        forms.Form(self.app.windows, hwnd, "window:Export-sync", "Export", "", list(fields.values()))
        fields["Format"].items = list(FORMATS)
        fields["Range"].items = list(RANGES)
        return fields

    def _configure(self, hwnd):
        self._export = hwnd
        # Melodyne draws the window's contents a moment after it opens.
        actuator.later(250, self._read_choices, hwnd)

    def _read_choices(self, hwnd, tries=14):
        fields = self.export_fields(hwnd)
        if not fields:
            self.abort("the Export window was not found")
            return
        fmt, rng = fields["Format"], fields["Range"]

        def read():
            if not self.busy or self._aborting:
                return
            old = (screen.closest(fmt.value or "", FORMATS), screen.closest(rng.value or "", RANGES))
            devlog.trace("sync: the Export window shows %r %r" % (fmt.value, rng.value))
            if not old[0] and not old[1] and tries > 1:
                # Nothing read yet: Melodyne drew the window's contents more
                # than 1.5 s after it opened (with two songs open), and the
                # choice failed - "the format could not be chosen",
                # 2026-10-28. Read again shortly.
                actuator.later(300, self._read_choices, hwnd, tries - 1)
                return
            if old[0] and old[1] and old != ("MIDI", "Entire Length") and self.restore is None:
                self.restore = old          # put back when the user opens it
                options.put("export_restore", list(old))
            self._choose(fields, old)

        self.app.windows.read_values(fmt.form, [fmt, rng], read)

    def _choose(self, fields, old):
        fmt, rng = fields["Format"], fields["Range"]

        def range_done(ok):
            if not self.busy or self._aborting:
                return
            if not ok:
                self.abort("the range could not be chosen")
                return
            actuator.later(150, self._press_export, fields)

        def format_done(ok):
            if not self.busy or self._aborting:
                return
            if not ok:
                self.abort("the format could not be chosen")
                return
            if old[1] == "Entire Length":
                range_done(True)
            else:
                actuator.later(150, self.app.windows.select_index, rng, 0, range_done)

        if old[0] == "MIDI":
            format_done(True)
        else:
            self.app.windows.select_index(fmt, FORMATS.index("MIDI"), format_done)

    def _press_export(self, fields):
        if not self.busy or self._aborting:
            # (Stopped meanwhile: pressed anyway, Export opened its Save As
            # box after the stop, and the user's keys went into its name
            # field, 2026-10-28.)
            return
        button = fields["Export..."]
        if screen.is_greyed(ocr.luminance(*button.rect)):
            # Melodyne exports no muted track: with every track muted its
            # Export button is off (2026-10-22).
            self.abort("Melodyne's Export button is off; are all tracks muted?")
            return
        x, y = button.center
        if not actuator.click(self.app.processID, x, y):
            self.abort("Melodyne is not in front")
            return
        self._wait(self._save_box, self._save, 4000, "the Save box did not open")

    @staticmethod
    def _save_box():
        hwnd = winapi.foreground()
        return hwnd if hwnd and winapi.class_name(hwnd) == "#32770" else 0

    # -- a project of several tracks: Melodyne asks for a folder ------------
    #
    # With more than one track Melodyne writes one MIDI file per track and
    # asks for a folder ("Browse For Folder"), not a name: the sync stopped
    # there ("the Save box has no name field (window 'Browse For Folder')",
    # on a friend's PC, 2026-10-28). Its own choice of folder is taken, the
    # files written then are found by their time, the vocal track's (or the
    # first) is read, and only those new files are deleted again.

    def _export_folders(self):
        home = os.path.expanduser("~")
        dirs = [os.path.dirname(self._path)]
        try:
            from . import settingsfile
            dirs += [os.path.dirname(p) for p in settingsfile.recent_files()[:3] if p]
        except Exception:
            pass
        dirs += [os.path.join(home, name) for name in ("Desktop", "Documents", "Music", "Downloads")] + [home]
        out = []
        for d in dirs:
            d = os.path.normcase(os.path.abspath(d))
            if d not in out and os.path.isdir(d):
                out.append(d)
        return out

    @staticmethod
    def _midis(dirs):
        found = {}
        for d in dirs:
            try:
                for name in os.listdir(d):
                    if name.lower().endswith(".mid"):
                        path = os.path.join(d, name)
                        found[path] = os.path.getmtime(path)
            except OSError:
                pass
        return found

    def _folder_export(self, box):
        ok = winapi.dialog_item(box, 1)
        if not ok:
            self.abort("the folder box has no OK button")
            return
        self._dirs = self._export_folders()
        self._before = self._midis(self._dirs)
        self._since = time.time() - 1.0
        self._fsizes = None
        self._deep = False
        winapi.click_button(ok)
        self._wait(self._folder_written, self._read_folder, 12000, "the exported files were not found", every=150)

    def _new_midis(self):
        now = self._midis(self._dirs)
        found = sorted(p for p, t in now.items() if t >= self._since and p not in self._before)
        if not found and time.time() - self._since > 4.0 and not getattr(self, "_deep", False):
            # Not in the usual folders after a few seconds (Melodyne's own
            # choice of folder may be elsewhere): once, the folders of the
            # user's own a few levels down (not AppData).
            self._deep = True
            extra = []
            home = os.path.expanduser("~")
            for root, dirs, _files in os.walk(home):
                depth = root[len(home):].count(os.sep)
                dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("appdata", "node_modules")]
                if depth >= 3:
                    dirs[:] = []
                extra.append(os.path.normcase(root))
                if len(extra) > 3000:
                    break
            new = [d for d in extra if d not in self._dirs]
            # (Files there before the export did not count: none could be
            # "before" in folders not looked at; only new times count.)
            self._dirs = self._dirs + new
            found = sorted(p for p, t in self._midis(new).items() if t >= self._since)
        return found

    def _folder_written(self):
        box = self._save_box()
        if box:
            if not winapi.has_child(box, "SysTreeView32"):
                # A question (a file of that name is there: replace it?):
                # No - nothing of the user's is written over.
                for item in (7, 2):          # IDNO, IDCANCEL
                    button = winapi.dialog_item(box, item)
                    if button:
                        winapi.click_button(button)
                        break
            return False
        files = self._new_midis()
        if not files:
            return False
        try:
            sizes = tuple(os.path.getsize(f) for f in files)
        except OSError:
            return False
        if sizes and all(sizes) and self._fsizes == sizes:
            return files
        self._fsizes = sizes
        return False

    def _read_folder(self, files):
        import shutil
        # Melodyne 5.4.1 writes the tempo map to a file of its own
        # ("voctest.tempo.mid"): it is no track, but its tempo is the song's.
        tempos = [f for f in files if os.path.basename(f).lower().endswith(".tempo.mid")]
        tracks = [f for f in files if f not in tempos] or files
        vocal = [f for f in tracks if "vocal" in os.path.basename(f).lower()]
        chosen = (vocal or tracks)[0]
        devlog.trace("sync: %d files by tracks %s; read %s%s" % (
            len(files), [os.path.basename(f) for f in files], os.path.basename(chosen),
            " with the tempo of %s" % os.path.basename(tempos[0]) if tempos else ""))
        try:
            shutil.copyfile(chosen, self._path)
            if tempos:
                shutil.copyfile(tempos[0], self._tempo_path)
        except OSError:
            self.abort("the exported file could not be copied")
            return
        for f in files:
            # Only the files this export made (none that were there before).
            try:
                os.remove(f)
            except OSError:
                pass
        self._read(None)

    def _save(self, box):
        self._box = box
        name = winapi.save_name_field(box)     # the file name box of Windows' Save As
        if not name and winapi.has_child(box, "SysTreeView32"):
            # No name to give, a tree of folders: Browse For Folder. (A tree
            # alone said nothing: Save As has one too, its folders pane, and
            # the sync took it for a folder box and failed, 2026-10-28.)
            self._folder_export(box)
            return
        if not name:
            # (Its title said, so a report tells which window it was.)
            self.abort("the Save box has no name field (window %r)" % winapi.window_text(box))
            return
        winapi.set_window_text(name, self._path)
        ok = winapi.dialog_item(box, 1)
        if not ok:
            self.abort("the Save box has no Save button")
            return
        winapi.click_button(ok)
        self._wait(self._written, self._read, 8000, "the file was not written", every=60)

    def _written(self):
        # Done when the file is there in full and the Save box has gone
        # (Melodyne's main window need not be in front by then: it was not,
        # and the sync waited in vain, 2026-10-22).
        if not os.path.exists(self._path) or self._save_box():
            return False
        try:
            size = os.path.getsize(self._path)
        except OSError:
            return False
        # Written in full: the same size twice.
        if size and getattr(self, "_size", None) == size:
            return True
        self._size = size
        return False

    def _read(self, _found):
        self._size = None
        try:
            song = midifile.read(self._path)
        except (OSError, ValueError):
            self.abort("the exported file could not be read")
            return
        if os.path.exists(self._tempo_path):
            try:
                song = midifile.with_tempo(song, midifile.read(self._tempo_path))
                devlog.trace("sync: tempo map from the tempo file: %d tempos, %s" % (
                    len(song.tempos), song.signatures[:2]))
            except (OSError, ValueError):
                devlog.trace("sync: the tempo file could not be read")
        self.busy = False
        self._quiet_until = time.time() + 0.6
        self._back_to_focus()
        self.song = song
        self._votes = {}
        self._finished_at = time.time()
        devlog.trace("sync: %d notes in %.1f s" % (len(song.notes), time.time() - self._started))
        count = len(song.notes)
        # Right after a file is opened Melodyne is still finding its notes:
        # the export had 1 (2026-10-28). Exported again every 2 s until it is
        # done - by the add-on itself: with the automatic sync off the "again
        # in a moment" never came (2026-10-29). A count that stays the same
        # five times running is the song's own (a song of 3 notes is no
        # unfinished one) - twice was not enough: a friend's new file gave 1
        # note twice and "1 note synced" was said, Melodyne still finding its
        # 1646 (2026-10-29).
        same = self._few_same + 1 if count == self._few_count else 0
        # Melodyne marks the document changed ("Melodyne *") once it has found
        # the notes of a file just opened - 22 s after it for "Wildflower",
        # its exports had 1 note all that time (2026-10-29): until then it is
        # waited for, up to 90 s after the file was opened.
        hwnd = self._main_in_front()
        title = winapi.window_text(winapi.root(hwnd) or hwnd) if hwnd else ""
        finding = "*" not in title and time.time() - self._opened_at < 90
        few = count < 8 and ((finding and self._few_tries < 40) or (self._few_tries < 15 and same < 4))
        manual = self._manual or self._few_manual
        if few:
            if self._manual and not self._few_tries:
                ui.message("Melodyne is still finding the notes: the sync waits for it")
            self._few_tries += 1
            self._few_count = count
            self._few_same = same
            self._few_manual = manual
            self.stale = True
            devlog.trace("sync: %d notes only, again in 2 s (%d)" % (count, self._few_tries))
            actuator.later(2000, self._again_for_few, 20)
        else:
            self._few_tries, self._few_count, self._few_manual, self._few_same = 0, None, False, 0
            self.stale = False
            self._backoff = 0
            if manual:
                ui.message("1 note synced" if count == 1 else "%d notes synced" % count)
        self._tell(song)

    _few_tries = 0           # exports in a row with next to no notes
    _few_count = None        # how many the last of them had
    _few_same = 0            # how many times running after it the count stayed so
    _opened_at = 0.0         # when another file was last opened (its notes are found then)
    _few_manual = False      # one of them was asked for with Alt+M (the end is said)

    def _again_for_few(self, tries):
        """The export again, Melodyne still finding the notes (_read)."""
        if not self._few_tries:
            return                # done meanwhile (another export)
        if self.busy or not self._main_in_front() or not self._may_start(self._main_in_front()):
            if tries > 0:
                actuator.later(1000, self._again_for_few, tries - 1)
            else:
                self._few_tries, self._few_count, self._few_manual = 0, None, False
            return
        self.run(False)

    def abort(self, reason):
        """Stops a running export: its windows are closed, nothing is said
        (unless it was asked for with Alt+M)."""
        if not self.busy or self._aborting:
            # (Stopped already: a second stop let the first one's end come
            # in the middle of the next export, which then stood open.)
            return
        self._aborting = True
        devlog.trace("sync: stopped, %s" % reason)
        for hwnd in (self._save_box(), self._export_window()):
            if hwnd:
                if winapi.class_name(hwnd) == "#32770":
                    cancel = winapi.dialog_item(hwnd, 2)
                    if cancel:
                        winapi.click_button(cancel)
                        continue
                winapi.close_window(hwnd)
        self._backoff += 1
        self._failed_at = time.time()
        manual = self._manual
        # The windows are gone before keys go to Melodyne again.
        actuator.later(300, self._done_aborting, manual, reason)

    def _done_aborting(self, manual, reason):
        # A window of the export that opened after the stop: closed too.
        for hwnd in (self._save_box(), self._export_window()):
            if hwnd and winapi.thread_and_process(hwnd)[1] == self.app.processID:
                cancel = winapi.dialog_item(hwnd, 2) if winapi.class_name(hwnd) == "#32770" else 0
                if cancel:
                    winapi.click_button(cancel)
                else:
                    winapi.close_window(hwnd)
        self.busy = False
        self._aborting = False
        self._quiet_until = time.time() + 0.6
        self._back_to_focus()
        if manual and reason != "a key was pressed":
            ui.message("Note sync failed: " + reason)
        if self._few_tries:
            actuator.later(2000, self._again_for_few, 20)     # still waiting for Melodyne's notes
        self._tell(None)

    def _back_to_focus(self):
        """NVDA's focus back where the user was (a control of a panel), quietly:
        the windows of the export took it."""
        import api
        # Melodyne's own focus left the Note Editor too: the next note key
        # gives it back first (Right selected nothing after a sync, 2026-10-22).
        self.app.main.editor_focused = False
        obj = getattr(self, "_focus_before", None)
        self._focus_before = None
        if isinstance(obj, forms.MelodyneVirtual):
            try:
                api.setFocusObject(obj)
            except Exception:
                pass

    # -- putting the user's own choices back --------------------------------

    def restore_choices(self, form):
        """The user opened the Export window: the format and range they had
        chosen before the add-on's export are chosen again."""
        if self.busy or not self.restore:
            return False
        fmt_name, rng_name = self.restore
        self.restore = None
        options.put("export_restore", [])
        fields = {f.label: f for f in form.fields}
        fmt, rng = fields.get("Format"), fields.get("Range")
        if fmt is None or rng is None:
            return False
        fmt.items, rng.items = list(FORMATS), list(RANGES)
        devlog.trace("sync: putting back %s, %s" % (fmt_name, rng_name))

        def then(_ok=True):
            if rng_name != "Entire Length":
                actuator.later(150, self.app.windows.select_index, rng, RANGES.index(rng_name),
                               lambda _ok: self.app.windows.read_values(form, None, lambda: form.focus(form.fields[0])))
            else:
                self.app.windows.read_values(form, None, lambda: form.focus(form.fields[0]))

        if fmt_name != "MIDI":
            self.app.windows.select_index(fmt, FORMATS.index(fmt_name), then)
        else:
            then()
        return True

    # -- the notes ---------------------------------------------------------

    def place(self, number, bar, beat, beats_per_bar):
        """A note's place from the export: the note of that pitch starting
        nearest to where the screen saw it ((bar, beat) or None). Returns
        (bar, beat) in Melodyne's numbering, or None."""
        song = self.song
        if song is None or self.stale or number is None:
            return None
        if bar is not None and beat is not None:
            self._calibrate(number, bar, beat)
        if self.offset is None or bar is None:
            return None
        tick = song.tick_at(bar - self.offset, beat, 0.5)
        if tick is None:
            return None
        # The screen's beat is the one the note starts in: within a beat.
        note = song.near(number, tick, song.division)
        if note is None:
            return None
        return self._remember(note)

    def follow(self, number, direction):
        """No place from the screen: the next note of that pitch after the last
        one placed (Right) or before it (Left), if it is within two bars.
        Melodyne's order of notes is not the file's (faint notes in between),
        so the pitch and the nearness decide. (bar, beat) or None."""
        song, last = self.song, getattr(self, "last", None)
        if song is None or self.stale or last is None or self.offset is None or not direction:
            return None
        note = song.following(number, last.start, direction, song.division * 8)
        return self._remember(note) if note is not None else None

    def _remember(self, note):
        self.last = note
        bar, beat, _frac = self.song.bar_beat(note.start)
        return bar + self.offset, beat

    def calibrate_start(self, bar, again=False):
        """The playhead is at Melodyne's start (Stop pressed twice), which is
        the export's first tick: Melodyne's `bar` is the file's bar 1. With
        `again` it overrules a counting learned less surely."""
        if self.song is not None and (self.offset is None or again):
            self.offset = bar - 1
            self.sure = True
            devlog.trace("sync: bars are file bars %+d (by the start)" % self.offset)

    def calibrate_time(self, position, seconds):
        """How Melodyne counts bars, from the playhead's position and its time
        as the editor's scroll bar gives it (half a second or so): the
        counting that puts that position at that time. Bars lie 1.5 s or
        more apart, so only one fits."""
        song = self.song
        if song is None or position is None or seconds is None or self.offset is not None:
            return
        fits = []
        for offset in OFFSETS:
            tick = song.tick_at(position[0] - offset, position[1], (position[2] - 1) / 4.0)
            if tick is not None and tick >= 0:
                fits.append((abs(song.seconds(tick) - seconds), offset))
        fits.sort()
        if fits and fits[0][0] < 0.75 and (len(fits) == 1 or fits[1][0] > 1.2):
            self.offset = fits[0][1]
            devlog.trace("sync: bars are file bars %+d (by the time %.2f s)" % (self.offset, seconds))

    def _calibrate(self, number, bar, beat):
        """Melodyne counts bars from -1 or so, the file from 1: the difference
        is the one that puts a note of the screen's pitch where the screen saw
        it - agreed by at least two notes and twice as often as any other."""
        song = self.song
        if self.sure:
            return       # the ruler said it (notenav): no guessing over it
        for offset in OFFSETS:
            tick = song.tick_at(bar - offset, beat, 0.5)
            if tick is not None and song.near(number, tick, song.division):
                self._votes[offset] = self._votes.get(offset, 0) + 1
        ranked = sorted(self._votes.items(), key=lambda kv: -kv[1])
        # (Only -4 to +4 were tried before: a song counted -5 got -4, and
        # every place was a bar off, 2026-10-28.)
        if ranked and ranked[0][1] >= 3 and (len(ranked) == 1 or ranked[0][1] >= 2 * ranked[1][1]):
            if self.offset != ranked[0][0]:
                devlog.trace("sync: bars are file bars %+d" % ranked[0][0])
            self.offset = ranked[0][0]
