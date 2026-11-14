"""Melodyne's note monitoring: Options > Note Editor > Monitor When Editing
Blobs - a note sounds while it is edited. Its own shortcut is A alone, which
had switched it off unnoticed and the edits went silent (2026-10-29).

Kept on when the add-on's "Hear notes when editing" is (each time Melodyne
comes to the front); Alt+Shift+A switches it and says so; an A pressed in
the work area is said too, and taken as the user's choice. Its state is read
from the menu's tick (Melodyne updates it as the menu would open).
"""

import ui

from . import actuator, devlog, options, winapi

PATH = ("Options", "Note Editor", "Monitor When Editing Blobs")


def _item(hwnd):
    owner = winapi.root(hwnd) or hwnd
    menu, command = winapi.menu_path_item(owner, PATH)
    return owner, menu, command


def state(hwnd):
    """True / False as Melodyne's menu ticks it, None if not found."""
    try:
        owner, menu, command = _item(hwnd)
        return winapi.menu_checked(owner, menu, command) if menu else None
    except Exception:
        return None


def _switch(hwnd):
    owner, menu, command = _item(hwnd)
    if not menu:
        return False
    winapi.post_command(owner, command)
    return True


def keep_on(hwnd):
    """Melodyne in front: switched back on if the add-on keeps it on."""
    if not options.get("note_monitoring") or state(hwnd) is not False:
        return
    if _switch(hwnd):
        devlog.trace("monitoring: was off, switched on")
        actuator.later(400, _said_if_on, hwnd)


def _said_if_on(hwnd):
    if state(hwnd):
        ui.message("note monitoring on")


def toggle(hwnd):
    """Alt+Shift+A: on / off, said as Melodyne then shows it."""
    if not _switch(hwnd):
        ui.message("note monitoring not found")
        return
    actuator.later(400, _tell, hwnd)


def a_pressed(hwnd):
    """A alone went to Melodyne (its own key for it): said, and kept as chosen."""
    actuator.later(400, _tell, hwnd)


def _tell(hwnd):
    now = state(hwnd)
    if now is None:
        return
    options.put("note_monitoring", now)
    devlog.trace("monitoring: %s" % ("on" if now else "off"))
    ui.message("note monitoring %s" % ("on" if now else "off"))
