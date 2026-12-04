"""
Melodyne's Master Volume: the level of its main output (Preferences, Audio,
Master output), a horizontal slider in the Transport left of the record and
play buttons (2026-11-08).

Measured on Melodyne 5.4.2.006: the mouse wheel over it moves the knob a step
(about 2 px; one step back puts it exactly where it was); hovering shows no
tool tip, but the button held down on the knob shows one at once ("Master
Volume: 0 dB") and let go of without a move changes nothing. No undo step.
From 0 dB 39 notches down reach OFF (-1, -2.1 ... -42, -46, -56, OFF), 11 up
+12 dB, the top; the steps are not quite the same both ways (39 down and 39
up came back at +0.56 dB), so the value is always read, never reckoned.

So a step is a turn of the wheel, and the value is read afterwards with the
button held on the knob for a moment - never on the rail (a click there could
move the knob) and never twice within a double click's time.
"""

import re
import time

import ui
import winUser

from . import actuator, devlog, glyphdata, glyphs, ocr

# The slider, anchored at the client area's middle, in 96-DPI units.
RAIL = (-337, 14, 150, 21)
KNOB_DARK = 120        # the knob's frame (the rail and its ends are lighter)
MODIFIERS = (0x10, 0x11, 0x12)   # Shift, Ctrl, Alt
GAP_MS = 25            # between notches (at once, Melodyne speeds them up)
SETTLE_MS = 300        # after the last notch, before the value is read
HOLD_MS = 120          # the button held on the knob before its tip is looked for
HOLD_MAX = 0.45        # s at most the button is held while the tip is looked for
PRESS_GAP = 0.6        # s at least between two presses (not a double click)

# (Wheel steps are not exact both ways: "-0.000007" was shown near 0 dB,
# 2026-11-10; such a value is said rounded.)
_VALUE = re.compile(r"^(OFF|[-+]?\d{1,2}(\.\d{1,7})?)$")

_state = {"left": 0, "turning": False, "gen": 0, "home": None, "label": "", "pressed_at": 0.0,
          "field": None, "last": None}


def rail_rect(hwnd):
    from .mainwin import CENTER, Layout
    layout = Layout(hwnd)
    if not layout.ok:
        return None
    return layout.at(CENTER, *RAIL)


