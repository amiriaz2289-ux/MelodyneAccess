# -*- coding: utf-8 -*-
"""Tempo regions in the Tempo Editor's Assign Tempo mode (Alt+Shift+R).

Melodyne's manual (Tempo regions): each region has a pop-up menu in the
ruler at the bottom of the Tempo Editor ("82 bpm (2)"): the tempo in other
ratios of its sub-beats ("2/1 = 164 bpm (2)" doubles it, "1/2 = 41 bpm (4)"
halves it; the number in brackets: how many sub-beats make a beat) and
Enter Subdivision. Measured 2026-11-14: the region's box is a neutral grey
box (206, 206, 206) in the beige ruler, in the middle of the region's visible
part; region boundaries are black lines across the editor with small arrows
4 px either side in that ruler; the list is one of Melodyne's GNWindowMenu
lists (rows of 15 px), which closes with Escape posted to it.

Alt+Shift+R opens the list of the region at the playhead; Up / Down walk it
(the add-on says the row), Enter chooses it with a click on the row, Escape
closes it. The current row is said as "current".
"""

import re
import time

import ui

from . import actuator, devlog, ocr, winapi

state = {"open": False, "hwnd": 0, "rows": [], "index": 0, "main_hwnd": 0, "box": None}


def _lum_row(x, y, width):
    row = ocr.luminance(int(x), int(y), int(width), 1)
    return row[0] if row else []


def _rgb_row(x, y, width):
    return ocr.colours_sampled(int(x), int(y), int(width), 1, step=1)


def words(text):
    """A row said plainly: "2/1 = 164 bpm (2)" -> "164 BPM, ratio 2/1, 2 sub-beats"."""
    t = text.replace("bpm", "BPM").strip()
    m = re.match(r"^\s*(\d+)\s*/\s*(\d+)\s*=\s*([\d.]+)\s*BPM\s*(?:\((\d+)\))?", t)
    if m:
        # (The bracket's number not said here: read "(1)" for Melodyne's
        # "(2)" once, 2026-11-14 - a wrong number is worse than none.)
        return "%s BPM, ratio %s/%s" % (m.group(3), m.group(1), m.group(2))
    m = re.match(r"^\s*=\s*([\d.]+)\s*BPM", t)
    if m:
        # (Its ratio not read - "= 197 bpm (I)": not the current one.)
        return "%s BPM" % m.group(1)
    m = re.match(r"^\s*[^\d]*([\d.]+)\s*BPM\s*(?:\((\d+)\))?", t)
    if m:
        sub = ", %s sub-beats" % m.group(2) if m.group(2) else ""
        return "%s BPM, current%s" % (m.group(1), sub)
    return t


def merge_rows(rows):
    """Pieces of one row read apart joined again: ("3/2", 489) and
    ("= 98 bpm (2)", 489) are "3/2 = 98 bpm (2)" (2026-11-15)."""
    out = []
    for text, cy in rows:
        if out and abs(out[-1][1] - cy) <= 3:
            prev = out[-1][0]
            ratio_first = re.match(r"^\s*\d+\s*/\s*\d+\s*$", text) and not re.match(r"^\s*\d+\s*/", prev)
            out[-1] = ((text + " " + prev) if ratio_first else (prev + " " + text), out[-1][1])
        else:
            out.append((text, cy))
    return out


