"""
Exact values from Melodyne's own settings file (no NVDA imports).

Melodyne keeps some preferences in
%APPDATA%\\Celemony Software GmbH\\com.celemony.melodyne.plist (an XML plist).
Where a value is there, it is exact - better than reading it from the screen,
where Melodyne may also shorten it ("C:\\Users\\(name)\\App...melodyne\\Separations").
"""

import os
import xml.etree.ElementTree as ET

PLIST = os.path.join(os.environ.get("APPDATA", ""), "Celemony Software GmbH", "com.celemony.melodyne.plist")

# What the Preferences window showed in this session: Melodyne writes the file
# only when it quits (the audio device was changed to Realtek ASIO and the
# file still said DirectX, 2026-11-11).
LIVE = {}


def audio_device():
    """The audio device Melodyne uses: as last seen in its Preferences, else
    from the settings file ("" if unknown)."""
    if LIVE.get("audio_device"):
        return LIVE["audio_device"]
    try:
        import re
        text = open(PLIST, encoding="utf-8", errors="replace").read()
        m = re.search(r"<key>GNDefaultAudioDeviceName</key>\s*<string>([^<]*)</string>", text)
        return m.group(1) if m else ""
    except Exception:
        return ""


def read(key, path=PLIST):
    """The value stored under a top-level key (str, int, float or bool), or None."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    top = root.find("dict")
    if top is None:
        return None
    children = list(top)
    for i, child in enumerate(children[:-1]):
        if child.tag == "key" and child.text == key:
            value = children[i + 1]
            if value.tag == "string":
                return value.text or ""
            if value.tag == "integer":
                return int(value.text)
            if value.tag == "real":
                return float(value.text)
            if value.tag in ("true", "false"):
                return value.tag == "true"
            return None
    return None


def saved_at(path=PLIST):
    """When Melodyne last wrote the file (it does so as soon as a preference
    changes - seen 2026-10-21: the file's time is the moment Enter was pressed)."""
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def audio_cache_size(path=PLIST):
    """"10 GB" as Melodyne shows it, or "". Windows OCR cannot read a short
    value such as "0 GB" even from a clean 3x picture (tried 2026-10-21)."""
    value = read("audioSourceSeparationCacheMaxSize", path)
    return "%d GB" % value if isinstance(value, int) and not isinstance(value, bool) else ""


def default_tuning(path=PLIST):
    """"440.0 Hz" as Melodyne shows it, or ""."""
    value = read("scalePitchSystemDefaultTuning", path)
    return "%.1f Hz" % value if isinstance(value, (int, float)) and not isinstance(value, bool) else ""


def recent_files(path=PLIST):
    """The files Melodyne opened last (RecentlyOpenedPosixPaths), Windows
    paths, newest first."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return []
    top = root.find("dict")
    children = list(top) if top is not None else []
    for i, child in enumerate(children[:-1]):
        if child.tag == "key" and child.text == "RecentlyOpenedPosixPaths" and children[i + 1].tag == "array":
            return [(s.text or "").replace("/", "\\") for s in children[i + 1] if s.tag == "string" and s.text]
    return []


def file_for_track(name, paths):
    """The file a track was made from: Melodyne names a track after its file
    (without the extension) and shortens a long name in the middle ("Amir
    Tataloo...Alo 3 [320]" for "Amir Tataloo - Alo 3 [320].mp3", 2026-10-22).
    None unless exactly one file fits."""
    import difflib

    def norm(text):
        # Letters and digits only, with what OCR mixes up taken as one: "0"
        # and "o", "1", "l" and "i"; brackets dropped ("kOEgiaOuT2c)" for
        # "kOEgia0uT2c]", 2026-11-08).
        text = "".join(c for c in text.lower() if c.isalnum())
        return text.replace("0", "o").replace("1", "i").replace("l", "i")

    name = name.strip()
    head, sep, tail = name.partition("...")
    found = []
    for p in paths:
        base = os.path.splitext(os.path.basename(p))[0]
        if sep:
            b = norm(base)
            h, t = norm(head), norm(tail)
            # OCR may misread a letter of the name, or lose the first ones
            # ("ir T...Roo To" for "Amir T...Roo To"; "Eilis..." for "Billie
            # Eilis...", 2026-11-08): the ends must be close.
            head_ok = not h or any(difflib.SequenceMatcher(None, b[o:o + len(h)], h).ratio() >= 0.85
                                   for o in range(0, 9))
            ok = (head_ok and len(h) + len(t) >= 6 and
                  difflib.SequenceMatcher(None, b[-len(t):] if t else "", t).ratio() >= 0.85)
        else:
            ok = difflib.SequenceMatcher(None, norm(base), norm(name)).ratio() >= 0.9
        if ok and p not in found:
            found.append(p)
    return found[0] if len(found) == 1 else None


def audio_cache_folder(path=PLIST):
    """The audio cache folder, written the Windows way, or ""."""
    value = read("separationCachePosixPath", path)
    return value.replace("/", "\\") if isinstance(value, str) else ""
