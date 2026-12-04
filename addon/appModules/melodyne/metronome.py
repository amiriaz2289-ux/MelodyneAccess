"""
Melodyne's metronome: on / off and its volume, said (2026-11-08).

M (Melodyne's own Toggle Click) and Space on the Transport panel's
Metronome control switch it; Up / Down, Page Up / Page Down and Home / End on
that control turn the dial's volume with the mouse wheel (see metromodel).

On or off is seen on the dial: while on, its ring is drawn white (255) as far
as the volume goes; off, it is grey (at most 234). At the two lowest steps
(-34.87 and -36.00 dB) nothing of the ring is white, on or off alike: then
what was seen last is taken (measured step by step, 2026-11-08).

The volume is said at once from the steps of the wheel (metromodel) and
checked a moment later in the dial's tool tip, read by its letter shapes;
said again only if it differs (or was not known).
"""

import time

import ui
import winUser

from . import actuator, devlog, glyphdata, glyphs, metromodel, ocr, winapi

# The dial, anchored at the client area's middle, in 96-DPI units: between
# the Time signature (ends at 181) and the Tempo (starts at 207) fields.
ICON = (182, 13, 21, 22)
WHITE = 250        # the ring while on (255); off it is at most 234
RING = 1           # white pixels that make it "on" (3 left at -32.98 dB, 1 at -33.88)
UNSEEN = -34.5     # dB at and below which the ring shows nothing (-34.87, -36.00)
GAP_MS = 25        # between two notches of the wheel (none at once: sped up)
LOOK_MS = 25       # how often a switch is looked for
SWITCH_WAIT = 0.5  # s a switch is waited for before the click
TIP_WAIT = 1.8     # s the tool tip is waited for (it comes after 0.8 s)

_level = None      # the volume last seen or set (dB), None if unknown
_on = None         # on / off last seen
# left: notches still to turn; turning: the wheel is being turned; running:
# turning or reading (the pointer is the add-on's); home: where it goes back.
_pump = {"left": 0, "turning": False, "running": False, "home": None, "gen": 0, "said": None, "at": 0.0,
         "quiet": False, "label": ""}


def icon_rect(hwnd):
    from .mainwin import CENTER, Layout
    layout = Layout(hwnd)
    if not layout.ok:
        return None
    return layout.at(CENTER, *ICON)


def _centre(rect):
    left, top, width, height = rect
    return left + width // 2, top + height // 2


def seen_on(rect):
    """True / False as the dial shows it; None where it cannot show it (the
    lowest volume) - or not read."""
    lum = ocr.luminance(*rect)
    if not lum:
        return None
    white = sum(1 for row in lum for v in row if v >= WHITE)
    if white >= RING:
        return True
    if _level is not None and _level <= UNSEEN:
        return None
    return False


def state(rect):
    """On / off: as seen, else as last seen."""
    global _on
    seen = seen_on(rect)
    if seen is not None:
        _on = seen
    return _on


def _say_state(on, unseen=False):
    words = "Metronome %s" % ("on" if on else "off")
    if unseen:
        words += ", not shown at this low volume"
    ui.message(words)


def toggle(controller, hwnd, gesture=None, field=None):
    """Switches the metronome: with `gesture` (M) Melodyne's own shortcut,
    else a click on the dial. Said once the dial shows it. The first key
    after Melodyne comes to the front is not taken (measured twice): then
    the dial is clicked."""
    rect = icon_rect(hwnd)
    if rect is None:
        if gesture is not None:
            gesture.send()
        return
    before = seen_on(rect)
    known = before if before is not None else bool(_on)
    if gesture is not None:
        gesture.send()
        how = "key"
    else:
        if not actuator.click(controller.pid, *_centre(rect)):
            ui.message("Melodyne is not in front")
            return
        how = "click"
    _watch(controller, hwnd, rect, before, known, how, time.time(), field)


def _watch(controller, hwnd, rect, before, known, how, began, field):
    global _on
    now = seen_on(rect)
    if before is not None and now is not None and now != before:
        _on = now
        devlog.trace("metronome: %s by %s after %d ms" % ("on" if now else "off", how, (time.time() - began) * 1000))
        _settled(field, now)
        _say_state(now)
        return
    if before is None:
        # The lowest volume: nothing to see either way. Taken as switched.
        if time.time() - began < 0.15:
            actuator.later(LOOK_MS, _watch, controller, hwnd, rect, before, known, how, began, field)
            return
        _on = not known
        devlog.trace("metronome: switched unseen (lowest volume) by %s" % how)
        _settled(field, _on)
        _say_state(_on, unseen=True)
        return
    if time.time() - began < SWITCH_WAIT:
        actuator.later(LOOK_MS, _watch, controller, hwnd, rect, before, known, how, began, field)
        return
    if how == "key":
        if _level is None and not before:
            # Unknown volume: at the two lowest steps the dial shows nothing,
            # and a key taken would look like one lost - a click then would
            # switch it back. The volume is read first (its tool tip).
            def then():
                if _level is not None and _level <= UNSEEN:
                    _watch(controller, hwnd, rect, None, known, how, 0.0, field)
                elif seen_on(rect) != before:
                    _watch(controller, hwnd, rect, before, known, "key (late)", time.time(), field)
                else:
                    _click_instead(controller, hwnd, rect, before, known, field)
            _read_level(controller, rect, then)
            return
        _click_instead(controller, hwnd, rect, before, known, field)
        return
    devlog.trace("metronome: no switch seen (%s)" % how)
    ui.message("Metronome not switched, still %s" % ("on" if before else "off"))


