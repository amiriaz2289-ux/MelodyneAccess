"""
Melodyne's menu bar, used as the real Windows menu.

Measured on Melodyne 5.4.2.006 (2026-10-20):
  * The menu bar is a normal Windows menu (HMENU). Clicked with the mouse it
    opens as a real Windows menu, so NVDA reads it with its own menu support:
    names, shortcuts, checked / unavailable / submenu, "3 of 12".
  * Melodyne never starts the menu from the keyboard: Alt, F10 and
    WM_SYSCOMMAND/SC_KEYMENU do nothing.
  * Once the menu runs, keys posted to Melodyne's window drive it exactly like
    real keys (Down, Right, Escape, Enter verified), while keys typed on the
    keyboard did not move it in testing.

So the add-on starts the menu with one click on the menu bar entry and then
passes every menu key on to Windows' own menu code. The add-on never speaks
for the menu: everything the user hears comes from NVDA's normal menu
support.
"""

import winUser
from logHandler import log

from . import actuator, winapi

VK_ESCAPE = 0x1B


class NativeMenu:
    def __init__(self, pid):
        self.pid = pid
        self.hwnd = 0
        self.thread = 0
        self._parked_from = None  # pointer position to restore after the menu
        # While the bar is being highlighted (a click opens the first menu,
        # Escape closes it again) the in-between focus events are not said:
        # 0 = off, 1 = waiting for the drop-down, 2 = drop-down seen.
        self.hushing = 0
        self._hush_until = 0.0

    def hush(self, obj):
        """True if this focus event belongs to highlighting the bar and is not to be said."""
        import time
        if not self.hushing or time.time() > self._hush_until:
            self.hushing = 0
            return False
        cls = getattr(obj, "windowClassName", "")
        if cls == winapi.MENU_POPUP_CLASS:
            self.hushing = 2
            return True
        if self.hushing == 1:
            return True     # the bar entry, before its drop-down opened
        self.hushing = 0    # the bar entry once the drop-down closed: say it
        return False

    def bind(self, hwnd):
        self.hwnd = hwnd
        self.thread, _pid = winapi.thread_and_process(hwnd)

    @property
    def is_open(self):
        return bool(self.thread) and winapi.in_menu_mode(self.thread)

    def titles(self):
        return winapi.menu_bar_titles(self.hwnd) if self.hwnd else []

    def index_of(self, letter):
        """Index of the first menu bar entry starting with `letter`, or None."""
        letter = letter.lower()
        for i, title in enumerate(self.titles()):
            if title[:1].lower() == letter:
                return i
        return None

    def open(self, index=0, bar_only=False):
        """Opens menu bar entry `index`; with bar_only the entry is only highlighted
        (like a tap of Alt in other programs). Returns False if it could not."""
        if not self.hwnd:
            return False
        if winapi.is_minimized(self.hwnd):
            # Minimized, the menu bar is off screen: bring the window back
            # first, as Windows does when a minimized program is chosen.
            winapi.restore_window(self.hwnd)
            actuator.later(400, self.open, index, bar_only)
            return True
        rect = winapi.menu_bar_item_rect(self.hwnd, index)
        if not rect:
            return False
        x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2

        def opened():
            if bar_only and self.is_open:
                # Escape closes the drop-down and leaves the entry selected on
                # the bar, which is exactly the state a tap of Alt gives.
                winapi.post_key(self.hwnd, VK_ESCAPE)
            self._watch_close()

        if bar_only:
            import time
            self.hushing = 1
            self._hush_until = time.time() + 1.5
        old = actuator.click(self.pid, x, y, restore=False, on_done=opened)
        if not old:
            self.hushing = 0
            return False
        if isinstance(old, tuple):
            self._parked_from = old
        return True

    def send(self, vk, extended=False):
        """Passes a key to the running menu."""
        target = self.hwnd
        popups = winapi.menu_popups(self.thread)
        if popups:
            target = popups[-1]
        winapi.post_key(target, vk, extended)

    def close(self):
        if self.hwnd:
            winapi.cancel_menu(self.hwnd)

    def _watch_close(self):
        """Puts the pointer back once the menu has closed."""
        if self.is_open:
            actuator.later(250, self._watch_close)
            return
        if self._parked_from:
            try:
                winUser.setCursorPos(*self._parked_from)
            except Exception:
                log.debugWarning("Melodyne Access: could not restore the pointer", exc_info=True)
            self._parked_from = None