def knob_x(rect):
    """Screen x of the knob's middle, or None (not seen)."""
    left, top, width, height = rect
    lum = ocr.luminance(left, top + height // 2, width, 1)
    if not lum:
        return None
    dark = [x for x, v in enumerate(lum[0]) if v < KNOB_DARK]
    if len(dark) < 2 or dark[-1] - dark[0] > 30:
        return None
    return left + (dark[0] + dark[-1]) // 2


def value_from_words(words):
    """The level in the tip's words ("Master", "Volume:", "-3.5", "dB"), as text, or None."""
    found = [t for t, _x in words if _VALUE.match(t)]
    return found[0] if len(found) == 1 else None


def tidy(text):
    """More than two decimals rounded: "-0.000007" -> "0", "+3.1049" -> "+3.1"."""
    if text == "OFF" or "." not in text or len(text.split(".")[1]) <= 2:
        return text
    value = round(float(text), 1)
    if value == 0:
        return "0"
    return ("%+.1f" % value).rstrip("0").rstrip(".")


def spoken(text, label=""):
    """"-2.1 dB" as Melodyne writes it; the ends said: "off" (the bottom) and
    "+12 dB, loudest"."""
    text = tidy(text)
    if text == "OFF":
        words = "off"
    else:
        words = "%s dB" % text
        if text == "+12":
            words += ", loudest"
    return "%s %s" % (label, words) if label else words


def turn(controller, hwnd, notches=0, end=None, field=None, label=""):
    """Turns the Master Volume `notches` steps (positive: louder) or to an
    `end`; the value Melodyne then shows is said (with `label` before it
    when not on the slider itself)."""
    if not actuator.melodyne_in_front(controller.pid):
        ui.message("Melodyne is not in front")
        return
    rect = rail_rect(hwnd)
    if rect is None:
        return
    if end is not None:
        notches = 200 if end == "top" else -200     # more than the rail has
    if not _state["turning"]:
        _ends["x"], _ends["same"] = None, 0
    _state["left"] += notches
    _state["gen"] += 1
    _state["label"] = label
    _state["field"] = field
    _state["quiet"] = False
    if _state["home"] is None:
        _state["home"] = winUser.getCursorPos()
    if not _state["turning"]:
        _state["turning"] = True
        _notch(controller, rect, _state["gen"])


def held():
    """A modifier still held (Alt+Shift+Up): Melodyne would take the wheel
    or the press with it (Shift+wheel, Alt+click) - waited for."""
    from . import winapi
    return any(winapi.key_down(vk) for vk in MODIFIERS)


def _notch(controller, rect, gen):
    if not actuator.melodyne_in_front(controller.pid):
        _stop()
        return
    if actuator._clicks["busy"] or held():
        actuator.later(GAP_MS, _notch, controller, rect, gen)
        return
    if _state["left"] == 0:
        _state["turning"] = False
        actuator.later(SETTLE_MS, _read, controller, rect, _state["gen"])
        return
    x = knob_x(rect)
    if x is None:
        x = rect[0] + rect[2] // 2
    y = rect[1] + rect[3] // 2
    if not actuator.on_melodyne(controller.pid, x, y):
        _stop()
        return
    step = 1 if _state["left"] > 0 else -1
    if end_reached(x):
        _state["left"] = 0
    else:
        winUser.setCursorPos(x, y)
        winUser.mouse_event(0x0800, 0, 0, (120 * step) & 0xFFFFFFFF, 0)    # MOUSEEVENTF_WHEEL
        _state["left"] -= step
    actuator.later(GAP_MS, _notch, controller, rect, gen)


_ends = {"x": None, "same": 0}


def end_reached(x):
    """Turns stop once the knob has stayed put for 6 notches: an end (Home /
    End send more notches than the rail has; 6, as a busy Melodyne draws late)."""
    if x is not None and x == _ends["x"]:
        _ends["same"] += 1
    else:
        _ends["x"], _ends["same"] = x, 0
    return _ends["same"] >= 6


def _read(controller, rect, gen, tries=3):
    """The value under the button held on the knob for a moment."""
    if gen != _state["gen"] or _state["left"] or _state["turning"]:
        return
    if not actuator.melodyne_in_front(controller.pid):
        _stop()
        return
    if actuator._clicks["busy"] or held():
        actuator.later(40, _read, controller, rect, gen, tries)
        return
    wait = PRESS_GAP - (time.time() - _state["pressed_at"])
    if wait > 0:
        actuator.later(int(wait * 1000) + 10, _read, controller, rect, gen, tries)
        return
    x = knob_x(rect)
    if x is None:
        devlog.trace("master volume: knob not seen")
        _done(None)
        return
    y = rect[1] + rect[3] // 2
    winUser.setCursorPos(x, y)
    _state["pressed_at"] = time.time()
    actuator._clicks["busy"] = True          # no other click while the button is down
    winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)

    began = time.time()
    _state["tip_unread"] = False

    def look():
        value = None
        try:
            value = read_tip(x, y)
        except Exception:
            value = None
        if value is None and time.time() - began < HOLD_MAX and not _state.get("tip_unread"):
            # The tip not drawn yet (a busy Melodyne: three reads in a row
            # found none, 2026-11-08): looked for again, the button still down.
            actuator.later(40, look)
            return
        # (Let go of whatever happens: a button left down would drag.)
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        actuator._clicks["busy"] = False
        devlog.trace("master volume: read %r" % value)
        if value is None and tries > 1 and not _state.get("tip_unread"):
            actuator.later(50, _read, controller, rect, gen, tries - 1)
            return
        if gen == _state["gen"]:
            _done(value)

    actuator.later(HOLD_MS, look)


