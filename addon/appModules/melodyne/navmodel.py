"""
Moving through the notes by Melodyne's own MIDI export (no NVDA imports, for
the tests).

Melodyne's Left and Right arrows go through the notes in an order of their own
(not by time: a note came back on the way left that was not on the way right,
2026-10-22), skip some, and the screen alone does not say which note was
chosen. The export lists every note with its start, end and pitch, so the
add-on keeps its own place in that list, works out where the next note is
drawn and clicks it there; the screen only confirms it.

Where a note is drawn: the Note Editor's x runs evenly with time, not with
bars (bars of one song were 95 to 122 px wide with the tempo changing; the
bar lines fitted x = a + k * seconds within 1 px, 2026-10-28).
"""

import bisect
import copy
import zlib

FAINT_VELOCITY = 32     # quieter than this the note is said to be faint


def time_axis(marks, song, offset):
    """(a, k, worst): screen x = a + k * seconds for the ruler's bar lines
    [(bar, x)], with Melodyne's bar = the export's bar + offset; worst is the
    largest distance in px of a bar line from that line. None if too few."""
    points = []
    for bar, x in marks:
        tick = song.tick_at(bar - offset, 1)
        if tick is None or tick < 0:
            continue
        points.append((song.seconds(tick), x))
    fit = _line(points)
    if fit is not None and fit[2] > 3 and len(points) >= 5:
        # One bar line may be off: Melodyne draws the first bar whole where
        # the export has a one-beat bar 1 (a 1/4 bar before 3/4, 2026-10-28).
        a, k, _w = fit
        worst = max(points, key=lambda p: abs(a + k * p[0] - p[1]))
        fit = _line([p for p in points if p is not worst])
    return fit


def _line(points):
    # (Two bar lines read are enough: the ones the ruler's ends get guessed
    # one bar further, as wide as the next bar, which a 7/4 bar before 5/4
    # ones is not - the notes came out 14 px off and cuts, joins and boxes
    # missed them, a friend's PC 2026-11-06. Calibrating needs five anyway.)
    if len(points) < 2:
        return None
    n = float(len(points))
    mean_t = sum(t for t, _x in points) / n
    mean_x = sum(x for _t, x in points) / n
    var = sum((t - mean_t) ** 2 for t, _x in points)
    if var <= 0:
        return None
    k = sum((t - mean_t) * (x - mean_x) for t, x in points) / var
    a = mean_x - k * mean_t
    worst = max(abs(a + k * t - x) for t, x in points)
    return a, k, worst


def calibrate(marks, song, offsets=range(-16, 17)):
    """Melodyne's bar numbering against the export's, from the ruler alone:
    only the right count of bars makes the bar lines fall on one straight
    line in time when the tempo changes (offset -5: 1.1 px off, the next
    best 14.5 px, 2026-10-28). None when it is not that clear (a steady
    tempo fits every count).

    A count that puts most bar lines before the file's start keeps only a
    few, and a few always fit a line: those are not compared (offset 8 kept
    7 of 16 lines and fitted within 2.2 px, against the right -2 within
    1.0 px, so none was chosen, 2026-10-28)."""
    fits = _offset_fits(marks, song, offsets)
    if not fits or fits[0][0] > 3.0:
        return None
    if len(fits) > 1 and fits[1][0] < max(6.0, 3 * fits[0][0]):
        return None
    return fits[0][1]


def _offset_fits(marks, song, offsets):
    """[(px off a straight line, offset)], the best first."""
    fits = []
    used = {}
    def kept(tick):
        return tick is not None and tick >= 0

    for offset in offsets:
        used[offset] = sum(1 for bar, _x in marks if kept(song.tick_at(bar - offset, 1)))
    most = max(used.values()) if used else 0
    for offset in offsets:
        if used[offset] < max(5, 0.75 * most):
            continue
        axis = time_axis(marks, song, offset)
        if axis is not None and axis[1] > 0:
            fits.append((axis[2], offset))
    fits.sort()
    return fits


def best_offset(marks, song, offsets=range(-16, 17)):
    """The count that fits the ruler best, clear or not (calibrate): in a steady
    tempo every count fits, and any of them gives the right seconds there -
    for how far a step goes, not for where in the song it is. None without a
    fit within a few pixels."""
    fits = _offset_fits(marks, song, offsets)
    return fits[0][1] if fits and fits[0][0] <= 3.0 else None


def tempo_key(song):
    """The same for the same song in Melodyne, whatever its notes are made into
    (a cut, a deletion): what its bars are counted by."""
    return "%08x" % (zlib.crc32(repr((song.division, song.tempos, song.signatures)).encode()) & 0xffffffff)


def numbering_key(song, project):
    """The same while the bars are counted the same: the project file and its
    time signatures - not its tempo. (Make Tempo Constant gave the song a new
    tempo_key; the bars kept their numbers, but after NVDA restarted they were
    not known: a steady tempo fits every count on the ruler, 2026-11-12.)"""
    return "n%08x" % (zlib.crc32(repr((str(project or "").lower(), song.division, song.signatures)).encode())
                      & 0xffffffff)


