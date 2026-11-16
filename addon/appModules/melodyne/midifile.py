"""
Melodyne's MIDI export read back (no NVDA imports).

Melodyne studio exports its notes as a MIDI file (File > Export, Format MIDI):
every note with its exact start and pitch, and the whole tempo map and time
signatures (a vocal of 5:14 gave 2049 notes, 1525 tempo changes, 11/16 then
5/4; 2026-10-22). Read here, a note's bar, beat and time come from Melodyne
itself instead of from pictures of the screen.
"""

import bisect
import struct


class Note:
    __slots__ = ("start", "end", "key", "track", "velocity")

    def __init__(self, start, end, key, track, velocity=100):
        self.start, self.end, self.key, self.track = start, end, key, track
        # Melodyne writes a note's loudness here (16 to 127 for a vocal,
        # 2026-10-28): the faint ones are the quietest.
        self.velocity = velocity


class Song:
    def __init__(self, division, notes, tempos, signatures, names):
        self.division = division          # ticks per quarter note
        self.notes = sorted(notes, key=lambda n: (n.start, n.key))
        self.tempos = tempos or [(0, 500000)]   # (tick, microseconds per quarter)
        if self.tempos[0][0] != 0:
            self.tempos.insert(0, (0, 500000))
        self.signatures = signatures or [(0, 4, 4)]   # (tick, numerator, denominator)
        if self.signatures[0][0] != 0:
            self.signatures.insert(0, (0, 4, 4))
        self.names = names                # track number -> name
        self._starts = [n.start for n in self.notes]
        # Seconds at every tempo change, for seconds().
        self._seconds = [0.0]
        for (t0, us), (t1, _us) in zip(self.tempos, self.tempos[1:]):
            self._seconds.append(self._seconds[-1] + (t1 - t0) * us / 1e6 / division)

    def seconds(self, tick):
        """Seconds from the file's start at `tick`."""
        i = bisect.bisect_right([t for t, _us in self.tempos], tick) - 1
        t0, us = self.tempos[max(0, i)]
        return self._seconds[max(0, i)] + (tick - t0) * us / 1e6 / self.division

    def tick_at_seconds(self, seconds):
        """The tick at `seconds` from the file's start (the inverse of seconds())."""
        i = bisect.bisect_right(self._seconds, seconds) - 1
        i = max(0, min(i, len(self.tempos) - 1))
        t0, us = self.tempos[i]
        return int(t0 + (seconds - self._seconds[i]) * 1e6 / us * self.division)

    def bar_beat(self, tick):
        """(bar, beat, fraction of the beat) at `tick`, bars counted from 1 at
        the file's start, beats in the time signature's unit."""
        bar = 1
        for i, (start, num, den) in enumerate(self.signatures):
            end = self.signatures[i + 1][0] if i + 1 < len(self.signatures) else None
            beat_ticks = self.division * 4.0 / den
            bar_ticks = beat_ticks * num
            if end is None or tick < end:
                bars, rest = divmod(tick - start, bar_ticks)
                beat, frac = divmod(rest, beat_ticks)
                return bar + int(bars), int(beat) + 1, frac / beat_ticks
            bar += int(round((end - start) / bar_ticks))
        return bar, 1, 0.0

    def bar_beat_heard(self, tick, early=0.05):
        """(bar, beat) where a note starting at `tick` is heard: on the next
        beat if it starts in the last `early` of a beat. Said by bar_beat()
        alone, a note 15 ms before beat 5 was "beat 4" - on the screen it lies
        on beat 5 (C 3 at bar 59 beat 4.99; G 3 at 1.996, 2026-11-16)."""
        bar, beat, frac = self.bar_beat(tick)
        if frac >= 1.0 - early:
            for start, num, den in reversed(self.signatures):
                if tick >= start:
                    beat_ticks = self.division * 4.0 / den
                    break
            else:
                return bar, beat
            bar, beat, _frac = self.bar_beat(int(tick + (1.0 - frac) * beat_ticks) + 1)
        return bar, beat

    def tick_at(self, bar, beat, frac=0.0):
        """The tick of (bar, beat) as bar_beat() counts them, or None."""
        first = 1
        for i, (start, num, den) in enumerate(self.signatures):
            end = self.signatures[i + 1][0] if i + 1 < len(self.signatures) else None
            beat_ticks = self.division * 4.0 / den
            bar_ticks = beat_ticks * num
            bars_here = None if end is None else int(round((end - start) / bar_ticks))
            if bars_here is None or bar < first + bars_here:
                return int(start + (bar - first) * bar_ticks + (beat - 1 + frac) * beat_ticks)
            first += bars_here
        return None

    def near(self, key, tick, within):
        """The note of pitch `key` that starts nearest `tick`, no further than
        `within` ticks away, or None."""
        i = bisect.bisect_left(self._starts, tick - within)
        best = None
        while i < len(self.notes) and self.notes[i].start <= tick + within:
            n = self.notes[i]
            if n.key == key and (best is None or abs(n.start - tick) < abs(best.start - tick)):
                best = n
            i += 1
        return best

    def following(self, key, after, direction, within):
        """The next note of pitch `key` starting after tick `after` (direction
        1) or before it (-1), no more than `within` ticks away, or None."""
        found = [n for n in self.notes if n.key == key and
                 (0 < n.start - after <= within if direction > 0 else 0 < after - n.start <= within)]
        if not found:
            return None
        return min(found, key=lambda n: abs(n.start - after))


