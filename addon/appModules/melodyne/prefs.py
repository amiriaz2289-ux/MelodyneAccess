"""
Catalogue of Melodyne's Preferences window (pure Python, no NVDA imports).

Melodyne draws Preferences itself, so Windows sees no controls in it. Every
control is listed here with its exact label, its kind and its rectangle
(x, y, width, height) in the window's client area at 96 DPI. The labels are
never read by OCR; only the values (what a drop-down shows, the text of a
field) are read from the screen.

Measured on Melodyne 5.4.2.006, 2026-10-20 (client area 380 x 373 at 96 DPI).
Drop-down items were copied from the opened lists on the same day.
"""

from collections import namedtuple

BUTTON = "button"
CHECKBOX = "checkbox"
COMBO = "combo"
EDIT = "edit"
TEXT = "text"

# For a check box, `rect` is the box itself.
# items: the entries of a drop-down, exactly as Melodyne lists them, where known
# (Windows OCR cannot read "日本語" and misreads "Español").
Spec = namedtuple("Spec", "kind label rect description menu items", defaults=("", False, ()))

WINDOW_TITLE = "Preferences"

# The page selector at the top of every page.
PAGE_SELECTOR = Spec("tabs", "Preferences pages", (10, 11, 359, 18))

PAGES = (
    ("Shortcuts", (
        Spec(EDIT, "Search commands", (10, 51, 215, 17)),
        Spec("keyfield", "Search by key", (237, 51, 110, 17), "Enter, then press a key"),
        Spec(BUTTON, "Shortcut sets", (353, 52, 16, 16), menu=True),
        Spec("tree", "Commands", (10, 80, 352, 285)),
    )),
    ("User Interface", (
        Spec(COMBO, "Language", (150, 50, 219, 17),
             items=("English", "Deutsch", "Français", "Español", "日本語")),
        Spec(COMBO, "Pitch labels", (150, 72, 219, 17), items=("English", "Latin", "German")),
        Spec(COMBO, "Chord symbols, major seventh", (150, 94, 52, 17), items=("maj7", "Δ7")),
        Spec(COMBO, "Chord symbols, augmented and diminished", (203, 94, 59, 17),
             items=("aug/dim", "+/o/ø")),
        Spec(COMBO, "Chord symbols, omitted notes", (264, 94, 51, 17), items=("omit5", "no5", "5/")),
        Spec(COMBO, "Chord symbols, suspended", (317, 94, 52, 17), items=("sus", "sus4")),
        Spec(COMBO, "Minor", (204, 116, 59, 17), items=("−", "m")),
        Spec(CHECKBOX, "Lower Case", (268, 119, 11, 11)),
        Spec(COMBO, "Look", (150, 138, 219, 17),
             items=("Default", "Dimmed", "High Contrast 1", "High Contrast 2")),
        Spec(EDIT, "Default tuning", (150, 160, 79, 17)),
        Spec(COMBO, "Maximum undo levels", (150, 182, 79, 17), items=("10", "25", "50", "100")),
        Spec(CHECKBOX, "Show tooltips", (150, 207, 12, 12)),
    )),
    ("Recording", (
        Spec(TEXT, "Audio cache", (150, 50, 219, 17)),
        Spec(EDIT, "Audio cache size", (150, 72, 79, 17)),
        Spec(COMBO, "Audio file format", (150, 94, 219, 17)),
    )),
    ("Audio", (
        Spec(COMBO, "Audio device", (150, 50, 196, 17)),
        Spec(BUTTON, "Audio device settings", (352, 50, 17, 17)),
        Spec(COMBO, "Sample rate", (150, 73, 219, 17)),
        Spec(COMBO, "Buffer size", (150, 96, 219, 17)),
        Spec(CHECKBOX, "Ignore buffer underruns", (151, 121, 11, 11)),
        Spec(COMBO, "Master output", (150, 167, 79, 17)),
        Spec(COMBO, "Default input", (150, 190, 79, 17)),
    )),
    ("Check for Updates", (
        Spec(COMBO, "Check for updates", (150, 50, 124, 17)),
        Spec(BUTTON, "Check Now", (280, 50, 89, 17)),
        Spec(TEXT, "Version installed", (150, 73, 219, 17)),
        Spec(TEXT, "Last check", (150, 96, 219, 17)),
    )),
)

PAGE_NAMES = tuple(name for name, _specs in PAGES)

# A label only one page shows. Windows OCR reads these long labels reliably,
# but often not a lone short page name such as "Audio" in the page selector
# (seen 2026-10-20), so the page is recognised from what it shows.
PAGE_MARKERS = (
    ("language", "User Interface"),
    ("pitch labels", "User Interface"),
    ("audio cache", "Recording"),
    ("audio file format", "Recording"),
    ("audio device", "Audio"),
    ("buffer size", "Audio"),
    ("version installed", "Check for Updates"),
    ("last check", "Check for Updates"),
    ("transport bar", "Shortcuts"),
    ("view configuration", "Shortcuts"),
    ("editing tools", "Shortcuts"),
)


def page_from_content(text):
    """The page whose own labels appear in the (lower-case) OCR text, or None."""
    for marker, page in PAGE_MARKERS:
        if marker in text:
            return page
    return None


def page_specs(name):
    for page, specs in PAGES:
        if page == name:
            return specs
    return ()


def match_page(text):
    """The page name OCR read in the selector (tolerant to small misreadings), or None."""
    import difflib

    key = "".join(ch for ch in text.lower() if ch.isalnum())
    if not key:
        return None
    names = {"".join(ch for ch in n.lower() if ch.isalnum()): n for n in PAGE_NAMES}
    if key in names:
        return names[key]
    near = difflib.get_close_matches(key, names, n=1, cutoff=0.6)
    return names[near[0]] if near else None


def to_screen(rect, origin, scale=1.0):
    """A catalogue rectangle in screen pixels, for a client area at `origin`."""
    x, y, w, h = rect
    return (
        origin[0] + int(round(x * scale)),
        origin[1] + int(round(y * scale)),
        max(1, int(round(w * scale))),
        max(1, int(round(h * scale))),
    )