def region_here(main, hwnd, turns=0, last=None, synced=False):
    from . import tempo
    from .mainwin import Layout
    from . import tempoedit
    tempoedit.hold()
    mode = tempo.read_mode(hwnd)
    if mode != "Assign Tempo":
        ui.message("tempo regions are shown in Assign Tempo: Tempo options, Assign Tempo")
        return
    if turns == 0 and not synced and (actuator._clicks["busy"] or main.nav.occupied()):
        # A note key still at work (its clicks, Melodyne's arrows): they went
        # on into the list - "A 2, too short" said in it (2026-11-16). A
        # moment later, as Alt+Shift+B.
        waits = state.get("waits", 0)
        if waits < 10:
            state["waits"] = waits + 1
            actuator.later(300, region_here, main, hwnd, turns, last, synced)
            return
    state["waits"] = 0
    sync = getattr(main.app, "sync", None)
    if not synced and turns == 0 and sync is not None and sync.song is not None             and main._tempo_dirty is sync.song:
        # The tempo map changed since the last export: read first, so that a
        # choice in the list is checked against the map as it is now (else a
        # step Melodyne never made stayed on Ctrl+Z's record).
        ui.message("reading the tempo first")
        sync.check_now(lambda song: region_here(main, hwnd, 0, None, True) if song is not None
                       else ui.message("the tempo could not be read; try again"), 400, None, True)
        return
    layout = Layout(hwnd)
    bar = layout.editor_bar() if layout.ok else None
    if bar is None:
        ui.message("the editor was not found")
        return
    s = layout.scale
    lo = bar[0] + int(60 * s)
    hi = main._editor_right(layout) - int(30 * s)
    covered, _floor = main._grid_span(layout, bar)
    top = bar[1] + int(30 * s)
    # Seven columns across, as for the notes: one in the middle alone fell
    # on a bar line or a region boundary in Assign Tempo, and every
    # Alt+Shift+R was "the Tempo Editor was not found" (2026-11-15).
    area = None
    for i in range(7):
        x = lo + (hi - lo) * i // 6
        column = ocr.luminance(x, top, 1, layout.origin[1] + layout.size[1] - top)
        area = tempoedit.white_area([r[0] for r in column], s) if column else None
        if area is not None:
            break
    if covered is None or area is None:
        devlog.trace("tempo region: not found - grid bottom %s, white area %s, columns %d-%d from y %d"
                     % (covered, area, lo, hi, top))
        ui.message("the Tempo Editor was not found")
        return
    box_y = covered - int(9 * s)
    white_y = top + area[0] + int(10 * s)
    width = hi - lo
    dark = [lo + i for i, v in enumerate(_lum_row(lo, white_y, width)) if v < 70]
    ruler = _lum_row(lo, box_y, width)

    def marked(x):
        # Region boundaries carry little arrows in the ruler 4 px either side.
        i = x - lo
        side = int(4 * s)
        return 0 <= i - side and i + side < len(ruler) and 120 <= ruler[i - side] <= 170 \
            and 120 <= ruler[i + side] <= 170
    handles = [x for x in dark if marked(x)]
    others = [x for x in dark if x not in handles]
    devlog.trace("tempo region: handles %s, other dark lines %s, ruler row y %d" % (handles, others, box_y))

    def go(play_x):
        left = max([lo] + [h for h in handles if h <= play_x])
        right = min([hi] + [h for h in handles if h > play_x])
        cols = _rgb_row(lo, box_y, width)
        grey = [lo + i for i, (r, g, b) in enumerate(cols) if abs(r - b) < 8 and 185 <= r <= 225]
        runs = []
        for x in grey:
            # (Its text breaks the box's grey: gaps up to 14 px are one box.)
            if runs and x <= runs[-1][1] + int(14 * s):
                runs[-1][1] = x
            else:
                runs.append([x, x])
        boxes = [r for r in runs if r[1] - r[0] >= 40 * s and left < (r[0] + r[1]) / 2.0 < right]
        devlog.trace("tempo region: playhead x %s, region %d-%d, boxes %s" % (play_x, left, right, boxes))
        all_boxes = [(r[0], r[1]) for r in runs if r[1] - r[0] >= 40 * s]
        start = max([h for h in handles if h <= play_x] or [None], key=lambda h: -1 if h is None else h)
        state.update(play_x=int(play_x), box_y=box_y, white_y=white_y, boxes=all_boxes,
                     start=start, scan=(lo, width), main=main, scale=s, used_at=time.time())
        if not boxes:
            # A narrow region: Melodyne draws no box (and so no list) for it.
            # Its boundaries can still be changed: the add-on's own two rows.
            rows = [(ADD, None)] + ([(REMOVE, None)] if start is not None else [])
            state.update(open=True, virtual=True, hwnd=0, rows=rows, index=0, main_hwnd=hwnd)
            ui.message("tempo region with no tempo box (too narrow). %d choices: Up and Down, Enter chooses, "
                       "Escape closes. %s" % (len(rows), rows[0][0]))
            return
        state["virtual"] = False
        box = boxes[0]
        state["box"] = (box[0], box_y, box[1] - box[0])
        # For the two rows the add-on adds to the list: a boundary at the
        # playhead (a double-click in the ruler - measured: it lands on the
        # nearest beat; never on a region's box, which opens its list) and the
        # one this region starts with (a double-click on its handle removes it,
        # measured). Both are undo steps of Melodyne's (one Undo put a removed
        # one back, 2026-11-14).
        cx = (box[0] + box[1]) // 2
        before = set(winapi.find_windows(main.pid, "GNWindowMenu"))
        if not actuator.click(main.pid, cx, box_y, settle=150,
                              on_done=lambda: actuator.later(400, _opened, main, hwnd, before, 8)):
            ui.message("Melodyne is not in front")

    if others:
        go(others[0])
        return
    if len(dark) == 1 and handles:
        go(handles[0])           # (the playhead on a boundary)
        return

    # Not in view as a line: by its bar on the ruler.
    now = main.read_position(layout)
    if now is None:
        ui.message("position not read")
        return

    def got(marks):
        sync = getattr(main.app, "sync", None)
        x = tempoedit.bar_x(marks, now[0], getattr(sync, "song", None), getattr(sync, "offset", None))
        if x is not None and lo + 10 * s <= x <= hi - 10 * s:
            go(x + 2)
            return
        # Not in view: the Tempo Editor scrolled to it with the horizontal
        # wheel, as for Alt+Shift+B (it does not follow the playhead).
        if not marks or turns >= tempoedit.SCROLLS or (last is not None and list(marks) == list(last)):
            ui.message("bar %d could not be brought into view" % now[0])
            return
        labels = [m[0] for m in marks]
        bar_px = (marks[-1][1] - marks[0][1]) / float(max(1, marks[-1][0] - marks[0][0]))
        centre = (lo + hi) / 2.0
        if x is None:
            later_bars = now[0] > labels[-1]
            far = abs(now[0] - (labels[0] + labels[-1]) / 2.0) * bar_px
        else:
            later_bars = x > centre
            far = abs(x - centre)
        per = tempoedit._wheel["per_notch"] or 20.0
        count = max(1, min(150, int(round(far / per))))
        notches = count * (1 if later_bars else -1) * tempoedit._wheel["sign"]
        if turns == 0:
            ui.message("finding bar %d" % now[0])
        devlog.trace("tempo region: wheel %+d to bar %d" % (notches, now[0]))
        tempoedit.hold(count * 0.03 + 2.5)
        if not actuator.wheel(main.pid, int(centre), white_y, notches, horizontal=True, spacing=30):
            ui.message("Melodyne is not in front")
            return
        actuator.later(count * 30 + 400, region_here, main, hwnd, turns + 1, list(marks))

    main.with_ruler(layout, bar, got)


