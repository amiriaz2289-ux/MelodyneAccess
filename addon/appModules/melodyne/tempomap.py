"""
The song's tempo, from Melodyne's own tempo map (the synced MIDI export,
midifile.Song): exact, read from no screen, so nothing here can misread or
move anything.

Tempos are in beats per minute of a quarter note, as MIDI keeps them. A bar's
tempo is its average: Melodyne's free tempo writes a tempo change at almost
every beat (1525 for a song of 5 minutes), so single values jitter.

Bars are counted as the export counts them (from 1 at the file's start);
the caller adds Melodyne's offset (notesync: "bars are file bars -1").
"""

STEADY = 0.04        # a bar within 4 % of the section's first bar belongs to it
RAMP_STEP = 0.01     # a ramp: each bar 1 % or more faster (or slower) than the last
SAME = 0.05          # BPM: tempos this close count as the same (one constant tempo)
MOST_SECTIONS = 5    # sections said at most; the rest counted


def bpm(us_per_quarter):
    return 60e6 / us_per_quarter if us_per_quarter else 0.0


def span_bpm(song, start, end):
    """The average tempo from tick `start` to tick `end` (quarters per minute)."""
    seconds = song.seconds(end) - song.seconds(start)
    if seconds <= 0 or end <= start:
        return None
    return (end - start) / float(song.division) * 60.0 / seconds


def last_tick(song):
    """Where the music ends: the last note's end (else the last tempo change)."""
    ends = [n.end for n in song.notes]
    return max(ends) if ends else song.tempos[-1][0]


def first_tick(song):
    """Where the music begins: the first note's start (0 without notes)."""
    return min(n.start for n in song.notes) if song.notes else 0


def first_bar(song):
    return song.bar_beat(first_tick(song))[0]


def bar_count(song):
    bar, beat, frac = song.bar_beat(max(0, last_tick(song) - 1))
    return bar


def bar_tempo(song, bar):
    """The average tempo of bar `bar` (export numbering), or None."""
    start = song.tick_at(bar, 1)
    end = song.tick_at(bar + 1, 1)
    if start is None or end is None or start < 0:
        return None
    return span_bpm(song, start, end)


def beat_tempo(song, tick):
    """The average tempo of the beat that holds `tick`."""
    bar, beat, _frac = song.bar_beat(tick)
    start = song.tick_at(bar, beat)
    end = song.tick_at(bar, beat + 1)
    if start is None or end is None:
        return None
    return span_bpm(song, start, end)


def is_constant(song, upto=None):
    """True if the tempo never changes before tick `upto` (the music's end)."""
    upto = last_tick(song) if upto is None else upto
    # From the tempo in force where the music begins (after Make Tempo
    # Constant the empty pickup bar before it kept 76.11 and the song, 77.16,
    # was said "changing", 2026-11-12).
    begin = first_tick(song)
    values = [tempo_at(song, begin)] + [bpm(us) for t, us in song.tempos if begin < t < max(1, upto)]
    return bool(values) and max(values) - min(values) <= SAME


def sections(song):
    """[(first bar, last bar, tempo at its start, tempo at its end, average)]:
    from each bar on, the longer of a steady part (bars within STEADY of its
    first) and a ramp (3 bars or more, each 1 % or more faster - or slower -
    than the one before: a ritardando is one part, not one a bar)."""
    count = bar_count(song)
    bars = [(b, bar_tempo(song, b)) for b in range(first_bar(song), count + 1)]
    bars = [(b, t) for b, t in bars if t]
    out, i = [], 0
    while i < len(bars):
        first = bars[i][1]
        steady = i + 1
        while steady < len(bars) and abs(bars[steady][1] - first) <= STEADY * first:
            steady += 1
        ramp, way = i + 1, 0
        while ramp < len(bars):
            step = (bars[ramp][1] - bars[ramp - 1][1]) / bars[ramp - 1][1]
            sign = 1 if step >= RAMP_STEP else (-1 if step <= -RAMP_STEP else 0)
            if not sign or (way and sign != way):
                break
            way, ramp = sign, ramp + 1
        stop = ramp if ramp - i >= 3 and ramp > steady else steady
        values = [t for _b, t in bars[i:stop]]
        out.append((bars[i][0], bars[stop - 1][0], values[0], values[-1], sum(values) / len(values)))
        i = stop
    return out


def number(value):
    """74.3, or 120 for a whole number (shorter to hear)."""
    text = "%.1f" % value
    return text[:-2] if text.endswith(".0") else text


def signature_at(song, bar, offset=0):
    """(numerator, denominator) in force at Melodyne's bar `bar`."""
    now = (4, 4)
    for tick, num, den in song.signatures:
        if song.bar_beat(tick)[0] + offset > bar:
            break
        now = (num, den)
    return now


