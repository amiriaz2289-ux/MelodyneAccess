"""
Builds addon/appModules/melodyne/glyphdata.py from screen captures of the
Note Editor tool bar with known values.

Each capture is a brightness dump (text: one row of numbers per line) of the
screen area 170 x 28 px whose left top is 12 px left and 13 px above the
tool bar's "Selected Note" field (left edge of the editor + 220, centre line
- 13). Run: python tools/build_glyphs.py <folder with the dumps>
"""

import os
import pprint
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "addon", "appModules", "melodyne"))
import glyphs  # noqa: E402

NOTE = (8, 4, 69, 18)      # x, y, w, h inside a capture: the Selected Note field
CENTS = (87, 4, 70, 18)    # the "Offset in cents" field

# Captured 2026-10-21 (Melodyne 5.4.2.006, Default look): the selected note
# moved with Ctrl+Shift+Up (cents), Ctrl+Up and Ctrl+Down (notes).
UP = ["Bb 4", "B 4", "C 5", "Db 5", "D 5", "Eb 5", "E 5", "F 5", "Gb 5", "G 5", "Ab 5", "A 5", "Bb 5", "B 5"]
DOWN = ["Bb 5", "A 5", "Ab 5", "G 5", "Gb 5", "F 5", "E 5", "Eb 5", "D 5", "Db 5", "C 5", "B 4", "Bb 4",
        "A 4", "Ab 4", "G 4", "Gb 4", "F 4", "E 4", "Eb 4", "D 4", "Db 4", "C 4", "B 3"]
CENTS_SEQ = ["-6 ct", "-5 ct", "-4 ct", "-3 ct", "-2 ct", "-1 ct", "0 ct"] + ["+%d ct" % i for i in range(1, 11)]

LABELS = {}
for i, c in enumerate(CENTS_SEQ):
    LABELS["c%d" % i] = ("A 4", c)
for i, n in enumerate(UP, 1):
    LABELS["u%d" % i] = (n, "-6 ct")
for i, n in enumerate(DOWN, 1):
    LABELS["d%d" % i] = (n, "-6 ct")
LABELS["back1"] = ("A 4", "-6 ct")
LABELS["back2"] = ("A 4", "-6 ct")


def crop(lum, rect):
    x, y, w, h = rect
    return [row[x:x + w] for row in lum[y:y + h]]


def main(folder):
    templates = {}
    samples = []
    for name, (note, cents) in sorted(LABELS.items()):
        path = os.path.join(folder, name + ".txt")
        if not os.path.exists(path):
            continue
        lum = [[int(v) for v in line.split()] for line in open(path) if line.strip()]
        for rect, text in ((NOTE, note), (CENTS, cents)):
            field = crop(lum, rect)
            if not glyphs.learn(field, text, templates):
                print("could not learn %s %r: %d letters" % (name, text,
                      len(glyphs.segment(glyphs.binarize(field)))))
            samples.append((name, field, text))
    # extra\: more tool bar captures (same 170 x 28 area) with their values in
    # extra\labels.tsv (name, note, cents) - sharps from an E minor song.
    extra = os.path.join(folder, "extra")
    if os.path.exists(os.path.join(extra, "labels.tsv")):
        for line in open(os.path.join(extra, "labels.tsv"), encoding="utf-8"):
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 3:
                continue
            name, note, cents = parts
            lum = [[int(v) for v in l.split()] for l in open(os.path.join(extra, name + ".txt")) if l.strip()]
            for rect, text in ((NOTE, note), (CENTS, cents)):
                field = crop(lum, rect)
                if not glyphs.learn(field, text, templates):
                    print("could not learn extra", name, text)
                samples.append(("extra/" + name, field, text))
    # ts\: time signatures of the Transport bar (40 x 21 px): "3/4" is the
    # shapes "3" and "/4" (the slash touches the number after it).
    for name, parts in (("34", ["3", "/4"]), ("44", ["4", "/4"])):
        path = os.path.join(folder, "ts", name + ".txt")
        if os.path.exists(path):
            field = [[int(v) for v in l.split()] for l in open(path) if l.strip()]
            if not glyphs.learn_parts(field, parts, templates):
                print("could not learn time signature", name)
            samples.append(("ts/" + name, field, "".join(parts)))
    # Slider values of the Correct Pitch window (45 x 17 px dumps of the value).
    percent = [("pct_51", "51 %"), ("pct_100", "100 %")]
    # pct\NN.txt: the value NN % (collected by clicking along the slider and
    # labelling each picture with Windows OCR of the whole window).
    pct_dir = os.path.join(folder, "pct")
    if os.path.isdir(pct_dir):
        percent += [(os.path.join("pct", f[:-4]), f[:-4] + " %") for f in sorted(os.listdir(pct_dir))
                    if f.endswith(".txt")]
    for name, text in percent:
        path = os.path.join(folder, name + ".txt")
        if os.path.exists(path):
            field = [[int(v) for v in line.split()] for line in open(path) if line.strip()]
            if not glyphs.learn(field, text, templates):
                print("could not learn", name, "(touching letters; read by splitting)")
            samples.append((name, field, text))
    bad = [(n, t, glyphs.read(f, templates)) for n, f, t in samples if glyphs.read(f, templates) != t]
    print("chars:", "".join(sorted(templates)), "- misread:", bad)
    labels = learn_labels(folder)
    position = learn_position(folder)
    out = os.path.join(HERE, "..", "addon", "appModules", "melodyne", "glyphdata.py")
    with open(out, "w", encoding="utf-8") as f:
        f.write('"""Letters of Melodyne\'s small fonts, learnt by tools/build_glyphs.py."""\n\n')
        f.write("# The tool bar's values, slider values, ruler numbers.\n")
        f.write("TOOLBAR = ")
        f.write(pprint.pformat({k: v for k, v in sorted(templates.items())}, width=110))
        f.write("\n\n# The pitch names left of the notes (fainter: read with dark=50).\n")
        f.write("PITCH_NAMES = ")
        f.write(pprint.pformat({k: v for k, v in sorted(labels.items())}, width=110))
        f.write("\n\n# The Transport's Position display (larger: bar.beat.sixteenth).\n")
        f.write("POSITION = ")
        f.write(pprint.pformat({k: v for k, v in sorted(position.items())}, width=110))
        f.write("\n")
    print("wrote", out)


