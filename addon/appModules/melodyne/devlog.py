"""
The troubleshooting log (NVDA menu > Preferences > Settings > Melodyne Access).

Off unless switched on there (or, for the developer, with a file named
"enabled" in <NVDA config>\\melodyneAccess-debug, as before).

  trace.log   what the add-on does (keys, what it reads on the screen, the
              clicks it makes, what it decides).
  speech.log  what NVDA says in Melodyne - only speech of the add-on and of
              Melodyne's own controls, so notifications of other programs
              (chats, a game, mail) are not recorded.
  pictures\\  small pictures of Melodyne's screen where something could not
              be read (at most the last 40).

Every line carries its date and time; each file is kept under MAX_BYTES (the
older half goes to name.1.log), so the folder stays a few megabytes at most.
"Create a report" (in the settings) puts it all, with the versions of NVDA,
Melodyne, the add-on and Windows, into one zip to send.
"""

import os
import time

from logHandler import log

from . import winapi

MAX_BYTES = 2 * 1024 * 1024      # each log; the one before is kept as name.1.log
SPEECH_AFTER = 4.0               # s after a key in Melodyne in which speech is logged

_state = {"pid": 0, "pids": set(), "dir": None, "registered": False, "key_at": 0.0, "session": False}


def _legacy_folder():
    """The developer's folder in NVDA's configuration (also the test channel's)."""
    try:
        import globalVars
        return os.path.join(globalVars.appArgs.configPath, "melodyneAccess-debug")
    except Exception:
        return None


_folder = _legacy_folder          # (kept: remotetest and older code call it)


def default_folder():
    return os.path.join(os.path.expanduser("~"), "Documents", "Melodyne Access logs")


def folder():
    """Where the log goes now: the folder chosen in the settings, else the
    developer's folder if its "enabled" file is there, else Documents."""
    try:
        from . import options
        chosen = (options.get("debug_folder") or "").strip()
    except Exception:
        chosen = ""
    if chosen:
        return chosen
    legacy = _legacy_folder()
    if legacy and os.path.exists(os.path.join(legacy, "enabled")):
        return legacy
    return default_folder()


def enabled():
    try:
        from . import options
        if options.get("debug_log"):
            return True
    except Exception:
        pass
    legacy = _legacy_folder()
    return bool(legacy) and os.path.exists(os.path.join(legacy, "enabled"))


def _dir():
    path = folder()
    if _state["dir"] != path:
        _state["dir"] = path
        _state["session"] = False
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        return None
    return path


def _rotate(path):
    try:
        if os.path.getsize(path) > MAX_BYTES:
            old = path[:-4] + ".1.log"
            if os.path.exists(old):
                os.remove(old)
            os.replace(path, old)
            if path.endswith("trace.log"):
                _state["session"] = False     # (the versions at the top of the new file too)
    except OSError:
        pass


def _write(name, text, header=False):
    if not enabled():
        return
    base = _dir()
    if not base:
        return
    try:
        path = os.path.join(base, name)
        _rotate(path)
        if not header and not _state["session"]:
            # Once a session, and at the top of each new trace file: what is
            # running. (Set after the header: its own write may start a new
            # file, which twice wrote it, 2026-11-14.)
            _write("trace.log", "=== session: %s" % versions(), header=True)
            _state["session"] = True
        now = time.time()
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s.%03d  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
                                       int(now * 1000) % 1000, text))
    except Exception:
        pass


def trace(text):
    _write("trace.log", text)


def key_pressed():
    """A key in Melodyne: the speech that follows is Melodyne's (logged)."""
    _state["key_at"] = time.time()


def picture(why, left, top, width, height):
    """A picture of the screen region next to trace.log, when something could
    not be read or went wrong: at most the last 40 are kept."""
    if not enabled():
        return
    try:
        from . import ocr
        raw = ocr.raw_capture(left, top, width, height)
        if not raw:
            return
        rgb = bytearray(width * height * 3)
        rgb[0::3] = raw[2::4]
        rgb[1::3] = raw[1::4]
        rgb[2::3] = raw[0::4]
        pictures = os.path.join(_dir(), "pictures")
        os.makedirs(pictures, exist_ok=True)
        name = "%s-%s-%d_%d.ppm" % (time.strftime("%Y%m%d-%H%M%S"), why, left, top)
        with open(os.path.join(pictures, name), "wb") as f:
            f.write(b"P6 %d %d 255\n" % (width, height) + bytes(rgb))
        trace("picture %s" % name)
        for extra in sorted(os.listdir(pictures))[:-40]:
            os.remove(os.path.join(pictures, extra))
    except Exception:
        pass


def melodyne_in_front():
    hwnd = winapi.foreground()
    return bool(hwnd) and winapi.thread_and_process(hwnd)[1] in _state["pids"]


def _speech_wanted():
    try:
        from . import options
        return bool(options.get("debug_speech"))
    except Exception:
        return True


