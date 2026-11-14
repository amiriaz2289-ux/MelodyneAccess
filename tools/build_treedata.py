"""Builds addon/appModules/melodyne/treedata.py: the fingerprints of the rows
of Preferences > Shortcuts (screen.list_rows), named.

Input: a picture of the whole list, every category open, made by scrolling
it and joining the pages (raw BGRA, 360 px wide, column 0 = the client's left
edge; Melodyne 5.4.2.006, 96 DPI, Default look, "Melodyne 5" shortcut set).

    python tools/build_treedata.py <all.bin>
"""

import importlib.util
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "addon", "appModules", "melodyne")
pkg = types.ModuleType("mp")
pkg.__path__ = [PKG]
sys.modules["mp"] = pkg
for name in ("catalog", "lexicon", "screen"):
    spec = importlib.util.spec_from_file_location("mp." + name, os.path.join(PKG, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mp." + name] = mod
    spec.loader.exec_module(mod)
screen = sys.modules["mp.screen"]

NAME_X, KEY_X = 22, 234

# The list as shown, in order: a category, then its commands with their keys.
TREE = [
    ("Transport Bar", [("Pause", "Space Bar"), ("Stop", "0 (Num)"), ("Start", "Return (Num)"),
                       ("Record", "* (Num)"), ("Toggle Cycle Mode", "/ (Num)"), ("Toggle Click", "M"),
                       ("Playback Selection", "Alt-Space Bar"), ("Set Cycle to Selection", "Shift-/ (Num)")]),
    ("View Configuration", [("Show Tracks", ""), ("Show Note Editor", ""), ("Show Sound Editor", ""),
                            ("Show Chords", "Ctrl-Shift-C"), ("Show Keys", "Ctrl-Shift-K"),
                            ("Open Tempo Editor in Edit Mode", ""), ("Open Tempo Editor in Assign Mode", "Ctrl-Shift-T"),
                            ("Show Info Pane Left", ""), ("Show Info Pane Right", ""), ("Show Info Pane Top Right", ""),
                            ("Show Info Pane Bottom Right", ""), ("Auto-Scroll Tracks", ""), ("Auto-Scroll Note Editor", "F"),
                            ("Zoom In", "Ctrl-Alt-+"), ("Zoom Out", "Ctrl-Alt--"),
                            ("Zoom In Horizontally", "Ctrl-Alt-Right"), ("Zoom Out Horizontally", "Ctrl-Alt-Left"),
                            ("Zoom In Vertically", "Ctrl-Alt-Up"), ("Zoom Out Vertically", "Ctrl-Alt-Down")]),
    ("File", [("New", "Ctrl-N"), ("Open...", "Ctrl-O"), ("Close", "Ctrl-W"), ("Save", "Ctrl-S"),
              ("Save As...", "Ctrl-Shift-S"), ("Save and Replace Audio", ""), ("Revert to Saved", ""),
              ("Export ...", "Ctrl-E"), ("Import Audio...", "Ctrl-Shift-I"), ("Quit", "")]),
    ("Note Assignment", [("Note Assignment Mode", "Ctrl-Shift-N"), ("Toggle Preview Synthesizer", ""),
                         ("Reseparate Notes a...arting-Point Lines", "Alt-S"),
                         ("Paste Attack at Cursor and Split Note", "Ctrl-Alt-S"), ("Activation Tool", ""),
                         ("Note Separation Tool", ""), ("Starting Point Tool", ""), ("Energy Share Tool", ""),
                         ("Sibilant Range Tool", "")]),
    ("Tracks", [("New Track", "Ctrl-Alt-N"), ("Duplicate Track", "Alt-Shift-D"), ("Delete Track", ""),
                ("Merge Tracks", ""), ("Split Track by Source Files", ""), ("Split Track by Selection", ""),
                ("Clear Mute Buttons", "Ctrl-Shift-M"), ("Clear Solo Buttons", "Ctrl-Shift-S"),
                ("Clear Record-Enable Buttons", "Alt-R"), ("Clear Track-Reference Buttons", "Ctrl-Shift-R"),
                ("Clear Track-Editing Buttons", "Ctrl-Shift-E"), ("Toggle Reference S...f Selected Tracks", ""),
                ("Toggle Edit Status of Selected Tracks", ""), ("Toggle Muting of Selected Tracks", ""),
                ("Toggle Soloing of Selected Tracks", ""), ("Toggle Record-Ena...f Selected Tracks", "")]),
    ("Select Notes", [("Select to the Left", "Left"), ("Select to the Right", "Right"), ("Select Upwards", "Up"),
                      ("Select Downwards", "Down"), ("Extend Selection to the Left", "Shift-Left"),
                      ("Extend Selection to the Right", "Shift-Right"), ("Extend Selection Upwards", "Shift-Up"),
                      ("Extend Selection Downwards", "Shift-Down"), ("Restore Last Selection", "Alt-L"),
                      ("Invert Note Selection", "I"), ("Select Following Notes", "Shift-F"), ("Select Same Note", ""),
                      ("Select Same Note in All Octaves", ""), ("Select Fifth in All Octaves", ""),
                      ("Select Same Beat in All Bars", "Shift-P"), ("Select Notes Between Locators", ""),
                      ("Rotate and Select Hidden Notes", "Shift-H")]),
    ("Editing Tools", [("Main/Scroll/Zoom Tool", "1"), ("Main Tool", ""), ("Scroll Tool", ""), ("Zoom Tool", ""),
                       ("Switch Pitch Tools", "2"), ("Pitch Tool", ""), ("Pitch Modulation Tool", ""),
                       ("Pitch Drift Tool", ""), ("Formant Tool", "3"), ("Formant Tool", ""), ("Amplitude Tool", "4"),
                       ("Amplitude Tool", ""), ("Fade Tool", ""), ("Sibilant Balance Tool", ""),
                       ("Switch Timing Tools", "5"), ("Time Tool", ""), ("Time Handle Tool", ""),
                       ("Attack Speed Tool", ""), ("Switch Note Separation Tools", "6"), ("Note Separation Tool", ""),
                       ("Separation Type Tool", ""), ("Switch to Last-Used Tool", "L")]),
    ("Edit", [("Repeat Last Menu Action", ""), ("Undo", "Ctrl-Z"), ("Redo", "Ctrl-Shift-Z"),
              ("Redo (alternative)", "Ctrl-Y"), ("Cut", "Ctrl-X"), ("Copy", "Ctrl-C"), ("Paste", "Ctrl-V"),
              ("Delete", "Backspace"), ("Delete (alternative)", "Delete"), ("Select All", "Ctrl-A"),
              ("Move Left", "Ctrl-Left"), ("Move Right", "Ctrl-Right"), ("Move Up", "Ctrl-Up"),
              ("Move Down", "Ctrl-Down"), ("Nudge Left", "Ctrl-Shift-Left"), ("Nudge Right", "Ctrl-Shift-Right"),
              ("Nudge Up", "Ctrl-Shift-Up"), ("Nudge Down", "Ctrl-Shift-Down"), ("Correct Pitch", "P"),
              ("Quantize Time", "Q"), ("Note Leveling", "N"), ("Separate Note", "S"), ("Merge Note", ""),
              ("Separate Notes as Trills", "T"), ("Begin Editing Text", "Return"),
              ("Copy Song Data To Note Assignment...", ""), ("Copy Note Assignment Data to Song...", "")]),
    ("Editing Options", [("Show Pitch Curve", ""), ("Show Note Separations", ""), ("Show Tails", ""),
                         ("Show Sibilants", ""), ("Show Blob Info", ""), ("Show Intended Notes", ""),
                         ("Highlight Notes During Playback", ""), ("Highlight Track Affiliation", ""),
                         ("Monitor When Editing Blobs", "A"), ("Activate/Deactivate Time Grid", ""),
                         ("Spread Unison Tracks", "")]),
    ("Scale Settings", [("Selection & Master Tuning", ""), ("Intervals & Degrees", ""), ("Scale Detective", "")]),
    ("Restore Original", [("Undo All Changes", "Shift-0 (Num)"), ("Undo All Changes to Entire File", ""),
                          ("Undo All Pitch Changes", ""), ("Pitch Centers", ""), ("Pitch Modulation", ""),
                          ("Pitch Drift", ""), ("Pitch Transitions", ""), ("Formants", ""),
                          ("Formant Transitions", ""), ("Amplitude", ""), ("Amplitude Transitions", ""),
                          ("Unmute All", ""), ("Timing", ""), ("Remove Time Handles", ""), ("Attack Speeds", ""),
                          ("Discard Fades", ""), ("Sibilant Balance", "")]),
    ("Add Random Deviations", [("Pitch: Drastic", ""), ("Pitch: Moderate", ""), ("Pitch: Subtle", ""),
                               ("Timing: Drastic", ""), ("Timing: Moderate", ""), ("Timing: Subtle", "")]),
    ("Tempo Editing", [("Smooth Tempo Over Several Beats", ""), ("Smooth Tempo Over Several Bars", ""),
                       ("Smooth Tempo Between Beats", ""), ("Create Linear Tempo Progression", ""),
                       ("Make Tempo Constant", ""), ("Set Bar 1 to Start of File", ""),
                       ("Detect Tempo of S...ith Current Tempo", ""), ("Detect Tempo of Selection", ""),
                       ("Import Tempo...", "")]),
    ("Chord Editing", [("Analyze Chords", "Alt-C")]),
]


def main(path):
    raw = open(path, "rb").read()
    width = 360
    height = len(raw) // (width * 4)
    lum = [[(299 * raw[o + 2] + 587 * raw[o + 1] + 114 * raw[o]) // 1000
            for o in range(y * width * 4, (y + 1) * width * 4, 4)] for y in range(height)]
    rows = screen.list_rows(lum, NAME_X, KEY_X)
    labels = []
    for category, commands in TREE:
        labels.append((1, category, ""))
        labels += [(2, name, key) for name, key in commands]
    # The capture starts with the first category at its very top: its row is cut.
    if len(rows) == len(labels) - 1:
        labels = labels[1:]
    if len(rows) != len(labels):
        sys.exit("%d rows seen, %d expected" % (len(rows), len(labels)))
    names, keys = {}, {}
    for (top, left, name_print, key_print), (level, name, key) in zip(rows, labels):
        if (left < 35) != (level == 1):
            sys.exit("level differs at %s (left %d)" % (name, left))
        if names.get(name_print, name) != name:
            sys.exit("two names, one print: %s / %s" % (names[name_print], name))
        names[name_print] = name
        if key:
            if keys.get(key_print, key) != key:
                sys.exit("two keys, one print: %s / %s" % (keys[key_print], key))
            keys[key_print] = key
        elif key_print:
            sys.exit("ink in the key column of %s" % name)
    out = os.path.join(PKG, "treedata.py")
    with open(out, "w", encoding="utf-8") as f:
        f.write('"""Generated by tools/build_treedata.py - do not edit.\n\n'
                'Fingerprints (screen.list_rows) of the rows of Preferences > Shortcuts,\n'
                'Melodyne 5.4.2, 96 DPI, Default look."""\n\n')
        f.write("NAMES = {\n")
        for k in sorted(names):
            f.write("    %r: %r,\n" % (k, names[k]))
        f.write("}\n\nKEYS = {\n")
        for k in sorted(keys):
            f.write("    %r: %r,\n" % (k, keys[k]))
        f.write("}\n")
    print("%d rows, %d names, %d keys -> %s" % (len(rows), len(names), len(keys), out))


if __name__ == "__main__":
    main(sys.argv[1])
