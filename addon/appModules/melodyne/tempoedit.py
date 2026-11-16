"""
A stretch of bars chosen in Melodyne's Tempo Editor, by keys (2026-11-12).

Melodyne's manual (Editing tempo, Edit Tempo Mode): "Select first the desired
segment of the tempo curve by clicking in the white area above the curve and
dragging horizontally" - a selection only, nothing is changed. With a stretch
selected, the Transport's Tempo field shows its average tempo, and a tempo
typed there changes that stretch only; the commands of Edit > Tempo (Make
Tempo Constant, the Smooth commands, Create Linear Tempo Progression) act on
it alone. So one safe drag is all the mouse does; the rest is the keyboard.

Alt+Shift+S marks the bar at the playhead as the first; Alt+Shift+E the bar
at the playhead as the last, and the stretch is selected and said.

Where the white area is (measured 2026-11-12, Edit Tempo, 100 %): under the
editor's ruler, the time signature strip (23 px, brightness 230), a dark line,
then the white area above the curve (250), the curve (dark), the grey area
under it (226). The drag goes near the TOP of the white area, far from the
curve: a press on or just above the curve would reshape the tempo.
"""

import ui

from . import actuator, devlog, ocr

WHITE = 248          # the area above the curve (250 measured)
LANE_LOW, LANE_HIGH = 222, 247   # the time signature strip (230)
LANE_MIN, LANE_MAX = 15, 40      # its height, px at 100 %
WHITE_MIN = 18       # the white area at least this tall where the drag goes
BELOW_TOP = 5        # px under the white area's top edge: the drag's height
CLEAR_OF_CURVE = 12  # px at least between the drag and the curve ("the shallow strip just above the curve" edits: its height is not given)

_mark = {"first": None, "busy": 0.0}
# The stretch the add-on selected last (bars), while the Tempo Editor stays
# open: a drag that STARTS INSIDE a selected stretch is no selection but an
# edit - the same drag pressed again moved the tempo 37.04, 36.74, 36.37,
# 36.33, 36.30, and one into the stretch before made it constant 40.86
# (2026-11-12). So a stretch is never dragged into again.
_last = {"bars": None}
# What the wheel was seen to do (kept between selections): only the
# horizontal wheel scrolls sideways - the plain one scrolled the BPM scale up
# and down, and after a few selections it showed 120 to 820, the curve out of
# sight (2026-11-12).
_wheel = {"sign": 1, "per_notch": None}


def _runs(column):
    """[(kind, top, bottom)] down a column of brightness values."""
    out = []
    for y, v in enumerate(column):
        kind = "W" if v >= WHITE else ("g" if LANE_LOW <= v <= LANE_HIGH else "d")
        if out and out[-1][0] == kind:
            out[-1][2] = y
        else:
            out.append([kind, y, y])
    return out


LANE_BELOW = 50     # the time signature strip begins within this many px of the column's top (22 measured)


def white_area(column, scale=1.0):
    """(top, bottom) in the column of the white area above the tempo curve,
    found by what lies above it: the time signature strip, a dark line - or
    None (the Tempo Editor not shown there, a beat line hit...).

    Only right under the editor's ruler (the column's top): further down, the
    note rows of a tall zoom (a grey row, an octave line, a white row) could
    look the same, and a drag there would be among the notes."""
    runs = _runs(column)
    for i in range(len(runs) - 2):
        lane, line, white = runs[i], runs[i + 1], runs[i + 2]
        if lane[1] > LANE_BELOW * scale:
            return None
        if lane[0] == "g" and LANE_MIN * scale <= lane[2] - lane[1] + 1 <= LANE_MAX * scale \
                and line[0] == "d" and line[2] - line[1] + 1 <= 3 * scale \
                and white[0] == "W" and white[2] - white[1] + 1 >= WHITE_MIN * scale:
            return white[1], white[2]
    return None


def drag_height(columns, top, scale=1.0):
    """The y (relative to `top`) to drag along: near the white area's top,
    white at every column looked at and clear of the curve - or None."""
    areas = [white_area(c, scale) for c in columns]
    if not areas or None in areas:
        return None
    y = max(a[0] for a in areas) + int(BELOW_TOP * scale)
    if any(y > a[1] - CLEAR_OF_CURVE * scale for a in areas):
        return None
    return y


_work = {"until": 0.0}


def hold(seconds=3.0):
    """A tempo action is at work for about this long (its wheel turns and
    clicks): no automatic note sync meanwhile - one began while Alt+Shift+B
    scrolled to its bar, and its Export window came up in the middle
    (2026-11-16)."""
    import time
    _work["until"] = max(_work["until"], time.time() + seconds)


def working():
    """A tempo action at work, or the time signature field open."""
    import time
    now = time.time()
    return now < _work["until"] or now < typing.get("until", 0.0)