def calibrate_by_notes(marks, song, notes, row_y, view, is_note_at, offsets=range(-16, 17)):
    """Melodyne's bar numbering when the ruler alone cannot tell (a steady
    tempo): the count under which the export's notes fall on drawn notes on
    the screen. row_y(key) -> y or None (row out of view); is_note_at(x, y)
    looks at the screen picture. None if no count is clearly best."""
    scores = []
    for offset in offsets:
        axis = time_axis(marks, song, offset)
        if axis is None or axis[1] <= 0:
            continue
        hits = total = 0
        for n in notes:
            x = x_of(n.start, song, axis)
            if not view[0] + 4 <= x <= view[1] - 8:
                continue
            y = row_y(n.key)
            if y is None:
                continue
            total += 1
            if is_note_at(x + 3, y):
                hits += 1
        if total >= 6:
            scores.append((hits / float(total), hits, offset))
    scores.sort(reverse=True)
    if not scores or scores[0][0] < 0.6:
        return None
    if len(scores) > 1 and scores[1][0] > 0.7 * scores[0][0]:
        return None
    return scores[0][2]


def x_of(tick, song, axis):
    a, k, _worst = axis
    return a + k * song.seconds(tick)


def playable(notes, skip_faint=False):
    """The notes one can go to: none of no length (nothing is drawn), and
    no faint ones if so chosen."""
    return [n for n in notes if n.end > n.start and not (skip_faint and n.velocity < FAINT_VELOCITY)]


def first_from(notes, tick, direction):
    """Index of the note to start at from the playhead (tick): the first one
    starting there or later (Right), the last one before it (Left); None."""
    starts = [n.start for n in notes]
    if direction > 0:
        i = bisect.bisect_left(starts, tick)
        return i if i < len(notes) else None
    i = bisect.bisect_left(starts, tick) - 1
    return i if i >= 0 else None


def index_of(notes, note):
    """Where `note` is in `notes` (sorted by start and pitch), or None."""
    keys = [(n.start, n.key) for n in notes]
    i = bisect.bisect_left(keys, (note.start, note.key))
    while i < len(notes) and keys[i] == (note.start, note.key):
        if notes[i] is note:
            return i
        i += 1
    return None


def nearest(notes, start, key):
    """The note of pitch `key` starting nearest `start` (after a new export
    the old note objects are gone), or None."""
    best = None
    for n in notes:
        if n.key == key and (best is None or abs(n.start - start) < abs(best.start - start)):
            best = n
    return best


def same_pitch(notes, chosen):
    """Melodyne's Select Same Note: the MIDI note numbers of the chosen, all
    through the song (measured by export, 2026-11-03: 198 of 198 C 4; with A 3, G 4
    and E 4 chosen 79 + 19 + 107)."""
    keys = set(n.key for n in chosen)
    return [n for n in notes if n.key in keys]


def same_pitch_class(notes, chosen):
    """Select Same Note in All Octaves (B 3: 62 of 62 B's in three octaves)."""
    classes = set(n.key % 12 for n in chosen)
    return [n for n in notes if n.key % 12 in classes]


def with_fifths(notes, chosen):
    """Select Fifth in All Octaves: the note, and the notes a fifth above and
    below it (A chose A, E and D: 511; G chose G, D and C: 581)."""
    classes = set((n.key + d) % 12 for n in chosen for d in (0, 7, 5))
    return [n for n in notes if n.key % 12 in classes]


def from_note_on(notes, note):
    """Select Following Notes: it and all that start from it on (953 of 997)."""
    return [n for n in notes if n.start >= note.start]


def all_but(notes, chosen):
    """Invert Note Selection."""
    gone = set(id(n) for n in chosen)
    return [n for n in notes if id(n) not in gone]


def step_from(notes, note, direction):
    """The note before or after `note` in `notes`, or None at an end; with no
    note at all, the first or last. (`note` may have left the list: its place in
    time still says which.)"""
    if not notes:
        return None
    if note is None:
        return notes[0] if direction > 0 else notes[-1]
    i = index_of(notes, note)
    if i is None:
        at = bisect.bisect_left([(n.start, n.key) for n in notes], (note.start, note.key))
        j = at if direction > 0 else at - 1
    else:
        j = i + direction
    return notes[j] if 0 <= j < len(notes) else None


def neighbour(notes, origin, up, window):
    """The note for Up (up) or Down from `origin`: of the notes higher (lower)
    in pitch that sound with it or start or end within `window` ticks of it,
    the nearest in time, then the nearest in pitch; None if there is none.
    (Melodyne's own Up went to notes close by in time too - F 4 to the F# 4
    just after it, 2026-10-28 - but it read the tool bar only.)"""
    best = None
    for n in notes:
        if n is origin or n.key == origin.key or (n.key > origin.key) != up or n.end <= n.start:
            continue
        gap = max(0, n.start - origin.end, origin.start - n.end)
        if gap > window:
            continue
        score = (gap, abs(n.key - origin.key), abs(n.start - origin.start))
        if best is None or score < best[0]:
            best = (score, n)
    return best[1] if best else None


