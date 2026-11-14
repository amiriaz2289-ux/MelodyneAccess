"""
Reading OCR output and pixels of Melodyne's dialogs (pure Python, no NVDA imports).

`lines` everywhere is a list of OCR lines, each a list of objects with
.text, .cx, .cy and .left (screen pixels), see ocr.Word.
`lum` is a list of rows of brightness values 0-255.
"""

import re

from . import catalog

_PUNCT = re.compile(r"[\"'“”‘’.,!:;?()]")


def norm(text):
    """Lower case without punctuation, single spaces ("Don’t  Save" -> "dont save")."""
    return " ".join(_PUNCT.sub("", text.lower()).split())


APP = "Melodyne"
APP_PREFIX = "Melodyne - "
_OLD_SUFFIX = " - Melodyne"     # the form used by add-on 2.0 before 2026-10-21


def bare_title(title):
    """A window title without the program name the add-on adds."""
    title = title.strip()
    if title.startswith(APP_PREFIX):
        title = title[len(APP_PREFIX):]
    elif title == APP or title == APP + " *":
        title = title[len(APP):]          # "" or " *" (a new project with changes)
    if title.endswith(_OLD_SUFFIX):
        title = title[:-len(_OLD_SUFFIX)]
    return title.strip()


def window_title(title):
    """The title a Melodyne window should carry, or None if it already does.

    Melodyne titles its windows with the project name only ("Untitled"), so
    Alt+Tab, the taskbar and NVDA said "Untitled". The program comes first,
    as the user asked: "Melodyne" for a new project, "Melodyne - Song" for a
    named one, "Melodyne - Preferences" for that window; a "*" (unsaved
    changes) is kept."""
    title = title.strip()
    if title == APP or title == APP + " *" or title.startswith(APP_PREFIX):
        return None
    name = bare_title(title)
    modified = name.endswith("*")
    core = name.rstrip("*").strip()
    if not core or core.lower() == "untitled":
        wanted = APP + (" *" if modified else "")
    else:
        wanted = APP_PREFIX + name
    return None if wanted == title else wanted


def title_speech(title):
    """Name for Melodyne's main window: "Melodyne", "Melodyne, Song" or "Melodyne, Song, modified"."""
    title = bare_title(title)
    modified = title.endswith("*")
    name = title.rstrip("*").strip()
    text = "Melodyne" if not name or name.lower() == "untitled" else "Melodyne, " + name
    return text + ", modified" if modified else text

def line_text(line):
    return " ".join(w.text for w in line)


def all_text(lines):
    return " ".join(norm(line_text(l)) for l in lines)


def locate(lines, caption, lowest=True):
    """Where a caption is on screen: (cx, cy, left) of its words, or None.

    The same words can also occur in a dialog's explanation ('click on
    "Activate"'), so by default the lowest occurrence wins: Melodyne puts the
    controls below the text.
    """
    parts = norm(caption).split()
    n = len(parts)
    found = None
    for line in lines:
        words = [norm(w.text) for w in line]
        for i in range(len(line) - n + 1):
            if words[i:i + n] == parts:
                span = line[i:i + n]
                hit = (
                    sum(w.cx for w in span) // n,
                    sum(w.cy for w in span) // n,
                    span[0].left if span[0].left is not None else span[0].cx,
                )
                if found is None or (lowest and hit[1] >= found[1]):
                    found = hit
    return found


