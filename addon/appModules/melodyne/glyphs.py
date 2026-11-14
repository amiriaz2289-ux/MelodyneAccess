"""
Reading Melodyne's small value fields by their letter shapes (no NVDA imports).

Windows OCR misses or misreads the short values in the Note Editor's tool
bar ("A 4" not read, "Bb 4" read as "3b 4", 2026-10-21). Melodyne draws them
always in the same small font, so each letter is cut out (letters are
separated by empty columns) and compared with letters learnt from the
screen. Reading is exact and immediate - no OCR round trip.

The learnt letters are in glyphdata.py (made by tools/build_glyphs.py from
screen captures of known values).
"""

SPACE_GAP = 4        # empty columns between words (between letters: 1-3)


def binarize(lum, edge=3, dark=100):
    """Ink (True) of a field's inside: pixels clearly darker than the field's
    ground. `edge` pixels of frame are left out all round."""
    rows = [row[edge:len(row) - edge] for row in lum[edge:len(lum) - edge]]
    values = sorted(v for row in rows for v in row)
    if not values:
        return []
    ground = values[len(values) // 2]
    # Only clearly dark pixels: neighbouring letters touch through their
    # light anti-aliased edges ("ct", "Eb", "-6" in this font). The pitch
    # names left of the notes are fainter (dark=50).
    return [[v < ground - dark for v in row] for row in rows]


def segment(ink):
    """The letters of a field, left to right: [(gap_before, top, rows)], where
    rows are strings of '#' and '.' trimmed to the letter, and top is the
    letter's first row counted from the highest ink of the whole field."""
    if not ink or not ink[0]:
        return []
    height, width = len(ink), len(ink[0])
    used = [any(ink[y][x] for y in range(height)) for x in range(width)]
    inked_rows = [y for y in range(height) if any(ink[y])]
    if not inked_rows:
        return []
    band_top = inked_rows[0]
    letters = []
    x, last_end = 0, None
    while x < width:
        if not used[x]:
            x += 1
            continue
        start = x
        while x < width and used[x]:
            x += 1
        ys = [y for y in range(height) if any(ink[y][start:x])]
        rows = tuple("".join("#" if ink[y][c] else "." for c in range(start, x)) for y in range(ys[0], ys[-1] + 1))
        gap = start - last_end if last_end is not None else 0
        letters.append((gap, ys[0] - band_top, rows))
        last_end = x
    return letters


def _distance(a, b):
    """Differing pixels between two letters (rows of '#'/'.'), with the
    smaller one padded; a different size costs extra."""
    (atop, arows), (btop, brows) = a, b
    height = max(atop + len(arows), btop + len(brows))
    width = max(max(len(r) for r in arows), max(len(r) for r in brows))

    def grid(top, rows):
        g = [["."] * width for _ in range(height)]
        for y, row in enumerate(rows):
            for x, c in enumerate(row):
                g[top + y][x] = c
        return g

    ga, gb = grid(atop, arows), grid(btop, brows)
    differ = sum(1 for y in range(height) for x in range(width) if ga[y][x] != gb[y][x])
    # Letters of another size are another letter ("-" is not a "7").
    sizes = abs(len(arows) - len(brows)) + abs(len(arows[0]) - len(brows[0]))
    return differ + 3 * sizes


def _best(top, rows, templates):
    best, best_d = None, None
    for char, shapes in templates.items():
        for t_top, t_rows in shapes:
            # A letter may sit a pixel higher or lower ("E" of "Eb 3" was one
            # pixel lower than in "Eb 5", 2026-10-21).
            d = min(_distance((max(0, top + dt), rows), (t_top, t_rows)) for dt in (-1, 0, 1))
            if best_d is None or d < best_d:
                best, best_d = char, d
    return best, best_d


def _trim(top, rows):
    """A letter cut out of a wider shape, with empty rows removed."""
    keep = [i for i, r in enumerate(rows) if "#" in r]
    if not keep:
        return None
    return top + keep[0], tuple(rows[keep[0]:keep[-1] + 1])


def _split(top, rows, templates, limit):
    """Two touching letters ("44"): the cut that matches two known letters best."""
    width = len(rows[0])
    best = None
    for cut in range(2, width - 1):
        left = _trim(top, tuple(r[:cut] for r in rows))
        right = _trim(top, tuple(r[cut:] for r in rows))
        if left is None or right is None:
            continue
        a, da = _best(left[0], left[1], templates)
        b, db = _best(right[0], right[1], templates)
        if da is not None and db is not None and da <= limit and db <= limit:
            if best is None or da + db < best[0]:
                best = (da + db, a + b)
    return best[1] if best else None


def bands(ink, full=0.8):
    """Lines of text in a column, top to bottom: [(first row, last row)].
    Rows inked almost all across are the grid's lines, not text."""
    out, start = [], None
    for y, row in enumerate(ink + [[]]):
        inked = any(row) and sum(row) < full * len(row) if row else False
        if inked and start is None:
            start = y
        elif not inked and start is not None:
            out.append((start, y - 1))
            start = None
    return out


def read_lines(lum, templates, dark=50, limit=6):
    """The lines of text of a column (the pitch names left of the notes):
    [(text or None, centre row)]."""
    ink = binarize(lum, 0, dark)
    out = []
    for first, last in bands(ink):
        part = [row for row in ink[first:last + 1]]
        out.append((_read_ink(part, templates, limit), (first + last) // 2))
    return out


def _read_ink(ink, templates, limit):
    letters = segment(ink)
    if not letters:
        return ""
    out = []
    for gap, top, rows in letters:
        best, best_d = _best(top, rows, templates)
        if best is None or best_d > limit:
            best = _split(top, rows, templates, limit)
            if best is None:
                return None
        if out and gap >= SPACE_GAP:
            out.append(" ")
        out.append(best)
    return "".join(out)


def read(lum, templates, edge=3, limit=6):
    """The text of a field (rows of brightness), or None if a letter is not
    recognised well enough (then something else must read it)."""
    ink = binarize(lum, edge)
    # A box's top or bottom frame caught in the picture: a line across.
    ink = [row if sum(row) < 0.7 * len(row) else [False] * len(row) for row in ink]
    letters = segment(ink)
    if ink:
        # A box's frame caught at the side: a thin line as tall as the box.
        tall = len(ink) - 2
        letters = [l for l in letters if not (len(l[2][0]) <= 2 and len(l[2]) >= tall and l[1] == 0)]
    if not letters:
        return ""
    if len(letters) == 1 and len(letters[0][2]) <= 2:
        # A lone flat line: Melodyne's "-" for "nothing" (no note selected).
        # Alone it has no height to compare with, so it is told by its shape.
        return "-"
    out = []
    for gap, top, rows in letters:
        best, best_d = _best(top, rows, templates)
        if best is None or best_d > limit:
            best = _split(top, rows, templates, limit)
            if best is None:
                return None
        if out and gap >= SPACE_GAP:
            out.append(" ")
        out.append(best)
    return "".join(out)


def read_words(lum, templates, edge=0, limit=6):
    """Words of a strip with their left x: [(text, x)] - the bar numbers of a
    ruler. Letters not recognised make their word left out."""
    ink = binarize(lum, edge)
    letters = segment(ink)
    if not letters:
        return []
    # x of each letter: segment() gives gaps; rebuild the positions.
    width = len(ink[0])
    used = [any(row[x] for row in ink) for x in range(width)]
    starts = [x for x in range(width) if used[x] and (x == 0 or not used[x - 1])]
    # Each letter's height within its own word, not within the strip: a tool
    # tip over the ruler's left end ("Main Tool") stood higher than the
    # numbers, every number then sat too low for its shape, and none was read
    # (a friend's PC, 2026-11-06).
    tops, word_top = [], None
    for i, (gap, top, _rows) in enumerate(letters):
        if i == 0 or gap >= SPACE_GAP:
            word_top = min(t for g, t, _r in _word_from(letters, i))
        tops.append(top - word_top)
    words, current, start = [], "", None
    for (gap, _top, rows), top, x in zip(letters, tops, starts):
        char, d = _best(top, rows, templates)
        if current and gap >= SPACE_GAP:
            words.append((current, start))
            current, start = "", None
        if char is None or d > limit:
            current, start = "\0", x if start is None else start   # spoilt word
            continue
        if start is None:
            start = x
        current += char
    if current:
        words.append((current, start))
    return [(t, x + edge) for t, x in words if "\0" not in t]


def _word_from(letters, i):
    """The letters of the word that begins with letter i."""
    out = [letters[i]]
    for letter in letters[i + 1:]:
        if letter[0] >= SPACE_GAP:
            break
        out.append(letter)
    return out


def _split_known(letters, chars, templates, limit=6):
    """One letter too few: two touching letters ("C#", "Ab" in the pitch
    names). The pair is cut where one part matches a letter already known;
    the letters list is returned with the pair as two."""
    for i, (gap, top, rows) in enumerate(letters):
        if i + 1 >= len(chars):
            break
        width = len(rows[0])
        best = None
        for cut in range(2, width - 1):
            left = _trim(top, tuple(r[:cut] for r in rows))
            right = _trim(top, tuple(r[cut:] for r in rows))
            if left is None or right is None:
                continue
            scores = []
            for part, char in ((left, chars[i]), (right, chars[i + 1])):
                shapes = templates.get(char)
                if shapes:
                    scores.append(min(_distance(part, s) for s in shapes))
            if scores and max(scores) <= limit and (best is None or sum(scores) < best[0]):
                best = (sum(scores), left, right)
        if best is not None:
            _, left, right = best
            return letters[:i] + [(gap, left[0], left[1]), (0, right[0], right[1])] + letters[i + 1:]
    return None


def learn_ink(ink, text, templates):
    """learn() for an already binarized line (a pitch name)."""
    letters = segment(ink)
    chars = [c for c in text if c != " "]
    if len(letters) == len(chars) - 1:
        split = _split_known(letters, chars, templates)
        if split is not None:
            letters = split
        elif len(letters) == 1:
            # Two letters drawn differently when they touch ("Ab"): the pair
            # is learnt as one shape, read back as both letters.
            chars = ["".join(chars)]
    if len(letters) != len(chars):
        return False
    for (gap, top, rows), char in zip(letters, chars):
        shapes = templates.setdefault(char, [])
        if (top, rows) not in shapes:
            shapes.append((top, rows))
    return True


def learn_parts(lum, parts, templates, edge=3):
    """Learns a field letter shape by letter shape with the text of each shape
    given ("3", "/4": a slash touching the number after it)."""
    letters = segment(binarize(lum, edge))
    if len(letters) != len(parts):
        return False
    for (gap, top, rows), text in zip(letters, parts):
        shapes = templates.setdefault(text, [])
        if (top, rows) not in shapes:
            shapes.append((top, rows))
    return True


def learn(lum, text, templates, edge=3):
    """Adds the letters of a field showing `text` (spaces ignored) to
    templates {char: [(top, rows)]}. False if the letters do not match up."""
    letters = segment(binarize(lum, edge))
    chars = [c for c in text if c != " "]
    if len(letters) != len(chars):
        return False
    for (gap, top, rows), char in zip(letters, chars):
        shapes = templates.setdefault(char, [])
        if (top, rows) not in shapes:
            shapes.append((top, rows))
    return True
