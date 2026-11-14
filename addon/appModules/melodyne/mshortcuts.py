"""Melodyne's keyboard shortcuts, as its settings file holds them.

The add-on sends Melodyne's own shortcuts for some of its keys: Ctrl+Shift+
arrows (fine moves: cents, nudges) and Ctrl+Alt+Left / Right (Zoom Out / In
Horizontally, for Alt+Z). Melodyne's factory set has no key for the zoom, and
Ctrl+Alt+arrows there are fine moves - an edit, not a zoom; Melodyne 5.4.1 also
lacked the Ctrl+Shift ones (cents did nothing on a friend's PC, 2026-10-29).

So the set the add-on was tested with (shortcutset.py) is written into
Melodyne's settings file - only while Melodyne is closed (it writes the file
when it quits), only over the factory set (a set of the user's own is left as
it is), and after a copy of the file is kept next to it.

The set is a GNBKVA archive (zlib inside): each shortcut is a GNEvent whose
last number is the key - high byte 1/2/4/8 Left/Right/Up/Down, low bits 0x02
Ctrl, 0x04 Shift, 0x08 Alt - followed in order by the command names.
"""

import base64
import os
import re
import shutil
import struct
import zlib

from logHandler import log

from . import devlog, shortcutset, winapi

CTRL, SHIFT, ALT = 0x02, 0x04, 0x08
LEFT, RIGHT, UP, DOWN = 0x100, 0x200, 0x400, 0x800

# What the add-on needs: command -> key code.
NEEDED = {
    "handleMoveUpFine": UP | CTRL | SHIFT,
    "handleMoveDownFine": DOWN | CTRL | SHIFT,
    "handleZoomInHorizontally": RIGHT | CTRL | ALT,
    "handleZoomOutHorizontally": LEFT | CTRL | ALT,
}

_EVENT = re.compile(rb"\x24\x00\x00\x00.\x00\x00\x00\xff\xff\xff\xff\x00\x00\x00\x00(.{4})(.{4})(.{4})(.{4})", re.S)
_NAME = re.compile(rb"(handle[A-Za-z0-9]+)\x00|((?:h\x00a\x00n\x00d\x00l\x00e\x00)(?:[A-Za-z0-9]\x00)+)\x00\x00")


def settings_path():
    return os.path.join(os.environ.get("APPDATA", ""), "Celemony Software GmbH", "com.celemony.melodyne.plist")