def with_tempo(song, tempo):
    """`song`'s notes with the tempo map, time signatures and key of `tempo`:
    Melodyne 5.4.1, exporting a file for each track, writes the tempo to a
    file of its own ("voctest.tempo.mid"); the notes alone were read with
    120 bpm in 4/4, and no bar matched the ruler (a friend's PC, 2026-10-29)."""
    scale = float(song.division) / tempo.division if tempo.division else 1.0
    tempos = [(int(round(t * scale)), us) for t, us in tempo.tempos]
    signatures = [(int(round(t * scale)), num, den) for t, num, den in tempo.signatures]
    merged = Song(song.division, song.notes, tempos, signatures, song.names)
    merged.flats = getattr(tempo, "flats", None) if getattr(tempo, "flats", None) is not None \
        else getattr(song, "flats", None)
    return merged


def _varlen(data, i):
    value = 0
    while True:
        b = data[i]
        i += 1
        value = (value << 7) | (b & 0x7F)
        if b < 0x80:
            return value, i


def parse(data):
    """A Song from the bytes of a standard MIDI file; ValueError if it is not one."""
    if data[:4] != b"MThd":
        raise ValueError("not a MIDI file")
    length = struct.unpack(">I", data[4:8])[0]
    _fmt, count, division = struct.unpack(">HHH", data[8:14])
    if division & 0x8000:
        raise ValueError("SMPTE time is not supported")
    pos = 8 + length
    notes, tempos, signatures, names = [], [], [], {}
    key_flats = None
    for track in range(count):
        if data[pos:pos + 4] != b"MTrk":
            raise ValueError("track %d missing" % track)
        size = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        i, end = pos + 8, pos + 8 + size
        pos = end
        tick, status, sounding = 0, 0, {}
        while i < end:
            delta, i = _varlen(data, i)
            tick += delta
            if data[i] & 0x80:
                status = data[i]
                i += 1
            if status == 0xFF:
                kind = data[i]
                length, i = _varlen(data, i + 1)
                body = data[i:i + length]
                i += length
                if kind == 0x51 and length == 3:
                    tempos.append((tick, int.from_bytes(body, "big")))
                elif kind == 0x58 and length >= 2:
                    signatures.append((tick, body[0], 2 ** body[1]))
                elif kind == 0x03:
                    names[track] = body.decode("latin-1", "replace")
                elif kind == 0x59 and length >= 1 and key_flats is None:
                    # The song's key: below 0 flats (Eb minor: -6), as
                    # Melodyne writes the names there.
                    key_flats = 256 - body[0] if body[0] >= 0x80 else 0
            elif status in (0xF0, 0xF7):
                length, i = _varlen(data, i)
                i += length
            else:
                kind = status >> 4
                if kind in (0x8, 0x9):
                    key, velocity = data[i], data[i + 1]
                    i += 2
                    if kind == 0x9 and velocity:
                        sounding.setdefault(key, []).append((tick, velocity))
                    elif sounding.get(key):
                        start, loud = sounding[key].pop(0)
                        notes.append(Note(start, tick, key, track, loud))
                elif kind in (0xC, 0xD):
                    i += 1
                else:
                    i += 2
    tempos.sort()
    signatures.sort()
    song = Song(division, notes, tempos, signatures, names)
    song.flats = key_flats            # number of flats of the key; None: no key in the file
    return song


def read(path):
    with open(path, "rb") as f:
        return parse(f.read())
