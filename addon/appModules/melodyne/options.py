"""
The add-on's own settings, kept in melodyneAccess.json in NVDA's settings
folder (no NVDA imports needed to read them, for the tests).

    maximize      Melodyne's main window is kept maximized: more rows and bars
                  of notes in view, so notes are found more surely and faster
                  (a window half the screen wide showed 7 rows, maximized 33;
                  60 of 60 notes placed, 2026-10-22).
    auto_sync     The notes are taken from Melodyne's own MIDI export by
                  themselves (after a project is opened and after edits).
    sync_wait     Seconds of quiet (no key, NVDA silent) before that export.
    bar_offsets   Melodyne's bar numbers against the export's, by song (a hash
                  of its tempo map): known at once after a restart of NVDA.
    export_restore  [format, range] the user had in Melodyne's Export window
                  before the add-on chose MIDI there, put back when the user
                  opens it ([] when nothing is to be put back); kept here so a
                  restart of NVDA does not lose it.
    skip_faint    Left / Right pass over the faint notes (the quietest, often
                  breath or the tail of a sound).
    say_number    Each note is said with its place in the list ("note 12 of
                  1469").
    say_time      Each note is said with its time in the song ("1:23"), to
                  know which part of the song it is in.
    scrub_unit    What Alt+Left / Alt+Right step by: "seconds" or "bars".
    scrub_seconds The step in seconds (Alt+Up / Alt+Down choose it).
    scrub_bars    The step in bars as an index of mainwin.BAR_STEPS (1 beat,
                  1 bar, 2, 4, 8, 16 bars).
    note_monitoring  Melodyne's "Monitor When Editing Blobs" (Options > Note
                  Editor) is kept on: a note sounds when it is edited. Its
                  own key, A alone, had switched it off unnoticed (2026-10-29).
    block_a       A alone does nothing in the work area (Melodyne's key for
                  that monitoring); Alt+Shift+A switches it instead.
    note_tone     A short NVDA tone of the note's pitch (with its cents) when
                  Left / Right / Up / Down come to it: "off", "silent" (only notes
                  Melodyne does not sound - too short to click, or all of them
                  with note monitoring off) or "all" (every note, besides
                  Melodyne's own sound). Off by default (2026-11-08).
    silent_note_tone  The first form of it (a check box): True is "silent".
    melodic_default_set  Algorithm > Set Default > Melodic was chosen once
                  (a user's own choice after it stays).
    melodyne_layout_set  Melodyne's Inspector and Sound Editor were shown
                  once, as on the tested PC (mshortcuts.install_layout).
"""

import json
import os

DEFAULTS = {"maximize": True, "auto_sync": True, "sync_wait": 5, "export_restore": [], "skip_faint": False,
            "say_number": False, "say_time": False, "scrub_unit": "seconds", "scrub_seconds": 2,
            "scrub_bars": 1, "note_monitoring": True, "block_a": True, "melodyne_layout_set": False,
            "bar_offsets": {}, "silent_note_tone": False, "note_tone": "off", "melodic_default_set": False,
            "debug_log": False, "debug_folder": "", "debug_speech": True}

_state = {"values": None, "path": None}


def _path():
    if _state["path"] is None:
        try:
            import globalVars
            folder = globalVars.appArgs.configPath
        except Exception:
            folder = os.path.join(os.environ.get("APPDATA", ""), "nvda")
        _state["path"] = os.path.join(folder, "melodyneAccess.json")
    return _state["path"]


def _load():
    if _state["values"] is None:
        values = dict(DEFAULTS)
        try:
            # (utf-8-sig: a file saved by Notepad or PowerShell starts with a
            # byte-order mark, and every setting was taken as unset.)
            with open(_path(), encoding="utf-8-sig") as f:
                stored = json.load(f)
            for key, default in DEFAULTS.items():
                if isinstance(stored.get(key), type(default)):
                    values[key] = stored[key]
        except (OSError, ValueError):
            pass
        _state["values"] = values
    return _state["values"]


def get(key):
    return _load()[key]


def put(key, value):
    values = _load()
    values[key] = value
    try:
        with open(_path(), "w", encoding="utf-8") as f:
            json.dump(values, f, indent=1)
    except OSError:
        pass


TONE_VALUES = ("off", "silent", "all")


def tone_mode():
    """note_tone, with the earlier check box (silent_note_tone) taken over."""
    mode = get("note_tone")
    if mode not in TONE_VALUES:
        mode = "off"
    if mode == "off" and get("silent_note_tone"):
        mode = "silent"
    return mode
