"""
Melodyne studio's Sound Editor (under the notes) as a panel (F6), 2026-11-10.

Measured on Melodyne 5.4.2.006 (Default look, 100 %):
  * Tabs Lo, Harmonics, Hi, EQ, Synth (the chosen one drawn white).
  * Sliders without the mouse wheel (it does nothing on them); a drag moves
    them (Emphasis: 5 px right = +17 %, back to the start = 0 % again) and
    their tool tip ("Emphasis: +17 %") shows while the button is held, at once.
    The Gain knob is dragged up and down (3 px up = +0.5 dB).
  * Above: Emphasis, Dynamics; at the right Gain, Bypass (white while on) and
    the Sound Editor's menu. Below, by tab: Harmonics, Lo, Hi: Brilliance,
    Contour, Odd/Even, Comb; EQ: Brilliance, Contour, Tonality, Comb; Synth:
    Magnitudes, Phases (Resynthesize). The working area's own menu at its top
    left (not on Synth).
  * No undo step for any of it.

Places are measured from the Note Editor's left edge (the Sound Editor sits
under it) and from the bottom and right of the window. Everything here is
kept apart: what fails is said, nothing else is touched.
"""

import re
import time
from collections import namedtuple

import ui
import winUser

from . import actuator, devlog, ocr, winapi

TAB_ROW = 209       # px above the window's bottom: the tabs, Emphasis, Dynamics, Gain, Bypass
LOW_ROW = 22        # px above the bottom: the sliders under the display
MENU_BELOW = 29     # the working area's menu (its gear), below the tabs' row

TABS = (("Lo", 16, 25), ("Harmonics", 44, 68), ("Hi", 114, 25), ("EQ", 142, 47), ("Synth", 193, 48))
TOP_SLIDERS = (("Emphasis", 254, 99), ("Dynamics", 368, 99))
LOW_SLIDERS = {
    # (Comb: its rail only, 379-452 - its buttons at each side were inside the
    # old 365-463, and a button's digit with the knob's frame could look like
    # a knob, the press then a button's, 2026-11-10.)
    "Harmonics": (("Brilliance", 16, 98), ("Contour", 131, 98), ("Odd/Even", 249, 98), ("Comb", 379, 74)),
    "EQ": (("Brilliance", 16, 98), ("Contour", 131, 98), ("Tonality", 249, 98), ("Comb", 379, 74)),
    # (Their knobs rest at the left end: the frame's left line is 1 px inside
    # the rail - 101 left it outside, "not found", 2026-11-10.)
    "Synth": (("Magnitudes", 97, 104), ("Phases", 212, 104)),
}
LOW_SLIDERS["Lo"] = LOW_SLIDERS["Hi"] = LOW_SLIDERS["Harmonics"]
GAIN = -103          # x of the knob's middle, from the window's right edge
BYPASS = (-86, 46)   # x from the right edge, width
GEAR = -23           # the Sound Editor's menu, from the right edge
LOCAL_GEAR = 28      # the working area's menu, from the editor's left

KNOB_DARK = 45       # the knob's frame lines (the end icons are lighter)
KNOB_PAD = 6         # px looked at beyond Emphasis' and Dynamics' ends

# The bars of Harmonics, Lo, Hi and the bands of EQ (measured 2026-11-10):
# a white display above a strip of labels; in the strip a light line between
# two bars. A bar's top is dragged up or down, by the pixel (no dead zone),
# with its level in a tip under the strip ("+5.50 dB", 8 px up); Ctrl+click
# puts it back to its original level.
BAR_AREAS = ("Harmonics", "Lo", "Hi", "EQ")
DISPLAY_BELOW = 21   # px under the tabs' row: the display's top (the pane's
                     # height can differ; the strip and sliders keep to the bottom)
STRIP_TOP = 62       # the label strip under the bars
STRIP_MID = 52
TIP_BELOW = 27       # the tip's middle, above the bottom
DISPLAY_SIDE = 13    # the display's edges in from the editor's left / right
GEAR_ROWS = 20       # the display's top rows, where its menu's gear is
SEPARATOR = 180      # the strip's lines are lighter than this, its cells darker
BAR_CAP = 170        # a bar's top is a dark line; the display's level line is lighter
BAR_STEP = 2         # px a step (about 1.4 dB near the original level)
FINE_PX = 12         # px a fine step (Shift+Up/Down): dragged with Alt - 12 px moved
                     # Emphasis's knob 1 px, and Alt did not open the menu (2026-11-11)
FORMANT_STEP = 32    # px a formant step: about a semitone - with no bar chosen the
                     # drag gives about 3 ct a pixel (5 px +16 ct, 11 px +34 ct,
                     # live 2026-11-11; 20 px gave +374 ct only with a bar chosen)
FORMANT_PAGE = 160   # px: about five semitones (dragged 4 px at a time)
SELECTED = 165       # a chosen bar's face is darker than this (others lighter)

# Synth: three panes side by side (Spectrum, Formant, Amplitude), each with
# a check box at its top left that switches its envelope on and off
# (measured on the Synth picture, 2026-11-10: boxes 12 px, 180 px above the
# bottom, 12 px in from each pane's left; the panes 565 px apart on a display
# 1688 px wide - (width + 7) / 3).
ENVELOPES = ("Spectrum", "Formant", "Amplitude")
BOX_BELOW = 30       # px under the tabs' row: the Synth panes' check boxes
BOX_IN = 12
PANE_GAP = 7
TICK_DARK = 80       # the check mark; the box's frame is lighter

# The envelopes (measured 2026-11-11 on the Spectrum pane, each handle moved and
# undone; Melodyne shows no value while one is dragged, so time and level are
# read from where the handles are): the start and end handles are triangles
# pointing right (start: the level at time 0; end: the final level, and the
# time the glide to it ends), attack and sustain two half-triangles that stand
# as one down-pointing triangle at time 0 (their times; their level moves with
# the start's). The ruler under each pane: 0 to 0.5 s.
ENV_POINTS = ("start", "attack", "sustain", "end")
ENV_NEUTRAL = 104    # px under the tabs' row: the neutral line (level 0)
ENV_TIME0 = 13       # px right of the pane's inner left: time 0
ENV_HALF_S = 454     # px from time 0 to the ruler's 0.5 s mark
ENV_RULER_S = 0.5    # the ruler's second label (its first is 0)
ENV_RULER = 163      # px under the tabs' row: the ruler's labels
ENV_TOP = 24         # px under the tabs' row: the highest level (the pane's top)
ENV_BOTTOM = 157     # px under the tabs' row: the lowest (above the ruler)
ENV_STEP = 4         # px a level step (about 5 % up; 2 px gave +2 %, 50 presses to the top)
ENV_TIME_STEP = 10   # px a time step (about 11 ms)
ENV_DARK = 100
ENV_INK = 160        # the halves' top bars are mid grey
# where a handle is grabbed, from its point (inside its face, away from the
# others: the start's lower half, the halves' upper parts)
ENV_GRAB = {"start": (3, 3), "attack": (-4, -8), "sustain": (4, -8), "end": (3, -2)}
# Comb's buttons at each side of its slider (Harmonics, Lo, Hi: they slide
# the comb; EQ: the left one names the tonic). From the editor's left.
COMB_BUTTONS = (("left", 371), ("right", 462))
STEP_MS = 40
DRAG_START = 4       # px a drag needs before Melodyne moves the slider
DRAG_SETTLE_MS = 150 # ms held there, so Melodyne takes the drag as begun
PRESS_SETTLE_MS = 200  # ms after the button goes down before the first move (half before it)
HOLD_MAX = 1.2       # s at most the button is held while the tip is read
PRESS_GAP = 0.6      # s at least between two presses (not a double click; see press_gap)
MODIFIERS = (0x10, 0x11, 0x12)
FAILSAFE_MS = 4000   # the button is let go of after this (plus the move's own time), whatever happens
WAIT_MAX = 3.0       # s a step waits for a held key or a busy pointer before it is dropped

_state = {"busy": False, "queue": [], "pressed_at": 0.0, "last_bar": None}

# A queued step. quiet: False (said), True (a read on focus: said only if the
# slider still has the focus) or SILENT (never said: a bar chosen in Melodyne
# before a reset). bar: the bar it is for (bars only) - taken when the key
# came: Up then Right at once moved the next bar, as the step looked the bar
# up only when it ran (2026-11-10).
Step = namedtuple("Step", "controller field px quiet bar fine", defaults=(False,))
SILENT = "silent"


def shown(hwnd):
    """True if Options > Show Sound Editor is ticked."""
    owner = winapi.root(hwnd) or hwnd
    try:
        menu, command = winapi.menu_path_item(owner, ("Options", "Show Sound Editor"))
        return bool(menu) and bool(winapi.menu_checked(owner, menu, command))
    except Exception:
        return False


def _base(layout):
    bar = layout.editor_bar()
    return bar[0] if bar else None


