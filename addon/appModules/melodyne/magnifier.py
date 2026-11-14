"""NVDA's own magnifier (NVDA 2026.3), turned off when Melodyne comes to front.

The add-on reads Melodyne from the screen's pixels; the full-screen
magnifier enlarges what a screen capture returns, so every reading went
wrong ("the format could not be chosen", "note not read", 2026-10-28).
It is turned off as NVDA's own command does (NVDA+Shift+W turns it on
again): the user had switched it on by accident and wanted it gone.
"""

from logHandler import log

from . import devlog


def _module():
    try:
        import _magnifier
        return _magnifier
    except Exception:
        return None


def _active(mod):
    try:
        mag = mod.getMagnifier()
        return bool(mag and getattr(mag, "_isActive", False))
    except Exception:
        return False


def turn_off():
    """Stops the magnifier if it runs; True when it was stopped (to be said)."""
    mod = _module()
    if mod is None or not _active(mod):
        return False
    try:
        mod.stop()
    except Exception:
        log.error("Melodyne Access: the magnifier was not stopped", exc_info=True)
        return False
    devlog.trace("magnifier: turned off")
    return True
