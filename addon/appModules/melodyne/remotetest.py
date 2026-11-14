# -*- coding: utf-8 -*-
"""A test channel for the developer: keys run by NVDA itself, as if pressed.

Only active while a file named "remote" lies in the debug folder
(%APPDATA%\\nvda\\melodyneAccess-debug\\remote): without it nothing here runs.
NVDA ignores keys sent by other programs, so a test from outside could not
reach the add-on's scripts; written into commands.txt next to it, they are
carried out one by one:

    front                   Melodyne's main window brought to the front
    key rightArrow          a key as NVDA names it (alt+shift+e, control+z ...)
    wait 500                ms
    mark some text          a line in trace.log

When all are done, commands.txt is removed and done.txt written.
"""

import os
import time

from . import actuator, devlog

_state = {"busy": False, "polling": False}


def _folder():
    return devlog._legacy_folder()


def active():
    folder = _folder()
    return bool(folder) and os.path.exists(os.path.join(folder, "remote"))


def start(app):
    if _state["polling"]:
        return
    _state["polling"] = True
    actuator.later(500, _poll, app)


def _poll(app):
    if not getattr(app, "_alive", False):
        _state["polling"] = False
        return
    try:
        if active() and not _state["busy"]:
            path = os.path.join(_folder(), "commands.txt")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    lines = [l.strip() for l in f if l.strip() and not l.startswith("#")]
                os.remove(path)
                _state["busy"] = True
                devlog.trace("remote: %d commands" % len(lines))
                _run(app, lines, 0)
    except Exception as e:
        devlog.trace("remote: error %r" % (e,))
        _state["busy"] = False
    actuator.later(300, _poll, app)


def _run(app, lines, i):
    if i >= len(lines):
        _state["busy"] = False
        try:
            with open(os.path.join(_folder(), "done.txt"), "w", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S"))
        except Exception:
            pass
        devlog.trace("remote: done")
        return
    line = lines[i]
    cmd, _sep, arg = line.partition(" ")
    delay = 50
    try:
        if cmd == "wait":
            delay = int(arg)
        elif cmd == "mark":
            devlog.trace("remote: --- %s ---" % arg)
        elif cmd == "front":
            _front(app)
            delay = 600
        elif cmd == "refocus":
            # After a reload NVDA's focus still belongs to the old load and
            # no script of the new one runs until the focus changes.
            import eventHandler
            import winUser
            from NVDAObjects.IAccessible import getNVDAObjectFromEvent
            from . import winapi
            obj = getNVDAObjectFromEvent(winapi.foreground(), winUser.OBJID_CLIENT, 0)
            if obj is not None:
                eventHandler.queueEvent("gainFocus", obj)
                devlog.trace("remote: focus given again to %r" % (obj,))
            delay = 800
        elif cmd == "key":
            from . import winapi
            if winapi.thread_and_process(winapi.foreground())[1] != app.processID:
                devlog.trace("remote: %s not sent, Melodyne is not in front" % arg)
            else:
                import inputCore
                import keyboardHandler
                devlog.trace("remote: key %s" % arg)
                gesture = _gesture(arg)
                run = getattr(inputCore.manager, "emulateGesture", None) or inputCore.manager.executeGesture
                run(gesture)
    except Exception as e:
        devlog.trace("remote: %r failed: %r" % (line, e))
    actuator.later(delay, _run, app, lines, i + 1)


def _gesture(name):
    """A key by NVDA's name; letters and digits by their key code (by name
    "alt+shift+b" failed with the keyboard layout changed, and "3" came as
    the number pad's 3, 2026-11-13)."""
    import keyboardHandler
    parts = name.split("+")
    key = parts[-1]
    if len(key) == 1 and (key.isalpha() or key.isdigit()):
        mods = {"alt": 0x12, "shift": 0x10, "control": 0x11, "ctrl": 0x11}
        modifiers = set((mods[m.lower()], False) for m in parts[:-1] if m.lower() in mods)
        if len(modifiers) == len(parts) - 1:
            vk = ord(key.upper())
            import winUser
            scan = winUser.user32.MapVirtualKeyW(vk, 0)
            return keyboardHandler.KeyboardInputGesture(modifiers, vk, scan, False)
    return keyboardHandler.KeyboardInputGesture.fromName(name)


def _front(app):
    from . import winapi
    import winUser
    for hwnd in winapi.find_windows(app.processID, "GNWindowDoc"):
        winUser.setForegroundWindow(hwnd)
        devlog.trace("remote: Melodyne brought to the front")
        return