def fields(controller, layout, hwnd):
    """The panel's controls, or [] if the Sound Editor is not shown."""
    from . import forms
    from .mainwin import probe_lit
    if not shown(hwnd):
        return []
    base = _base(layout)
    if base is None:
        return []
    s = layout.scale
    bottom = layout.origin[1] + layout.size[1]
    right = layout.origin[0] + layout.size[0]
    inspector = getattr(controller, "_inspector", None)
    if inspector is not None and inspector[0] > layout.origin[0] + layout.size[0] // 2:
        right -= int(206 * s)      # the Inspector on the right narrows it, as the Note Editor
    # The tabs' row found on the screen (the pane's height can differ); the
    # measured place if not found.
    top_y = tab_row(layout, base)
    if top_y is None:
        # Not seen (a layout not measured): the upper row is left out rather
        # than clicked blind; the lower sliders stay.
        devlog.trace("sound editor: tabs' row not found - the panel is not offered")
        return []
    low_y = bottom - int(LOW_ROW * s)
    out = []
    current = None
    lit = []
    for name, x, w in TABS:
        f = controller._field(forms.RADIO, "%s tab" % name, (base + int(x * s), top_y - int(9 * s), int(w * s), int(18 * s)), "lit")
        f.group = "tabs"
        f.checked = probe_lit(f)
        if f.checked:
            lit.append(name)
        out.append(f)
    if len(lit) == 1:
        current = lit[0]
    for name, x, w in TOP_SLIDERS:
        top = _slider(controller, name, (base + int(x * s), top_y - int(9 * s), int(w * s), int(18 * s)))
        # At its left end (End) the knob's frame lies on the box's edge, past
        # the rectangle: "Emphasis not found" for every key after End - and 0
        # could not put it back (2026-11-11). Looked for a little wider (the
        # tabs end 13 px to the left, Emphasis and Dynamics are 15 px apart).
        top.search_pad = int(KNOB_PAD * s)
        out.append(top)
    gain = controller._field(forms.VOLUME, "Gain", (right + int((GAIN - 9) * s), top_y - int(9 * s), int(18 * s), int(18 * s)),
                             None, "Up and Down: a step. 0: reset")
    gain.sound = "vertical"
    out.append(gain)
    out.append(controller._field(forms.TOGGLE, "Bypass", (right + int(BYPASS[0] * s), top_y - int(9 * s), int(BYPASS[1] * s), int(18 * s)),
                                 "lit", "The sound unedited, to compare"))
    menu = controller._field(forms.BUTTON, "Sound Editor menu", (right + int((GEAR - 8) * s), top_y - int(8 * s), int(16 * s), int(16 * s)))
    menu.menu = True
    out.append(menu)
    # Several working areas side by side (Ctrl+click on the tabs, measured
    # 2026-11-11 with Harmonics and Hi): the width is shared as the Synth panes
    # share theirs (7 px between), and each area is laid out as a single one,
    # in the tabs' order. Its controls then carry its name ("Hi Brilliance").
    width = right - base - 2 * int(DISPLAY_SIDE * s)
    step = (width + int(PANE_GAP * s)) / float(max(1, len(lit)))
    for k, name in enumerate(lit):
        area_base = int(base + k * step)
        area_right = int(base + k * step + step) - int(PANE_GAP * s) + 2 * int(DISPLAY_SIDE * s)
        out.extend(_area_fields(controller, name, area_base, area_right, top_y, bottom, low_y, s,
                                "%s " % name if len(lit) > 1 else ""))
    for f in out:
        # Grey icons here say nothing: the gears are always grey and Bypass is
        # never unavailable ("Bypass unavailable" was said, and Space then did
        # nothing, 2026-11-10).
        f.greyable = False
    devlog.trace("sound editor: tab %s, %d controls; base %d, tabs' row %d, bottom %d, right %d" % (
        current, len(out), base, top_y, bottom, right))
    return out


def _area_fields(controller, name, base, right, top_y, bottom, low_y, s, prefix):
    """One working area's controls; base and right as for a single area."""
    from . import forms
    out = []
    if name != "Synth":
        local = controller._field(forms.BUTTON, "%s menu" % name,
                                  (base + int((LOCAL_GEAR - 8) * s), top_y + int((MENU_BELOW - 8) * s), int(16 * s), int(16 * s)))
        local.menu = True
        out.append(local)
    if name in BAR_AREAS:
        left = base + int(DISPLAY_SIDE * s)
        display_top = top_y + int(DISPLAY_BELOW * s)
        rect = (left, display_top, right - int(DISPLAY_SIDE * s) - left,
                bottom - int(STRIP_TOP * s) - display_top)
        label = "EQ bands" if name == "EQ" else "%s bars" % name
        bars = controller._field(forms.VOLUME, label, rect, None,
                                 "Left and Right: a bar. Up and Down: its level. 0: back to the original level")
        bars.sound = "bars"
        bars.pid = controller.pid
        bars.area = name
        bars.scale = s
        bars.strip_y = bottom - int(STRIP_MID * s)
        bars.tip_y = bottom - int(TIP_BELOW * s)
        bars.value = bar_name(bars)
        out.append(bars)
        # Formants: dragged sideways in the strip under the bars (all of them,
        # or the chosen ones); Melodyne shows "Formants: +374 ct" meanwhile;
        # Ctrl+click in the strip puts them back (measured 2026-11-11).
        formants = controller._field(forms.VOLUME, "%s formants" % name, rect, None,
                                     "Up and Down: about a semitone. 0: back to the original formants")
        formants.sound = "formant"
        formants.pid = controller.pid
        formants.area = name
        formants.scale = s
        formants.strip_y = bars.strip_y
        formants.tip_y = bars.tip_y
        out.append(formants)
        # A choice of bars made by hand (two or more dark ones) is kept as such.
        try:
            shown_now = selected_bars(bars)
            _user_sel[name] = bool(shown_now) and (_user_sel.get(name, False) or len(shown_now) >= 2)
        except Exception:
            _user_sel[name] = False
    for slider, x, w in LOW_SLIDERS.get(name, ()):
        out.append(_slider(controller, prefix + slider, (base + int(x * s), low_y - int(9 * s), int(w * s), int(18 * s))))
    if name in BAR_AREAS:
        for side, x in COMB_BUTTONS:
            # ("Comb left", not "... button": NVDA says the role after it.)
            b = controller._field(forms.BUTTON, "%sComb %s" % (prefix, side),
                                  (base + int((x - 8) * s), low_y - int(9 * s), int(16 * s), int(18 * s)),
                                  None, "Shifts the comb" if name != "EQ" else "Chooses the tonic")
            b.comb = side
            b.area = name
            out.append(b)
    if name == "Synth":
        out.extend(_envelope_boxes(controller, base, right, top_y + int(BOX_BELOW * s), s))
    return out


def _envelope_boxes(controller, base, right, y, s):
    """The Synth panes' check boxes (on row y), each only where a box is seen."""
    from . import forms
    left = base + int(DISPLAY_SIDE * s)
    width = right - int(DISPLAY_SIDE * s) - left
    step = (width + int(PANE_GAP * s)) / 3.0
    out = []
    for i, name in enumerate(ENVELOPES):
        x = int(left + BOX_IN * s + i * step)
        rect = _find_box(x, y, s)
        if rect is None:
            devlog.trace("sound editor: %s check box not seen at %d,%d" % (name, x, y))
            continue
        box = controller._field(forms.CHECKBOX, "%s envelope" % name, rect, None,
                                "Switches the %s envelope on and off" % name.lower())
        box.probe = probe_ticked
        out.append(box)
        out.append(_envelope_field(controller, name, rect, y, s, int(step) - int(PANE_GAP * s) - int(2 * s)))
    return out