def learn_position(folder):
    """pos\\<bar.beat>.txt: the Position field (124 x 21 px, the add-on's
    field rectangle) after typing <bar.beat>; it shows <bar.beat>.1
    (2026-10-22)."""
    templates = {}
    pos_dir = os.path.join(folder, "pos")
    if not os.path.isdir(pos_dir):
        return templates
    samples = []
    for f in sorted(os.listdir(pos_dir)):
        if not f.endswith(".txt"):
            continue
        text = f[:-4] + ".1"
        field = [[int(v) for v in line.split()] for line in open(os.path.join(pos_dir, f)) if line.strip()]
        if not glyphs.learn(field, text, templates):
            print("could not learn position", text)
        samples.append((field, text))
    # Spaces are left out when the position is read (a narrow "1" stands apart).
    bad = [(t, glyphs.read(f, templates)) for f, t in samples
           if (glyphs.read(f, templates) or "").replace(" ", "") != t]
    print("position:", "".join(sorted(templates)), "- misread:", bad)
    return templates


# The pitch names of a D minor project (octave numbers on D), 2026-10-21:
# labels.txt is the column of names (36 px wide) from screen y 415 down.
LABEL_CYCLE = ["A", "Ab", "G", "Gb", "F", "E", "Eb", "D %d", "C#", "C", "B", "Bb"]


def learn_labels(folder):
    path = os.path.join(folder, "labels.txt")
    templates = {}
    if not os.path.exists(path):
        return templates
    lum = [[int(v) for v in line.split()] for line in open(path) if line.strip()]
    ink = glyphs.binarize(lum, 0, 50)
    lines = glyphs.bands(ink)[2:]          # the first two are cut off at the top
    names = []
    octave = 5
    while len(names) < len(lines):
        for name in LABEL_CYCLE:
            names.append(name % octave if "%d" in name else name)
        octave -= 1
    # labels2: an E minor song (sharps, octave numbers on E): the column
    # from screen y 424 and its names line by line in labels2.tsv.
    # labels3: the same song scrolled ("E 5" and "E 4").
    # labels9: a C major song with flats, 12 px rows (its "C" drawn half a
    # pixel further right: no octave was read, 2026-10-28), from "B" under
    # "C 4" down.
    names = names[:len(lines)]
    for extra in ("labels2", "labels3", "labels4", "labels5", "labels6", "labels7", "labels8", "labels9"):
        path2 = os.path.join(folder, extra + ".txt")
        if not os.path.exists(path2):
            continue
        lum2 = [[int(v) for v in line.split()] for line in open(path2) if line.strip()]
        ink2 = glyphs.binarize(lum2, 0, 50)
        names2 = [n.strip() for n in open(os.path.join(folder, extra + ".tsv")) if n.strip()]
        lines2 = glyphs.bands(ink2)[:len(names2)]
        # Learnt together with the first column: the rows of all, one list.
        offset = len(ink)
        ink = ink + ink2
        lines = lines + [(a + offset, z + offset) for a, z in lines2]
        names = names + names2[:len(lines2)]
    # Twice: names whose letters touch ("C#") are cut using letters learnt
    # from other names in the first pass.
    for _round in range(2):
        failed = []
        for (first, last), name in zip(lines, names):
            if not glyphs.learn_ink(ink[first:last + 1], name, templates):
                failed.append(name)
    if failed:
        print("labels not learnt:", failed)
    bad = [(n, glyphs._read_ink(ink[a:z + 1], templates, 6)) for (a, z), n in zip(lines, names)
           if glyphs._read_ink(ink[a:z + 1], templates, 6) != n]
    print("pitch names:", "".join(sorted(templates)), "- misread:", bad)
    return templates


if __name__ == "__main__":
    main(sys.argv[1])