def _from_melodyne():
    """True if this speech comes from the add-on or from one of Melodyne's
    objects (its focus, its menus): the code that asked for it is looked at.
    Other programs' notifications spoken while Melodyne was in front (chats,
    a game) were recorded before (2026-11-14)."""
    import sys
    try:
        frame = sys._getframe(2)
    except ValueError:
        return False
    depth = 0
    while frame is not None and depth < 60:
        name = frame.f_code.co_filename.replace("/", "\\").lower()
        if "\\appmodules\\melodyne\\" in name:
            return True
        if name.endswith(("\\queuehandler.py", "\\core.py")):
            # Where NVDA runs what was queued: what lies further back only
            # happened to wait for the queue (the add-on during a sync) - a
            # game's chat messages were recorded that way (2026-11-14).
            return False
        thing = frame.f_locals.get("obj")
        if thing is None:
            thing = frame.f_locals.get("self")
            if thing is not None and not type(thing).__module__.startswith("NVDAObjects"):
                thing = None
        pid = getattr(thing, "processID", None) if thing is not None else None
        if isinstance(pid, int) and pid in _state["pids"]:
            return True
        frame = frame.f_back
        depth += 1
    return False


def _on_speech(speechSequence, *args, **kwargs):
    try:
        if enabled() and _speech_wanted() and melodyne_in_front() and _from_melodyne():
            text = " ".join(s for s in speechSequence if isinstance(s, str)).strip()
            if text:
                _write("speech.log", text)
    except Exception:
        pass
    return speechSequence


def start(pid):
    _state["pid"] = pid
    # Every Melodyne running: with a second one opened and closed, the log
    # stopped for the first (2026-11-11).
    _state["pids"].add(pid)
    _state["dir"] = folder()
    if _state["registered"]:
        return
    try:
        from speech.extensions import filter_speechSequence
        filter_speechSequence.register(_on_speech)
        _state["registered"] = True
    except Exception:
        log.debugWarning("Melodyne Access: speech log unavailable", exc_info=True)


def stop(pid=None):
    # NVDA may retire the app module of a Melodyne that has quit only after
    # the next Melodyne has started: that one keeps the log.
    _state["pids"].discard(pid)
    if not _state["registered"] or (pid is not None and _state["pids"]):
        return
    try:
        from speech.extensions import filter_speechSequence
        filter_speechSequence.unregister(_on_speech)
    except Exception:
        pass
    _state["registered"] = False


# -- the report ---------------------------------------------------------------

def addon_version():
    try:
        import addonHandler
        for addon in addonHandler.getRunningAddons():
            if addon.name == "melodyneAccess":
                return addon.version
    except Exception:
        pass
    return "unknown"


def melodyne_version():
    """From Melodyne.exe's file version, if it is found."""
    try:
        import ctypes
        path = r"C:\Program Files\Celemony\Melodyne 5\Melodyne.exe"
        if not os.path.exists(path):
            return "unknown"
        size = ctypes.windll.version.GetFileVersionInfoSizeW(path, None)
        buf = ctypes.create_string_buffer(size)
        ctypes.windll.version.GetFileVersionInfoW(path, 0, size, buf)
        p = ctypes.c_void_p()
        n = ctypes.c_uint()
        ctypes.windll.version.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(n))
        info = ctypes.cast(p, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
        ms, ls = info[2], info[3]
        return "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except Exception:
        return "unknown"


def versions():
    parts = ["Melodyne Access %s" % addon_version()]
    try:
        import buildVersion
        parts.append("NVDA %s" % buildVersion.version)
    except Exception:
        pass
    parts.append("Melodyne %s" % melodyne_version())
    try:
        import platform
        parts.append("Windows %s (%s)" % (platform.version(), platform.machine()))
    except Exception:
        pass
    try:
        import ctypes
        dpi = ctypes.windll.user32.GetDpiForSystem()
        w, h = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
        parts.append("screen %dx%d at %d%%" % (w, h, round(dpi * 100 / 96.0)))
    except Exception:
        pass
    return ", ".join(parts)


def make_report():
    """A zip of the logs, the pictures, NVDA's own log and the versions, in
    the log folder; its path, or None."""
    import zipfile
    base = _dir()
    if not base:
        return None
    out = os.path.join(base, "MelodyneAccess-report-%s.zip" % time.strftime("%Y-%m-%d_%H-%M"))
    try:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("versions.txt", versions() + "\n")
            for log_name in ("trace.1.log", "trace.log", "speech.1.log", "speech.log"):
                path = os.path.join(base, log_name)
                if os.path.exists(path):
                    z.write(path, log_name)
            pictures = os.path.join(base, "pictures")
            if os.path.isdir(pictures):
                for pic in sorted(os.listdir(pictures)):
                    z.write(os.path.join(pictures, pic), "pictures/" + pic)
            nvda_log = os.path.join(os.environ.get("TEMP", ""), "nvda.log")
            if os.path.exists(nvda_log):
                z.write(nvda_log, "nvda.log")
        return out
    except Exception:
        log.error("Melodyne Access: report not made", exc_info=True)
        return None


def clear():
    """The logs and pictures removed (not the reports)."""
    base = _dir()
    if not base:
        return
    for log_name in ("trace.1.log", "trace.log", "speech.1.log", "speech.log"):
        try:
            os.remove(os.path.join(base, log_name))
        except OSError:
            pass
    pictures = os.path.join(base, "pictures")
    if os.path.isdir(pictures):
        for pic in os.listdir(pictures):
            try:
                os.remove(os.path.join(pictures, pic))
            except OSError:
                pass
    _state["session"] = False
