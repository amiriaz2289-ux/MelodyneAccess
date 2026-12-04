"""
Corrects OCR mistakes with Melodyne's own vocabulary, and says symbols properly
(no NVDA imports).

Windows OCR reads Melodyne's small text well but not perfectly: "Check for
Updates" came out as "Check for Lpdates", "Pitch labels:" as "tch labels:",
"user Interface" for "User Interface". Melodyne's interface text is a closed
vocabulary, so a near miss can safely be replaced by the real phrase:

  1. an exact phrase (ignoring case and punctuation) is returned as written;
  2. otherwise the closest known phrase is used if it is very similar;
  3. otherwise every word is checked against the known words the same way.

Phrases come from the pages that were read on the real program, from the native
menus (added at run time, see add_phrases) and from the common words in them.
"""

import difflib
import re

# Interface text seen on Melodyne 5.4.2.6 (Preferences pages, dialogs, tools).
PHRASES = [
    # Preferences pages
    "Shortcuts", "User Interface", "Recording", "Audio", "Check for Updates",
    # User Interface
    "Language:", "Pitch labels:", "Chord Symbols:", "Minor:", "Lower Case", "Look:",
    "Default tuning:", "Maximum undo levels:", "Show tooltips", "English", "Default",
    # Recording
    "Audio cache:", "Audio cache size:", "Audio file format:", "WAV",
    # Audio
    "Audio device:", "Sample rate:", "Buffer size:", "Ignore buffer underruns",
    "Master output:", "Default input:", "Samples", "Realtek ASIO",
    # Check for Updates
    "Check for updates:", "Automatically", "Check Now", "Version installed:",
    "This is the latest version", "Last check:",
    # Shortcut sets menu (Shortcuts page)
    "Melodyne 4", "Melodyne 5", "Pro Tools", "Logic Pro", "Studio One", "Cubase", "Open...", "Save...",
    # Values seen in the drop-downs (2026-10-20)
    "maj7", "omit5", "sus", "Lower Case", "Manually", "kHz", "Samples", "AIFF",
    # Dialogs
    "Welcome!", "Melodyne player", "Activate", "What you need to know now",
    "To the Quick Start guide", "Show this window when Melodyne opens", "Close",
    # Shortcuts page: categories
    "Transport Bar", "View Configuration", "File", "Note Assignment", "Tracks",
    "Select Notes", "Editing Tools", "Edit", "Editing Options", "Scale Settings",
    "Restore Original", "Add Random Deviations", "Tempo Editing", "Chord Editing",
    # Shortcuts page: actions seen
    "Select to the Left", "Select to the Right", "Select Upwards", "Select Downwards",
    "Extend Selection to the Left", "Extend Selection to the Right",
    "Extend Selection Upwards", "Extend Selection Downwards",
    "Formant Tool", "Amplitude Tool", "Fade Tool", "Sibilant Balance Tool",
    "Switch Timing Tools", "Time Tool", "Time Handle Tool", "Attack Speed Tool",
    "Switch Note Separation Tools", "Note Separation Tool", "Separation Type Tool",
    "Switch to Last-Used Tool", "Pitch Tool", "Pitch Modulation Tool", "Pitch Drift Tool",
    "Main Tool",
    "Undo All Changes", "Undo All Changes to Entire File", "Undo All Pitch Changes",
    "Pitch Centers", "Pitch Modulation", "Pitch Drift", "Formant Transitions",
    "Amplitude", "Amplitude Transitions", "Unmute All", "Timing", "Remove Time Handles",
    "Attack Speeds", "Discard Fades", "Sibilant Balance",
    "Pitch: Drastic", "Pitch: Moderate", "Pitch: Subtle",
    "Timing: Drastic", "Timing: Moderate", "Timing: Subtle",
    "Selection & Master Tuning", "Intervals & Degrees", "Scale Detective",
    "Show Pitch Curve", "Show Note Separations", "Show Tails", "Show Sibilants",
    "Show Blob Info",
    # Sound Editor menus (2026-11-10)
    "Reset All", "Reset Spectrum",
    # Menu bar
    "File", "Edit", "Algorithm", "Track", "Options", "Window", "Help", "Preferences",
]

# Misreadings too far from the phrase for the near match (normalised key ->
# phrase): "Reset All" read as "Reset AJI" in the Sound Editor's menu.
MISREADS = {"resetaji": "Reset All", "resetaii": "Reset All", "resetali": "Reset All"}

_extra = []          # phrases added at run time (native menu text)
_index = {}          # normalised phrase -> canonical phrase
_words = {}          # normalised word -> canonical word
_built_for = (-1, -1)

_NORM = re.compile(r"[^a-z0-9]+")
_CUTOFF_PHRASE = 0.82
_CUTOFF_WORD = 0.85


def _norm(text):
    return _NORM.sub("", text.lower())


def _pkey(text):
    """Index key of a phrase: letters and digits, plus a marker for a trailing colon
    (a label such as "Check for updates:" differs from a title "Check for Updates")."""
    return _norm(text) + (":" if text.rstrip().endswith(":") else "")


def add_phrases(phrases):
    """Adds interface text found at run time (e.g. every native menu entry)."""
    for phrase in phrases:
        phrase = phrase.strip()
        if phrase and phrase not in _extra:
            _extra.append(phrase)


def _build():
    global _built_for
    marker = (len(PHRASES), len(_extra))
    if marker == _built_for:
        return
    _index.clear()
    _words.clear()
    for phrase in PHRASES + _extra:
        _index.setdefault(_pkey(phrase), phrase)
        for word in re.findall(r"[A-Za-z]{3,}", phrase):
            _words.setdefault(_norm(word), word)
    _built_for = marker