def signature_change_words(before, song, bar, offset=0):
    """What a time signature typed at `bar` did, from the signatures before
    (None: not known) and the song read after: "bar 5 now 3/4", "not
    changed: bar 5 stays 4/4"; Melodyne's added bars named too."""
    after = list(song.signatures)
    num, den = signature_at(song, bar, offset)
    if before is not None and after == list(before):
        return "not changed: bar %d stays %d/%d" % (bar, num, den)
    words = "bar %d now %d/%d" % (bar, num, den)
    new = [s for s in after if (before is None or s not in before) and song.bar_beat(s[0])[0] + offset != bar]
    if new:
        words += "; also " + ", ".join("%d/%d from bar %d" % (n, d, song.bar_beat(t)[0] + offset)
                                       for t, n, d in new[:3])
    if before is not None:
        ticks = [t for t, _n, _d in after]
        # (Not the bar's own one: set back to the time signature before it,
        # Melodyne takes the mark away - "1 other time signature removed" was
        # said for that, 2026-11-14.)
        gone = [s for s in before if s not in after and s[0] not in ticks
                and song.bar_beat(s[0])[0] + offset != bar]
        if gone:
            words += "; %d other time signature%s removed" % (len(gone), "" if len(gone) == 1 else "s")
    return words


def signatures_words(song, offset=0):
    """"4/4", or "4/4, 3/4 from bar 17" (Melodyne's bar numbers)."""
    words = []
    upto = last_tick(song)
    for tick, num, den in song.signatures:
        if tick >= upto and words:
            break
        if not words:
            words.append("%d/%d" % (num, den))
        else:
            words.append("%d/%d from bar %d" % (num, den, song.bar_beat(tick)[0] + offset))
    return ", ".join(words[:4])


def summary(song, offset=0):
    """The whole song's tempo in a sentence or two (bars as Melodyne counts
    them: export bar + `offset`)."""
    end = last_tick(song)
    if end <= 0:
        return "no tempo known yet"
    if is_constant(song, end):
        return "constant tempo %s BPM, %s" % (number(tempo_at(song, first_tick(song))), signatures_words(song, offset))
    average = span_bpm(song, first_tick(song), end)
    bars = [bar_tempo(song, b) for b in range(first_bar(song), bar_count(song) + 1)]
    bars = [t for t in bars if t]
    if not bars:
        return "changing tempo, average %s BPM, %s" % (number(average), signatures_words(song, offset))             if average else "no tempo known yet"
    words = "changing tempo, %s to %s BPM, average %s, %s" % (
        number(min(bars)), number(max(bars)), number(average), signatures_words(song, offset))
    parts = sections(song)
    if len(parts) > 2 * MOST_SECTIONS:
        # (A free tempo: it changes from bar to bar - a list would be noise.)
        return words + ". It changes from bar to bar; Alt+Shift+P says it at the playhead"
    if len(parts) == 1 and abs(parts[0][3] - parts[0][2]) > STEADY * parts[0][2]:
        return words + ". " + _way(parts[0])
    if 1 < len(parts):
        said = []
        for part in parts[:MOST_SECTIONS]:
            first, last, start, stop, mean = part
            where = "bar %d" % (first + offset) if first == last else "bars %d to %d" % (first + offset, last + offset)
            if abs(stop - start) > STEADY * start:
                said.append("%s %s" % (where, _way(part)))
            else:
                said.append("%s about %s" % (where, number(mean)))
        words += ". " + "; ".join(said)
        if len(parts) > MOST_SECTIONS:
            words += "; %d more parts" % (len(parts) - MOST_SECTIONS)
    return words


def _way(part):
    _first, _last, start, stop, _mean = part
    return "%s from %s to %s" % ("slowing down" if stop < start else "speeding up", number(start), number(stop))


def tempo_at(song, tick):
    """The tempo in force at `tick` - what Melodyne's Tempo field shows there
    (95.28 on the screen at 20.2.1, 95.28 in the map, 2026-11-12)."""
    import bisect
    i = bisect.bisect_right([t for t, _us in song.tempos], tick) - 1
    return bpm(song.tempos[max(0, i)][1])


def here(song, tick, offset=0):
    """At tick `tick`: "95.3 BPM, bar 20 averages 96.2" - the tempo there, as
    Melodyne's Tempo field shows it, and its bar's average when it differs.
    (The beat's average said 95.5 where Melodyne showed 95.28.)"""
    bar, _beat, _frac = song.bar_beat(max(0, tick))
    now = tempo_at(song, max(0, tick))
    whole = bar_tempo(song, bar)
    if now is None:
        return "no tempo known here"
    words = "%s BPM" % number(now)
    if whole is not None and abs(whole - now) >= 0.1:
        words += ", bar %d averages %s" % (bar + offset, number(whole))
    else:
        words += ", bar %d" % (bar + offset)
    return words