def _opened(main, hwnd, before, tries):
    lists = [h for h in winapi.find_windows(main.pid, "GNWindowMenu") if h not in before]
    if not lists:
        if tries > 1:
            actuator.later(150, _opened, main, hwnd, before, tries - 1)
        else:
            ui.message("the tempo region list did not open")
        return
    lst = lists[-1]
    rect = winapi.window_rect(lst)
    if not rect:
        return
    from . import screen, lexicon

    def got(lines):
        rows = [(lexicon.correct(t), cy) for t, cy in screen.popup_rows(lines or [])]
        rows = merge_rows([(t, cy) for t, cy in rows if t.strip()])
        devlog.trace("tempo region: list rows %s" % (rows,))
        if not rows:
            winapi.post_key(lst, 0x1B)
            ui.message("the tempo region list could not be read; closed")
            return
        current = next((i for i, (t, _cy) in enumerate(rows) if "=" not in t and "bpm" in t.lower()), 0)
        rows = rows + [(ADD, None)] + ([(REMOVE, None)] if state.get("start") is not None else [])
        state.update(open=True, hwnd=lst, rows=rows, index=current, main_hwnd=hwnd, opened_at=time.time())
        ui.message("tempo region, %s. %d choices: Up and Down, Enter chooses, Escape closes"
                   % (words(rows[current][0]), len(rows)))
        state["rows"] = rows

    if not main._ocr(rect[0], rect[1], rect[2], rect[3], got, factor=2, margin=8):
        actuator.later(200, _opened, main, hwnd, before, tries)


ADD = "add a tempo region boundary at the playhead"
REMOVE = "remove the boundary this region starts with"


def _handles():
    """The region boundaries in view now (as in region_here)."""
    lo, width = state["scan"]
    dark = [lo + i for i, v in enumerate(_lum_row(lo, state["white_y"], width)) if v < 70]
    ruler = _lum_row(lo, state["box_y"], width)

    # (Scaled as in region_here: 4 px at 100 % - at 150 % the arrows are 6
    # px off and every add or remove was "nothing changed".)
    side = int(4 * state.get("scale", 1.0))

    def marked(x):
        i = x - lo
        return side <= i < len(ruler) - side and 120 <= ruler[i - side] <= 170             and 120 <= ruler[i + side] <= 170
    return [x for x in dark if marked(x)]