def _read():
    try:
        with open(settings_path(), encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def _blob(text, key):
    m = re.search(r"<key>%s</key>\s*<data>([^<]+)</data>" % re.escape(key), text or "")
    return m.group(1) if m else None


def bindings(b64):
    """{command: set of key codes} of a stored set (special keys only)."""
    raw = base64.b64decode("".join(b64.split()))
    data = zlib.decompress(raw[raw.find(b"x^"):])
    events = [tuple(struct.unpack("<I", g)[0] for g in m.groups()) for m in _EVENT.finditer(data)]
    names = [m.group(1).decode() if m.group(1) else m.group(2).decode("utf-16le") for m in _NAME.finditer(data)]
    out = {}
    for (seq, _a, _b, code), name in zip(events, names):
        if seq == 0xFFFFFFFF:
            out.setdefault(name, set()).add(code)
    return out


def state():
    """"ready" (the set has what the add-on needs), "factory" (Melodyne's
    own set: to be written), "own" (a set of the user's without it), or
    "unknown" (no settings file)."""
    text = _read()
    if text is None:
        return "unknown"
    b64 = _blob(text, "GNShortCuts5")
    if b64 is None:
        return "factory"
    try:
        found = bindings(b64)
    except Exception:
        log.debugWarning("Melodyne Access: Melodyne's shortcut set not read", exc_info=True)
        return "own"
    ok = all(code in found.get(cmd, ()) for cmd, code in NEEDED.items())
    return "ready" if ok else "own"


# Melodyne's other settings as on the PC it was all tested on, put in with the
# shortcuts (once, over a factory set): the export as one file (a file for
# each track wrote the tempo apart, "voctest.tempo.mid", and the bars were
# wrong, 2026-10-29) and the notes drawn with their separations.
SETTINGS = (("Selected Export Type", "integer", 0), ("showsNoteSeparations", "bool", True))


def _with_setting(text, key, kind, value):
    if kind == "integer":
        new = "<integer>%d</integer>" % value
        pattern = r"(<key>%s</key>\s*)<integer>-?\d+</integer>" % re.escape(key)
    elif kind == "real":
        new = "<real>%f</real>" % value
        pattern = r"(<key>%s</key>\s*)<real>[-0-9.eE+]+</real>" % re.escape(key)
    else:
        new = "<true/>" if value else "<false/>"
        pattern = r"(<key>%s</key>\s*)<(?:true|false)/>" % re.escape(key)
    if re.search(pattern, text):
        return re.sub(pattern, lambda m: m.group(1) + new, text, count=1)
    end = text.rfind("</dict>")
    return text[:end] + "\t<key>%s</key>\n\t%s\n" % (key, new) + text[end:]


# Melodyne's layout as on the tested PC (after a friend's had the Inspector and
# the Sound Editor hidden, and the editor's scroll bar sat elsewhere,
# 2026-10-29): the Inspector at the left shown, the Sound Editor under the
# notes shown - always, put back whenever Melodyne closes (asked so).
LAYOUT = (("MDPrefsLeftInspectorPosKey", "integer", 0), ("MDPrefsSpectrumShaperVisibleKey", "bool", True))


def install_layout():
    """The layout of LAYOUT written into Melodyne's settings while it is
    closed, if it differs; True if it is so now."""
    from . import options
    if melodyne_running():
        return False
    text = _read()
    if text is None or text.rfind("</dict>") < 0:
        return False
    before = text
    for key, kind, value in LAYOUT:
        text = _with_setting(text, key, kind, value)
    if options.get("note_monitoring"):
        # Note monitoring on from Melodyne's first start (Options > Note
        # Editor > Monitor When Editing Blobs; kept on while it runs too,
        # monitoring.py).
        text = _with_setting(text, "blobMonitoringKey", "bool", True)
    text = _realtek_rate(text)
    if text == before:
        return True                       # as it should be already
    path = settings_path()
    try:
        backup = path + ".before-melodyne-access"
        if not os.path.exists(backup):
            shutil.copyfile(path, backup)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    except OSError:
        log.error("Melodyne Access: Melodyne's layout not written", exc_info=True)
        return False
    options.put("melodyne_layout_set", True)
    devlog.trace("layout: the Inspector and the Sound Editor shown, as tested")
    return True


def windows_playback_rate():
    """The sample rate Windows plays at (its active playback devices, the most
    common one), or None."""
    try:
        import winreg
        base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render"
        rates = {}
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
            i = 0
            while True:
                try:
                    guid = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(root, guid) as dev:
                        if winreg.QueryValueEx(dev, "DeviceState")[0] != 1:      # active only
                            continue
                    with winreg.OpenKey(root, guid + r"\Properties") as props:
                        fmt = winreg.QueryValueEx(props, "{f19f064d-082c-4e27-bc73-6882a1bb8e4c},0")[0]
                except OSError:
                    continue
                if isinstance(fmt, bytes) and len(fmt) >= 16:
                    # A header of 8 bytes, then WAVEFORMATEX: its rate at 4.
                    rate = int.from_bytes(fmt[12:16], "little")
                    if 8000 <= rate <= 192000:
                        rates[rate] = rates.get(rate, 0) + 1
        return max(rates, key=rates.get) if rates else None
    except Exception:
        return None


def windows_inputs(maker="realtek"):
    """Names of Windows' active recording devices of that maker, with their
    channel count: [("Microphone Array", 2)] - what an ASIO driver of the same
    maker offers as inputs 1, 2 ..."""
    out = []
    try:
        import winreg
        base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
            i = 0
            while True:
                try:
                    guid = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(root, guid) as dev:
                        if winreg.QueryValueEx(dev, "DeviceState")[0] != 1:
                            continue
                    with winreg.OpenKey(root, guid + r"\Properties") as props:
                        name = winreg.QueryValueEx(props, "{a45c254e-df1c-4efd-8020-67d146a850e0},2")[0]
                        card = winreg.QueryValueEx(props, "{b3f8fa53-0004-438e-9003-51a46e139bfc},6")[0]
                        try:
                            fmt = winreg.QueryValueEx(props, "{f19f064d-082c-4e27-bc73-6882a1bb8e4c},0")[0]
                            channels = int.from_bytes(fmt[10:12], "little")
                        except OSError:
                            channels = 0
                except OSError:
                    continue
                if maker in str(card).lower():
                    out.append((str(name), channels))
    except Exception:
        pass
    return out


def _realtek_rate(text):
    """With Realtek ASIO, Melodyne's sample rate set to the one Windows plays
    at: at 44.1 kHz against Windows' 48 kHz the file did not play
    (2026-11-11; other users report the same with this driver). Other
    devices are left as they are."""
    m = re.search(r"<key>GNDefaultAudioDeviceName</key>\s*<string>([^<]*)</string>", text)
    if not m or not m.group(1).strip().lower().startswith("realtek asio"):
        return text
    rate = windows_playback_rate() or 48000
    m = re.search(r"<key>GNDefaultAudioSampleRate</key>\s*<real>([-0-9.eE+]+)</real>", text)
    try:
        if m and abs(float(m.group(1)) - rate) < 1:
            return text
    except ValueError:
        pass
    devlog.trace("audio: Realtek ASIO sample rate set to %d (as Windows plays)" % rate)
    return _with_setting(text, "GNDefaultAudioSampleRate", "real", rate)


def melodyne_running():
    return bool(winapi.find_window("GNApplication") or winapi.find_window("GNWindowDoc"))


def install():
    """Writes the add-on's set over Melodyne's factory set while Melodyne is
    closed. Returns the state after it ("ready" when written or already so)."""
    now = state()
    if now != "factory" or melodyne_running():
        return now
    path = settings_path()
    text = _read()
    end = text.rfind("</dict>")
    if end < 0:
        return now
    data = "".join(shortcutset.SET)
    insert = ("\t<key>GNShortCutsTitle</key>\n\t<string>%s</string>\n"
              "\t<key>GNShortCuts5</key>\n\t<data>%s</data>\n"
              "\t<key>GNNotEditedKeySequences</key>\n\t<data>%s</data>\n") % (shortcutset.TITLE, data, data)
    text = text[:end] + insert + text[end:]
    for key, kind, value in SETTINGS:
        text = _with_setting(text, key, kind, value)
    try:
        backup = path + ".before-melodyne-access"
        if not os.path.exists(backup):
            shutil.copyfile(path, backup)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    except OSError:
        log.error("Melodyne Access: Melodyne's shortcuts not written", exc_info=True)
        return now
    devlog.trace("shortcuts: the add-on's set written into Melodyne's settings")
    return state()