def mark_first(main, hwnd, tries=3):
    """Alt+Shift+S: the bar at the playhead, the stretch's first."""
    from .mainwin import Layout
    layout = Layout(hwnd)
    now = main.read_position(layout) if layout.ok else None
    if now is None:
        # (Read while an Alt+arrow still typed the new place: once more.)
        if tries > 1:
            actuator.later(300, mark_first, main, hwnd, tries - 1)
        else:
            ui.message("position not read")
        return
    _mark["first"] = now[0]
    ui.message("tempo selection from bar %d" % now[0])


def bar_x(marks, bar, song=None, offset=None):
    """Screen x of bar `bar`'s line: from the ruler's number; else between the
    numbered bars around it by Melodyne's own tempo map (zoomed out the ruler
    numbers only every 2nd or 4th bar: bar 36 had no number, "not all in
    view" was said, 2026-11-12) - the editor's x goes by time. None if not
    known."""
    xs = dict(marks)
    if bar in xs:
        return xs[bar]
    left = [m for m in marks if m[0] < bar]
    right = [m for m in marks if m[0] > bar]
    if not left or not right or song is None or offset is None:
        return None
    (lb, lx), (rb, rx) = max(left), min(right)

    def seconds(n):
        tick = song.tick_at(n - offset, 1)
        return song.seconds(max(0, tick)) if tick is not None else None

    t, tl, tr = seconds(bar), seconds(lb), seconds(rb)
    if None in (t, tl, tr) or tr <= tl:
        return None
    return int(round(lx + (t - tl) * (rx - lx) / (tr - tl)))


SCROLLS = 12         # wheel turns at most, to bring a bar into view
NOTCHES = 3          # notches a turn