def _ruler_marks(left, width, y, s):
    """The ruler's labels under an envelope ("0", "0.5"): the middles of the
    first two clusters of ink on row y - each label stands at its time, so
    this is the time scale whatever the pane's width (panes are narrower with
    areas side by side). None if not two."""
    lum = ocr.luminance(left, y - int(3 * s), width, int(7 * s))
    if not lum:
        return None
    cols = [x for x in range(width) if any(row[x] < 120 for row in lum)]
    groups = []
    for x in cols:
        if groups and x - groups[-1][-1] <= int(6 * s):
            groups[-1].append(x)
        else:
            groups.append([x])
    if len(groups) < 2:
        return None
    return tuple(left + (g[0] + g[-1]) // 2 for g in groups[:2]) + (len(groups),)


def _ruler_number(text):
    """"0.5", "0,5", "O.1", "1" -> a float; None if not a number."""
    t = text.strip().replace(",", ".").replace("O", "0").replace("o", "0")
    if t.endswith("s"):
        t = t[:-1].strip()
    if len(t) > 1 and t[0] == "0" and "." not in t and t.isdigit():
        t = "0." + t[1:]           # ("05": the dot lost by OCR - read as 0.5, not 5)
    try:
        return float(t)
    except ValueError:
        return None


def _ruler_groups(left, width, y, s):
    """The ruler's labels as (first x, last x) of their ink, on row y."""
    lum = ocr.luminance(left, y - int(3 * s), width, int(7 * s))
    if not lum:
        return []
    cols = [x for x in range(width) if any(row[x] < 120 for row in lum)]
    groups = []
    for x in cols:
        if groups and x - groups[-1][-1] <= int(6 * s):
            groups[-1].append(x)
        else:
            groups.append([x])
    return [(left + g[0], left + g[-1]) for g in groups if g[-1] - g[0] >= int(2 * s)]


def _read_ruler(field, left, width, y, s, tries=12, then=None):
    """The ruler's labels read one by one (Windows' OCR found nothing in the
    whole row - "ruler not read ([])", live 2026-11-11 - but reads a short
    value alone, as Comb's "1" and "3"): the first and the last; the scale
    from them. then(True / False) when known or not."""
    groups = _ruler_groups(left, width, y, s)
    if len(groups) < 2:
        devlog.trace("sound editor: %s ruler labels not seen (%s)" % (field.label, groups))
        if then:
            then(False)
        return
    ends = [groups[0], groups[-1]]
    values = []
    # First by the labels' shapes (instant, no OCR: Windows' OCR read "0.5" as
    # nothing or "0", live 2026-11-11); OCR only for a label not learnt.
    shaped = [(( a + b) // 2, _ruler_label(a, b, y, s)) for a, b in ends]
    if all(v is not None for _x, v in shaped):
        values[:] = shaped

    def finish():
        if len(values) == 2 and None not in [v for _x, v in values]:
            (x1, t1), (x2, t2) = values
            per_s = (x2 - x1) / (t2 - t1) if t2 > t1 else 0
            # (A misread label gives an absurd scale: the pane must show
            # between 0.05 s and two minutes, or the time is "not read".)
            if t2 > t1 and x2 - x1 > int(30 * s) and 0.05 <= width / per_s <= 120:
                field.time0_x = int(round(x1 - t1 * per_s))
                field.half_x = int(round(field.time0_x + ENV_RULER_S * per_s))
                field.time_known = True
                field.ruler_sig = _ruler_sig(field) if hasattr(field, "ruler_y") else None
                devlog.trace("sound editor: %s ruler %s -> 0 s at %d, 0.5 s at %d" % (
                    field.label, values, field.time0_x, field.half_x))
                if then:
                    then(True)
                return
        devlog.trace("sound editor: %s ruler not read (%s)" % (field.label, values))
        if then:
            then(False)

    def read(i, left_tries):
        if i >= len(ends):
            finish()
            return
        a, b = ends[i]
        pad = int(3 * s)

        def got(text):
            values.append(((a + b) // 2, _ruler_number(text or "")))
            read(i + 1, tries)

        if not ocr.recognize_value(a - pad, y - int(6 * s), b - a + 1 + 2 * pad, int(12 * s), got):
            if left_tries > 0:
                actuator.later(200, read, i, left_tries - 1)
            else:
                finish()

    if len(values) == 2:
        finish()
        return
    read(0, tries)


def _ruler_label(a, b, y, s):
    """A ruler label's number read by its shapes (glyphdata.RULER_LABEL), or None."""
    from . import glyphdata, glyphs
    lum = ocr.luminance(a - 2, y - int(6 * s), b - a + 5, int(13 * s))
    if not lum:
        return None
    ink = [[v < 150 for v in row] for row in lum]
    try:
        text = glyphs._read_ink(ink, glyphdata.RULER_LABEL, 6)
    except Exception:
        return None
    return _ruler_number(text) if text else None


def _envelope_field(controller, name, box, box_y, s, width=None):
    """One slider for an envelope's four points (its pane found from its box:
    the pane's inner left is 5 px left of the box)."""
    from . import forms
    tab_y = box_y - int(BOX_BELOW * s)
    inner = box[0] - int(5 * s)
    width = width or int(552 * s)
    rect = (inner, tab_y + int(DISPLAY_BELOW * s), width, int((ENV_BOTTOM - DISPLAY_BELOW + 12) * s))
    f = controller._field(forms.VOLUME, "%s envelope points" % name, rect, None,
                          "Left and Right: a point. Up and Down: its level. "
                          "Page Up and Page Down: its time. 0: back to neutral")
    f.sound = "envelope"
    f.pid = controller.pid
    f.area = name
    f.scale = s
    f.neutral_y = tab_y + int(ENV_NEUTRAL * s)
    f.top_y = tab_y + int(ENV_TOP * s)
    f.bottom_y = tab_y + int(ENV_BOTTOM * s)
    # The time scale: dragging the ruler zooms it (measured 2026-11-11: 30 px
    # gave labels 0, 0.1 ... 0.5 with 0.5 at x 749, not 0 and 0.5 at 687), so
    # it is read from what the labels say (OCR, below). Meanwhile - and if
    # that fails - the pixels serve only for the usual ruler of two labels
    # ("0", "0.5", 60-95 % apart); otherwise the time is not said.
    ruler_y = tab_y + int(ENV_RULER * s)
    f.ruler_y = ruler_y + int(1 * s)
    f.ruler_x = inner + width // 2          # (where the ruler is dragged to zoom)
    marks = _ruler_marks(inner, width, ruler_y, s)
    f.time_known = bool(marks and marks[2] == 2 and 0.6 * width <= marks[1] - marks[0] <= 0.95 * width)
    if f.time_known:
        f.time0_x, f.half_x = marks[0], marks[1]
    else:
        f.time0_x = inner + int(ENV_TIME0 * s)
        f.half_x = f.time0_x + int(ENV_HALF_S * s)
    _read_ruler(f, inner, width, ruler_y, s)
    f.ruler_sig = _ruler_sig(f)
    f.value = env_words(f, env_point(f), env_points(f))
    return f


def _find_box(cx, cy, s):
    """The check box around (cx, cy): its frame found within 10 px (the
    reckoned place was 1 px off), as (left, top, width, height); None if
    there is no box of about 12 px (checked on the Synth picture: all three
    found exactly, none on bare display)."""
    r = int(10 * s)
    n = 2 * r + 1
    lum = ocr.luminance(cx - r, cy - r, n, n)
    if not lum:
        return None
    need = int(10 * s)
    rows = [y for y in range(n) if sum(1 for v in lum[y] if v < 200) >= need]
    cols = [x for x in range(n) if sum(1 for y in range(n) if lum[y][x] < 200) >= need]
    if len(rows) < 2 or len(cols) < 2:
        return None
    top, bottom, left, right = rows[0], rows[-1], cols[0], cols[-1]
    if not (int(9 * s) <= bottom - top <= int(15 * s) and int(9 * s) <= right - left <= int(15 * s)):
        return None
    return (cx - r + left, cy - r + top, right - left + 1, bottom - top + 1)


def probe_ticked(field):
    """True if the box shows its check mark (dark pixels inside)."""
    left, top, width, height = field.rect
    lum = ocr.luminance(left + 2, top + 2, width - 4, height - 4)
    if not lum:
        return False
    return sum(1 for row in lum for v in row if v < TICK_DARK) >= 5


def say_comb(controller, field):
    """After a Comb button: what both buttons show now ("1", "3"; in EQ the
    tonic's name)."""
    buttons = [f for f in field.form.fields
               if getattr(f, "comb", None) and getattr(f, "area", None) == getattr(field, "area", None)]
    texts = {}

    def read(i):
        if i >= len(buttons):
            words = ", ".join("%s %s" % (b.comb, texts.get(b.comb) or "unread") for b in buttons)
            devlog.trace("sound editor: comb buttons %s" % words)
            ui.message(words)
            return
        b = buttons[i]

        def got(text):
            text = (text or "").strip()
            texts[b.comb] = text
            b.value = text
            read(i + 1)

        # (Short captions - "1", "3", a note name - read with an anchor word.)
        if not ocr.recognize_value(*b.rect, got):
            if tries[0] > 20:
                read(i + 1)
                return
            tries[0] += 1
            actuator.later(150, read, i)

    tries = [0]
    read(0)


def tab_row(layout, base):
    """Screen y of the middle of the tabs' row, or None: the row where of the
    five tabs' faces exactly one is white (the chosen tab) and the others
    the grey of a button, for at least 6 rows running (a tab is 18 px high)."""
    s = layout.scale
    bottom = layout.origin[1] + layout.size[1]
    top = max(layout.origin[1], bottom - int(600 * s))
    height = bottom - int(100 * s) - top
    width = int(260 * s)
    if height <= 0:
        return None
    lum = ocr.luminance(base, top, width, height)
    if not lum:
        return None
    # 3 px inside each tab's left edge: its face, before the letters (the
    # middle of "Harmonics" is ink).
    centres = [int((x + 3) * s) for _n, x, w in TABS]
    runs, run = [], []
    for y, row in enumerate(lum):
        values = [row[c] for c in centres if c < len(row)]
        ok = len(values) == len(TABS) and all(150 <= v <= 255 for v in values) and             sum(1 for v in values if v >= 235) == 1
        if ok:
            run.append(y)
        elif run:
            runs.append(run)
            run = []
    if run:
        runs.append(run)
    # A tab's face is 18 px high. The harmonics bars below show the same
    # white-and-grey (the "<" bar white, the others grey: taken for the tabs'
    # row, 112 px above the bottom instead of 209, 2026-11-10), and so can the
    # Note Editor's rows above: a run counts only if Emphasis's knob (two dark
    # frame lines, which neither has) is found on that row.
    runs = [r for r in runs if int(12 * s) <= len(r) <= int(24 * s)]
    candidates = [top + (r[0] + r[-1]) // 2 for r in reversed(runs)]
    expected = bottom - int(TAB_ROW * s)
    candidates.sort(key=lambda y: abs(y - expected))
    for y in candidates + [expected]:
        if _emphasis_at(base, y, s):
            devlog.trace("sound editor: tabs' row at %d (%d px above the bottom)" % (y, bottom - y))
            return y
    devlog.trace("sound editor: tabs' row not seen (candidates %s)" % candidates)
    return None


def _emphasis_at(base, y, s):
    """True if the Emphasis slider's knob is on row y."""
    name, x, w = TOP_SLIDERS[0]
    left = base + int(x * s)
    lum = ocr.luminance(left, y - 6, int(w * s), 9)
    return bool(lum) and _knob_x(lum, left, y) is not None


def _slider(controller, name, rect):
    from . import forms
    f = controller._field(forms.VOLUME, name, rect, None, "Up and Down: a step. 0: reset")
    f.sound = "horizontal"
    return f


# -- the knob ---------------------------------------------------------------

def knob(field, bar=None):
    """Screen (x, y) of the slider's knob (its dark frame; on the bars, the
    top of bar `bar`), or None."""
    left, top, width, height = field.rect
    if field.sound == "vertical":
        return left + width // 2, top + height // 2
    if field.sound == "bars":
        return bar_point(field, bar, body=_user_sel.get(field.area, False))
    if field.sound == "formant":
        return (left + width // 2, field.strip_y)
    cy = top + height // 2
    pad = getattr(field, "search_pad", 0)
    lum = ocr.luminance(left - pad, cy - 6, width + 2 * pad, 9)
    if not lum:
        return None
    found = _knob_x(lum, left - pad, cy)
    if found is None:
        # (A picture, to see why: on a friend's PC the sliders did not move.)
        devlog.picture("knob", left - pad - 10, cy - 12, width + 2 * pad + 20, 24)
    return found


def _knob_x(lum, left, cy):
    """The knob: its frame's two dark upright lines, 8-22 px apart. Other
    dark marks in the slider (Comb's "1" and "3", 2026-11-10) are not two
    such lines (the frame spanning all of them was taken for the knob)."""
    width = len(lum[0])
    dark = [x for x in range(width) if sum(1 for row in lum if row[x] < KNOB_DARK) >= 2]
    groups = []
    for x in dark:
        if groups and x - groups[-1][-1] <= 1:
            groups[-1].append(x)
        else:
            groups.append([x])
    for a, b in zip(groups, groups[1:]):
        if len(a) <= 3 and len(b) <= 3 and 8 <= b[0] - a[-1] <= 22:
            return left + (a[0] + b[-1]) // 2, cy
    return None


# -- the bars ----------------------------------------------------------------

_bars = {}           # area -> the bar chosen (0 is "<", 1 the fundamental)


def bar_index(field):
    return _bars.get(field.area, 1)


NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
EQ_FIRST_OCTAVE = 2  # EQ's first band (after "<") is C 2: measured 2026-11-11 -
                     # the band under its "100" Hz mark is G 2 (98 Hz), under
                     # "12800" G 9; octaves as in the Inspector (F# 4 = 373 Hz)


def bar_name(field, index=None):
    index = bar_index(field) if index is None else index
    if index == 0:
        return "below the lowest band" if field.area == "EQ" else "below the fundamental"
    if field.area == "EQ":
        # A semitone a band, from C 2.
        return "%s %d" % (NOTE_NAMES[(index - 1) % 12], EQ_FIRST_OCTAVE + (index - 1) // 12)
    return "harmonic %d" % index


def covered(field):
    """True if another window lies over the bars' strip anywhere (Windows'
    hidden-icons flyout over its right half: its dark face was read as no
    bars, and the last bar was called harmonic 140 instead of 172,
    2026-11-10)."""
    left, _top, width, _h = field.rect
    pid = getattr(field, "pid", None) or winapi.thread_and_process(field.form.hwnd)[1]
    for i in range(17):
        x = left + width * i // 16 - (1 if i == 16 else 0)
        if not actuator.on_melodyne(pid, x, field.strip_y):
            return True
    return False


def bar_cells(field):
    """The bars' (left, right) screen x, from the light lines in the label
    strip; [] if not seen (or a window lies over it)."""
    if covered(field):
        return []
    left, _top, width, _h = field.rect
    lum = ocr.luminance(left, field.strip_y, width, 1)
    if not lum:
        return []
    row = list(lum[0])
    # The display's own edges bound the first and last bar: with the Sound
    # Editor focused its frame is drawn dark there (no light line), and "<"
    # was skipped - every harmonic then had the next one's number (2026-11-11).
    # Every cell counts, the narrowest high harmonics too.
    cells, start = [], None
    for x, v in enumerate(row[1:-1], 1):
        if v < SEPARATOR:
            if start is None:
                start = x
        else:
            if start is not None:
                cells.append((left + start, left + x - 1))
            start = None
    if start is not None:
        cells.append((left + start, left + len(row) - 2))
    return cells


def bar_point(field, index=None, body=False):
    """Where a bar's top is pressed (the chosen one if index is None): (x, y),
    or None (the bar not seen, or at the very bottom, where a press would be
    in the strip). body: its face instead (dragged there, all the chosen bars
    move together - the manual's "medium-dark area within the selection")."""
    cells = bar_cells(field)
    index = bar_index(field) if index is None else index
    if index >= len(cells):
        return None
    a, b = cells[index]
    x = (a + b) // 2
    _left, top, _w, height = field.rect
    skip = int(GEAR_ROWS * field.scale)
    if height - skip < 8:
        return None     # (a display squeezed to nothing on a small screen)
    lum = ocr.luminance(x, top + skip, 1, height - skip)
    if not lum:
        return None
    # The bar's top is its dark line: the thin level line across the display
    # is lighter (taken for the top, a press above a short bar would start a
    # range selection instead).
    # In playback balls bounce over the bars: a dark line counts as a bar's
    # top only with the bar's face under it ("<" is a line alone).
    for i, row in enumerate(lum):
        if row[0] < BAR_CAP:
            below = [r[0] for r in lum[i + 3:i + 6]]
            if index == 0 or all(v < 235 for v in below):
                y = top + skip + i
                if body:
                    face = (y + top + height) // 2
                    return (x, face) if top + height - y > int(12 * field.scale) else None
                return (x, y + 1) if y + 2 < top + height else None
    # A bar reaching into the top rows (where the gear is): pressed at the top
    # of the face that is seen - a drag in a bar's face moves it as well.
    if len(lum) > 6 and all(r[0] < 235 for r in lum[:6]):
        return (x, top + skip + 1)
    return None


_user_sel = {}       # area -> a choice of bars made with Space / Shift+Space


def chosen_bars(field):
    """Indexes of the bars shown chosen (their faces darker), from pixels; None
    if they cannot be seen (a window over them - "none chosen" was said then,
    and the choice forgotten). Two rows, both dark: in playback the bouncing
    balls pass over one."""
    cells = bar_cells(field)
    if not cells:
        return None
    bottom = field.rect[1] + field.rect[3]
    y1, y2 = bottom - int(6 * field.scale), bottom - int(10 * field.scale)
    lum = ocr.luminance(cells[0][0], y2, cells[-1][1] - cells[0][0] + 1, y1 - y2 + 1)
    if not lum:
        return None
    out = []
    for i, (a, b) in enumerate(cells):
        x = (a + b) // 2 - cells[0][0]
        if lum[-1][x] < SELECTED and lum[0][x] < SELECTED:
            out.append(i)
    return out


def selected_bars(field):
    return chosen_bars(field) or []


COVERED = "covered"


def _hand_choice(field):
    """The bars chosen by hand (Space, Shift+Space), COVERED if they cannot be
    seen now, or None: no such choice - or it is gone (let go of in Melodyne
    with the mouse: Up was refused for ever as "not chosen")."""
    if not _user_sel.get(field.area):
        return None
    now = chosen_bars(field)
    if now is None:
        return COVERED
    if not now:
        _user_sel[field.area] = False
        return None
    return now


def choose_bar(controller, field, step=0, end=None):
    """Left / Right (step), Home / End (end): another bar; its name said, its
    level read after (quietly, if it is still the one chosen)."""
    cells = bar_cells(field)
    if not cells:
        ui.message("bars partly covered by another window" if covered(field) else "bars not seen")
        return
    index = bar_index(field)
    if end == "top":
        index = 0
    elif end == "bottom":
        index = len(cells) - 1
    else:
        index = max(0, min(len(cells) - 1, index + step))
    _bars[field.area] = index
    name = bar_name(field, index)
    hand = _hand_choice(field)
    if hand is not None:
        # (Read from the pixels: a press would choose this bar alone.)
        if hand == COVERED:
            name += ", covered by another window"
        elif index in hand:
            name += ", chosen"
        field.value = name
        ui.message(name)
        return
    field.value = name
    ui.message(name)
    # Only the last bar arrowed to is read (arrowing past ten bars would
    # queue ten presses).
    _state["queue"] = [q for q in _state["queue"] if not (q.field is field and q.quiet is True)]
    actuator.later(350, _read_bar, controller, field, index)


def _read_bar(controller, field, index):
    if bar_index(field) == index:
        read_now(controller, field)


# -- the envelopes ------------------------------------------------------------

_env = {}            # envelope name -> the point chosen (an index in ENV_POINTS)


def env_point(field):
    return ENV_POINTS[_env.get(field.area, 0)]


def env_covered(field):
    """True if another window lies over the envelope's pane (its pixels would
    give wrong values)."""
    left, top, width, height = field.rect
    # (Melodyne's process kept on the field: while the panel is being built the
    # field has no form yet - its hwnd was asked for and the Sound Editor panel
    # was not offered at all, 2026-11-11.)
    pid = getattr(field, "pid", None) or winapi.thread_and_process(field.form.hwnd)[1]
    for fx in (0.05, 0.5, 0.95):
        for fy in (0.3, 0.7):
            if not actuator.on_melodyne(pid, left + int(width * fx), top + int(height * fy)):
                return True
    return False


def env_points(field):
    """{point: (x, y)} on the screen - x its time, y its level - for the
    points seen (checked offline on nine pictures of moved handles); {} if a
    window lies over the pane."""
    if env_covered(field):
        return {}
    left, top, width, height = field.rect
    lum = ocr.luminance(left, top, width, height)
    if not lum:
        return {}
    skip = int(GEAR_ROWS * field.scale)

    def ink(x, y, limit):
        return 0 <= y < len(lum) and 0 <= x < len(lum[0]) and lum[y][x] < limit

    found, tris = {}, []
    for x in range(len(lum[0])):
        y = skip
        while y < len(lum) - 12:
            if lum[y][x] < ENV_DARK:
                start = y
                while y < len(lum) and lum[y][x] < ENV_DARK:
                    y += 1
                tall = y - start
                if 10 <= tall <= 16:
                    lbar = sum(1 for d in range(2, 7) if any(ink(x - d, start + r, ENV_INK) for r in (-1, 0, 1)))
                    rbar = sum(1 for d in range(2, 7) if any(ink(x + d, start + r, ENV_INK) for r in (-1, 0, 1)))
                    if lbar >= 4 or rbar >= 4:
                        tip = (left + x, top + start + 12)
                        if lbar >= 4:
                            found.setdefault("attack", tip)
                        if rbar >= 4:
                            found.setdefault("sustain", tip)
                    elif tall <= 13 and (ink(x + 1, start, ENV_INK) or ink(x + 1, start + 1, ENV_INK)):
                        tris.append((left + x, top + (start + y - 1) // 2))
            y += 1
    if tris:
        tris.sort()
        found["start"] = tris[0]
        if len(tris) > 1 and tris[-1][0] - tris[0][0] > 20:
            found["end"] = tris[-1]
    return found


def _level_y(point, xy):
    """The level's row: a triangle's middle; a half's tip is a row above it."""
    return xy[1] + (1 if point in ("attack", "sustain") else 0)


def env_level(field, y):
    """Percent of the way from the neutral line to the top (+) or bottom (-)."""
    if y < field.neutral_y:
        return round(100.0 * (field.neutral_y - y) / max(1, field.neutral_y - field.top_y))
    return -round(100.0 * (y - field.neutral_y) / max(1, field.bottom_y - field.neutral_y))


def _ruler_sig(field):
    """Where the ruler's labels are (cheap: one row of pixels)."""
    left, _top, width, _h = field.rect
    lum = ocr.luminance(left, field.ruler_y - 1, width, 1)
    if not lum:
        return None
    ink = [x for x, v in enumerate(lum[0]) if v < 120]
    groups = []
    for x in ink:
        if groups and x - groups[-1][-1] <= int(6 * field.scale):
            groups[-1].append(x)
        else:
            groups.append([x])
    # (Labels only: a thin line - the playhead in playback - is left out, or
    # the scale would be read again all the time.)
    return tuple((g[0] + g[-1]) // 2 for g in groups if g[-1] - g[0] >= int(2 * field.scale))


def _check_ruler(field):
    """A ruler zoomed since it was read (by the mouse): read again; the time
    is "not read" until then rather than wrong."""
    if not hasattr(field, "ruler_y"):
        return
    sig = _ruler_sig(field)
    if sig is not None and sig != getattr(field, "ruler_sig", sig):
        devlog.trace("sound editor: %s ruler changed - read again" % field.label)
        field.time_known = False
        field.ruler_sig = sig
        _read_ruler(field, field.rect[0], field.rect[2], field.ruler_y - int(1 * field.scale), field.scale)


def env_time(field, x):
    """Seconds at screen x, or None if the ruler's scale is not known."""
    _check_ruler(field)
    if not getattr(field, "time_known", True):
        return None
    return max(0.0, ENV_RULER_S * (x - field.time0_x) / float(field.half_x - field.time0_x))


def _fmt_time(t):
    if t is None:
        return "time not read"
    return "0 s" if t < 0.005 else "%.2f s" % t


def _fmt_level(v):
    return "0 %" if v == 0 else "%+d %%" % v


def env_words(field, point, pts, changed=None):
    """What is said of a point: its name and values ("attack, 0.02 s"); with
    `changed` ("time" or "level") only that value."""
    xy = pts.get(point)
    if xy is None:
        return "covered by another window" if env_covered(field) else "%s not seen" % point
    time_ = _fmt_time(env_time(field, xy[0]))
    level = _fmt_level(env_level(field, _level_y(point, xy)))
    if changed == "time":
        return time_
    if changed == "level":
        return level
    parts = {"start": [level], "attack": [time_], "sustain": [time_, level], "end": [time_, level]}[point]
    return ", ".join([point] + parts)


def choose_point(controller, field, step=0, end=None):
    """Left / Right, Home / End: another point of the envelope, said with its values."""
    index = _env.get(field.area, 0)
    if end == "top":
        index = 0
    elif end == "bottom":
        index = len(ENV_POINTS) - 1
    else:
        index = max(0, min(len(ENV_POINTS) - 1, index + step))
    _env[field.area] = index
    words = env_words(field, ENV_POINTS[index], env_points(field))
    field.value = words
    ui.message(words)


def env_move(controller, field, dx=0, dy=0, reset=False):
    """A step of the chosen point: dx (time) or dy (level) px, or back to neutral."""
    if not actuator.melodyne_in_front(controller.pid):
        ui.message("Melodyne is not in front")
        return
    _state["queue"].append(Step(controller, field, ("env", dx, dy, reset), False, env_point(field)))
    if not _state["busy"]:
        _next()


def _env_neutral(field, point):
    """Where a point is at neutral: (x or None, y or None) for its level row."""
    end_x = field.time0_x + int(452 * field.scale)     # (the end's side at 0.5 s)
    return {"start": (None, field.neutral_y),
            "attack": (field.time0_x, None),
            "sustain": (field.time0_x, field.neutral_y),
            "end": (end_x, field.neutral_y)}[point]


def _env_drag(controller, field, point, dx, dy, reset, since=None):
    if not _ready(controller, field, lambda t: _env_drag(controller, field, point, dx, dy, reset, t), False, since):
        return
    pts = env_points(field)
    xy = pts.get(point)
    if xy is None:
        ui.message("%s not seen" % point)
        _next()
        return
    if reset:
        nx, ny = _env_neutral(field, point)
        dx = 0 if nx is None else nx - xy[0]
        dy = 0 if ny is None else ny - _level_y(point, xy)
        if not dx and not dy:
            ui.message(env_words(field, point, pts))
            _next()
            return
    gx, gy = ENV_GRAB[point]
    x, y = xy[0] + int(gx * field.scale), xy[1] + int(gy * field.scale)
    if not actuator.on_melodyne(controller.pid, x, y):
        ui.message("%s covered by another window" % field.label)
        _next()
        return
    before = (xy[0], _level_y(point, xy))
    home = winUser.getCursorPos()
    actuator._clicks["busy"] = True
    _state["pressed_at"] = time.time()
    # (Out to 4 px first for a shorter move, then back: as on the sliders.)
    path = []
    for d, axis in ((dx, 0), (dy, 1)):
        if d:
            sgn = 1 if d > 0 else -1
            reach = sgn * max(abs(d), DRAG_START)
            seg = list(range(sgn, reach + sgn, sgn))
            if abs(d) < DRAG_START:
                seg += list(range(reach - sgn, d - sgn, -sgn))
            path += [(v, 0) if axis == 0 else (0, v) for v in seg]
    holding = [False]
    finished = [False]

    def failsafe():
        # A button left down would drag: let go of, whatever went wrong.
        if not finished[0]:
            devlog.trace("sound editor: %s %s timed out, button let go" % (field.label, point))
            let_go(False)

    def let_go(said):
        if finished[0]:
            return
        finished[0] = True
        if holding[0]:
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            holding[0] = False
        actuator._clicks["busy"] = False
        if home:
            winUser.setCursorPos(*home)
        if said:
            actuator.later(150, report)
        else:
            _next()

    def report():
        # (The queue goes on whatever happens here.)
        try:
            pts = env_points(field)
            now = pts.get(point)
            if now is None:
                words = "%s not seen" % point
            elif (now[0], _level_y(point, now)) == before:
                words = "no change"
            else:
                words = env_words(field, point, pts, None if reset else ("time" if dx else "level"))
            devlog.trace("sound editor: %s %s -> %s" % (field.label, point, words))
            field.value = env_words(field, point, pts)
            ui.message(words)
        finally:
            _next()

    def move(i=0):
        try:
            if i < len(path):
                ox, oy = path[i]
                winUser.setCursorPos(x + ox, y + oy)
                winUser.mouse_event(0x0001, 0, 0, 0, 0)
                actuator.later(STEP_MS if len(path) < 20 else 20, move, i + 1)
                return
            actuator.later(120, let_go, True)
        except Exception:
            let_go(False)

    def press():
        try:
            winUser.setCursorPos(x, y)
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            holding[0] = True
        except Exception:
            let_go(False)
            return
        actuator.later(FAILSAFE_MS + len(path) * STEP_MS, failsafe)
        actuator.later(PRESS_SETTLE_MS, move)

    winUser.setCursorPos(x, y)
    winUser.mouse_event(0x0001, 0, 0, 0, 0)
    actuator.later(PRESS_SETTLE_MS // 2, press)


def held():
    return any(winapi.key_down(vk) for vk in MODIFIERS)


def press_gap():
    """Time between two presses on the same place: Windows' own double click
    time (another PC may have it slower than the 0.5 s default; a double
    click on a bar chooses all its octaves, and the next step moved them
    all), and never under PRESS_GAP."""
    import ctypes
    try:
        ms = ctypes.windll.user32.GetDoubleClickTime()
    except Exception:
        ms = 500
    return max(PRESS_GAP, ms / 1000.0 + 0.1)


def menu_open(controller):
    """One of Melodyne's lists or menus is open: a press would land on it."""
    from . import forms
    try:
        return bool(forms.open_lists(controller.pid))
    except Exception:
        return False


# -- a step: the knob dragged, the tip read with the button down ------------

def turn(controller, field, px, label=False, fine=False):
    """Moves the slider `px` pixels (positive: up / right) and says its value."""
    if not actuator.melodyne_in_front(controller.pid):
        ui.message("Melodyne is not in front")
        return
    if field.sound == "bars" and not _choosing(field):
        hand = _hand_choice(field)
        if hand == COVERED:
            ui.message("bars partly covered by another window")
            return
        if hand is not None and bar_index(field) not in hand:
            ui.message("%s is not chosen; Space adds it, Backspace chooses none" % bar_name(field))
            return
    if field.sound == "formant":
        _clear_choice_first(controller, field)
    _enqueue(controller, field, px, False, fine)


def to_end(controller, field, px):
    """Home / End on Gain: dragged far (silently), then its value read with a
    press on the knob. Read at the end of the drag, its tip was looked for by
    the pointer 400 px away: "Gain not read" (2026-11-11)."""
    if not actuator.melodyne_in_front(controller.pid):
        ui.message("Melodyne is not in front")
        return
    _state["queue"].append(Step(controller, field, px, SILENT, None))
    _enqueue(controller, field, ("read",), False)


def _choosing(field):
    """A choosing step (Space, Shift+Space, Backspace) of these bars still
    waits: what is chosen cannot be checked yet (Space then Up at once was
    refused as "not chosen")."""
    return any(q.field is field and isinstance(q.px, tuple) and q.px[0] == "sel" for q in _state["queue"])


def _clear_choice_first(controller, field):
    """Formants move for the chosen bars, or all if none is chosen: a bar
    chosen only by the add-on's own presses (on the bars) is let go of first."""
    bars = _area_bars(field)
    if bars is not None and not _user_sel.get(field.area) and selected_bars(bars):
        _state["queue"].append(Step(controller, bars, ("sel", "clear"), SILENT, None))


def _area_bars(field):
    form = getattr(field, "form", None)
    for f in (form.fields if form is not None else []):
        if getattr(f, "sound", "") == "bars" and getattr(f, "area", None) == field.area:
            return f
    return None


def volume_key(controller, field, key):
    """Shift+Up / Shift+Down (fine steps), Space / Shift+Space / Backspace (choosing
    bars), Ctrl+Page Up / Down (the envelope's ruler). False: not used here."""
    kind = getattr(field, "sound", "")
    if key in ("fine_up", "fine_down"):
        if kind == "envelope":
            ui.message("no fine steps here")
            return True
        if kind in ("horizontal", "vertical", "bars", "formant"):
            turn(controller, field, FINE_PX if key == "fine_up" else -FINE_PX, fine=True)
            return True
        return False
    if key in ("select", "octaves", "clear"):
        if kind != "bars":
            return False
        if key == "octaves" and bar_index(field) == 0:
            ui.message("%s has no octaves" % bar_name(field))
            return True
        if not actuator.melodyne_in_front(controller.pid):
            ui.message("Melodyne is not in front")
            return True
        index = bar_index(field)
        if key == "select" and not _user_sel.get(field.area) and not _choosing(field):
            shown_now = chosen_bars(field)
            if shown_now == [index]:
                # Chosen already - by the add-on's own press when its value was
                # read. Shift+click would take it away again (it toggles: Space
                # said "not chosen", live 2026-11-11): taken over as is.
                _user_sel[field.area] = True
                ui.message("chosen")
                return True
        if key != "clear" and not _user_sel.get(field.area) and selected_bars(field):
            # (Other bars chosen by the add-on's own presses would be kept in the
            # choice: let go of first, unsaid.)
            _state["queue"].append(Step(controller, field, ("sel", "clear"), SILENT, None))
        _state["queue"].append(Step(controller, field, ("sel", key), False, bar_index(field)))
        # (The user's choice from the key on - not only once its click is read
        # back: Space, Right, Space at once let the add-on "clean up" the first
        # bar.)
        _user_sel[field.area] = key != "clear"
        if not _state["busy"]:
            _next()
        return True
    if key in ("zoom_in", "zoom_out"):
        if kind != "envelope":
            return False
        if not actuator.melodyne_in_front(controller.pid):
            ui.message("Melodyne is not in front")
            return True
        _state["queue"].append(Step(controller, field, ("ruler", 30 if key == "zoom_in" else -30), False, None))
        if not _state["busy"]:
            _next()
        return True
    return False


def _enqueue(controller, field, px, quiet, fine=False):
    bar = bar_index(field) if field.sound == "bars" else None
    _state["queue"].append(Step(controller, field, px, quiet, bar, fine))
    if not _state["busy"]:
        _next()


RESET = "reset"


def reset(controller, field):
    if field.sound == "envelope":
        env_move(controller, field, reset=True)
        return
    _reset_slider(controller, field)


def _reset_slider(controller, field):
    """Key 0: the slider back to its neutral place, as Melodyne's own
    Ctrl+click on the knob does (measured 2026-11-10: Emphasis dragged 12 px,
    Ctrl+click put the knob back exactly), then its value said."""
    if not actuator.melodyne_in_front(controller.pid):
        ui.message("Melodyne is not in front")
        return
    hand = _hand_choice(field) if field.sound == "bars" and not _choosing(field) else None
    if hand == COVERED:
        ui.message("bars partly covered by another window")
        return
    if field.sound == "bars" and _choosing(field):
        _enqueue(controller, field, RESET, False)      # (in its turn, after the choice)
        return
    if hand is not None:
        if bar_index(field) not in hand:
            ui.message("%s is not chosen; Space adds it, Backspace chooses none" % bar_name(field))
            return
        # (Ctrl+click on a chosen bar puts all the chosen ones back.)
        _enqueue(controller, field, RESET, False)
        return
    if field.sound == "formant":
        _clear_choice_first(controller, field)
    if field.sound == "bars" and _state["last_bar"] != (field.area, bar_index(field)):
        # Ctrl+click restores the bar - or the selection, if another bar is
        # the one chosen in Melodyne: this one is chosen first (a press out
        # 1 px and back, not said).
        _enqueue(controller, field, 0, SILENT)
    _enqueue(controller, field, RESET, False)


def _next():
    if not _state["queue"]:
        _state["busy"] = False
        return
    # Quiet reads (begun as a slider was focused) of sliders no longer
    # focused are dropped: tabbing past ten sliders queued ten presses that
    # went on long after.
    import api
    focused = getattr(api.getFocusObject(), "field", None)
    # Steps of a panel no longer open (another tab chosen - its sliders sit in
    # the same places -, or the panel left) are dropped too: they would move
    # whatever is there now.
    _state["queue"] = [q for q in _state["queue"]
                       if (q.quiet is not True or q.field is focused) and _current(q.controller, q.field)]
    if not _state["queue"]:
        _state["busy"] = False
        return
    head = _state["queue"][0]
    _state["busy"] = True
    if isinstance(head.px, tuple) and head.px[0] == "sel":
        _state["queue"].pop(0)
        _choose(head.controller, head.field, head.px[1], head.bar, head.quiet)
        return
    if isinstance(head.px, tuple) and head.px[0] == "read":
        # The value read with a press on the knob, unmoved (after Home / End
        # on Gain, below).
        _state["queue"].pop(0)
        _drag(head.controller, head.field, 0, head.quiet)
        return
    if isinstance(head.px, tuple) and head.px[0] == "ruler":
        _state["queue"].pop(0)
        dx = head.px[1]
        while _state["queue"] and _state["queue"][0].field is head.field \
                and isinstance(_state["queue"][0].px, tuple) and _state["queue"][0].px[0] == "ruler":
            dx += _state["queue"].pop(0).px[1]
        _ruler_drag(head.controller, head.field, dx)
        return
    if isinstance(head.px, tuple):
        # Envelope steps of the same point and kind go in one drag.
        _state["queue"].pop(0)
        _kind, dx, dy, reset = head.px
        while not reset and _state["queue"]:
            q = _state["queue"][0]
            if q.field is not head.field or q.bar != head.bar or not isinstance(q.px, tuple) \
                    or q.px[0] != "env" or q.px[3] or bool(q.px[1]) != bool(dx):
                break
            _state["queue"].pop(0)
            dx += q.px[1]
            dy += q.px[2]
        _env_drag(head.controller, head.field, head.bar, dx, dy, reset)
        return
    if head.px == RESET:
        _state["queue"].pop(0)
        _reset(head.controller, head.field, bar=head.bar)
        return
    # Steps queued for the same slider (and bar) go in one drag; a reset is
    # kept apart. Said if any of them asks it, quietly if any was a focus.
    total, levels = 0, set()
    while _state["queue"]:
        q = _state["queue"][0]
        # (A step of another kind - a reset, a choice of bars - is not a number
        # to add: kept apart.)
        if q.field is not head.field or q.bar != head.bar or q.px == RESET \
                or isinstance(q.px, tuple) or q.fine != head.fine:
            break
        # (A silent move - Home / End on Gain, read afterwards on the knob -
        # is kept apart from steps that are said: merged, Up then Home said
        # "Gain not read" before the value.)
        if (q.quiet == SILENT) != (head.quiet == SILENT):
            break
        _state["queue"].pop(0)
        total += q.px
        levels.add(q.quiet)
    quiet = False if False in levels else (True if True in levels else SILENT)
    _drag(head.controller, head.field, total, quiet, bar=head.bar, fine=head.fine)


def _point(controller, field, bar):
    """Where to press (knob or bar top), or (None, why): never on another
    window lying over the Sound Editor - its pixels were read as a knob and
    the press went into it."""
    try:
        point = knob(field, bar)
    except Exception:
        devlog.trace("sound editor: %s knob not read" % field.label)
        point = None
    if point is None:
        return None, _not_found(field)
    if not actuator.on_melodyne(controller.pid, *point):
        devlog.trace("sound editor: %s at %s is under another window" % (field.label, point))
        return None, "%s covered by another window" % field.label
    return point, ""


def _outside_choice(field, bar, quiet=False):
    """Checked when a step runs: with a choice made by hand, a bar not in it is
    left alone (a drag in an unchosen bar's face does something else); the
    reason said. True if the step is not to be made."""
    if field.sound != "bars" or not _user_sel.get(field.area):
        return False
    hand = chosen_bars(field)
    if hand is None:
        if quiet is False:
            ui.message("bars partly covered by another window")
        return True
    if hand and bar not in hand:
        if quiet is False:
            ui.message("%s is not chosen; Space adds it, Backspace chooses none" % bar_name(field, bar))
        return True
    if not hand:
        _user_sel[field.area] = False       # (gone: single bars again, from the next step)
    return False


def _not_found(field):
    if field.sound == "bars" and covered(field):
        return "bars partly covered by another window"
    return "%s not found" % field.label


def _current(controller, field):
    """True if the slider belongs to the panel open now."""
    form = getattr(controller, "form", None)
    return form is not None and field.form is form


def _ready(controller, field, retry, quiet=False, since=None):
    """True if a press may be made now; else it is tried again later (retry),
    given up after WAIT_MAX, or the queue dropped (Melodyne not in front, the
    Sound Editor hidden)."""
    since = since or time.time()
    busy = actuator._clicks["busy"] or held() or menu_open(controller)
    if busy or time.time() - _state["pressed_at"] < press_gap():
        if time.time() - since > WAIT_MAX:
            devlog.trace("sound editor: %s step dropped, the pointer or a key was busy" % field.label)
            if not quiet:
                why = ", a menu is open" if menu_open(controller) else (", a key is held" if held() else "")
                ui.message("%s not changed%s" % (field.label, why))
            _next()
            return False
        actuator.later(40, retry, since)
        return False
    if not actuator.melodyne_in_front(controller.pid):
        _state["queue"] = []
        _state["busy"] = False
        return False
    if not shown(field.form.hwnd):
        _state["queue"] = []
        _state["busy"] = False
        if not quiet:
            ui.message("Sound Editor not shown")
        return False
    return True


def _reset(controller, field, since=None, bar=None):
    if not _ready(controller, field, lambda t: _reset(controller, field, t, bar), since=since):
        return
    if _outside_choice(field, bar):
        _next()
        return
    point, why = _point(controller, field, bar)
    if point is None:
        ui.message(why)
        _next()
        return
    home = winUser.getCursorPos()
    actuator._clicks["busy"] = True
    _state["pressed_at"] = time.time()
    import keyboardHandler
    try:
        winUser.setCursorPos(*point)
        # (Kept from NVDA: a Ctrl it saw alone would cut its speech off.)
        with keyboardHandler.ignoreInjection():
            winUser.keybd_event(0x11, 0x1D, 0, 0)          # Ctrl
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    finally:
        with keyboardHandler.ignoreInjection():
            winUser.keybd_event(0x11, 0x1D, 2, 0)
        actuator._clicks["busy"] = False
        if home:
            winUser.setCursorPos(*home)
    devlog.trace("sound editor: %s reset (Ctrl+click)" % field.label)
    if bar is not None:
        _state["last_bar"] = (field.area, bar)
    # The value read as on a focus, but said: a press without a move, once the
    # double click time has passed (_drag waits for it).
    _state["queue"].insert(0, Step(controller, field, 0, False, bar))
    actuator.later(300, _next)


def _drag(controller, field, px, quiet=False, since=None, bar=None, fine=False):
    if not _ready(controller, field, lambda t: _drag(controller, field, px, quiet, t, bar, fine), quiet, since):
        return
    if _outside_choice(field, bar, quiet):
        _next()
        return
    point, why = _point(controller, field, bar)
    if point is None:
        devlog.trace("sound editor: %s: %s" % (field.label, why))
        if not quiet:
            ui.message(why)
        _next()
        return
    x, y = point
    home = winUser.getCursorPos()
    winUser.setCursorPos(x, y)
    winUser.mouse_event(0x0001, 0, 0, 0, 0)
    _state["pressed_at"] = time.time()
    actuator._clicks["busy"] = True     # (the pointer is ours from here)
    if bar is not None:
        _state["last_bar"] = (field.area, bar)      # (a press chooses the bar in Melodyne)
    vertical = field.sound in ("vertical", "bars")         # (formants: sideways)
    step = 1 if px > 0 else -1
    stride = 4 if abs(px) > 20 else 1
    done = [0]
    pressed = [time.time()]      # (from the end of the move: the tip's reading time)
    # Melodyne keeps a slider where it was within 3 px of the press (1-3 px,
    # and back to 1 px after 4, all gave the old value; 4 px gave +13 %,
    # measured 2026-11-10): a horizontal step is 4 px (mainwin). A shorter
    # move still goes out to 4 px first (the knob of Gain has no such zone).
    path = []
    bars = field.sound in ("bars", "formant")      # (both: no dead zone, a tip under the strip)
    if bars and not px:
        # (A bar shows its tip only while dragged: out 1 px and back - it
        # follows the pointer exactly, so its level is as before.)
        path = [1, 0]
    elif bars and field.sound == "formant" and stride > 1:
        # (A long formant move 4 px at a time: 160 px a pixel at a time took 6 s.)
        path = list(range(step * stride, px, step * stride)) + [px]
    elif bars:
        path = list(range(step, px + step, step))
    elif px:
        reach = step * max(abs(px), DRAG_START)
        path = list(range(step, reach + step, step)) if stride == 1 else             list(range(step * stride, reach, step * stride)) + [reach]
        if abs(px) < DRAG_START:
            path += list(range(reach - step, px - step, -step))

    holding = [False]
    finished = [False]

    def let_go():
        if holding[0]:
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            holding[0] = False
        if alt[0]:
            _alt(False)
            alt[0] = False
        actuator._clicks["busy"] = False
        if home:
            winUser.setCursorPos(*home)

    alt = [False]

    def failsafe():
        # Whatever went wrong (OCR never answering...), the button is let go
        # of and the queue goes on: a button left down would drag.
        if not finished[0]:
            devlog.trace("sound editor: %s step timed out, button let go" % field.label)
            finished[0] = True
            let_go()
            _said(field, None, quiet, bar)
            _next()

    def move():
        if finished[0]:
            return
        try:
            if path:
                done[0] = path.pop(0)
                if vertical and field.sound != "formant":
                    winUser.setCursorPos(x, y - done[0])
                else:
                    winUser.setCursorPos(x + done[0], y)
                winUser.mouse_event(0x0001, 0, 0, 0, 0)
                # At the drag's start Melodyne is given time to see it: moves
                # sent at once were taken as their last place only (out 4 px
                # and back to 1 changed nothing, 2026-11-10).
                wait = DRAG_SETTLE_MS if abs(done[0]) == DRAG_START else (STEP_MS if stride == 1 else 20)
                actuator.later(wait, move)
                return
            # (Where the pointer really is: a long move stops at the screen's
            # edge - End on Gain - and the tip is by the pointer.)
            cur = winUser.getCursorPos() or ((x, y - done[0]) if vertical else (x + done[0], y))
            if bars:
                # (The bars' tip is under the strip; the formants' by the pointer.)
                cur = (x + (done[0] if field.sound == "formant" else 0), field.tip_y)
            pressed[0] = time.time()
            actuator.later(120, read, cur)
        except Exception:
            end(None)

    def end(text):
        if finished[0]:
            return
        finished[0] = True
        let_go()
        _said(field, text, quiet, bar)
        _next()

    def read(cur, tries=8):
        if finished[0]:
            return

        def got(text):
            if finished[0]:
                return
            if text is None and tries > 1 and time.time() - pressed[0] < HOLD_MAX:
                actuator.later(60, read, cur, tries - 1)
                return
            end(text)
        try:
            started = read_tip(cur[0], cur[1], got)
        except Exception:
            end(None)
            return
        if not started:
            if time.time() - pressed[0] < HOLD_MAX:
                actuator.later(60, read, cur, tries)
            else:
                end(None)

    def press():
        # (A moment on the knob before the button, and after it before the
        # first move: moved at once, Melodyne took the press where the
        # pointer had gone and nothing changed, 2026-11-10.)
        try:
            winUser.setCursorPos(x, y)
            if fine:
                _alt(True)                  # (Alt while dragging: Melodyne's fine steps)
                alt[0] = True
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            holding[0] = True
        except Exception:
            finished[0] = True
            let_go()
            _next()
            return
        actuator.later(FAILSAFE_MS + len(path) * (STEP_MS if stride == 1 else 20) + DRAG_SETTLE_MS, failsafe)
        actuator.later(PRESS_SETTLE_MS, move)

    actuator.later(PRESS_SETTLE_MS // 2, press)


def _alt(down):
    """Alt down or up, kept from NVDA; let go of, Melodyne's menu bar is closed
    if it opened (it did not when measured, but a lone Alt can open it)."""
    import keyboardHandler
    with keyboardHandler.ignoreInjection():
        winUser.keybd_event(0x12, 0x38, 0 if down else 2, 0)
    if not down:
        hwnd = winapi.foreground()
        try:
            tid = winapi.thread_and_process(hwnd)[0]
            if hwnd and winapi.in_menu_mode(tid):
                devlog.trace("sound editor: the menu opened after Alt - closed")
                winapi.cancel_menu(hwnd)
        except Exception:
            pass


def _choose(controller, field, kind, bar, quiet, since=None):
    """Choosing bars: Space (Shift+click: add or take away this bar), Shift+Space
    (double click: all octaves of it), Backspace (a click in the white zone:
    none). What is chosen is then read from the pixels and said."""
    if not _ready(controller, field, lambda t: _choose(controller, field, kind, bar, quiet, t), quiet, since):
        return
    if kind == "clear":
        point = _white_point(field)
    elif bar == 0:
        # ("<" is a line with white under it: a click on its "face" was in the
        # white zone, where a click changes or ends the choice. Its line.)
        point = bar_point(field, bar)
    else:
        point = bar_point(field, bar, body=True) or bar_point(field, bar)
    if point is None or not actuator.on_melodyne(controller.pid, *point):
        if quiet is not SILENT:
            ui.message("covered by another window" if point else "not found")
        _next()
        return
    import keyboardHandler
    home = winUser.getCursorPos()
    actuator._clicks["busy"] = True
    _state["pressed_at"] = time.time()
    try:
        winUser.setCursorPos(*point)
        if kind == "select":
            with keyboardHandler.ignoreInjection():
                winUser.keybd_event(0x10, 0x2A, 0, 0)        # Shift
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        if kind == "octaves":
            time.sleep(0.08)
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    finally:
        if kind == "select":
            with keyboardHandler.ignoreInjection():
                winUser.keybd_event(0x10, 0x2A, 2, 0)
        actuator._clicks["busy"] = False
        if home:
            winUser.setCursorPos(*home)
    _state["last_bar"] = None

    def said():
        try:
            chosen = chosen_bars(field)
            if chosen is None:
                # (Not seen: the choice is kept as it was believed.)
                if quiet is not SILENT:
                    ui.message("covered by another window")
                return
            _user_sel[field.area] = bool(chosen) and kind != "clear"
            if quiet is SILENT:
                return
            if kind == "clear":
                words = "none chosen" if not chosen else "%d chosen" % len(chosen)
            elif kind == "select":
                words = ("chosen" if bar in chosen else "not chosen") + (", %d chosen" % len(chosen) if len(chosen) > 1 else "")
            else:
                words = "%d chosen, %s" % (len(chosen), " ".join(str(i) for i in chosen[:8])) if chosen else "none chosen"
            devlog.trace("sound editor: %s %s -> %s" % (field.label, kind, words))
            ui.message(words)
        finally:
            _next()

    actuator.later(300, said)


def _white_point(field):
    """A place in the white zone above the bars (a click there lets go of the
    choice): high up at the right, where the bars are lowest; checked white."""
    left, top, width, height = field.rect
    y = top + int(14 * field.scale)
    for fx in (0.9, 0.7, 0.5):
        x = left + int(width * fx)
        lum = ocr.luminance(x - 2, y - 2, 5, 5)
        if lum and all(v > 235 for row in lum for v in row):
            return (x, y)
    return None


def _ruler_drag(controller, field, dx, since=None):
    """Ctrl+Page Up / Down: the envelope's ruler dragged (it zooms the time:
    measured 2026-11-11), then what it shows said."""
    if not _ready(controller, field, lambda t: _ruler_drag(controller, field, dx, t), False, since):
        return
    x, y = field.ruler_x, field.ruler_y
    if not actuator.on_melodyne(controller.pid, x, y):
        ui.message("covered by another window")
        _next()
        return
    home = winUser.getCursorPos()
    actuator._clicks["busy"] = True
    _state["pressed_at"] = time.time()
    step = 1 if dx > 0 else -1
    path = list(range(step, dx + step, step))
    finished = [False]

    def failsafe():
        # (A button left down would drag: let go of, whatever went wrong.)
        if not finished[0]:
            devlog.trace("sound editor: %s ruler drag timed out, button let go" % field.label)
            finish()

    def finish():
        if finished[0]:
            return
        finished[0] = True
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        actuator._clicks["busy"] = False
        if home:
            winUser.setCursorPos(*home)
        field.time_known = False

        def done(ok):
            field.ruler_sig = _ruler_sig(field)
            try:
                if ok:
                    shown_s = env_time(field, field.rect[0] + field.rect[2])
                    ui.message("%.2f s shown" % shown_s if shown_s is not None else "ruler changed")
                else:
                    ui.message("ruler changed, its time not read")
            finally:
                _next()

        # (The labels' row as when the panel was built: the shapes are matched
        # with their height.)
        actuator.later(250, _read_ruler, field, field.rect[0], field.rect[2],
                       field.ruler_y - int(1 * field.scale), field.scale, 12, done)

    def move(i=0):
        try:
            if i < len(path):
                winUser.setCursorPos(x + path[i], y)
                winUser.mouse_event(0x0001, 0, 0, 0, 0)
                actuator.later(STEP_MS, move, i + 1)
                return
        except Exception:
            pass
        actuator.later(120, finish)

    winUser.setCursorPos(x, y)
    winUser.mouse_event(0x0001, 0, 0, 0, 0)

    def press():
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        actuator.later(FAILSAFE_MS + len(path) * STEP_MS, failsafe)
        actuator.later(PRESS_SETTLE_MS, move)

    actuator.later(PRESS_SETTLE_MS // 2, press)


def _said(field, text, quiet=False, bar=None):
    devlog.trace("sound editor: %s %s-> %r" % (field.label, "" if bar is None else "bar %d " % bar, text))
    if quiet == SILENT:
        return
    if text is not None and field.sound == "bars":
        import api
        chosen = bar is None or bar == bar_index(field)
        if chosen:
            # The value kept with the bar's name (what NVDA says on the field).
            field.value = "%s, %s" % (bar_name(field, bar), text)
        if not quiet:
            ui.message(text if chosen else "%s %s" % (bar_name(field, bar), text))
        elif chosen and getattr(api.getFocusObject(), "field", None) is field:
            ui.message(text)
        return
    if quiet:
        # A read begun as the slider was focused: said only if it still is.
        import api
        if text is not None:
            field.value = text
            if getattr(api.getFocusObject(), "field", None) is field:
                ui.message(text)
        return
    if text is None:
        ui.message("%s not read" % field.label)
        return
    field.value = text
    ui.message(text)


def read_tip(x, y, then):
    """Reads the tool tip near (x, y) (a pale yellow box above or below):
    then(value text after the name, or None). False if OCR is busy."""
    left, top, width, height = x - 160, y - 50, 460, 100
    # (Kept on the screen: a bar at its right edge put the area past it.)
    import ctypes
    screen_w = ctypes.windll.user32.GetSystemMetrics(0)
    screen_h = ctypes.windll.user32.GetSystemMetrics(1)
    left = max(0, min(left, screen_w - width))
    top = max(0, min(top, screen_h - height))
    colours = ocr.colours(left, top, width, height)
    if not colours or len(colours) < width * height:
        then(None)
        return True
    xs, ys = [], []
    for i, (r, g, b) in enumerate(colours):
        if r > 245 and g > 245 and b < 240:
            xs.append(i % width)
            ys.append(i // width)
    if len(xs) < 200:
        then(None)
        return True
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)

    def got(lines):
        from . import screen
        text = " ".join(screen.line_text(l) for l in lines or []).strip()
        then(value_of(text))

    return ocr.recognize(left + x0, top + y0, x1 - x0 + 1, y1 - y0 + 1, got, factor=3, margin=6)


def value_of(text):
    """"Emphasis: +17 %" -> "+17 %"; None if there is no value."""
    if not text:
        return None
    if ":" in text:
        value = text.split(":", 1)[1].strip()
    elif re.match(r"^[+\-]?\s*[\dOo]", text.strip()):
        value = text.strip()       # the bars' tip: "+5.50 dB"
    else:
        return None
    value = re.sub(r"\s+", " ", value)
    # "-0.00 dB" (a level a hair under its original): said "0 dB".
    value = re.sub(r"^[+\-]\s*(?=0(?:\.0+)?(?:\s|$|%))", "", value)
    value = re.sub(r"^0\.0+(?=\s|$|%)", "0", value)
    # OCR reads the zero as the letter ("O %" on the lower sliders, 2026-11-10).
    value = re.sub(r"(?<![A-Za-z])[Oo](?![A-Za-z])", "0", value)
    return value or None


def read_now(controller, field):
    """The value read as the slider is focused: the button held a moment on
    the knob without a move (the tip shows at once; nothing changes); said
    only if the slider is still the focus."""
    if not actuator.melodyne_in_front(controller.pid):
        return
    hand = _hand_choice(field) if field.sound == "bars" else None
    if hand is not None:
        # (A press would choose this bar alone: read from the pixels only.)
        import api
        words = bar_name(field) + (", covered by another window" if hand == COVERED
                                   else ", chosen" if bar_index(field) in hand else "")
        if words != field.value and getattr(api.getFocusObject(), "field", None) is field:
            ui.message(words)
        field.value = words
        return
    if field.sound == "formant":
        _clear_choice_first(controller, field)
    if field.sound == "envelope":
        # (An envelope is read from the screen: nothing pressed.)
        import api
        words = env_words(field, env_point(field), env_points(field))
        # (NVDA has just said the value it had: said again only if it changed -
        # "start, 0 %" came twice, 2026-11-11.)
        if words != field.value and getattr(api.getFocusObject(), "field", None) is field:
            ui.message(words)
        field.value = words
        return
    _enqueue(controller, field, 0, True)