def _hover_afresh(x, y):
    """The pointer off the dial and, 60 ms later, back onto it: Melodyne
    shows the tip again only after it has seen the pointer leave the dial
    (3 px within it, or out and back at once, after a turn of the wheel
    showed none, 2026-11-08; 40 px out for 50 ms did)."""
    winUser.setCursorPos(x + 40, y)
    winUser.mouse_event(0x0001, 0, 0, 0, 0)

    def back():
        if not actuator._clicks["busy"]:
            winUser.setCursorPos(x, y)
            winUser.mouse_event(0x0001, 0, 0, 0, 0)

    actuator.later(60, back)


def _click_instead(controller, hwnd, rect, before, known, field):
    """The key was not taken (the first after Melodyne came to the front):
    the dial clicked instead."""
    devlog.trace("metronome: M not taken, the dial clicked")
    if actuator.click(controller.pid, *_centre(rect)):
        _watch(controller, hwnd, rect, before, known, "click after the key", time.time(), field)
        return
    ui.message("Metronome not switched, still %s" % ("on" if before else "off"))


def _read_level(controller, rect, then):
    """The volume read from the tool tip (pointer put back after), then then()."""
    global _level
    if _pump["running"] or not actuator.melodyne_in_front(controller.pid) or actuator._clicks["busy"]:
        then()
        return
    _pump["running"] = True
    if _pump["home"] is None:
        _pump["home"] = winUser.getCursorPos()
    x, y = _centre(rect)
    _hover_afresh(x, y)
    began = time.time()

    def look():
        global _level
        value = read_tip(x, y)
        if value is None and time.time() - began < TIP_WAIT + 0.7:
            actuator.later(60, look)
            return
        if value is not None:
            _level = value
        devlog.trace("metronome: volume read %r before deciding" % value)
        if not _pump["turning"]:
            # (A turn that came meanwhile puts the pointer back itself.)
            _pump["running"] = False
            home, _pump["home"] = _pump["home"], None
            if home and not actuator._clicks["busy"]:
                winUser.setCursorPos(*home)
        then()

    actuator.later(760, look)


def _settled(field, on):
    if field is None:
        return
    field.checked = on
    try:
        field.obj.invalidateCache()
    except Exception:
        pass


# -- the volume ------------------------------------------------------

def turn(controller, hwnd, notches=0, end=None, field=None, label=""):
    """Turns the volume `notches` steps (positive: louder), or to an `end`
    ("top" / "bottom"). Said at once when the volume is known, then checked;
    with `label` ("Metronome") before it when not said on the control."""
    _pump["label"] = label
    if not actuator.melodyne_in_front(controller.pid):
        ui.message("Melodyne is not in front")
        return
    rect = icon_rect(hwnd)
    if rect is None:
        return
    if end is not None:
        notches = metromodel.notches_to_end(_expected(), end == "top")
    expected = _expected()
    if notches == 0:
        if expected is not None:
            ui.message(_spoken(expected))
        return
    if expected is not None:
        new = metromodel.after(expected, notches)
        if new == expected:
            ui.message(_spoken(new))     # at the end already: no turn
            return
        _pump["said"] = new
        _show(field, new)
        _say_soon(new)
    _pump["left"] += notches
    _pump["gen"] += 1
    _pump["running"] = True
    _pump["quiet"] = False
    if _pump["home"] is None:
        _pump["home"] = winUser.getCursorPos()
    if not _pump["turning"]:
        _pump["turning"] = True
        _notch(controller, rect, field)


def _spoken(value):
    words = metromodel.spoken(value)
    return "%s %s" % (_pump["label"], words) if _pump["label"] else words


def _expected():
    """The volume once the notches still to come are turned."""
    if _level is None:
        return None
    return metromodel.after(_level, _pump["left"]) if _pump["left"] else _level


HELD_GAP = 0.35   # s: a press this soon after the last is a held key's repeat