def correct(text):
    """The text as Melodyne writes it, if it is a (slightly misread) known phrase."""
    stripped = text.strip()
    if not stripped:
        return text
    _build()
    key = _pkey(stripped)
    if not _norm(stripped):
        return text
    hit = _index.get(key) or MISREADS.get(key)
    if hit is not None:
        return hit
    if len(key) >= 5:
        near = difflib.get_close_matches(key, _index, n=1, cutoff=_CUTOFF_PHRASE)
        # Only a misreading of the same words: "D Minor" (a key in the main
        # window) is not the label "Minor:" (seen 2026-10-21).
        if near and len(_index[near[0]].split()) == len(stripped.split()):
            return _index[near[0]]
    return _correct_words(stripped)


_UNIT_WORDS = ("GB", "MB", "kHz", "Hz", "ms", "dB", "ct")


BUTTON_CAPTIONS = ["Check Now", "Close", "Cancel", "OK", "Apply", "Activate", "Melodyne player"]


def correct_caption(text):
    """A button caption read from its tiny face: matched loosely against the known captions.

    OCR of a 14 px high button reads "Check Now" as "Check t'40w"; the set of
    button captions is small, so a looser match is safe here.
    """
    key = _norm(text)
    if not key:
        return ""
    by_key = {_norm(c): c for c in BUTTON_CAPTIONS}
    if key in by_key:
        return by_key[key]
    near = difflib.get_close_matches(key, by_key, n=1, cutoff=0.62)
    return by_key[near[0]] if near else correct(text)


def _correct_words(text):
    """Word by word: unknown words close to a known word are replaced."""
    unit = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*([A-Za-z]{1,3})", text)
    if unit and unit.group(2) not in _UNIT_WORDS:
        # "10 Ga" -> "10 GB": the unit must start with the same letter.
        for candidate in _UNIT_WORDS:
            if candidate[0].lower() == unit.group(2)[0].lower() and len(candidate) == len(unit.group(2)):
                return "%s %s" % (unit.group(1), candidate)

    def fix(match):
        word = match.group(0)
        key = _norm(word)
        if len(key) < 4 or key in _words:
            return word
        if any(key.startswith(k) or k.startswith(key) for k in _words):
            return word   # a longer / shorter form of a known word (Sample - Samples)
        near = difflib.get_close_matches(key, _words, n=1, cutoff=_CUTOFF_WORD)
        return _words[near[0]] if near else word

    return re.sub(r"[A-Za-z]+", fix, text)

# ----------------------------------------------------------------------
# Speaking symbols
# ----------------------------------------------------------------------

_WHOLE = {
    "+/o/ø": "plus, circle, slashed circle",
    "...": "ellipsis",
    "…": "ellipsis",
}
_SYMBOLS = (
    ("ø", " slashed o "),
    ("♯", " sharp "),
    ("♭", " flat "),
    ("♮", " natural "),
    ("•", " "),
    ("·", " "),
    ("…", " ellipsis"),
    ("&", " and "),
)
_UNITS = (
    (r"(?<=\d)\s*kHz\b", " kilohertz"),
    (r"(?<=\d)\s*Hz\b", " hertz"),
    (r"(?<=\d)\s*GB\b", " gigabytes"),
    (r"(?<=\d)\s*MB\b", " megabytes"),
    (r"(?<=\d)\s*ms\b", " milliseconds"),
    (r"(?<=\d)\s*dB\b", " decibels"),
    (r"(?<=\d)\s*ct\b", " cents"),
    (r"(?<=\d)\s*%", " percent"),
)
_KEY = re.compile(r"\b(Ctrl|Shift|Alt|Cmd|Del)[-+]")
_KEY_WORDS = {"Ctrl": "Control", "Cmd": "Command", "Del": "Delete"}


def speakable(text):
    """The text with symbols and units written the way a screen reader should say them."""
    if text in _WHOLE:
        return _WHOLE[text]
    out = text
    for symbol, spoken in _SYMBOLS:
        out = out.replace(symbol, spoken)
    for pattern, spoken in _UNITS:
        out = re.sub(pattern, spoken, out)
    out = _KEY.sub(lambda m: _KEY_WORDS.get(m.group(1), m.group(1)) + " ", out)
    out = re.sub(r"(?<=[A-Za-z])-(?=[A-Z]\b)", " ", out)   # "Ctrl-L" -> "Control L"
    return re.sub(r"\s{2,}", " ", out).strip()

# Default shortcuts of Melodyne 5.4.2.6 as read from its own Shortcuts page.
# Windows OCR cannot read the short key names there ("F3" comes out as "Fl" or not
# at all), so they are only used when OCR found nothing, and are said as "default".
DEFAULT_SHORTCUTS = {
    "Main/Scroll/Zoom Tool": "F1",
    "Switch Pitch Tools": "F2",
    "Formant Tool": "F3",
    "Amplitude Tool": "F4",
    "Switch Timing Tools": "F5",
    "Switch Note Separation Tools": "F6",
    "Switch to Last-Used Tool": "Ctrl-L",
    "Select to the Left": "Left",
    "Select to the Right": "Right",
    "Select Upwards": "Up",
    "Select Downwards": "Down",
    "Extend Selection to the Left": "Shift-Left",
    "Extend Selection to the Right": "Shift-Right",
    "Extend Selection Upwards": "Shift-Up",
    "Extend Selection Downwards": "Shift-Down",
}


def default_shortcut(action):
    """The default key of an action, or ""."""
    return DEFAULT_SHORTCUTS.get(action, "")