class Selection:
    """The notes chosen with the arrows, as in a Windows list: an anchor (where
    Shift+arrows began) and an active end that Shift+arrows move. Going on
    away from the anchor adds the next note; going back towards it takes the
    last one off again. A plain arrow leaves only the neighbour chosen.

    Melodyne's Shift+click works the same way: it chooses every note that
    starts between the last plainly clicked note and the clicked one, at any
    pitch (verified 2026-10-28: a higher note in between was chosen too, the
    later ones not; Shift+click on the first note left it alone). So both
    adding and taking off are a Shift+click on the new active end, and the
    chosen notes are all those starting between the two ends."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.anchor = None
        self.active = None
        self.chosen = []
        self.kept = []      # chosen one by one before the range from the anchor

    def plan(self, notes, direction, extend):
        """What a key does, without doing it: ("select", note), ("add",
        note), ("remove", note, new active) or ("edge", None) at an end of
        the list. None when nothing is chosen yet (the caller starts from
        the playhead)."""
        if self.active is None:
            return None
        i = index_of(notes, self.active)
        if i is None:
            # The active note left the list (found hidden, deleted): its place
            # in time still says where the next and the one before are.
            keys = [(n.start, n.key) for n in notes]
            at = bisect.bisect_left(keys, (self.active.start, self.active.key))
            j = at if direction > 0 else at - 1
            if not 0 <= j < len(notes):
                return ("edge", None)
            return ("select", notes[j]) if not extend else ("add", notes[j])
        j = i + direction
        if not 0 <= j < len(notes):
            return ("edge", None)
        if not extend:
            return ("select", notes[j])
        a = index_of(notes, self.anchor) if self.anchor is not None else i
        if a is None:
            a = i
        if (direction > 0 and i >= a) or (direction < 0 and i <= a):
            return ("add", notes[j])
        return ("remove", notes[i], notes[j])

    def done(self, step, notes=None):
        """The step was carried out; `notes` (the whole export, faint notes
        too: Melodyne chooses them as well) gives what lies between the ends."""
        kind = step[0]
        if kind == "select":
            self.anchor = self.active = step[1]
            self.chosen = [step[1]]
            self.kept = []
            return
        if kind == "join":
            # Shift+Up / Shift+Down: one note more, above or below (a
            # Shift+box), the anchor where it was.
            if self.anchor is None:
                self.anchor = self.active
            self.active = step[1]
            if step[1] not in self.chosen:
                self.chosen = self.chosen + [step[1]]
            return
        if kind == "add":
            if self.anchor is None:
                self.anchor = self.active
            self.active = step[1]
        elif kind == "remove":
            self.active = step[2]
        lo, hi = sorted((self.anchor.start, self.active.start))
        if notes is None:
            notes = sorted(set(self.chosen) | {self.anchor, self.active}, key=lambda n: (n.start, n.key))
        ranged = [n for n in notes if lo <= n.start <= hi and n.end > n.start]
        inside = set(id(n) for n in ranged)
        self.chosen = [n for n in self.kept if id(n) not in inside] + ranged

    def click_target(self, step):
        """The note to click for a step: a plain click on it (select) or a
        Shift+click on the new active end (add, remove)."""
        return step[2] if step[0] == "remove" else step[1]

    def span(self):
        """(first, last) chosen note in time, or None."""
        if not self.chosen:
            return None
        ordered = sorted(self.chosen, key=lambda n: (n.start, n.key))
        return ordered[0], ordered[-1]

    def remap(self, notes, within=120):
        """The same notes in a new export (moved `within` ticks at most). A
        note not there any more (deleted) is not taken for another of its
        pitch elsewhere (an A 3 bars before was, and Right went on from
        there, 2026-10-28): the anchor and the active end keep its place in
        time, as a note out of the list (plan() goes on from its place)."""
        def again(note, keep):
            if note is None:
                return None
            found = nearest(notes, note.start, note.key)
            if found is not None and abs(found.start - note.start) <= within:
                return found
            return copy.copy(note) if keep else None
        self.anchor = again(self.anchor, True)
        self.active = again(self.active, True)
        self.chosen = [m for m in (again(n, False) for n in self.chosen) if m is not None]
        self.kept = [m for m in (again(n, False) for n in self.kept) if m is not None]


_SHARPS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_FLATS = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")


def key_name(key, flats=False):
    """Melodyne's name of MIDI note `key`: 69 -> "A 4", 70 -> "A# 4" or "Bb 4".
    `flats` may be the number of flats of the song's key: from 6 (Eb minor)
    Melodyne writes B as "Cb", from 7 E as "Fb", the octave unchanged
    ("Cb 3" for B 3, 2026-10-28)."""
    name = (_FLATS if flats else _SHARPS)[key % 12]
    if flats is not True and flats:
        if flats >= 6 and name == "B":
            name = "Cb"
        elif flats >= 7 and name == "E":
            name = "Fb"
    return "%s %d" % (name, key // 12 - 1)


def same_note(number, cents, key):
    """Whether Melodyne's name for the chosen note (MIDI number, cents text
    "+57 ct") is the export's note `key`: the export rounds the pitch with
    its cents (Melodyne's "A 3, +57 cents" is the export's A# 3, 2026-10-28)."""
    if number is None:
        return False
    if number == key:
        return True
    try:
        offset = int((cents or "").replace("ct", "").strip())
    except ValueError:
        return False
    return int(round(number + offset / 100.0)) == key


def safe_x(x_start, x_end, share=0.5):
    """An x `share` of the way into a note, kept in its middle part (30 to
    70 %; towards its ends a click is an edit, see click_point); the middle
    of a note too short for that."""
    if x_end - x_start < 8:
        return int(round((x_start + x_end) / 2.0))
    share = min(max(share, 0.3), 0.7)
    return int(round(x_start + share * (x_end - x_start)))


def loudest_x(raw, left, top, width, height, x0, x1, y, row, margin):
    """The x where the drawn note (x0..x1 on the row centred at y) is thickest -
    its loudest part - within its middle 30 to 70 % and `margin` px from its
    ends (nearer them a click is an edit), or None. Held there, a click sounds
    "the frozen sound of the note at the point where you clicked" (Melodyne's
    manual): in a note's middle that was a breath or nothing at all, and the
    same note sounded or not by the zoom (2026-11-08)."""
    span = x1 - x0
    lo = int(round(max(x0 + 0.3 * span, x0 + margin)))
    hi = int(round(min(x1 - 0.3 * span, x1 - margin)))
    if hi < lo:
        return None
    mid = (x0 + x1) / 2.0
    best = None
    for sx in range(lo, hi + 1):
        px = sx - left
        if not 0 <= px < width:
            continue
        thick = 0
        for py in range(height):
            if abs(top + py - y) > row:
                continue
            i = (py * width + px) * 4
            if is_note_colour(raw[i + 2], raw[i + 1], raw[i]):
                thick += 1
        score = (thick, -abs(sx - mid))
        if thick and (best is None or score > best[0]):
            best = (score, sx)
    return best[1] if best else None


def is_note_colour(r, g, b):
    """A pixel of a note in the Note Editor: reds, oranges, pale yellows and
    crimson, on a grey grid (measured 2026-10-28: outline B1157F, fill
    F4E0A1, selected AD0101; grid FAFAFA / ECECEC, bar lines B7B7B7)."""
    return r >= 120 and r - min(g, b) >= 40


def is_selected_colour(r, g, b):
    """The deep crimson of a selected note's body (AD0101, B20D0B, 860B0A)."""
    return r >= 110 and g < 70 and b < 70


def click_point(raw, left, top, width, height, x_start, x_end, y, row):
    """Where to click the note that starts at screen x_start (ends x_end) on
    the row centred at y (rows `row` px apart), in a BGRA capture of
    (left, top, width, height): its drawn body some px inside it (never at
    its ends), nearest the row's centre. (x, y) or None."""
    # In its middle half: towards a note's start or end Melodyne's pointer is
    # the length tool, and a click there - even without moving - is an edit
    # (a note 2 ticks shorter; on a 50 px note 6 px in from either end made
    # an undo step, its middle never did, 2026-10-28).
    span = x_end - x_start
    aim_x = (x_start + x_end) / 2.0
    if span >= 8:
        lo, reach = x_start + 0.3 * span, x_end - 0.3 * span
    else:
        lo = reach = aim_x
    lo, reach = int(round(lo)), int(round(reach))

    def note_at(px, py):
        if not (0 <= px < width and 0 <= py < height):
            return False
        i = (py * width + px) * 4
        return is_note_colour(raw[i + 2], raw[i + 1], raw[i])

    best = None
    for py in range(height):
        sy = top + py
        dy = abs(sy - y)
        if dy > row:
            continue
        for px in range(width):
            sx = left + px
            if sx < lo or sx > reach or not note_at(px, py):
                continue
            # Inside the note's body (note all around) rather than on a thin
            # line through it: a click on a line beside a note chose nothing
            # (2026-10-28).
            inside = all(note_at(px + dx, py + dy2) for dx in (-1, 0, 1) for dy2 in (-1, 0, 1))
            score = abs(sx - aim_x) + 2 * dy + (0 if inside else 12)
            if best is None or score < best[0]:
                best = (score, sx, sy)
    return (best[1], best[2]) if best else None


def empty_spot(raw, left, top, width, height, near, size=9, away=0):
    """A point of the bare grid (no note within size/2 px) in a BGRA capture
    of (left, top, width, height), nearest to `near` but at least `away` px
    from it: a click there lets go of every chosen note and moves nothing
    else (verified 2026-10-28: the playhead stayed). None if there is none."""
    half = size // 2
    # Sums of note pixels over every rectangle from the corner: a box is
    # empty when its sum is 0.
    sums = [[0] * (width + 1) for _ in range(height + 1)]
    for py in range(height):
        base = py * width * 4
        above, here = sums[py], sums[py + 1]
        run = 0
        for px in range(width):
            i = base + px * 4
            run += is_note_colour(raw[i + 2], raw[i + 1], raw[i])
            here[px + 1] = above[px + 1] + run
    best = None
    for py in range(half, height - half, 3):
        y0, y1 = py - half, py + half + 1
        for px in range(half, width - half, 3):
            x0, x1 = px - half, px + half + 1
            if sums[y1][x1] - sums[y0][x1] - sums[y1][x0] + sums[y0][x0]:
                continue
            d = abs(left + px - near[0]) + abs(top + py - near[1])
            if d < away:
                continue
            if best is None or d < best[0]:
                best = (d, left + px, top + py)
    return (best[1], best[2]) if best else None


def is_separation(r, g, b):
    """The grey line Melodyne draws where one note of a blob ends and the
    next begins (999999; the bar lines behind the notes are B7B7B7)."""
    return abs(r - g) < 12 and abs(g - b) < 12 and 120 <= r <= 170


def drawn_note(raw, left, top, width, height, x_start, x_end, y, row):
    """The note as drawn on the screen near where the export puts it:
    (x0, x1, y) of the stretch of note pixels on one line, between
    separation lines or bare grid, that overlaps x_start..x_end the most,
    on the line near y (within half a row: its cents move it) where that
    overlap is longest. None if nothing is drawn there. The drawn ends are
    where Melodyne's length tool is - not always where the export's times
    put them (a click in the middle of the times made an edit, 2026-10-28)."""
    best = None
    for py in range(height):
        sy = top + py
        if abs(sy - y) > row / 2.0:
            continue
        base = py * width * 4
        run = None
        runs = []
        for px in range(width + 1):
            kind = 0
            if px < width:
                i = base + px * 4
                r, g, b = raw[i + 2], raw[i + 1], raw[i]
                if is_separation(r, g, b):
                    kind = 2
                elif is_note_colour(r, g, b):
                    kind = 1
            if kind == 1:
                run = [px, px] if run is None else [run[0], px]
            elif run is not None:
                runs.append(run)
                run = None
        for a, b in runs:
            x0, x1 = left + a, left + b
            overlap = min(x1, x_end) - max(x0, x_start)
            if overlap <= 0:
                continue
            score = (overlap, -abs(sy - y))
            if best is None or score > best[0]:
                best = (score, x0, x1, sy)
    return (best[1], best[2], best[3]) if best else None


def note_centre_at(raw, left, top, width, height, x, y, row, spread=2):
    """The screen line in the middle of the note as drawn at column x (a few px
    either way: a sibilant is drawn in stripes), or None. The note's shape comes
    and goes along its length: on the line where it is longest a double click at
    x may miss it - 5 px off, a cut did nothing (G flat 3, 2026-11-04). The
    thickest stretch within a row of `y`; of equals the nearest."""
    lines = []
    for py in range(height):
        sy = top + py
        hit = False
        if abs(sy - y) <= row:
            for px in range(max(0, x - left - spread), min(width, x - left + spread + 1)):
                i = (py * width + px) * 4
                if is_note_colour(raw[i + 2], raw[i + 1], raw[i]):
                    hit = True
                    break
        lines.append((sy, hit))
    best = None
    first = None
    for sy, hit in lines + [(None, False)]:
        if hit and first is None:
            first = sy
        elif not hit and first is not None:
            last = (sy if sy is not None else lines[-1][0] + 1) - 1
            centre = (first + last) // 2
            score = (last - first, -abs(centre - y))
            if best is None or score > best[0]:
                best = (score, centre)
            first = None
    return best[1] if best else None


def box_starts(note, near, x_at, x, x0, x1, y, dy, row, first, last, inside=()):
    """Where a selection box for the short `note` may begin, best first.
    Melodyne's box chooses every note whose row it crosses where that note
    sounds (a box begun on bare grid 8 px above an F 3, in the F# 3 row
    where an F# 3 sounded, chose the F# 3, 2026-10-28). So: the row above or
    below where the export has no note at x, else the note's own row just
    before (after) it where no note of that pitch is. The note is drawn
    x0..x1 at dy on the row centred at y (rows `row` px apart, those from
    first to last in view); x_at(tick) is the screen x; `near` the notes
    about it. [(x, y)] - the screen still has to be bare there. Notes in
    `inside` (ids; chosen anyway, with Shift) may be touched."""
    inside = set(inside)
    near = [n for n in near if id(n) not in inside]

    def busy(key, lo, hi):
        return any(n.key == key and n is not note and x_at(n.start) - 4 <= hi and x_at(n.end) + 4 >= lo
                   for n in near)

    def joint(c):
        # Where another note, of any pitch, begins or ends: Melodyne draws
        # its pitch line on to the next note there, and a box crossing it
        # chose that note too (a G 4 ending where the C 3 wanted began,
        # 2026-10-28).
        return any(n is not note and n.end > n.start and
                   (abs(x_at(n.end) - c) <= 6 or abs(x_at(n.start) - c) <= 6) for n in near)

    out = []
    # Down its own column too, clear of a note of the same pitch joined to
    # it (an E 3 ending where the E 3 wanted began: both were chosen,
    # 2026-10-28).
    columns = [c for c in sorted(range(int(x0) + 1, int(x1)), key=lambda c: abs(c - x))
               if not busy(note.key, c - 2, c + 2) and not joint(c)]
    # A few columns of it, 3 px apart (the screen may be bare beside one and
    # not another).
    tried = []
    for c in columns:
        if all(abs(c - t) >= 3 for t in tried):
            tried.append(c)
        if len(tried) == 3:
            break
    # Melodyne chooses a note sounding a row beyond where the box begins as
    # well (an F# 4 under the G 4 row a box began in, for a G# 4 above it:
    # nothing of the F# 4 was drawn there, 2026-10-28) - two rows each way
    # are kept clear, and the rows beside a box along the note's own row.
    for x in tried:
        for step, sy in ((1, y - row), (-1, y + row)):
            if first + 2 <= sy <= last - 2 and not busy(note.key + step, x - 2, x + 2) \
                    and not busy(note.key + 2 * step, x - 2, x + 2):
                out.append((x, sy))

    def row_free(lo, hi):
        return not any(busy(note.key + d, lo, hi) for d in (-1, 0, 1))

    if row_free(x0 - 12, x0 - 1) and not joint(x0 - 7):
        out.append((x0 - 7, dy))
    if row_free(x1 + 1, x1 + 12) and not joint(x1 + 7):
        out.append((x1 + 7, dy))
    return out


def bare_run(pixels, count):
    """True if the first `count` (r, g, b) pixels (from a box's start towards
    its note) are bare grid: no note and no note's separation line."""
    if len(pixels) < count:
        return False
    return not any(is_note_colour(r, g, b) or is_separation(r, g, b) for r, g, b in pixels[:count])


def looks_chosen(raw, width, height):
    """True if the note drawn in a BGRA capture is a chosen one. A chosen
    note is crimson all through (AD0101 in one song, a magenta crimson about
    C02050 in another); one not chosen has a yellow inside (F4E0A1, E0C070)
    with a dark red outline and pitch line - so crimson alone said nothing
    (every note had some, 2026-10-28). Much crimson, little yellow: chosen."""
    red = yellow = 0
    for i in range(0, width * height * 4, 4):
        r, g, b = raw[i + 2], raw[i + 1], raw[i]
        if r >= 200 and g >= 130 and b <= 175 and g - b >= 30:
            yellow += 1
        elif (r >= 110 and g < 40 and b < 40) or (150 <= r <= 225 and g <= 60 and 50 <= b <= 130):
            red += 1
    return red >= 6 and red >= 2.5 * yellow


def chosen_in_row(raw, width, height, y, row, note_w):
    """True if a chosen note note_w px wide shows anywhere along the row
    centred at y of a BGRA capture (`row` px high)."""
    top = y - row // 2
    if top < 0 or top + row > height:
        return False
    note_w = max(4, min(note_w, width))
    # looks_chosen() over every window along the row, by sums per column.
    reds, yellows = [0] * width, [0] * width
    for py in range(top, top + row):
        base = py * width * 4
        for px in range(width):
            i = base + px * 4
            r, g, b = raw[i + 2], raw[i + 1], raw[i]
            if r >= 200 and g >= 130 and b <= 175 and g - b >= 30:
                yellows[px] += 1
            elif (r >= 110 and g < 40 and b < 40) or (150 <= r <= 225 and g <= 60 and 50 <= b <= 130):
                reds[px] += 1
    red, yellow = sum(reds[:note_w]), sum(yellows[:note_w])
    for x in range(0, width - note_w + 1):
        if x:
            red += reds[x + note_w - 1] - reds[x - 1]
            yellow += yellows[x + note_w - 1] - yellows[x - 1]
        if red >= 6 and red >= 2.5 * yellow:
            return True
    return False


def rows_moved(raw, width, height, y, row, note_w, up, most=12):
    """How many rows a chosen note moved (Ctrl+Up / Ctrl+Down: a semitone, or
    to the next note of the scale with Melodyne's pitch snap), from a capture
    around where it was (its row centred at y): the nearest row on that side
    where it shows chosen, 1 to `most`; None if none."""
    for d in range(1, most + 1):
        if chosen_in_row(raw, width, height, y - d * row if up else y + d * row, row, note_w):
            return d
    return None


def pixels_changed(before, after, least=24):
    """True if at least `least` pixels differ between two BGRA captures of
    one place: a note moved. (Four pixels by the mouse pointer changed, and
    "moved later" was said for a Ctrl+Right that moved nothing, 2026-10-28.)"""
    if not before or not after or len(before) != len(after):
        return bool(before) != bool(after)
    count = 0
    for i in range(0, len(before), 4):
        if before[i:i + 3] != after[i:i + 3]:
            count += 1
            if count >= least:
                return True
    return False


def pitch_moves(before, notes, slack=3):
    """How far each note moved in pitch, by the export after the move:
    `before` [(start, end, key)], `notes` the new export's; a list of
    semitones (None for a note not found). A pitch move keeps the times, so
    each is found by its start and end (Melodyne moves the end a few ticks
    with the pitch: END_SLACK - 5 of 32 were not found, 2026-10-29)."""
    by_start = {}
    for n in notes:
        by_start.setdefault(n.start // 16, []).append(n)
    out = []
    for start, end, key in before:
        # (By the start alone: Melodyne also shortened a raised note's end,
        # by 213 ticks, and it was not found - "1 of 3 notes moved" when 2
        # had, 2026-10-29.)
        found = [n for b in (start // 16 - 1, start // 16, start // 16 + 1) for n in by_start.get(b, ())
                 if abs(n.start - start) <= slack and abs(n.key - key) <= 36]
        out.append(min(found, key=lambda n: abs(n.key - key)).key - key if found else None)
    return out


END_SLACK = 16      # ticks a note's end may move with its pitch


def changes(before, after, slack=3, reach=16000):
    """What changed between two states of the notes: `before` [(start, end,
    key)], `after` the export's notes. A list, the latest in time last, of
    ("pitch", note, semitones), ("time", note, ticks), ("new", note) and
    ("gone", (start, end, key)). An export rounds an end a tick either way:
    not a change."""
    left = list(before)
    rest = []
    exact = {}
    for i, b in enumerate(left):
        exact.setdefault(b, []).append(i)
    used = set()
    for n in after:
        hit = None
        for s, e in ((n.start, n.end), (n.start, n.end - 1), (n.start, n.end + 1),
                     (n.start - 1, n.end), (n.start + 1, n.end)):
            for i in exact.get((s, e, n.key), ()):
                if i not in used:
                    hit = i
                    break
            if hit is not None:
                break
        if hit is None:
            rest.append(n)
        else:
            used.add(hit)
    # Melodyne moves a note's end with a pitch move - its own or its
    # neighbour's (7 and 213 ticks, 2026-10-29): the same start and pitch is
    # the same note, its pitch unchanged.
    unmatched = []
    for n in rest:
        near = [i for i, b in enumerate(left) if i not in used and b[2] == n.key
                and abs(b[0] - n.start) <= 1]
        if near:
            used.add(near[0])
        else:
            unmatched.append(n)
    rest = unmatched
    gone = [b for i, b in enumerate(left) if i not in used]
    out = []
    for n in rest:
        # The same times, another pitch; else the same pitch and length, another time.
        pitch = [b for b in gone if abs(b[0] - n.start) <= 1]
        if pitch:
            b = min(pitch, key=lambda b: abs(b[2] - n.key))
            gone.remove(b)
            out.append(("pitch", n, n.key - b[2]))
            continue
        # (Its length may differ: Melodyne made D 4 55 ticks shorter as it
        # moved it, and its undo was said "D 4 back, and 1 more note",
        # 2026-10-29. The same length first, then the nearest.)
        moved = [b for b in gone if b[2] == n.key and abs(b[0] - n.start) <= reach]
        if moved:
            b = min(moved, key=lambda b: (abs((b[1] - b[0]) - (n.end - n.start)) > slack, abs(b[0] - n.start)))
            gone.remove(b)
            out.append(("time", n, n.start - b[0]))
            continue
        out.append(("new", n))
    out.extend(("gone", b) for b in gone)
    out.sort(key=lambda c: c[1].start if c[0] != "gone" else c[1][0])
    return out


def time_matches(before, notes, slack=3, reach=4000):
    """Each note of `before` [(start, end, key)] in the export after a move
    in time: found by its pitch and length (a move keeps both; a nudge moves
    the start 2 ticks), nearest first - the export's note, or None. None
    altogether if not even half were found."""
    by_key = {}
    for n in notes:
        by_key.setdefault(n.key, []).append(n)
    out = []
    for start, end, key in before:
        same = [n for n in by_key.get(key, ()) if abs((n.end - n.start) - (end - start)) <= slack
                and abs(n.start - start) <= reach]
        out.append(min(same, key=lambda n: abs(n.start - start)) if same else None)
    if sum(1 for m in out if m is not None) * 2 < len(before):
        return None
    return out


def time_moves(before, notes, slack=3, reach=4000):
    """How far each note moved in time (ticks), by time_matches; 0 where a
    note stands just where it was, None for a note not found; None
    altogether if not even half were found."""
    found = time_matches(before, notes, slack, reach)
    if found is None:
        return None
    # (An export rounds a tick either way; Melodyne's nudge is 2 ticks.)
    return [None if m is None else (0 if abs(m.start - b[0]) <= 1 else m.start - b[0])
            for m, b in zip(found, before)]


def notes_moved(old_notes, notes):
    """How many notes of an export are no longer at their start (a tick either
    way): what Quantize Time did."""
    now = {(n.start, n.key) for n in notes}
    return sum(1 for n in old_notes if not any((n.start + d, n.key) in now for d in (-1, 0, 1)))


def notes_levelled(old_notes, notes):
    """How many notes have another loudness (velocity) in the new export, at
    their place: what Note Leveling did."""
    now = {(n.start, n.key): n.velocity for n in notes}
    return sum(1 for n in old_notes if (n.start, n.key) in now and now[(n.start, n.key)] != n.velocity)


def cut_parts(start, end, tick, notes, reach, limit=None):
    """The two parts in an export of a note (start, end) cut near `tick`
    (within `reach` ticks), or None: the first at the note's start, the second
    beginning near `tick` and ending about where the note ended. By start, not
    pitch: each part gets its own rounded pitch (a B 2 cut became A 2 and B 2, an
    F# 3 C# 3 and F# 3); and the first may end as late as the second in the export
    (A 2 23493-23910 with B 2 23704-23910, 2026-11-04). Cut a few px from where
    two joined notes met, Melodyne gives the second its old start and pitch
    back, the first ending at the cut and a gap between them (D 4 55184-56991
    cut at 56382: D 4 55184-56382 and C 4 56564-57161, 2026-11-06): then the
    first ends near `tick`.

    `limit`: where the next note began (or None). Cut where two joined notes
    met, Melodyne may give the second part back the old note's end - after
    the joined note's, up to the next note (C 3 687824-689294 cut at 688559:
    C 3 687824-688496 and G# 3 688496-689727, the next note at 689727; it was
    taken for "changed otherwise" and undone, 2026-11-16)."""
    for second in notes:
        if second.start <= start + 1:
            continue
        near_end = abs(second.end - end) <= max(reach, 300)
        to_next = limit is not None and end < second.end <= limit + 1
        if not (near_end or to_next):
            continue
        for first in notes:
            if abs(first.start - start) > 1 or first is second or first.end <= first.start:
                continue
            if abs(second.start - tick) <= reach and first.end >= second.start - 2:
                return first, second
            if abs(first.end - tick) <= reach and first.end <= second.start:
                return first, second
    return None


def cut_outcome(note, tick, before, notes, reach):
    """What a double click of the Note Separation Tool made of `note`, near `tick`,
    by the export: (first part, second part or None, the tick of the cut), or
    None if not a cut. `before`: the export's prints (start, end, key, velocity)
    before it; no other note may have changed.

    A part that is only a sibilant (hatched in Melodyne) is no note in the
    export, though it can be chosen and deleted by itself (seen, 2026-11-04). So
    the note may also come out alone: ending at the cut (F 4 15793-16170 became
    15793-15982), or, cut at the sibilant's edge, the same but for its velocity
    (F# 3 11347-11815, 87 became 99)."""
    def print_of(n):
        return (n.start, n.end, n.key, n.velocity)

    now = set(print_of(n) for n in notes)
    if before - now != {print_of(note)}:
        return None
    fresh = [n for n in notes if print_of(n) not in before]
    if len(fresh) == 2:
        # (The next note's start: no part may reach past it.)
        later = [p[0] for p in before if p[0] >= note.end - 1 and p != print_of(note)]
        parts = cut_parts(note.start, note.end, tick, fresh, reach, min(later) if later else None)
        if not parts:
            return None
        first, second = parts
        return first, second, (second.start if abs(second.start - tick) <= reach else first.end)
    if len(fresh) != 1 or abs(fresh[0].start - note.start) > 1:
        return None
    alone = fresh[0]
    if abs(alone.end - tick) <= reach and alone.end < note.end:
        return alone, None, alone.end
    if abs(alone.end - note.end) <= 1 and alone.key == note.key:
        return alone, None, tick
    return None


def joined_note(start, old_end, notes):
    """The note in an export that a note (start, old_end) became when it was
    joined to the next one: the same start, ending later; or None."""
    longer = [n for n in notes if abs(n.start - start) <= 1 and n.end > old_end + 1]
    return max(longer, key=lambda n: n.end) if longer else None


def time_matches_by_song(before, old_notes, notes, reach=16000):
    """time_matches() by the whole song before and after: Melodyne changes a
    note's length when it moves it in time (D 4 went from 438 to 383 ticks,
    2026-10-29), so looked for by its length the note was not found - "not
    checked" said for a move made. A note of `before` still at its start (a
    tick either way) stayed; else it is the nearest note of its pitch that
    is new in the export (at no start the song had before). The export's
    note for each, or None; None altogether if not even half were found."""
    old = {(n.start, n.key) for n in old_notes}
    by_place = {(n.start, n.key): n for n in notes}

    def had(start, key, where):
        return any((start + d, key) in where for d in (-1, 0, 1))

    fresh = {}
    for n in notes:
        if not had(n.start, n.key, old):
            fresh.setdefault(n.key, []).append(n)
    out, used = [], set()
    for start, end, key in before:
        if had(start, key, by_place):
            out.append(next(by_place[(start + d, key)] for d in (0, -1, 1) if (start + d, key) in by_place))
            continue
        same = [n for n in fresh.get(key, ()) if id(n) not in used and abs(n.start - start) <= reach]
        m = min(same, key=lambda n: abs(n.start - start)) if same else None
        if m is not None:
            used.add(id(m))
        out.append(m)
    if sum(1 for m in out if m is not None) * 2 < len(before):
        return None
    return out


def moves_of(before, found):
    """Ticks each note of `before` moved by what time_matches*() found (0
    within a tick, as time_moves), or None."""
    if found is None:
        return None
    return [None if m is None else (0 if abs(m.start - b[0]) <= 1 else m.start - b[0])
            for m, b in zip(found, before)]


def song_time_changes(old_notes, notes, reach=16000):
    """Notes that moved in time between two exports of the song, for a move
    the list did not follow: [(the export's note, ticks)], paired as
    time_matches_by_song() pairs them. None if the songs differ by more than
    a move would make them (another edit, or another song)."""
    now = {(n.start, n.key) for n in notes}
    gone = [(n.start, n.end, n.key) for n in old_notes
            if not any((n.start + d, n.key) in now for d in (-1, 0, 1))]
    if len(gone) > 64 or abs(len(old_notes) - len(notes)) > 8:
        return None
    if not gone:
        return []
    found = time_matches_by_song(gone, old_notes, notes, reach)
    if found is None:
        return None
    return [(m, m.start - b[0]) for m, b in zip(found, gone) if m is not None]


def pitch_delta(before, notes, slack=3):
    """The semitones most of the notes moved (pitch_moves), or None if not
    even half were found."""
    from collections import Counter
    moves = Counter(d for d in pitch_moves(before, notes, slack) if d is not None)
    if not moves or sum(moves.values()) * 2 < len(before):
        return None
    return moves.most_common(1)[0][0]


def _cents_value(text):
    try:
        return int((text or "").replace("ct", "").strip())
    except ValueError:
        return 0


def semitones_between(number, cents, new_number, new_cents):
    """Semitones from one tool bar reading (MIDI number, "-78 ct") to
    another, by the pitch they name: G 3 -78 ct to G 3 +22 ct is one up."""
    before = number * 100 + _cents_value(cents)
    after = new_number * 100 + _cents_value(new_cents)
    return int(round((after - before) / 100.0))


def semitones_words(count):
    return "a semitone" if count == 1 else ("an octave" if count == 12 else "%d semitones" % count)


def selected_count(raw, width, height):
    """Pixels of a selected note's deep crimson in a BGRA capture."""
    count = 0
    for i in range(0, width * height * 4, 4):
        if is_selected_colour(raw[i + 2], raw[i + 1], raw[i]):
            count += 1
    return count
