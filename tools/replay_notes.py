"""
Replays the add-on's note reading on saved screens (1920 x 1080 BGRA dumps of
the main window, maximised, Note Editor tool bar centred at y 368): note,
cents, bar and beat as the add-on would say them. For checking against the
pictures by eye. Run: python tools/replay_notes.py <folder> <prefix> <count> [beats]
"""

import importlib.util
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(HERE, "..", "addon", "appModules", "melodyne")
pkg = types.ModuleType("mp")
pkg.__path__ = [PKG]
sys.modules["mp"] = pkg
for name in ("catalog", "lexicon", "screen", "glyphs", "glyphdata"):
    spec = importlib.util.spec_from_file_location("mp." + name, os.path.join(PKG, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mp." + name] = mod
    spec.loader.exec_module(mod)
screen, glyphs, glyphdata = sys.modules["mp.screen"], sys.modules["mp.glyphs"], sys.modules["mp.glyphdata"]

W = 1920
LEFT, CY = 8, 368          # editor left edge and tool bar centre on screen
RIGHT = 1920


def lum(raw, x, y, w, h):
    return [[(raw[((y + j) * W + x + i) * 4 + 2] * 299 + raw[((y + j) * W + x + i) * 4 + 1] * 587
              + raw[((y + j) * W + x + i) * 4] * 114) // 1000 for i in range(w)] for j in range(h)]


def crop_raw(raw, x, y, w, h):
    out = bytearray()
    for j in range(h):
        start = ((y + j) * W + x) * 4
        out += raw[start:start + w * 4]
    return bytes(out)


PL = dict(glyphdata.PITCH_NAMES)
for _d in "0123456789":
    if _d not in PL and _d in glyphdata.TOOLBAR:
        PL[_d] = glyphdata.TOOLBAR[_d]


def replay(raw, beats, bottom=1032):
    note = glyphs.read(lum(raw, LEFT + 220, CY - 9, 69, 18), glyphdata.TOOLBAR)
    cents = glyphs.read(lum(raw, LEFT + 299, CY - 9, 70, 18), glyphdata.TOOLBAR)
    strip_x = LEFT + 50
    marks = [(int(t), strip_x + x - 6) for t, x in glyphs.read_words(lum(raw, strip_x, CY + 27, RIGHT - strip_x - 30, 12),
                                                                    glyphdata.TOOLBAR) if t.lstrip("-").isdigit()]
    top = CY + 56
    lines = [(t, top + y) for t, y in glyphs.read_lines(lum(raw, LEFT + 8, top, 36, bottom - top - 20),
                                                         PL)]
    rows = screen.pitch_rows(lines)
    number = screen.note_number(note or "")
    place = None
    if rows and number is not None:
        offset = int((cents or "0").replace("ct", "").strip() or 0)
        y = screen.row_of(number, rows) - int(offset * rows[2] / 100.0)
        x0 = LEFT + 55
        width = RIGHT - x0 - 25
        t = y - int(rows[2] * 0.8)
        h = int(rows[2] * 1.6)
        x = screen.crimson_left(crop_raw(raw, x0, t, width, h), width, h)
        if x is not None:
            place = (x0 + x, screen.bar_position(x0 + x, marks, beats))
    return note, cents, rows, place


if __name__ == "__main__":
    folder, prefix, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
    beats = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    bottom = int(sys.argv[5]) if len(sys.argv) > 5 else 1032
    for n in range(1, count + 1):
        with open(os.path.join(folder, "%s%d.bin" % (prefix, n)), "rb") as f:
            raw = f.read()
        print(n, replay(raw, beats, bottom))

