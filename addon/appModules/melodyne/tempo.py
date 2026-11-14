"""
What Melodyne's tempo commands did, said (2026-11-08).

Melodyne's manual (Editing tempo): the tempo commands are in Edit > Tempo
(Make Tempo Constant, the three Smooth commands, Create Linear Tempo
Progression, Free Tempo Assignment...) and in the Tempo Editor's context
menu; they are greyed until the Tempo Editor is open (Options > Show Tempo
Editor > Edit Tempo / Assign Tempo, or the Tempo options button). The menu
bar is a real Windows menu NVDA reads itself; what such a command did is
not to be seen there - this says it: the Tempo field afterwards ("=" before
the number: a constant tempo, "~": a changing one; with the Tempo Editor
open it shows the average of the selected stretch).

Kept apart from the rest: whatever fails here is only not said.
"""

import ui

from . import actuator, devlog, ocr

# Commands after which the Tempo field is said (Edit > Tempo, and the editor).
TEMPO_COMMANDS = (
    "Smooth Tempo Over Several Bars", "Smooth Tempo Over Several Beats", "Smooth Tempo Between Beats",
    "Create Linear Tempo Progression", "Make Tempo Constant", "Set Bar 1 to Start of File",
    "Free Tempo Assignment", "Free Tempo Assignment to End", "Free Tempo Assignment from Start",
    "End Free Tempo Assignment", "Detect Tempo of Selection and Merge with Current Tempo",
    "Detect Tempo of Selection", "Enhanced Tempo Detection",
)
EDITOR_COMMANDS = ("Edit Tempo", "Assign Tempo")

# The Tempo field in the Transport (mainwin.TRANSPORT), and the "=" / "~" before it.
FIELD = (207, 13, 64, 21)


_hinted = [False]    # the long hint said once a session
_last = {"title": "", "at": 0.0}   # the command said last (not said twice)
_mode = {"value": None}            # the Tempo Editor's mode last read (None: closed or unknown)
_said = {}                         # the editor's state said last, and when


def read_mode(hwnd):
    """The mode ticked in Options > Show Tempo Editor ("Edit Tempo"), or None;
    kept for the Tempo options list (with Melodyne's own list open the menu
    bar's ticks did not read right, 2026-11-08)."""
    from . import winapi
    try:
        _mode["value"] = winapi.checked_item(hwnd, ("Options", "Show Tempo Editor"))
        _mode["read"] = True
    except Exception:
        pass
    return _mode["value"]


def editor_open(hwnd):
    """True if the Tempo Editor is shown (a mode ticked in Options > Show
    Tempo Editor), False if not, None if not known."""
    from . import winapi
    try:
        return bool(winapi.checked_item(hwnd, ("Options", "Show Tempo Editor")))
    except Exception:
        return None


def after_command(hwnd, title):
    """Called once a menu command has run (its title, without the shortcut)."""
    import time
    now = time.time()
    if title == _last["title"] and now - _last["at"] < 3.0:
        return
    _last["title"], _last["at"] = title, now
    try:
        if title in TEMPO_COMMANDS:
            # (A redetection takes Melodyne longer: read later.)
            actuator.later(1500 if title.startswith(("Detect", "Enhanced")) else 500, say_tempo, hwnd, title, 4)
        elif title in EDITOR_COMMANDS:
            actuator.later(600, _editor_words, hwnd, title)
    except Exception:
        devlog.trace("tempo: not said after %r" % title)


def _editor_words(hwnd, title):
    """The Tempo Editor shown or hidden (the check mark is said already)."""
    from . import winapi
    try:
        # (The ticked mode, or None: none ticked - the editor is closed.)
        shown = winapi.checked_item(hwnd, ("Options", "Show Tempo Editor"))
    except Exception:
        devlog.trace("tempo: editor state not read")
        return
    _mode["value"] = shown
    _mode["read"] = True
    devlog.trace("tempo: editor after %r: %r" % (title, shown))
    if not shown:
        from . import tempoedit
        tempoedit._last["bars"] = None       # (its selection is gone with it)
    import time
    key = ("editor", shown)
    if _said.get("key") == key and time.time() - _said.get("at", 0) < 3.0:
        return
    _said["key"], _said["at"] = key, time.time()
    if shown:
        words = "Tempo Editor open, %s" % shown
        if not _hinted[0]:
            _hinted[0] = True
            words += (". The Tempo field shows the average of the selection; Edit, Tempo has its "
                      "commands. Enter on Tempo options closes it")
        ui.message(words)
    else:
        ui.message("Tempo Editor closed")


def read_field(hwnd, then, tries=4):
    """then(number text, constant) from the Transport's Tempo field ("78.30",
    True for "=" / False for "~"), or then(None, None) if not read. With the
    Tempo Editor open it shows the average of the selected stretch."""
    from .mainwin import CENTER, Layout, tilde_first
    layout = Layout(hwnd)
    if not layout.ok:
        then(None, None)
        return
    rect = layout.at(CENTER, *FIELD)

    def got(lines):
        from . import screen
        text = " ".join(screen.line_text(l) for l in lines or []).strip()
        number = "".join(c for c in text if c.isdigit() or c == ".").strip(".")
        if not number:
            if tries > 1:
                actuator.later(300, read_field, hwnd, then, tries - 1)
            else:
                then(None, None)
            return
        changing = "~" in text or tilde_first(ocr.luminance(*rect))
        then(number, text.startswith("=") or not changing)

    if not ocr.recognize(*rect, got, factor=3, margin=8):
        if tries > 1:
            actuator.later(300, read_field, hwnd, then, tries - 1)
        else:
            then(None, None)


def say_tempo(hwnd, title="", tries=4):
    """The Tempo field read and said: "constant tempo 92.00" / "changing
    tempo, 74.33 here"."""
    from .mainwin import CENTER, Layout, tilde_first
    layout = Layout(hwnd)
    if not layout.ok:
        return
    rect = layout.at(CENTER, *FIELD)

    def got(lines):
        from . import screen
        text = " ".join(screen.line_text(l) for l in lines or []).strip()
        number = "".join(c for c in text if c.isdigit() or c == ".").strip(".")
        devlog.trace("tempo: after %r read %r" % (title, text))
        if not number:
            if tries > 1:
                actuator.later(300, say_tempo, hwnd, title, tries - 1)
            return
        changing = "~" in text or tilde_first(ocr.luminance(*rect))
        if text.startswith("=") or not changing:
            ui.message("constant tempo %s" % number)
        else:
            ui.message("changing tempo, %s here" % number)

    if not ocr.recognize(*rect, got, factor=3, margin=8):
        if tries > 1:
            actuator.later(300, say_tempo, hwnd, title, tries - 1)