def _done(value):
    field, label = _state["field"], _state["label"]
    if value is None:
        if not _state.get("quiet"):
            ui.message("Master Volume not read")
    else:
        _state["last"] = value
        if field is not None:
            field.value = spoken(value)
        import api
        if not _state.get("quiet") or (field is not None and getattr(api.getFocusObject(), "field", None) is field):
            # (A read begun as the slider was passed is not said elsewhere:
            # "-4.6 dB" came on the Stop button, 2026-11-08.)
            ui.message(spoken(value, label))
    _stop()


def _stop():
    _state["quiet"] = False
    _state["turning"] = False
    _state["left"] = 0
    home, _state["home"] = _state["home"], None
    if home and not actuator._clicks["busy"]:
        winUser.setCursorPos(*home)


def read_tip(x, y):
    """The level in the tip under the knob (pressed at x, y), or None: a pale
    yellow box 17 px below the pointer."""
    left, top, width, height = x - 160, y + 8, 420, 30
    colours = ocr.colours(left, top, width, height)
    if not colours or len(colours) < width * height:
        return None
    xs, ys = [], []
    for i, (r, g, b) in enumerate(colours):
        if r > 245 and g > 245 and b < 240:
            xs.append(i % width)
            ys.append(i // width)
    if len(xs) < 200:
        return None
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    lum = ocr.luminance(left + x0, top + y0, x1 - x0 + 1, y1 - y0 + 1)
    if not lum:
        return None
    words = glyphs.read_words(lum, glyphdata.MASTER_TIP)
    value = value_from_words(words)
    if value is None:
        # The tip was there but its value not made out: what was read, to
        # find the glyph that is missing.
        devlog.trace("master volume: tip %dx%d read as %r" % (x1 - x0 + 1, y1 - y0 + 1, [t for t, _x in words]))
        devlog.picture("master-tip", left + x0, top + y0, x1 - x0 + 1, y1 - y0 + 1)
        # (Seen but not made out: looking again reads the same - the "not
        # read" then came after three slow tries, 2026-11-10.)
        _state["tip_unread"] = True
    return value


def reset(controller, hwnd, field=None, label=""):
    """0 dB, as Melodyne's own Ctrl+click on the knob sets it (measured
    2026-11-08: the wheel cannot reach 0 dB from every place), then read."""
    if not actuator.melodyne_in_front(controller.pid):
        ui.message("Melodyne is not in front")
        return
    rect = rail_rect(hwnd)
    if rect is None or _state["turning"]:
        return
    _state["gen"] += 1
    gen = _state["gen"]
    _state["field"], _state["label"], _state["quiet"] = field, label, False
    if _state["home"] is None:
        _state["home"] = winUser.getCursorPos()

    def go():
        if gen != _state["gen"]:
            return
        if actuator._clicks["busy"] or held() or time.time() - _state["pressed_at"] < PRESS_GAP:
            actuator.later(40, go)
            return
        x = knob_x(rect)
        if x is None or not actuator.melodyne_in_front(controller.pid):
            _done(None)
            return
        y = rect[1] + rect[3] // 2
        winUser.setCursorPos(x, y)
        _state["pressed_at"] = time.time()
        actuator._clicks["busy"] = True
        try:
            winUser.keybd_event(0x11, 0x1D, 0, 0)
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        finally:
            winUser.keybd_event(0x11, 0x1D, 2, 0)
            actuator._clicks["busy"] = False
        devlog.trace("master volume: reset to 0 dB (Ctrl+click)")
        actuator.later(SETTLE_MS, _read, controller, rect, gen)

    go()


def read_now(controller, hwnd, field):
    """The value read once (the slider focused with it unknown)."""
    if _state["last"] is not None or _state["turning"]:
        if _state["last"] is not None and field is not None:
            field.value = spoken(_state["last"])
        return
    rect = rail_rect(hwnd)
    if rect is None or not actuator.melodyne_in_front(controller.pid):
        return
    _state["gen"] += 1
    _state["field"] = field
    _state["label"] = ""
    _state["quiet"] = True         # (on focus: a failed read is not worth a word)
    _state["home"] = winUser.getCursorPos()
    _read(controller, rect, _state["gen"])