def select_to_here(main, hwnd, tries=3, synced=False):
    """Alt+Shift+E: from the marked bar to the bar at the playhead (both
    whole), selected in the Tempo Editor and said with its average tempo.

    The bars are brought into view with the wheel over the white area (the
    manual: the mouse wheel scrolls the Tempo Editor horizontally; the editor
    does not follow the playhead moved by Alt+arrows - bars 63-83 were shown
    with the playhead at 36, 2026-11-12). Too long to be seen at once, the
    stretch is selected from its first bar to the view's edge, scrolled on,
    and extended to its end with Shift+click (the manual: "lengthen ... the
    selection by holding down Shift as you click"). Every press is in the
    white area, looked for at that very place."""
    hold()
    from . import tempo
    from .mainwin import Layout
    import time

    def fail(text):
        _mark["busy"] = 0.0
        if "white area" in text and "bar" in locals_:
            # What the columns showed (the reason was not in the trace, 2026-11-12).
            try:
                b_, t_ = locals_["bar"], locals_["top"]
                x_ = (locals_["lo"] + locals_["hi"]) // 2
                lum = ocr.luminance(x_, t_, 1, locals_["height"])
                col = [r[0] for r in lum] if lum else []
                devlog.trace("tempo selection: no white area at x %d: %s" % (
                    x_, [(k, a + t_, z + t_) for k, a, z in _runs(col)[:8]]))
                devlog.picture("tempo-white", x_ - 100, t_, 200, 260)
            except Exception:
                pass
        ui.message(text)

    locals_ = {}

    if not synced and tries == 3 and time.time() - _mark.get("busy", 0.0) < 20:
        # One selection at a time: Alt+Shift+E pressed again while the first
        # still scrolled - both clicked and dragged, interleaved (2026-11-12).
        ui.message(("still selecting " + _mark["what"]) if _mark.get("what") else "still selecting")
        return
    _mark["busy"] = time.time()
    if not synced and tries == 3:
        _mark["what"] = ""
    first = _mark["first"]
    if first is None:
        fail("Alt+Shift+S first, at the first bar")
        return
    if tempo.editor_open(hwnd) is not True:
        fail("the Tempo Editor is closed. Tempo options opens it")
        return
    layout = Layout(hwnd)
    now = main.read_position(layout) if layout.ok else None
    if now is None:
        # (Alt+Shift+E right after an Alt+arrow, which was still typing the
        # place: "position not read", 2026-11-12. Once more, a moment later.)
        if tries > 1:
            actuator.later(300, select_to_here, main, hwnd, tries - 1, synced)
        else:
            fail("position not read")
        return
    a, b = sorted((first, now[0]))
    if _last["bars"] == (a, b):
        # Selected already: said again, no drag (one now would edit).
        _mark["busy"] = 0.0

        def again(number, constant):
            ui.message("bars %d to %d are selected%s" % (
                a, b, ", %s %s BPM" % ("constant" if constant else "average", number) if number else ""))
        tempo.read_field(hwnd, again)
        return
    old = _last["bars"]
    if not synced:
        # Said at once: the scroll and the drags take seconds, and with nothing
        # said the key was pressed again and again (2026-11-12: 6 s silent,
        # then "still selecting" twice).
        _mark["what"] = "bars %d to %d" % (a, b) if a != b else "bar %d" % a
        ui.message("selecting %s" % _mark["what"])
    bar = layout.editor_bar()
    if bar is None:
        fail("the editor was not found")
        return
    s = layout.scale
    top = bar[1] + int(30 * s)
    height = layout.origin[1] + layout.size[1] - top
    lo = bar[0] + int(60 * s)
    hi = main._editor_right(layout) - int(30 * s)
    locals_.update(bar=bar, top=top, lo=lo, hi=hi, height=height)
    sync = getattr(main.app, "sync", None)
    song = getattr(sync, "song", None)
    offset = getattr(sync, "offset", None)
    if song is not None and song is main._tempo_dirty:
        song = None            # (a tempo changed since: its times are old)
    state = {"phase": "start", "turns": 0, "sign": _wheel["sign"], "horizontal": True, "last": None,
             "inset": int(4 * s), "per_notch": _wheel["per_notch"], "notches": NOTCHES, "far": 0, "stuck": 0}

    def white_y(xs):
        """The drag height (screen y) over these columns, or None."""
        columns = []
        for x in xs:
            column = None
            for dx in (0, 3, -3, 6, -6):
                lum = ocr.luminance(int(x + dx * s), top, 1, height)
                column = [row[0] for row in lum] if lum else None
                if column and white_area(column, s):
                    break
            if not column:
                return None
            columns.append(column)
        y = drag_height(columns, top, s)
        return None if y is None else y + top

    def look():
        main.with_ruler(layout, bar, got)

    def scroll(direction):
        """One turn of the wheel towards later (1) or earlier (-1) bars."""
        if state["turns"] >= SCROLLS:
            fail("bars %d to %d could not be brought into view; nothing more done" % (a, b))
            return
        y = white_y([(lo + hi) // 2])
        if y is None:
            fail("the white area above the tempo curve was not found; nothing done")
            return
        state["turns"] += 1
        # As far as the bar is (px), by what a notch was seen to move (learnt
        # from the turns before; 3 notches until then): a notch moved the view
        # only 20 px (2026-11-12), so up to 150 a turn.
        count = NOTCHES
        if state["per_notch"] and state["far"]:
            count = max(1, min(150, int(round(state["far"] / state["per_notch"]))))
        state["notches"] = count
        notches = count * direction * state["sign"]
        devlog.trace("tempo selection: wheel %+d (%s)" % (notches, "horizontal" if state["horizontal"] else "vertical"))
        hold(count * 0.03 + 2.5)
        if not actuator.wheel(main.pid, (lo + hi) // 2, y, notches, horizontal=state["horizontal"], spacing=30):
            fail("Melodyne is not in front")
            return
        state["want"] = direction
        actuator.later(count * 30 + 400, look)

    def got(marks):
        if not marks:
            fail("the ruler was not read; nothing done")
            return
        labels = [m[0] for m in marks]
        xs = dict(marks)
        # Bar width on screen now (px a bar), from the numbered bars in view.
        bar_px = (marks[-1][1] - marks[0][1]) / float(max(1, marks[-1][0] - marks[0][0]))
        if state["last"] is not None and "want" in state:
            # How far the view moved, in px: the same bar's line before and
            # after (judged by the first number in view, a turn that moved
            # 60 px - a third of a bar - was taken for none, 2026-11-12).
            before = state["last"]
            common = [n for n in before if n in xs]
            if common:
                moved = sum(before[n] - xs[n] for n in common) / float(len(common))
            else:
                moved = (min(labels) - min(before)) * bar_px
            if abs(moved) < 2:
                # Not scrolled (the song's start or end reached, or a turn
                # lost): once more, then given up.
                state["stuck"] += 1
                if state["stuck"] > 1:
                    fail("the Tempo Editor did not scroll; bring bars %d to %d into view and try again" % (a, b))
                    return
            else:
                if (moved > 0) != (state["want"] > 0):
                    state["sign"] = -state["sign"]      # (it went the other way: learnt)
                state["per_notch"] = abs(moved) / float(state["notches"])
                _wheel.update(sign=state["sign"], per_notch=state["per_notch"])
        state["last"] = xs
        target = a if state["phase"] == "start" else b + 1
        x = bar_x(marks, target, song, offset)
        if x is None and min(labels) <= target <= max(labels):
            if not synced and sync is not None:
                # The tempo map is needed for a bar without a number: read
                # first, then all over again.
                ui.message("reading the notes first")
                sync.check_now(lambda song: select_to_here(main, hwnd, 3, True) if song is not None
                               else fail("the notes could not be read; nothing done"), anywhere=True)
                return
            fail("bar %d has no number on the ruler and the notes were not read; Alt+M, then try again" % target)
            return
        # (Its first bar not at the very left: room for the click before it.)
        left = lo + (hi - lo) // 10 if state["phase"] == "start" and not state.get("cleared") else lo
        if x is None or x < left or x > hi:
            back = (x is None and target < min(labels)) or (x is not None and x < left)
            # Px to go: to put the target near the view's middle.
            if x is not None:
                state["far"] = abs(x - (lo + hi) / 2.0)
            else:
                middle = (min(labels) + max(labels)) / 2.0
                state["far"] = abs(target - middle) * bar_px
            scroll(-1 if back else 1)
            return
        if state["phase"] == "start" and not state.get("cleared"):
            # First a plain click (no drag) in the white area outside the
            # stretch selected before and the new one: the old selection is let
            # go of, so the drag after it starts on unselected ground.
            spots = [min(a, old[0] if old else a) - 1, max(b, old[1] if old else b) + 2]
            for spot in spots:
                cx = bar_x(marks, spot, song, offset)
                if cx is None or not lo + 4 * s <= cx <= hi - 4 * s:
                    continue
                cy = white_y([cx + int(3 * s)])
                if cy is None:
                    continue
                state["cleared"] = True
                state.pop("want", None)          # (no wheel turned before the next look)
                trace("clear", cx, cx, cy)
                if not actuator.click(main.pid, cx + int(3 * s), cy, on_done=lambda: actuator.later(350, look)):
                    fail("Melodyne is not in front")
                return
            fail("no free place beside bars %d to %d to let go of the selection first; nothing done. "
                       "Show more bars with Alt+Shift+Z, or close and open the Tempo Editor" % (a, b))
            return
        if state["phase"] == "start":
            end = bar_x(marks, b + 1, song, offset)
            if end is not None and end <= hi:
                beat = (end - x) / float(4 * (b - a + 1))
                inset = int(max(2 * s, min(10 * s, beat / 4)))
                y = white_y([x + int(4 * s), (x + end) // 2, end - int(4 * s)])
                trace("whole", x, end, y)
                if y is None:
                    fail("the white area above the tempo curve was not found; nothing done")
                    return
                if not actuator.sweep(main.pid, x + inset, y, end - inset, y, on_done=lambda: actuator.later(400, said)):
                    fail("Melodyne is not in front")
                return
            # Longer than the view: from the first bar to the view's edge now.
            edge = hi - int(6 * s)
            y = white_y([x + int(4 * s), (x + edge) // 2, edge])
            trace("start", x, edge, y)
            if y is None:
                fail("the white area above the tempo curve was not found; nothing done")
                return
            state["phase"] = "end"
            state["turns"] = 0
            if not actuator.sweep(main.pid, x + state["inset"], y, edge, y,
                                  on_done=lambda: actuator.later(300, scroll, 1)):
                fail("Melodyne is not in front")
            return
        # The end in view: the selection lengthened to it with Shift+click.
        y = white_y([x - int(4 * s)])
        trace("end", x, x, y)
        if y is None:
            fail("the white area above the tempo curve was not found; nothing done")
            return
        if not actuator.click(main.pid, x - state["inset"], y, shift=True,
                              on_done=lambda: actuator.later(400, said)):
            fail("Melodyne is not in front")

    def trace(what, x1, x2, y):
        devlog.trace("tempo selection (%s): bars %d-%d, x %d-%d, y %s" % (what, a, b, x1, x2, y))

    def said():
        # Melodyne's own Tempo field: with a stretch selected it shows that
        # stretch's average - what Melodyne took as selected (the synced map
        # needs the bar numbering, which can be wrong). The map only if the
        # field is not read.
        _last["bars"] = (a, b)
        words = "bars %d to %d selected" % (a, b) if a != b else "bar %d selected" % a

        def got_field(number, constant):
            average = number or _average(main, a, b)
            devlog.trace("tempo selection: field %r (constant %r), map %r" % (number, constant, _average(main, a, b)))
            text = words
            if average:
                text += ", %s %s BPM" % ("constant" if constant else "average", average)
            _mark["busy"] = 0.0
            ui.message(text + ". Type a tempo in the Tempo field, or use Edit, Tempo")

        tempo.read_field(hwnd, got_field)

    look()


def _average(main, a, b):
    """The stretch's average tempo from the synced tempo map, or None."""
    from . import tempomap
    sync = getattr(main.app, "sync", None)
    song = getattr(sync, "song", None)
    if song is None or sync.offset is None or song is main._tempo_dirty:
        return None
    start = song.tick_at(a - sync.offset, 1)
    end = song.tick_at(b + 1 - sync.offset, 1)
    if start is None or end is None or start < 0:
        return None
    value = tempomap.span_bpm(song, start, end)
    return tempomap.number(value) if value else None


# -- a time signature at a bar (Alt+Shift+B) ---------------------------------
#
# The manual (Time signature changes): "double-click at the appropriate place
# in the Time Signature Editor and enter the desired time signature in the text
# field that appears" - the strip above the white area. Measured 2026-11-13:
# a new one only by a double-click right on the bar line, an existing one on
# its label; a double-click between the lines of a double bar line deletes
# one, and a click with a drag moves the bars: so never with the pointer
# moving, and never near the line of a bar that has one already.

typing = {"until": 0.0, "hwnd": 0, "bar": None, "field": None}


def _field_px(row, before):
    """Pixels of the strip's row that show a text field: white (an empty
    field) or changed since before the double-click (a field with its text
    selected is not white)."""
    if not row:
        return []
    return [i for i, v in enumerate(row) if v >= 248 or (before and i < len(before) and abs(v - before[i]) > 24)]


def _cursor(to=None):
    """The pointer's place now (to=None), or put back there."""
    try:
        import winUser
        if to is None:
            return winUser.getCursorPos()
        winUser.setCursorPos(*to)
    except Exception:
        return None


def typing_over():
    """The typing ended (Enter, Escape, another key): the pointer back."""
    home = typing.get("home")
    typing["until"] = 0.0
    typing["home"] = None
    if home:
        actuator.later(300, _cursor, home)


def orange_px(x, y, width, height):
    """Pixels of the orange edge Melodyne draws around its time signature
    field ((247, 194, 146) measured; never in the strip otherwise)."""
    from . import ocr as _ocr
    cols = _ocr.colours_sampled(int(x), int(y), int(width), int(height), step=1)
    return sum(1 for r, g, b in cols if r - b > 60 and r > 200)


def field_open():
    """Melodyne's time signature field still open where it was found."""
    f = typing.get("field")
    if not f:
        return False
    own = typing.get("window")
    if own:
        from . import winapi
        return winapi.is_visible(own)
    return orange_px(f[0], f[5], f[2], f[6]) >= 8


def field_text():
    """The text in Melodyne's time signature field ("4/4", "3/", "" when
    empty) read by its letters, or None if it is not read for sure."""
    import re
    from . import glyphs, glyphdata
    f = typing.get("field")
    if not f or len(f) < 7:
        return None
    lum = ocr.luminance(f[0], f[1], f[2], 1)
    px = _field_px(lum[0] if lum else None, f[4])
    if len(px) < f[3]:
        return None
    left, right = f[0] + px[0], f[0] + px[-1]
    box = ocr.luminance(left, f[5], right - left + 1, f[6])
    text = glyphs.read(box, glyphdata.TOOLBAR) if box else None
    if text is None:
        return None
    text = text.replace(" ", "")
    if text == "":
        # "Empty" only for a white box (a selected text, light on blue, may
        # show no letters to the reader at all).
        cells = [v for row in box for v in row]
        return "" if cells and sum(1 for v in cells if v >= 248) >= 0.9 * len(cells) else None
    return text if re.match(r"^\d{0,2}/?\d{0,2}$", text) else None


def lane(column, scale=1.0):
    """(top, bottom) of the time signature strip in a column (as white_area
    finds it), or None."""
    runs = _runs(column)
    for i in range(len(runs) - 2):
        strip, line, white = runs[i], runs[i + 1], runs[i + 2]
        if strip[1] > LANE_BELOW * scale:
            return None
        if strip[0] == "g" and LANE_MIN * scale <= strip[2] - strip[1] + 1 <= LANE_MAX * scale \
                and line[0] == "d" and line[2] - line[1] + 1 <= 3 * scale \
                and white[0] == "W" and white[2] - white[1] + 1 >= WHITE_MIN * scale:
            return strip[1], strip[2]
    return None


_keys = {"count": 0}


def user_key():
    """Any key of the user's: a time signature search under way stops (its
    wheel turns went on for 18 s while the arrows clicked notes, 2026-11-12)."""
    _keys["count"] += 1


def signature_here(main, hwnd, turns=0, synced=False, last=None, keys=None):
    """Alt+Shift+B: the time signature strip double-clicked in the bar at the
    playhead; what is typed then goes into Melodyne's field (Enter ends)."""
    hold()
    from . import tempo
    from .mainwin import Layout
    if keys is None:
        keys = _keys["count"]
    elif keys != _keys["count"]:
        devlog.trace("time signature: stopped, a key was pressed")
        return
    if tempo.editor_open(hwnd) is not True:
        ui.message("the Tempo Editor is closed. Tempo options opens it")
        return
    if turns == 0 and not synced and (actuator._clicks["busy"] or main.nav.occupied()):
        # A note key still at work (its clicks): the double-click came between
        # them and no field opened (2026-11-14). A moment later.
        waits = typing.get("waits", 0)
        if waits < 10:
            typing["waits"] = waits + 1
            actuator.later(300, signature_here, main, hwnd, turns, synced, last, keys)
            return
    typing["waits"] = 0
    layout = Layout(hwnd)
    now = main.read_position(layout) if layout.ok else None
    if now is None:
        ui.message("position not read")
        return
    target = now[0]
    bar = layout.editor_bar()
    if bar is None:
        ui.message("the editor was not found")
        return
    s = layout.scale
    top = bar[1] + int(30 * s)
    height = layout.origin[1] + layout.size[1] - top
    lo = bar[0] + int(60 * s)
    hi = main._editor_right(layout) - int(30 * s)
    sync = getattr(main.app, "sync", None)
    song = getattr(sync, "song", None)
    if song is not None and song is main._tempo_dirty:
        song = None
    offset = getattr(sync, "offset", None)

    def got(marks):
        nonlocal offset
        if not marks:
            ui.message("the ruler was not read; nothing done")
            return
        if offset is None and song is not None:
            # Melodyne's bar numbers against the export's, as the note keys
            # learn them (only known after a note key: right after a reload
            # "time signature 4/4" was said for a bar in 3/4, and the result
            # a bar off, 2026-11-14).
            try:
                main.nav.notes()
                main.nav._know_bars(marks, layout, bar)
                offset = getattr(sync, "offset", None)
            except Exception:
                devlog.trace("time signature: bar numbering not learnt")
        labels = [m[0] for m in marks]
        x = bar_x(marks, target, song, offset)
        if x is None and min(labels) <= target <= max(labels):
            if not synced and sync is not None:
                ui.message("reading the notes first")
                sync.check_now(lambda song: signature_here(main, hwnd, turns, True, None, _keys["count"])
                               if song is not None
                               else ui.message("the notes could not be read; nothing done"), anywhere=True)
                return
            ui.message("bar %d has no number on the ruler; Alt+M, then try again" % target)
            return
        nxt = bar_x(marks, target + 1, song, offset)
        # (Only the click needs room: 10 px. A tenth of the view was asked for
        # before - bar 0 at the song's start can never get it, and the wheel
        # turned for ever, 2026-11-12.)
        left = lo + int(10 * s)
        # Needed in view: the bar's start (the click) and its middle (the strip
        # is read there) - not its end (a wide bar's end was asked for, and the
        # wheel turned the wrong way, towards earlier bars).
        middle = (x + nxt) / 2.0 if x is not None and nxt is not None else None
        if x is None or middle is None or x < left or middle > hi - 4 * s:
            # Brought into view with the horizontal wheel (as Alt+Shift+E).
            if turns >= SCROLLS or (last is not None and list(marks) == list(last)):
                # (Not moved by the last turn: the song's start or end.)
                ui.message("bar %d could not be brought into view; nothing done" % target)
                return
            bar_px = (marks[-1][1] - marks[0][1]) / float(max(1, marks[-1][0] - marks[0][0]))
            centre = (lo + hi) / 2.0
            if x is None:
                later_bars = target > labels[-1]
                far = abs(target - (labels[0] + labels[-1]) / 2.0) * bar_px
            elif x < left:
                later_bars = False
                far = abs(x - centre)
            else:
                later_bars = True          # (its start in view, its middle past the edge)
                far = max((middle if middle is not None else x + bar_px / 2.0) - centre, bar_px / 2.0)
            per = _wheel["per_notch"] or 20.0
            count = max(1, min(150, int(round(far / per))))
            column = _column(x if x is not None and lo <= x <= hi else (lo + hi) // 2)
            area = white_area(column, s) if column else None
            if area is None:
                ui.message("the Tempo Editor was not found; nothing done")
                return
            notches = count * (1 if later_bars else -1) * _wheel["sign"]
            devlog.trace("time signature: wheel %+d to bar %d" % (notches, target))
            hold(count * 0.03 + 2.5)
            if turns == 0:
                ui.message("finding bar %d" % target)
            if not actuator.wheel(main.pid, (lo + hi) // 2, top + area[0] + int(BELOW_TOP * s), notches,
                                  horizontal=True, spacing=30):
                ui.message("Melodyne is not in front")
                return
            actuator.later(count * 30 + 400, signature_here, main, hwnd, turns + 1, synced, list(marks), keys)
            return
        # The strip found in the bar's middle (at its start a time signature
        # already there is written, "4/4", and its letters break the strip).
        width = nxt - x
        if width < 24 * s:
            # (Bars of 4/32: 13 px each - the strip's lines too close to find
            # it, 2026-11-14.)
            ui.message("the bars are too narrow here: zoom in with Alt+Z, then Alt+Shift+B again")
            return
        # Several places in the bar, not only its middle: in a 6/4 bar the
        # middle is the line of beat 4, and a region boundary may lie there
        # too ("no strip" twice in bar 31, 2026-11-16).
        strip = None
        for part in (0.5, 0.42, 0.58, 0.3, 0.7):
            column = _column(x + width * part)
            strip = lane(column, s) if column else None
            if strip is not None:
                break
        if strip is None:
            devlog.trace("time signature: bar %d, line %d, %d px wide: no strip" % (target, x, width))
            devlog.picture("nostrip", int(x) - 10, top, int(width) + 20, int(80 * s))
            ui.message("the time signature strip was not found; nothing done")
            return
        cy = top + (strip[0] + strip[1]) // 2
        # The bar line itself, as drawn in the strip (the ruler's place can be
        # a pixel or two off): dark pixels within 8 px of it. Two of them 2 px
        # apart are a double bar line - a time signature begins there.
        look = int(8 * s)
        row = ocr.luminance(int(x) - look, cy, int(48 * s) + look, 1)
        row = row[0] if row else []
        dark = [int(x) - look + i for i, v in enumerate(row) if v < 180]
        lines = [d for d in dark if abs(d - x) <= look]
        if not lines:
            devlog.trace("time signature: bar %d: no bar line near x %d in the strip" % (target, x))
            ui.message("the bar line was not found; nothing done")
            return
        line = lines[0]
        text = [d for d in dark if lines[-1] + 3 * s <= d <= lines[-1] + 40 * s]
        existing = bool(text) or (len(lines) > 1 and lines[-1] - lines[0] <= 3 * s)
        # Measured on Melodyne 2026-11-13: a NEW time signature only by a
        # double-click right on the bar line (3 px from it: the field opened;
        # 8-20 px inside the bar, every try of 2026-11-12: nothing at all); an
        # existing one by a double-click on its label; a double-click between
        # the lines of a double bar line deletes one.
        cx = (lines[-1] + int(10 * s)) if existing else (line + int(2 * s))
        span = int(min(width, 120 * s))
        need = max(1, int(12 * s))
        first = ocr.luminance(int(line) - int(4 * s), cy, span, 1)
        row_before = list(first[0]) if first else None
        before = list(song.signatures) if song is not None else None
        home = _cursor()
        devlog.trace("time signature: bar %d, line %d (%s), %s: double-click at %d, %d"
                     % (target, line, lines, "existing" if existing else "new", cx, cy))

        def ready(tries=8):
            # Melodyne's field open? The strip changed where it opens (the
            # field is a grey box with an orange edge, not white). Not open:
            # nothing is typed - the digits would go to Melodyne as number pad
            # keys: "/" switches Cycle, 0 stops.
            import time
            # (Seen by its orange edge: a changed strip was taken for the field
            # when only Melodyne's new mark was drawn, 2026-11-13.)
            seen = orange_px(int(line) - int(4 * s), top + strip[0], span, strip[1] - strip[0] + 1)
            if seen < 8:
                if tries > 1:
                    actuator.later(100, ready, tries - 1)
                    return
                devlog.trace("time signature: no field after the double-click (%d orange px)" % seen)
                if not existing:
                    # Melodyne may have put a mark there all the same: taken out.
                    typing.update(hwnd=hwnd, bar=target, inserted=True, line=line, cy=cy, home=home,
                                  field=(int(line) - int(4 * s), cy, span, need, row_before, top + strip[0],
                                         strip[1] - strip[0] + 1))
                    cancel(main, "Melodyne's time signature field did not open; nothing typed")
                    return
                devlog.picture("signature", int(line) - 20, top + strip[0] - 12, span + 60, strip[1] - strip[0] + 30)
                _cursor(home)
                ui.message("Melodyne's time signature field did not open; nothing typed")
                return
            devlog.trace("time signature: field open (%d orange px)" % seen)
            typing.update(until=time.time() + 120, hwnd=hwnd, bar=target, before=before, target=hwnd,
                          window=0, home=home, inserted=not existing, line=line, cy=cy,
                          field=(int(line) - int(4 * s), cy, span, need, row_before, top + strip[0],
                                 strip[1] - strip[0] + 1))
            # What the field holds as it opens (selected: the first key
            # replaces it) - the time signature in force there, by
            # Melodyne's data. Its letters cannot be read (a font of its own);
            # the add-on follows the keys it sends instead (typing_key).
            orig = None
            if song is not None:
                from . import tempomap
                orig = "%d/%d" % tempomap.signature_at(song, target, offset or 0)
            typing.update(text=None, pos=0, orig=orig, offset=offset)
            devlog.trace("time signature: the field holds %r (selected)" % (orig,))
            # Said as an edit field with its text selected (as NVDA says one).
            held = ("%s selected" % _spell(orig)) if orig else "blank"
            ui.message("bar %d, time signature edit, %s. Type for example 3 slash 4; Enter applies, "
                       "Escape %s" % (target, held, "keeps it" if existing else "cancels"))

        # The pointer stays on the field until the typing ends.
        if not actuator.click(main.pid, cx, cy, double=True, gap=120, restore=False,
                              on_done=lambda: actuator.later(150, ready)):
            ui.message("Melodyne is not in front")

    def _column(x):
        lum = ocr.luminance(int(x), top, 1, height)
        return [row[0] for row in lum] if lum else None

    main.with_ruler(layout, bar, got)


def _spell(text):
    """The field's text said character by character ("3 slash 4", not
    "thirty-four"), or "blank"."""
    return " ".join("slash" if c == "/" else c for c in text) if text else "blank"


def signature_valid(text):
    """A time signature as Melodyne writes them: beats 1-99, a slash, and
    a note value of 1, 2, 4, 8, 16, 32 or 64 ("3/4", "12/8")."""
    import re
    m = re.match(r"^(\d{1,2})/(\d{1,2})$", text or "")
    return bool(m) and int(m.group(1)) >= 1 and int(m.group(2)) in (1, 2, 4, 8, 16, 32, 64)


def field_now():
    """The field's text as the add-on follows it (the old value while it is
    still selected)."""
    text = typing.get("text")
    return text if text is not None else (typing.get("orig") or "")


def typing_key(vk):
    """The field's text as the add-on sent it (the old value selected until
    the first key), as any Windows edit field: what NVDA says for this key -
    a character ("" for "blank") as for its other edit fields (forms.EditObject:
    Backspace the character deleted, the arrows, Home, End and Delete the
    character at the cursor), and the text after it in `typing`.
    vk: a digit (0x60-0x69), "/" (0x6F), Backspace (8), Delete (0x2E),
    Left (0x25), Right (0x27), Home (0x24), End (0x23)."""
    text, pos = typing.get("text"), typing.get("pos", 0)
    if vk in (0x25, 0x27, 0x24, 0x23):
        if text is None:
            # The selection let go of: the cursor at its start or end.
            text = typing.get("orig") or ""
            pos = 0 if vk in (0x25, 0x24) else len(text)
        elif vk == 0x24:
            pos = 0
        elif vk == 0x23:
            pos = len(text)
        else:
            pos = max(0, pos - 1) if vk == 0x25 else min(len(text), pos + 1)
        typing.update(text=text, pos=pos)
        return text[pos] if pos < len(text) else ""
    if vk == 0x2E:
        if text is None:
            text, pos = "", 0               # (the selected old value deleted)
        elif pos < len(text):
            text = text[:pos] + text[pos + 1:]
        typing.update(text=text, pos=pos)
        return text[pos] if pos < len(text) else ""
    if vk == 0x08:
        gone = ""
        if text is None:
            text, pos = "", 0               # (the selected old value deleted)
        elif pos > 0:
            gone = text[pos - 1]
            text, pos = text[:pos - 1] + text[pos:], pos - 1
        typing.update(text=text, pos=pos)
        if not text:
            return ""
        return gone or None                 # (nothing to delete: nothing said)
    char = "/" if vk == 0x6F else str(vk - 0x60)
    if text is None:
        text, pos = "", 0                   # (the first key replaces the selection)
    text, pos = text[:pos] + char + text[pos:], pos + 1
    typing.update(text=text, pos=pos)
    return char


def cancel(main, why="cancelled"):
    """Escape (or another key) while typing: Melodyne's field closed with
    Escape. A NEW time signature is in Melodyne as soon as the field opens
    (Escape left a "4/4" mark at bar 3, 2026-11-13): it is taken out again
    with a double-click between the lines of its double bar line - the
    manual's way to delete one - and the strip checked to be as before."""
    import time
    hwnd = typing.get("hwnd")
    inserted = typing.get("inserted")
    line, cy, f = typing.get("line"), typing.get("cy"), typing.get("field")
    typing["until"] = 0.0
    from . import winapi
    winapi.post_key(hwnd, 0x1B)
    if not inserted or line is None or not f:
        typing_over()
        ui.message(why)
        return

    def check():
        lum = ocr.luminance(f[0], f[1], f[2], 1)
        left = len(_field_px(lum[0] if lum else None, f[4])) if lum else None
        devlog.trace("time signature: after taking the new one out, %s px differ" % left)
        typing_over()
        if left is not None and left < f[3]:
            ui.message(why)
        else:
            ui.message("%s; Melodyne may have kept a time signature mark at bar %s" % (why, typing.get("bar")))

    def take_out():
        # Only if a double bar line is there now (two dark lines 2 px apart
        # around the bar line): a double-click on a plain bar line would put
        # a mark there itself.
        row = ocr.luminance(int(line) - 3, cy, 7, 1)      # (the label's text begins 4-5 px after it)
        dark = [i for i, v in enumerate(row[0] if row else []) if v < 180]
        if not (len(dark) >= 2 and dark[-1] - dark[0] <= 3):
            devlog.trace("time signature: no mark at x %d (%s): nothing to take out" % (line, dark))
            typing_over()
            ui.message(why)
            return
        devlog.trace("time signature: the new one taken out at x %d" % line)
        if not actuator.click(main.pid, line, cy, double=True, gap=120, restore=False,
                              on_done=lambda: actuator.later(400, check)):
            typing_over()
            ui.message("%s; Melodyne kept a time signature mark at bar %s" % (why, typing.get("bar")))

    actuator.later(300, take_out)


def signature_typed(main, hwnd):
    """After Enter: the time signatures said from the song read again."""
    from . import tempomap
    main.tempo_changed()
    sync = getattr(main.app, "sync", None)
    if sync is None:
        return
    sync.edited()

    before = typing.get("before")

    def got(song):
        if song is None:
            ui.message("the time signature was typed; Alt+M reads the song again")
            return
        if before is not None and list(song.signatures) != before:
            # A change Melodyne made: one of the user's own undo steps (Ctrl+Z
            # said "no edit of yours" after a typed one). Only when the time
            # signatures did change - else Ctrl+Z would take back an older step.
            main.nav.step_edit_once("tempo", "time signature at bar %s" % typing.get("bar"))
        # The bar numbering as known when the field opened: right after the
        # new export it may not be known yet, and 0 was taken - "bar 14 now
        # 4/4; also 3/4 from bar 15" for a 3/4 put at bar 14 (2026-11-14).
        offset = typing.get("offset")
        if offset is None:
            offset = sync.offset if sync.offset is not None else 0
        bar = typing.get("bar")
        ui.message(tempomap.signature_change_words(before, song, bar, offset) if bar is not None
                   else tempomap.signatures_words(song, offset))

    actuator.later(600, sync.check_now, got, 400, None, True)