def _boundary(main, what):
    """Add one at the playhead, or remove the region's start; checked by the
    handles seen before and after; one of the user's undo steps if done."""
    before = _handles()
    if what == ADD:
        x = state["play_x"]
        if any(a - 6 <= x <= b + 6 for a, b in state.get("boxes", [])):
            ui.message("a region's box is at the playhead: move the playhead a beat, then try again")
            return
        if any(abs(h - x) <= 3 for h in before):
            ui.message("there is a boundary at the playhead already")
            return
        point = (x, state["box_y"])
    else:
        x = state["start"]
        point = (x, state["white_y"])

    def check():
        after = _handles()
        devlog.trace("tempo region: boundaries %s -> %s" % (before, after))
        if what == ADD and len(after) == len(before) + 1:
            main.nav.step_edit_once("tempo", "tempo region boundary added")
            main.tempo_changed()
            ui.message("tempo region boundary added")
        elif what == REMOVE and len(after) == len(before) - 1:
            main.nav.step_edit_once("tempo", "tempo region boundary removed")
            main.tempo_changed()
            ui.message("tempo region boundary removed")
        elif what == ADD and after == before and any(0 < abs(h - x) <= 60 * state.get("scale", 1.0)
                                                     for h in before):
            # Melodyne puts a boundary on the nearest beat: there was one
            # there already ("nothing changed" said no more, 2026-11-16).
            ui.message("nothing changed: the nearest beat has a region boundary already")
        else:
            ui.message("nothing changed")

    if not actuator.click(main.pid, point[0], point[1], double=True, gap=120,
                          on_done=lambda: actuator.later(700, check)):
        ui.message("Melodyne is not in front")


def still_open():
    if state["open"] and state.get("virtual"):
        # The add-on's own two rows: open until a key closes them, or for a
        # minute without one (else the arrows stayed taken by them).
        if time.time() - state.get("used_at", 0) > 60:
            state["open"] = False
        return state["open"]
    return state["open"] and winapi.is_visible(state["hwnd"])


def key(main, vk):
    """A key while the list is open: True if it was taken."""
    if not still_open():
        state["open"] = False
        return False
    rows = state["rows"]
    state["used_at"] = time.time()
    if vk in (0x26, 0x28):
        state["index"] = (state["index"] + (1 if vk == 0x28 else -1)) % len(rows)
        text = rows[state["index"]][0]
        ui.message("%s, %d of %d" % (words(text), state["index"] + 1, len(rows)))
        return True
    if vk == 0x1B:
        if not state.get("virtual"):
            winapi.post_key(state["hwnd"], 0x1B)
        state["open"] = False
        ui.message("closed")
        return True
    if vk == 0x0D and rows[state["index"]][0] in (ADD, REMOVE):
        what = rows[state["index"]][0]
        if not state.get("virtual"):
            winapi.post_key(state["hwnd"], 0x1B)       # (its list closed first)
        state["open"] = False
        actuator.later(400, _boundary, main, what)
        return True
    if vk == 0x0D:
        text, cy = rows[state["index"]]
        if text.lower().startswith("enter subdivision"):
            ui.message("Enter Subdivision is not available from the add-on yet")
            return True
        if "=" not in text:
            winapi.post_key(state["hwnd"], 0x1B)
            state["open"] = False
            ui.message("already %s; closed" % words(text))
            return True
        rect = winapi.window_rect(state["hwnd"])
        if not rect:
            return True
        x = rect[0] + rect[2] // 2
        state["open"] = False
        devlog.trace("tempo region: %r chosen at %d, %d" % (text, x, cy))
        _chosen(main, text, x, cy)
        return True
    # Any other key: the list closed first.
    if not state.get("virtual"):
        winapi.post_key(state["hwnd"], 0x1B)
    state["open"] = False
    ui.message("tempo region list closed")
    return True


def _chosen(main, text, x, y):
    """A row clicked: what came of it said by the export, and one of the
    user's undo steps only if the tempo map changed."""
    app = main.app
    sync = getattr(app, "sync", None)
    song = getattr(sync, "song", None)
    before = app._tempo_state(song) if song is not None and song is not main._tempo_dirty else None
    if not actuator.click(main.pid, x, y, settle=100):
        ui.message("Melodyne is not in front")
        return
    main.tempo_changed()
    label = "tempo region %s" % words(text).split(",")[0]
    if sync is None:
        ui.message("%s chosen" % words(text).split(",")[0])
        return
    sync.edited()
    # On the record at once (a Ctrl+Z right after it), taken off again if
    # the export shows that nothing changed.
    main.nav.step_edit_once("tempo", label)
    entry = main.nav._undo[-1] if main.nav._undo else None
    ui.message("checking")

    def got(song):
        if song is None:
            ui.message("%s chosen; not checked" % words(text).split(",")[0])
            return
        if before is not None and app._tempo_state(song) == before:
            if main.nav._undo and main.nav._undo[-1] is entry:
                main.nav._undo.pop()
            devlog.trace("tempo region: %r changed nothing" % text)
            ui.message("nothing changed")
            return
        ui.message("tempo region now %s" % words(text).split(",")[0])

    actuator.later(800, sync.check_now, got, 400, None, True)
