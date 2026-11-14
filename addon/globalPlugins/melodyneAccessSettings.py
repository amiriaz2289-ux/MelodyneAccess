"""
Keeps "Melodyne Access" in NVDA's Settings dialog from NVDA's start.

The app module registered the panel only while Melodyne ran, and took it away
when Melodyne closed: opened before Melodyne (or after it), NVDA's Settings
had no Melodyne Access page at all (NVDA 2026.3, 2026-10-28).

Also sets up Melodyne's shortcuts for the add-on when NVDA starts and
Melodyne is closed (mshortcuts.py).
"""

import globalPluginHandler
from logHandler import log


def setup_melodyne(tries=0):
    """`tries`: Melodyne has just quit - its windows may linger a moment (the
    settings were not written then, "layout set False", 2026-11-12): looked
    at again every 2 s."""
    try:
        from appModules.melodyne import mshortcuts
        if tries > 0 and mshortcuts.melodyne_running():
            import wx
            wx.CallLater(2000, setup_melodyne, tries - 1)
            return
        log.info("Melodyne Access: Melodyne's shortcuts %s, layout set %s" % (
            mshortcuts.install(), mshortcuts.install_layout()))
    except Exception:
        log.error("Melodyne Access: Melodyne's shortcuts not set up", exc_info=True)


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super().__init__()
        try:
            from appModules.melodyne import settingspanel
            settingspanel.register()
        except Exception:
            log.error("Melodyne Access: settings panel not registered", exc_info=True)
        setup_melodyne()

    def terminate(self):
        try:
            from appModules.melodyne import settingspanel
            settingspanel.unregister()
        except Exception:
            pass
        super().terminate()
