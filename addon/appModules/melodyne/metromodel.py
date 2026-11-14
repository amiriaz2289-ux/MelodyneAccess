"""
The volume of Melodyne's metronome, as its dial sets it (no NVDA imports).

Measured on Melodyne 5.4.2.006, 2026-11-08: the dial between Time signature
and Tempo turns the metronome on and off with a click (or Melodyne's own
shortcut M, Toggle Click); its volume is shown only in a tool tip
("Metronome: -4.19 dB"), from 0.00 dB down to -36.00 dB. A turn of the mouse
wheel over it is one step of this ladder (53 values read from 0 dB, one notch
at a time); notches sent at once are sped up (8 went 9.5 steps), notches 20 ms
apart or more are not (10 gave exactly -6.99 dB at 20, 40 and 80 ms). The
wheel never switches the metronome on or off; a drag does (a press that
changes nothing switches it, and any press switches it on), so the add-on uses
only the wheel.
"""

import re

# dB at each notch below 0 dB (the 51st and on: -36.00, the bottom).
LADDER = (0.00, -0.70, -1.40, -2.10, -2.80, -3.50, -4.19, -4.89, -5.59, -6.29, -6.99, -7.69, -8.39,
          -9.09, -9.79, -10.49, -11.18, -11.88, -12.58, -13.28, -13.98, -14.68, -15.38, -16.08,
          -16.78, -17.48, -18.18, -18.87, -19.57, -20.27, -20.97, -21.67, -22.37, -23.07, -23.77,
          -24.47, -25.17, -25.86, -26.56, -27.26, -27.96, -28.66, -29.36, -30.06, -30.76, -31.46,
          -32.17, -32.98, -33.88, -34.87, -36.00)
TOP = LADDER[0]
BOTTOM = LADDER[-1]
NOTCHES = len(LADDER) - 1      # from the top to the bottom

_VALUE = re.compile(r"^[-+]?\d{1,2}\.\d\d$")


def position(db):
    """Notches below the top for a level (a fraction between two of them)."""
    if db >= TOP:
        return 0.0
    if db <= BOTTOM:
        return float(NOTCHES)
    for i in range(NOTCHES):
        hi, lo = LADDER[i], LADDER[i + 1]
        if lo <= db <= hi:
            return i + (hi - db) / (hi - lo)
    return float(NOTCHES)


def level(pos):
    """The level `pos` notches below the top."""
    if pos <= 0:
        return TOP
    if pos >= NOTCHES:
        return BOTTOM
    i = int(pos)
    frac = pos - i
    return LADDER[i] + (LADDER[i + 1] - LADDER[i]) * frac


def after(db, notches):
    """The level after `notches` turns of the wheel (positive: louder)."""
    return round(level(position(db) - notches), 2)


def notches_to_end(db, top):
    """Notches that take the level to the top (louder) or the bottom; with
    the level unknown, enough from anywhere."""
    if db is None:
        return NOTCHES + 2 if top else -(NOTCHES + 2)
    pos = position(db)
    if top:
        return int(-(-pos // 1))
    return -int(-(-(NOTCHES - pos) // 1))


def value_from_words(words):
    """The level in the tool tip's words [(text, x)] ("Metronome:", "-4.19",
    "dB"), or None."""
    found = [t for t, _x in words if _VALUE.match(t)]
    if len(found) != 1:
        return None
    value = float(found[0])
    return value if BOTTOM - 0.005 <= value <= TOP + 0.005 else None


def spoken(db, bounded=None):
    """"-4.19 dB" as Melodyne writes it (the Amplitude Tool's values too);
    at an end, which one."""
    words = "%.2f dB" % db
    if words == "-0.00 dB":
        words = "0.00 dB"
    if bounded is None:
        if db >= TOP - 0.005:
            bounded = "loudest"
        elif db <= BOTTOM + 0.005:
            bounded = "softest"
    return "%s, %s" % (words, bounded) if bounded else words