def _say_soon(value):
    """A single press said at once; a held key's repeats only once it is let
    go of (every step of a held Alt+Shift+Page Up was said: the repeats come
    every 160 ms, the wait was 120 ms, 2026-11-08)."""
    now = time.time()
    repeat = now - _pump["at"] < HELD_GAP
    _pump["at"] = now
    if not repeat:
        ui.message(_spoken(value))
        return

    def say(at=now):
        if at == _pump["at"]:
            ui.message(_spoken(value))

    actuator.later(int(HELD_GAP * 1000), say)


def _notch(controller, rect, field):
    global _level
    if not actuator.melodyne_in_front(controller.pid):
        _stop(None)
        return
    from .mastervol import held
    if actuator._clicks["busy"] or held():
        # (Alt+Shift+Page Up still held: Melodyne would take Shift+wheel.)
        actuator.later(GAP_MS, _notch, controller, rect, field)
        return
    if _pump["left"] == 0:
        _pump["turning"] = False
        actuator.later(250, _check, controller, rect, field, _pump["gen"])
        return
    x, y = _centre(rect)
    if not actuator.on_melodyne(controller.pid, x, y):
        _stop(None)
        return
    step = 1 if _pump["left"] > 0 else -1
    winUser.setCursorPos(x, y)
    winUser.mouse_event(0x0800, 0, 0, (120 * step) & 0xFFFFFFFF, 0)    # MOUSEEVENTF_WHEEL
    _pump["left"] -= step
    if _level is not None:
        _level = metromodel.after(_level, step)
    actuator.later(GAP_MS, _notch, controller, rect, field)


def _check(controller, rect, field, gen, tries=None, began=None):
    """The volume read in the dial's tool tip: the pointer moved on the dial
    afresh (the wheel hid the tip), then looked for until it shows."""
    global _level
    if gen != _pump["gen"] or _pump["left"]:
        return                      # more turns came: checked after them
    x, y = _centre(rect)
    if began is None:
        if not actuator.melodyne_in_front(controller.pid) or actuator._clicks["busy"]:
            _stop(None)
            return
        _hover_afresh(x, y)
        actuator.later(760, _check, controller, rect, field, gen, 0, time.time())
        return
    value = read_tip(x, y)
    if value is None and time.time() - began < TIP_WAIT:
        actuator.later(60, _check, controller, rect, field, gen, tries + 1, began)
        return
    said = _pump["said"]
    devlog.trace("metronome: volume read %r (said %r)" % (value, said))
    if value is not None:
        _level = value
        _show(field, value)
        if (said is None or abs(value - said) >= 0.05) and (not _pump["quiet"] or _focused(field)):
            # (A read begun as the control was passed is not said elsewhere:
            # "-14.68 dB" came on the Tempo field, 2026-11-08.)
            ui.message(_spoken(value))
    elif said is None and not _pump["quiet"]:
        ui.message("Metronome volume not read")
    _stop(gen)


def _stop(gen):
    if gen is not None and gen != _pump["gen"]:
        return
    _pump["turning"] = False
    _pump["running"] = False
    _pump["quiet"] = False
    _pump["left"] = 0
    _pump["said"] = None
    home, _pump["home"] = _pump["home"], None
    if home and not actuator._clicks["busy"]:
        winUser.setCursorPos(*home)


def _focused(field):
    import api
    return field is not None and getattr(api.getFocusObject(), "field", None) is field


def _show(field, value):
    if field is not None:
        field.value = metromodel.spoken(value, bounded=False)


def read_tip(x, y):
    """The volume in the dial's tool tip (pointer at x, y), or None. The tip
    is a pale yellow box 17 px below the pointer, from its x on."""
    left, top, width, height = x - 4, y + 8, 260, 28
    colours = ocr.colours(left, top, width, height)
    if not colours or len(colours) < width * height:
        return None
    xs, ys = [], []
    for i, (r, g, b) in enumerate(colours):
        if r > 245 and g > 245 and b < 240:
            xs.append(i % width)
            ys.append(i // width)
    if len(xs) < 300:
        return None
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    lum = ocr.luminance(left + x0, top + y0, x1 - x0 + 1, y1 - y0 + 1)
    if not lum:
        return None
    return metromodel.value_from_words(glyphs.read_words(lum, glyphdata.METRONOME_TIP))


def read_now(controller, hwnd, field=None):
    """The volume read once (the Metronome control focused with it unknown)."""
    if _level is not None or _pump["running"]:
        return
    rect = icon_rect(hwnd)
    if rect is None or not actuator.melodyne_in_front(controller.pid) or actuator._clicks["busy"]:
        return
    _pump["running"] = True
    _pump["quiet"] = True          # (on focus: a failed read is not worth a word)
    _pump["said"] = None
    _pump["home"] = winUser.getCursorPos()
    _pump["gen"] += 1
    _check(controller, rect, field, _pump["gen"])


def level_words():
    return metromodel.spoken(_level, bounded=False) if _level is not None else ""