def generic_buttons(lines):
    """Button captions of an unknown dialog: lines that hold (almost) only captions.

    Returns [(caption, cx, cy)], left to right.
    """
    labels = sorted(catalog.GENERIC_BUTTONS, key=lambda k: -len(k.split()))
    found = {}
    for line in lines:
        words = [norm(w.text) for w in line]
        hits = []
        i = 0
        while i < len(line):
            for label in labels:
                parts = norm(label).split()
                if words[i:i + len(parts)] == parts:
                    span = line[i:i + len(parts)]
                    hits.append((label, sum(w.cx for w in span) // len(span),
                                 sum(w.cy for w in span) // len(span), len(parts)))
                    i += len(parts)
                    break
            else:
                i += 1
        if hits and len(line) - sum(h[3] for h in hits) <= 1:
            for label, cx, cy, _n in hits:
                if label not in found or cy >= found[label][2]:
                    found[label] = (label, cx, cy)
    return sorted(found.values(), key=lambda b: (b[2] // 20, b[1]))


# A check box's label starts this far (96 DPI) right of the box's centre
# (measured on "Show this window when Melodyne opens": box 633-644, text at 648).
CHECKBOX_LABEL_DX = 9


def _control_lines(spec, lines):
    """Lines made (almost) only of the dialog's control captions.

    Explanations mention captions too ('click on "Activate"'), but a line of
    controls holds nothing else, apart from at most one stray OCR word.
    """
    captions = sorted((norm(c.caption).split() for c in spec.controls), key=len, reverse=True)
    keep = []
    for line in lines:
        words = [norm(w.text) for w in line]
        matched = i = 0
        while i < len(words):
            for parts in captions:
                if words[i:i + len(parts)] == parts:
                    matched += len(parts)
                    i += len(parts)
                    break
            else:
                i += 1
        if matched and len(words) - matched <= 1:
            keep.append(line)
    return keep


def place_controls(spec, lines, scale=1.0):
    """Screen positions of a catalogue dialog's controls.

    Returns {caption: (x, y, left)}: (x, y) is where to click (a check box's
    box, a button's centre), `left` the left edge of the caption text.
    A caption OCR reads on a line of controls gives the position directly;
    otherwise the catalogue offset from the dialog's heading is used.
    """
    places = {}
    rows = _control_lines(spec, lines)
    anchor = locate(lines, spec.marker, lowest=False)
    box_dx = int(round(CHECKBOX_LABEL_DX * scale))
    tolerance = 25 * scale
    for control in spec.controls:
        checkbox = control.kind == catalog.CHECKBOX
        expected = None
        if anchor and control.offset:
            x = anchor[2] + int(round(control.offset[0] * scale))
            y = anchor[1] + int(round(control.offset[1] * scale))
            expected = (x, y, x + box_dx) if checkbox else (x, y, x)
        hit = locate(rows, control.caption)
        if hit:
            hit = (hit[2] - box_dx, hit[1], hit[2]) if checkbox else hit
            # A caption far from where the dialog's layout puts the control is
            # a mention in the text, not the control.
            if expected and (abs(hit[0] - expected[0]) > 4 * tolerance or abs(hit[1] - expected[1]) > tolerance):
                hit = None
        if hit or expected:
            places[control.caption] = hit or expected
    return places


_JUNK = re.compile(r"[@{}\[\]<>|^~`$§¤\x00-\x1f]")


def sane(text):
    """False for OCR garbage ("lÜ@ja" read for the letter m): better unsaid than wrong.

    Letters of any script are fine (the Language list holds "Français",
    "日本語" ...); symbols OCR invents from noise are not."""
    text = text.strip()
    if not text or _JUNK.search(text):
        return False
    letters = sum(1 for ch in text if ch.isalnum())
    return letters >= max(1, len(text) // 3)


# Symbols Windows OCR reads as look-alike letters.
_FOLD = str.maketrans({"Δ": "A", "∆": "A", "−": "-", "–": "-", "ø": "o", "Ø": "O", "ñ": "n", "ç": "c"})


def closest(text, items):
    """The list item OCR text most likely means ("A7" -> "Δ7"), or None.

    Compared without case and with look-alike symbols folded; short lists
    allow a looser match, as there is little to confuse."""
    import difflib

    def key(s):
        return s.translate(_FOLD).lower().replace(" ", "")

    keys = {key(i): i for i in items}
    k = key(text)
    if k in keys:
        return keys[k]
    cutoff = 0.6 if len(items) > 4 else 0.45
    near = difflib.get_close_matches(k, list(keys), n=1, cutoff=cutoff)
    return keys[near[0]] if near else None


def words_in(lines, rect, pad=2):
    """Text of the OCR words whose centre lies in rect (left, top, width, height)."""
    left, top, width, height = rect
    found = [
        w for line in lines for w in line
        if left - pad <= w.cx <= left + width + pad and top - pad <= w.cy <= top + height + pad
    ]
    found.sort(key=lambda w: (w.cy // 8, w.cx))
    return " ".join(w.text for w in found)


class PopupLayout:
    """Rows of one of Melodyne's pop-up lists, worked out from geometry.

    Melodyne opens a list so that the current value sits over the drop-down;
    near the top of the screen the first rows are then above the screen edge
    and OCR cannot see them (seen 2026-10-20). So rows are numbered by their
    position (row height `h`, top padding `pad`), not by OCR order, and rows
    OCR did not read keep an empty name (or one from `known`).
    """

    def __init__(self, texts, height, row_height, known=(), pad=None):
        # texts: [(text, cy)] with cy relative to the pop-up window's top.
        texts = sorted(texts, key=lambda t: t[1])
        cys = [cy for _t, cy in texts]
        if pad is not None:
            h = row_height
        else:
            diffs = sorted(b - a for a, b in zip(cys, cys[1:]) if b - a > 4)
            h = diffs[len(diffs) // 2] if diffs else row_height
            if not 0.6 * row_height <= h <= 1.6 * row_height:
                h = row_height
        self.h = h
        if pad is not None:
            self.pad = float(pad)
        elif cys:
            k = int(round((cys[0] - h / 2.0) / h))
            self.pad = cys[0] - h / 2.0 - k * h
        else:
            self.pad = 0.0
        self.count = max(1, int(round((height - self.pad) / h)))
        self.names = [""] * self.count
        for text, cy in texts:
            i = self.index_at(cy)
            # A line between two rows is two rows OCR ran together ("Enet" for
            # "English" over "German", seen 2026-10-20): not trusted.
            if 0 <= i < self.count and not self.names[i] and abs(cy - self.center(i)) <= h * 0.3:
                self.names[i] = text
        if known and len(known) == self.count:
            self.names = [n or k for n, k in zip(self.names, known)]

    def index_at(self, y):
        return int((y - self.pad) // self.h)

    def band(self, i):
        top = self.pad + i * self.h
        return int(round(top)), int(round(top + self.h))

    def center(self, i):
        y0, y1 = self.band(i)
        return (y0 + y1) // 2


def uniform_height(height, row_height, tolerance=3):
    """True when a pop-up's height is a whole number of rows (a plain list)."""
    n = max(1, int(round(height / float(row_height))))
    return abs(height - n * row_height) <= tolerance


def regular_rows(cys, row_height, tolerance=3):
    """True when the gaps between read rows are whole multiples of one row
    height: a plain list (some rows unread), not a menu with separators."""
    for a, b in zip(cys, cys[1:]):
        gap = b - a
        n = max(1, int(round(gap / float(row_height))))
        if abs(gap - n * row_height) > tolerance:
            return False
    return True


class RowsLayout:
    """Rows of a pop-up menu taken from OCR (same interface as PopupLayout).

    Used when the whole menu is on screen. Menus with separators (the
    Shortcuts page's set menu) have uneven gaps, so geometry would misnumber
    them; here each read row is one item and its band reaches halfway to the
    neighbouring rows.
    """

    def __init__(self, texts, height):
        texts = sorted(texts, key=lambda t: t[1])
        self.names = [t for t, _cy in texts]
        self._cys = [cy for _t, cy in texts]
        self.count = len(texts)
        self._bands = _bands(self._cys, height)
        self.h = (self._bands[0][1] - self._bands[0][0]) if self._bands else 15

    def index_at(self, y):
        for i, (y0, y1) in enumerate(self._bands):
            if y0 <= y < y1:
                return i
        return -1

    def band(self, i):
        cy = self._cys[i]
        y0, y1 = self._bands[i]
        # Only the row itself (about 15 px), not the gap of a separator.
        return max(y0, cy - 7), min(y1, cy + 8)

    def center(self, i):
        return self._cys[i]


def _band_cells(lum, offset, y0, y1, xs):
    """Pixels of rows y0..y1 (pop-up coordinates) that are on screen."""
    cells = []
    for y in range(y0 + 2, y1 - 2):
        ly = y - offset
        if 0 <= ly < len(lum):
            row = lum[ly]
            cells.extend(row[x] for x in xs if x < len(row))
    return cells


def layout_highlight(lum, offset, layout):
    """Index of the highlighted row, or -1.
    `lum` starts `offset` pixels below the pop-up's top (the part on screen).

    In every Look the highlighted row is much darker than the others (Default:
    160 against 245; High Contrast 2: 84 against about 210, measured
    2026-10-21), so the row whose middle brightness stands out below the
    rest is the one."""
    if not lum:
        return -1
    width = len(lum[0])
    xs = range(min(20, width - 1), max(21, width - 10), 2)
    meds = []
    for i in range(layout.count):
        cells = _band_cells(lum, offset, *layout.band(i), xs)
        meds.append(sorted(cells)[len(cells) // 2] if len(cells) >= 10 else None)
    known = [(m, i) for i, m in enumerate(meds) if m is not None]
    if not known:
        return -1
    darkest, index = min(known)
    others = sorted(m for m, i in known if i != index)
    if not others:
        return index if darkest < 190 else -1
    typical = others[len(others) // 2]
    return index if typical - darkest >= 35 else -1


def layout_checked(lum, offset, layout, strip=16):
    """Index of the row with a check mark at its left edge (black, or white
    on the grey highlighted row), or -1."""
    rows = layout_checked_all(lum, offset, layout, strip)
    return rows[0] if rows else -1


def layout_checked_all(lum, offset, layout, strip=16):
    """Indexes of all rows with a check mark: a menu of options may have
    several (the Note Editor's Options menu, seen 2026-10-21)."""
    found = []
    if not lum:
        return found
    xs = range(1, min(strip, len(lum[0])))
    for i in range(layout.count):
        y0, y1 = layout.band(i)
        cells = []
        for y in range(y0 + 2, y1 - 2):
            ly = y - offset
            if 0 <= ly < len(lum):
                cells.extend(lum[ly][x] for x in xs)
        if not cells:
            continue
        grey_row = sorted(cells)[len(cells) // 2] < 200
        if sum(1 for v in cells if (v > 235 if grey_row else v < 110)) >= 4:
            found.append(i)
    return found


def popup_rows(lines):
    """Items of one of Melodyne's pop-up menus: [(text, cy)] top to bottom."""
    rows = [(line_text(line).strip(), sum(w.cy for w in line) // len(line)) for line in lines]
    rows = [r for r in rows if r[0]]
    rows.sort(key=lambda r: r[1])
    return rows


def _bands(row_cys, height):
    """(y0, y1) of each row, splitting halfway between neighbouring rows."""
    bands = []
    for i, cy in enumerate(row_cys):
        y0 = 0 if i == 0 else (row_cys[i - 1] + cy) // 2
        y1 = height if i == len(row_cys) - 1 else (cy + row_cys[i + 1]) // 2
        bands.append((max(0, y0), min(height, y1)))
    return bands


def popup_highlight(lum, row_cys):
    """Index of the highlighted row of a pop-up menu, or -1.

    `lum` covers the pop-up window, `row_cys` are the rows' centres relative to
    its top. Measured: a normal row is white (about 245) with dark text; the
    highlighted row is grey (about 160) all across.
    """
    if not lum or not row_cys:
        return -1
    width = len(lum[0])
    xs = range(min(20, width - 1), max(21, width - 10), 2)
    best, best_score = -1, 0.0
    for i, (y0, y1) in enumerate(_bands(row_cys, len(lum))):
        cells = [lum[y][x] for y in range(y0 + 1, max(y0 + 2, y1 - 1)) for x in xs if x < width]
        if not cells:
            continue
        score = sum(1 for v in cells if v < 215) / len(cells)
        if score > best_score:
            best, best_score = i, score
    return best if best_score >= 0.45 else -1


def popup_checked(lum, row_cys, strip=16):
    """Index of the row carrying a check mark at its left edge, or -1.

    The mark is black on a normal row and white on the highlighted (grey) row
    (seen 2026-10-20 on the Preferences page list).
    """
    if not lum or not row_cys:
        return -1
    width = len(lum[0])
    for i, (y0, y1) in enumerate(_bands(row_cys, len(lum))):
        cells = [lum[y][x] for y in range(y0, y1) for x in range(1, min(strip, width))]
        if not cells:
            continue
        grey_row = sorted(cells)[len(cells) // 2] < 200
        marks = sum(1 for v in cells if (v > 235 if grey_row else v < 110))
        if marks >= 4:
            return i
    return -1


def triangle_state(lum):
    """"collapsed" (pointing right), "expanded" (pointing down) or None.

    `lum` is a small grid left of a tree row's text. Measured in 1.6 on the
    Shortcuts page: collapsed is taller than wide (6 x 9 px), expanded wider
    than tall (9 x 5 px).
    """
    xs, ys = [], []
    for y, row in enumerate(lum):
        for x, value in enumerate(row):
            if value < 110:
                xs.append(x)
                ys.append(y)
    if len(xs) < 8:
        return None
    width = max(xs) - min(xs) + 1
    height = max(ys) - min(ys) + 1
    # On the selected (white) row the anti-aliased edges are lighter, so the
    # dark part is smaller: expanded 7 x 4 px (seen 2026-10-21).
    if height > width and height >= 5 and width >= 3:
        return "collapsed"
    if width > height and width >= 5 and height >= 3:
        return "expanded"
    return None


def scroll_shift(before, after, limit=200, dark=128):
    """How many pixels the content of a list moved up between two pictures
    of it (rows of brightness), negative when it moved down; None if the two
    cannot be matched.

    Melodyne scrolls the Shortcuts list by 25 px a wheel notch, not by rows
    of 19 px, and sometimes late or by several notches at once (measured
    2026-10-22): which row is where after a scroll is told by the picture,
    not by the text OCR reads. Every row of ink is reduced to its pattern;
    the shift is the one under which most of them match."""
    def patterns(lum):
        out = []
        for row in lum:
            ink = bytes(1 if v < dark else 0 for v in row)
            out.append(ink if any(ink) else None)
        return out

    b, a = patterns(before), patterns(after)
    n = min(len(b), len(a))
    best, best_score = None, 0
    for s in range(-min(limit, n - 1), min(limit, n - 1) + 1):
        match = miss = 0
        for y in range(max(0, -s), min(n, n - s)):
            p, q = a[y], b[y + s]
            if p is None and q is None:
                continue
            if p == q:
                match += 1
            else:
                miss += 1
        score = match - 2 * miss
        if match >= 8 and score > best_score:
            best, best_score = s, score
    return best


def _print(lum, first, last, x0, x1, dark):
    """Fingerprint of the ink of rows first..last, columns x0..x1-1: its size
    and a checksum of its pattern, cut to the ink; "" if there is none."""
    import zlib
    rows = [row[x0:x1] for row in lum[first:last + 1]]
    values = sorted(v for row in rows for v in row)
    if not values:
        return ""
    ground = values[len(values) // 2]
    ink = [[v < ground - dark for v in row] for row in rows]
    ys = [y for y, row in enumerate(ink) if any(row)]
    xs = [x for x in range(len(ink[0])) if any(row[x] for row in ink)]
    if not ys:
        return ""
    bits = "".join("".join("#" if ink[y][x] else "." for x in range(xs[0], xs[-1] + 1)) for y in range(ys[0], ys[-1] + 1))
    return "%dx%d:%08x" % (xs[-1] - xs[0] + 1, ys[-1] - ys[0] + 1, zlib.crc32(bits.encode()))


def list_rows(lum, name_x, key_x, dark=70, min_height=7):
    """The text rows of a picture of the Shortcuts list (rows of brightness,
    column 0 = the list's left edge): [(top, left, name_print, key_print)]
    top to bottom, top = the row's first inked line, left = its first inked
    column right of name_x. Rows cut by the picture's edges are left out.

    Melodyne draws a name always with the same pixels (the list scrolls by
    whole pixels), so its fingerprint names it exactly, where OCR misread
    "Show Info Pane Top Right" as "Rhnw Tnfn Ton Pinhy" (2026-10-22)."""
    if not lum:
        return []
    height = len(lum)
    inked = []
    for row in lum:
        part = row[name_x:]
        ground = sorted(part)[len(part) // 2] if part else 0
        inked.append(any(v < ground - dark for v in part))
    out, y = [], 0
    while y < height:
        if not inked[y]:
            y += 1
            continue
        first = y
        while y < height and inked[y]:
            y += 1
        last = y - 1
        # Cut by the picture's edges, or a sliver of a row cut by the list's
        # own edge (every name has capitals: 8 px at 96 DPI).
        if first == 0 or last == height - 1 or last - first + 1 < min_height:
            continue
        cols = [x for x in range(name_x, key_x) if any(lum[r][x] < 120 for r in range(first, last + 1))]
        left = cols[0] if cols else key_x
        out.append((first, left, _print(lum, first, last, name_x, key_x, dark),
                    _print(lum, first, last, key_x, len(lum[0]), dark)))
    return out


def overview(row, left=0):
    """The Note Editor's horizontal scroll bar, which shows the whole file's
    waveform, read from one row of brightness through its middle:
    {"track": (l, r), "thumb": (l, r), "audio": (l, r)} in the row's x (plus
    `left`), or None.

    Measured 2026-10-22 (Default look): outside the bar 191; the bar's empty
    part 180; the waveform 149, its quiet tail 167; the thumb (the part in
    view) 108, 94 where it covers the waveform. Thumb and bar are drawn 4 px
    inside their logical edges: with that, 20 s of playback moved the
    playhead 38.13 px and the bar predicted 38.20 px/s."""
    if not row:
        return None
    runs, start = [], None
    for x, v in enumerate(list(row) + [255]):
        if v < 185 and start is None:
            start = x
        elif v >= 185 and start is not None:
            runs.append((start, x - 1))
            start = None
    if not runs:
        return None
    tl, tr = max(runs, key=lambda r: r[1] - r[0])
    # Most of the row; a long note in the editor is neither this long nor
    # dark all along.
    if tr - tl < 0.6 * len(row):
        return None
    thumb = [x for x in range(tl, tr + 1) if row[x] < 120]
    if not thumb or thumb[-1] - thumb[0] < 3:
        return None
    hl, hr = thumb[0], thumb[-1]
    if len(thumb) < 0.9 * (hr - hl + 1):
        return None
    # The waveform under the thumb is darker than the thumb alone, its quiet
    # tail too (104 against 108; with 101 a thumb at the file's end put the
    # end 4.6 s early, 2026-10-22).
    # (The bar's own end pixels are blended with the ground: left out.)
    audio = [x for x in range(tl + 2, tr - 1) if (row[x] < 106 if hl <= x <= hr else row[x] < 174)]
    if not audio:
        return None
    return {"track": (left + tl - 4, left + tr + 4), "bar": (left + tl, left + tr),
            "thumb": (left + hl - 4, left + hr + 4),
            "audio": (left + audio[0], left + audio[-1] + 1)}


def overview_thumb(row, left, span):
    """The scroll bar read by its thumb alone, for paging only: on a friend's
    PC the bar's empty part was drawn like the ground around it (191 both),
    only the thumb (108) and the waveform stood out - so overview() saw no bar
    and the editor's paging found none ("the note could not be brought into
    view" for every note, zoomed in, 2026-10-29). `span` is (left, right) on
    screen of the editor's time area, the thumb the longest dark run in it;
    the track what is drawn there (waveform and thumb), or the whole span.
    Same keys as overview(), or None."""
    if not row:
        return None
    lo, hi = max(0, span[0] - left), min(len(row), span[1] - left)
    if hi - lo < 50:
        return None
    best, start = None, None
    for x in range(lo, hi + 1):
        dark = x < hi and row[x] < 120
        if dark and start is None:
            start = x
        elif not dark and start is not None:
            if best is None or x - start > best[1] - best[0] + 1:
                best = (start, x - 1)
            start = None
    if best is None or best[1] - best[0] < 3:
        return None
    hl, hr = best
    if hr - hl + 1 >= 0.9 * (hi - lo):
        return None                       # a line across, not a thumb
    drawn = [x for x in range(lo + 2, hi - 2) if row[x] < 174 and not hl <= x <= hr]
    al, ar = (min(drawn[0], hl), max(drawn[-1], hr)) if drawn else (hl, hr)
    if ar - al < 1.2 * (hr - hl):
        # Nothing drawn beside the thumb (its edge rows): the span is the bar.
        al, ar = lo + 2, hi - 3
    return {"track": (left + al - 4, left + ar + 4), "bar": (left + al, left + ar),
            "thumb": (left + hl - 4, left + hr + 4),
            "audio": (left + al, left + ar + 1)}


def slider_knob_percent(row, left, x0, x100):
    """The percent of a slider from one row of brightness through its line
    (`row`, starting at screen x `left`): the line is one flat value, the knob
    a stretch 8 to 24 px wide that differs from it, at x0 for 0 %, x100 for 100
    % (x100 may lie left of x0). None if no knob is seen."""
    if not row:
        return None
    line = sorted(row)[len(row) // 2]
    best, start = None, None
    for i, v in enumerate(list(row) + [line]):
        if v != line and start is None:
            start = i
        elif v == line and start is not None:
            if 8 <= i - start <= 24 and (best is None or i - start > best[1] - best[0]):
                best = (start, i)
            start = None
    if best is None or x100 == x0:
        return None
    middle = left + (best[0] + best[1] - 1) / 2.0
    return max(0, min(100, int(round((middle - x0) * 100.0 / (x100 - x0)))))


def time_at(x, view, bar, duration):
    """Seconds from the file's start at screen x of the Note Editor, where
    `view` is (left, right) of the editor's time area on screen, `bar` what
    overview() found and `duration` the file's length in seconds."""
    al, ar = bar["audio"]
    hl, hr = bar["thumb"]
    vl, vr = view
    if ar <= al or vr <= vl:
        return None
    per_px = duration / float(ar - al)           # seconds per pixel of the bar
    return (hl - al) * per_px + (x - vl) * (hr - hl) * per_px / float(vr - vl)


def parse_position(text):
    """(bar, beat, sixteenth) of the Position display ("21.3.1", "-1.1.1"), or None."""
    import re
    m = re.fullmatch(r"(-?\d+)\.(\d+)\.(\d+)", (text or "").replace(" ", ""))
    return tuple(int(g) for g in m.groups()) if m else None


def step_position(bar, beat, beats_per_bar, bars, beats, direction):
    """(bar, beat) `bars` bars and `beats` beats on (direction 1) or back (-1).
    Melodyne counts bars ... -1, 0, 1 ... (bar 0 exists, seen 2026-10-22)."""
    total = bar * beats_per_bar + (beat - 1) + direction * (bars * beats_per_bar + beats)
    return total // beats_per_bar, total % beats_per_bar + 1


def clock(seconds):
    """1:05 for 65 seconds; 1:02:03 past an hour."""
    seconds = int(round(max(0.0, seconds)))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def tick_in_box(lum):
    """True if the check box whose pixels are `lum` (the box itself) is ticked.

    The tick is far darker than the inside of the box in every Look
    (Default: inside 235, tick below 80; High Contrast 2: inside 150, tick
    below 50 - measured 2026-10-21); an empty box is even inside."""
    if not lum or len(lum) < 6 or len(lum[0]) < 6:
        return False
    inner = [v for row in lum[2:-2] for v in row[2:-2]]
    if not inner:
        return False
    middle = sorted(inner)[len(inner) // 2]
    return sum(1 for v in inner if v < middle - 70) >= 5


def selected_span(pixels, width, step=2, min_count=3):
    """(left, right) x of the selected notes in a picture of the Note Editor
    (rows of (r, g, b), `width` wide, sampled every `step` pixels), or None.

    Melodyne draws a selected note crimson (about 205, 50, 75) and the others
    orange (about 200, 130, 110) with a thin crimson outline (measured
    2026-10-21). Only crimson inside a shape counts - crimson with crimson
    on all four sides - which an outline never is."""
    height = len(pixels) // width if width else 0
    crimson = [r > 150 and g < 70 and 30 < b < 130 for r, g, b in pixels]
    xs = []
    for y in range(1, height - 1):
        row = y * width
        for x in range(1, width - 1):
            i = row + x
            if crimson[i] and crimson[i - 1] and crimson[i + 1] and crimson[i - width] and crimson[i + width]:
                xs.append(x)
    if len(xs) < min_count:
        return None
    return min(xs) * step, max(xs) * step


def crimson_left(raw, width, height):
    """Leftmost x of crimson body pixels (crimson left, right and above or
    below) in a full-size BGRA strip - the strip being the selected note's
    own pitch row, where no other note's edge can be mistaken for it."""
    def crimson(i):
        b, g, r = raw[i], raw[i + 1], raw[i + 2]
        return r > 150 and g < 70 and 30 < b < 130

    stride = width * 4
    counts = [0] * width
    solid = [0] * width
    for y in range(1, height - 1):
        row = y * stride
        for x in range(1, width - 1):
            i = row + x * 4
            if raw[i + 1] < 70 and crimson(i) and crimson(i - 4) and crimson(i + 4) \
                    and (crimson(i - stride) or crimson(i + stride)):
                counts[x] += 1
                # Solid fill: crimson all round (3 x 3). The other notes'
                # edges are 1-2 px thick and never are, however long the
                # note; a short selected note was outweighed by them
                # (2026-10-21).
                if crimson(i - stride) and crimson(i + stride) and crimson(i - stride - 4) \
                        and crimson(i - stride + 4) and crimson(i + stride - 4) and crimson(i + stride + 4):
                    solid[x] += 1
    cells = [sum(solid[c:c + CELL_W]) for c in range(0, width, CELL_W)]
    # In the melodic "blob" display other notes have a few crimson pixels
    # too (2-5 solid ones; a selected blob had 28 + 12, 2026-10-22).
    if not cells or max(cells) < 8:
        return None
    peak = cells.index(max(cells)) * CELL_W
    x = peak
    while x > 0 and (counts[x - 1] > 0 or (x > 1 and counts[x - 2] > 0)):
        x -= 1
    while x < width and counts[x] == 0:
        x += 1
    return x


def coreless_left(raw, width, height, min_width=15):
    """Left x of the selected note in the melodic ("blob") look, in a
    full-size BGRA strip of its pitch row: Melodyne draws every note with a
    pale yellow core (about 240, 200, 160) between red edges, and the
    selected one all crimson without it - quiet thin notes too, which have
    no 3 x 3 crimson inside for crimson_left (2026-10-22). A column counts
    when it has 3 or more red pixels and no pale one; the widest run of such
    columns (8 px at least: a note's red end cap is 2) is the note."""
    stride = width * 4
    good, thin = [], []
    # Only the middle of the strip: its top and bottom reach into the rows
    # above and below, whose notes' pale cores are not this note's.
    rows = range(height // 5, height - height // 5)
    for x in range(width):
        reds, pales = [], []
        for y in rows:
            i = y * stride + x * 4
            b, g, r = raw[i], raw[i + 1], raw[i + 2]
            if r > 130 and g < 110:
                reds.append(y)
            elif r > 215 and g > 150 and 90 < b < 215:
                pales.append(y)
        # Pale inside the red (a core), not the light halo just outside it.
        core = bool(reds) and any(reds[0] < p < reds[-1] for p in pales)
        good.append(len(reds) >= 3 and not core)
        thin.append(len(reds) >= 1 and not core)
    runs, start, misses = [], None, 0
    for x in range(width + 2):
        if x < width and good[x]:
            if start is None:
                start = x
            misses = 0
            end = x
        elif start is not None:
            misses += 1
            if misses > 1 or x >= width:
                if end - start + 1 >= min_width:
                    runs.append((start, end))
                start, misses = None, 0
    # Small notes have no pale core either (one was taken for the selection
    # two bars away, 2026-10-22): only one long coreless note is an answer.
    if len(runs) != 1:
        return None
    best = runs[0]
    # A note may start thin (2 px) before it swells: its start is where
    # the coreless red ends to the left.
    x = best[0]
    while x > 0 and (thin[x - 1] or (x > 1 and thin[x - 2])):
        x -= 1
    while not thin[x]:
        x += 1
    return x


def changed_left(before, after, width, height, avoid=None, threshold=60):
    """Left x of the note that changed between two full-size BGRA pictures
    of one pitch row: Melodyne redraws a note when it is selected, in every
    look - also a thin quiet note, which has no crimson inside (2026-10-22).
    `avoid`: x of the note selected before, if it is in the same row (it
    changes too). None if nothing changed or the view itself moved (most of
    the picture differs)."""
    if not before or not after or len(before) != len(after):
        return None
    stride = width * 4
    counts = [0] * width
    total = moved = 0

    def red(buf, i):
        return buf[i + 2] > 130 and buf[i + 1] < 110

    for y in range(height):
        row = y * stride
        for x in range(width):
            i = row + x * 4
            if abs(before[i] - after[i]) + abs(before[i + 1] - after[i + 1]) + abs(before[i + 2] - after[i + 2]) > threshold:
                total += 1
                # Only what turned red: the note just selected, not the one
                # left (they touch when they follow each other in a row,
                # and then were taken for one, 2026-10-22).
                if red(after, i) and not red(before, i):
                    counts[x] += 1
                    moved += 1
    if not moved or total > 0.4 * width * height:
        return None
    clusters, start, gap = [], None, 0
    for x in range(width + 7):
        on = x < width and counts[x] > 0
        if on:
            if start is None:
                start = x
            gap = 0
            last = x
        elif start is not None:
            gap += 1
            if gap > 6:
                clusters.append((start, last, sum(counts[start:last + 1])))
                start = None
    clusters = [c for c in clusters if c[2] >= 8]
    if avoid is not None:
        clusters = [c for c in clusters if not c[0] - 4 <= avoid <= c[1] + 4]
    if not clusters:
        return None
    return max(clusters, key=lambda c: c[2])[0]


CELL_W, CELL_H = 20, 10


def selected_span_raw(raw, width, height, seed=12, grow=6):
    """selected_span() for a full-size BGRA capture (a picture shrunk by
    Windows mixes the colours of small notes).

    A pixel is "inside crimson" with crimson left and right and above or
    below. Counted in cells of 20 x 10 px, measured 2026-10-21: a selected
    note gives 16-57 per cell (a thin G 6 too), the crimson edges of the
    other notes at most 5. Cells with `seed` or more are the selection;
    next to them, cells with `grow` or more belong to it as well."""
    def crimson(i):
        b, g, r = raw[i], raw[i + 1], raw[i + 2]
        return r > 150 and g < 70 and 30 < b < 130

    stride = width * 4
    cells = {}
    for y in range(1, height - 1):
        row = y * stride
        for x in range(1, width - 1):
            i = row + x * 4
            if raw[i + 1] < 70 and crimson(i) and crimson(i - 4) and crimson(i + 4) \
                    and (crimson(i - stride) or crimson(i + stride)):
                key = (x // CELL_W, y // CELL_H)
                hits = cells.get(key)
                if hits is None:
                    cells[key] = hits = []
                hits.append(x)
    seeds = {k for k, v in cells.items() if len(v) >= seed}
    if not seeds:
        return None
    chosen = set(seeds)
    for (cx, cy) in seeds:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                k = (cx + dx, cy + dy)
                if k in cells and len(cells[k]) >= grow:
                    chosen.add(k)
    xs = [x for k in chosen for x in cells[k]]
    return min(xs), max(xs)


# Cb, Fb, E# and B# too: Melodyne writes them in some keys ("Cb 3" for the B 3
# of the export, 2026-10-28). The octave number stays that of the sounding
# note (Ctrl+Up from "Cb 3" showed "C 4"), so Cb 3 is B 3 and B# 3 is C 3.
_PITCH_CLASS = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6,
                "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
                "Cb": 11, "Fb": 4, "E#": 5, "B#": 0}


def note_number(text):
    """MIDI number of a note as Melodyne writes it ("Eb 3" -> 51, "A 4" -> 69), or None."""
    # The space is narrow in the pitch names: "E4" as well as "E 4".
    match = re.match(r"^([A-G][#b]?)\s*(-?\d)$", (text or "").strip())
    if not match or match.group(1) not in _PITCH_CLASS:
        return None
    return 12 * (int(match.group(2)) + 1) + _PITCH_CLASS[match.group(1)]


def pitch_rows(lines):
    """From the pitch names left of the notes, [(text, centre y)] top to
    bottom, where only some names have an octave ("D 4": the key's tonic,
    or "C 5"): (anchor note number, its y, row height), or None."""
    ys = [y for _t, y in lines]
    if len(ys) < 3:
        return None
    steps = sorted(b - a for a, b in zip(ys, ys[1:]) if b > a)
    height = steps[len(steps) // 2] if steps else 0
    if height <= 0:
        return None
    # Every name with an octave says which note the top row is; they must
    # agree, so one misread digit ("E 5" read "E 3", 2026-10-21) is outvoted.
    votes = {}
    first = None
    y0 = ys[0]
    for text, y in lines:
        number = note_number(text)
        if number is None:
            continue
        top = number + int(round((y - y0) / float(height)))
        votes.setdefault(top, []).append((number, y))
        if first is None:
            first = top
    if not votes:
        return None
    best = max(votes, key=lambda k: (len(votes[k]), k == first))
    number, y = votes[best][0]
    return number, y, height


def row_of(number, rows):
    """Centre y of the row of note `number` (rows from pitch_rows)."""
    anchor, y, height = rows
    return y + (anchor - number) * height


def clean_marks(marks):
    """The ruler's bar numbers [(bar, x)] made safe: in order of x, a number
    not greater than the one before is left out (a "38" cut by the editor's
    edge read "31", 2026-10-22), and one more mark is added beyond each end,
    one spacing further, for notes between the last number and the edge."""
    marks = sorted(marks, key=lambda m: m[1])
    # The width of a bar most pairs of numbers agree on; then the longest
    # run of marks that rise with that width ("37" misread "87" gives a far
    # narrower bar and is left out).
    widths = sorted((b[1] - a[1]) / float(b[0] - a[0])
                    for i, a in enumerate(marks) for b in marks[i + 1:] if b[0] > a[0] and b[1] > a[1])
    if not widths:
        return list(marks[:1])
    usual = widths[len(widths) // 2]
    best = []          # best[i]: longest chain ending at mark i
    for i, (n, x) in enumerate(marks):
        chain = [(n, x)]
        for j in range(i):
            m, y = marks[j]
            if m < n and x > y and 0.7 * usual <= (x - y) / float(n - m) <= 1.4 * usual \
                    and len(best[j]) + 1 > len(chain):
                chain = best[j] + [(n, x)]
        best.append(chain)
    out = max(best, key=len)
    if len(out) >= 2:
        (n0, x0), (n1, x1) = out[0], out[1]
        out.insert(0, (n0 - (n1 - n0), x0 - (x1 - x0)))
        (n0, x0), (n1, x1) = out[-2], out[-1]
        out.append((n1 + (n1 - n0), x1 + (x1 - x0)))
    return out


def bar_position(x, marks, beats=4):
    """Bar and beat at screen x, from the ruler's bar numbers: marks are
    [(bar number, x of its line)] in order. None outside them."""
    marks = sorted(marks, key=lambda m: m[1])
    for (n, x0), (n1, x1) in zip(marks, marks[1:]):
        if x0 <= x < x1 and x1 > x0 and n1 > n:
            # Zoomed out, the ruler numbers every 4th bar ("1 5 9 13",
            # 2026-10-22): the marks may be several bars apart.
            bars = (x - x0) / float(x1 - x0) * (n1 - n)
            return n + int(bars), 1 + int((bars - int(bars)) * beats)
    return None


def spoken_note(note, cents=""):
    """What NVDA says for the selected note: "Bb 4", "-6 ct" -> "B flat 4,
    -6 cents"; Melodyne shows "-" when no note is selected."""
    note = (note or "").strip()
    if not note or note == "-":
        return "no note selected"
    name, _space, octave = note.partition(" ")
    if len(name) == 2 and name[1] == "b":
        name = name[0] + " flat"
    elif len(name) == 2 and name[1] == "#":
        name = name[0] + " sharp"
    words = name + (" " + octave if octave else "")
    cents = (cents or "").strip()
    if cents and cents != "-":
        words += ", " + cents.replace("ct", "cents").strip()
    return words


_DIGIT_LOOKALIKES ={"I": "1", "l": "1", "|": "1", "i": "1", "O": "0", "o": "0", "S": "5", "B": "8"}


def as_digits(text):
    """A number OCR read with look-alike letters ("I.I.I" -> "1.1.1",
    seen 2026-10-21 on the position display). Text that is not mostly a
    number is left alone."""
    fixed = "".join(_DIGIT_LOOKALIKES.get(c, c) for c in text.replace(" ", ""))
    if fixed and all(c.isdigit() or c in ".:/-," for c in fixed) and any(c.isdigit() for c in fixed):
        return fixed
    return text


def is_lit(lum, threshold=235):
    """A Melodyne button that is on is drawn white: the middle of the button
    (`lum`) is brighter than `threshold` (Default look: on 249, off 188-211,
    measured 2026-10-21 on Mute, Cycle, Start and the editing tools).
    The icon itself is dark and may fill half the middle (the Main Tool's
    arrow), so the ground is taken from the brighter part (80th percentile)."""
    values = sorted(v for row in lum or [] for v in row)
    return bool(values) and values[len(values) * 4 // 5] >= threshold


def is_greyed(lum, darkest=80):
    """True if a button's icon is drawn greyed out (unavailable): nothing in
    it is darker than `darkest`. Measured 2026-10-21: available icons have
    black (0-20), Melodyne player's greyed macro buttons nothing below 105."""
    values = [v for row in lum or [] for v in row]
    return bool(values) and min(values) > darkest


def is_coloured(pixels, needed=6):
    """True if at least `needed` of the (r, g, b) pixels are orange/red: Edit
    Mode and a track's "Edit Notes in Editor" show they are on in colour."""
    return sum(1 for r, g, b in pixels if r > 150 and r - b > 70) >= needed


def lone_dash(lum, edge=3):
    """True if the only thing drawn inside a control (`lum`, without its
    border: `edge` pixels are skipped all round) is a short flat line, the
    "-" Melodyne shows when a drop-down has nothing to offer. Windows OCR
    does not read a lone "-"."""
    if not lum or len(lum) <= 2 * edge or len(lum[0]) <= 2 * edge:
        return False
    rows = [row[edge:-edge] for row in lum[edge:-edge]]
    values = sorted(v for row in rows for v in row)
    middle = values[len(values) // 2]
    dark = [(x, y) for y, row in enumerate(rows) for x, v in enumerate(row) if v < middle - 70]
    if not dark:
        return False
    xs = [x for x, _y in dark]
    ys = [y for _x, y in dark]
    width = max(xs) - min(xs) + 1
    height = max(ys) - min(ys) + 1
    # "-" is about 5 px wide, "---" (the Inspector's "no file") about 20.
    return height <= 3 and 3 <= width <= 30


def checkbox_box(lum, dark=170):
    """Bounding box (x0, y0, x1, y1) of the check box drawn in `lum`, or None.

    `lum` covers the strip just left of the check box's label; the box is the
    largest block of dark-ish (border) pixels there.
    """
    xs, ys = [], []
    for y, row in enumerate(lum):
        for x, value in enumerate(row):
            if value < dark:
                xs.append(x)
                ys.append(y)
    if len(xs) < 8:
        return None
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    return x0, y0, x1, y1


def checkbox_checked(lum):
    """True / False for the check box in `lum` (see checkbox_box), None if not found.

    Measured on the "Show this window when Melodyne opens" box: the border is
    mid grey (lum 80-160) and the tick is black (< 80) inside the border.
    """
    box = checkbox_box(lum)
    if box is None:
        return None
    x0, y0, x1, y1 = box
    inner = [
        lum[y][x]
        for y in range(y0 + 2, y1 - 1)
        for x in range(x0 + 2, x1 - 1)
    ]
    return sum(1 for v in inner if v < 80) >= 6
