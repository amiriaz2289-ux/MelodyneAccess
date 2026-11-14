"""
The only place where the add-on clicks.

Melodyne's controls react to the mouse only. Every click checks first that a
Melodyne window is in front, so a click can never land in another program.
"""

import time

import winUser
from logHandler import log

from . import winapi

try:
    import wx
except ImportError:  # pragma: no cover
    wx = None

MELODYNE_CLASSES = ("GNWindowDoc", "GNWindow")


def later(ms, func, *args):
    if wx is not None:
        if wx.IsMainThread():
            wx.CallLater(ms, func, *args)
        else:
            # NVDA may create the app module on another thread (seen
            # 2026-10-21); wx timers can only start on the main one.
            wx.CallAfter(wx.CallLater, ms, func, *args)
    else:
        func(*args)


def melodyne_in_front(pid):
    hwnd = winapi.foreground()
    if not hwnd:
        return False
    _tid, owner = winapi.thread_and_process(hwnd)
    return owner == pid and winapi.class_name(hwnd) in MELODYNE_CLASSES


def wheel(pid, x, y, notches, horizontal=False, spacing=0):
    """Turns the mouse wheel over Melodyne at (x, y): positive notches
    scroll up (horizontal: to the right). The pointer is put back
    afterwards. False if refused. `spacing` ms between notches: Melodyne
    drops notches that come all at once (40 moved the notes 64 px, one moved
    them 20, 2026-10-22)."""
    if not melodyne_in_front(pid) or not on_melodyne(pid, x, y):
        return False
    if _clicks["busy"]:
        # The button is down (a note held to sound it, while fast arrows go on):
        # the pointer moved now would drag that note. A C 3 was taken away to
        # the far end of the song so, unsaid (2026-11-04).
        let_go()
        later(15, wheel, pid, x, y, notches, horizontal, spacing)
        return True
    old = winUser.getCursorPos()
    winUser.setCursorPos(int(x), int(y))
    step = 120 if notches > 0 else -120
    flag = 0x1000 if horizontal else 0x0800       # MOUSEEVENTF_HWHEEL / MOUSEEVENTF_WHEEL
    count = abs(int(notches))

    def turn():
        winUser.mouse_event(flag, 0, 0, step & 0xFFFFFFFF, 0)

    for i in range(count):
        if spacing:
            later(i * spacing, turn)
        else:
            turn()
    if old:
        def back():
            # (Not with a click's button down by now: a drag too. It goes home after it.)
            if not _clicks["busy"]:
                winUser.setCursorPos(*old)
        later(count * spacing + 150, back)
    return True


def on_melodyne(pid, x, y):
    """True if screen point (x, y) is on screen and shows a window of Melodyne."""
    hwnd = winapi.window_at(int(x), int(y))
    return bool(hwnd) and winapi.thread_and_process(hwnd)[1] == pid


def sweep(pid, x1, y1, x2, y2, on_done=None, shift=False):
    """A selection box drawn in Melodyne's Note Editor: the button goes down
    at (x1, y1) - on bare grid - and the pointer moves to (x2, y2) in a few
    steps before it comes up. Notes the box touches are chosen; nothing is
    edited (a click near a short note's ends was an edit, a box over it was
    not, 2026-10-28). One at a time with click()."""
    if not melodyne_in_front(pid) or not on_melodyne(pid, x1, y1) or not on_melodyne(pid, x2, y2):
        return False
    if _clicks["busy"]:
        let_go()
        later(15, sweep, pid, x1, y1, x2, y2, on_done, shift)
        return True
    _clicks["busy"] = True
    old = winUser.getCursorPos()
    if _clicks["home"] is None:
        _clicks["home"] = old
    x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
    own_shift = [False]
    steps = 4

    def press():
        if not melodyne_in_front(pid) or not on_melodyne(pid, x1, y1):
            _clicks["busy"] = False
            return
        winUser.setCursorPos(x1, y1)
        if shift and not winapi.key_down(0x10):
            own_shift[0] = True
            winUser.keybd_event(0x10, 0x2A, 0, 0)
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        later(30, move, 1)

    def move(i):
        winUser.setCursorPos(x1 + (x2 - x1) * i // steps, y1 + (y2 - y1) * i // steps)
        winUser.mouse_event(0x0001, 0, 0, 0, 0)     # MOUSEEVENTF_MOVE: Melodyne sees the move
        if i < steps:
            later(20, move, i + 1)
        else:
            later(30, release)

    def release():
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        _clicks["up_at"] = time.time()
        if own_shift[0]:
            later(80, winUser.keybd_event, 0x10, 0x2A, 2, 0)
        _clicks["busy"] = False
        later(300, _go_home)
        if on_done:
            later(40, on_done)

    winUser.setCursorPos(x1, y1)
    later(20, press)
    return old or True


def double_click(pid, x, y, on_done=None):
    """A double click at (x, y) in Melodyne, 70 ms between the clicks (with the
    Note Separation Tool it cuts a note there, verified 2026-11-03). One at a
    time with click(); the pointer goes back after it. False if refused."""
    if not melodyne_in_front(pid) or not on_melodyne(pid, x, y):
        return False
    if _clicks["busy"]:
        let_go()
        later(15, double_click, pid, x, y, on_done)
        return True
    _clicks["busy"] = True
    old = winUser.getCursorPos()
    if _clicks["home"] is None:
        _clicks["home"] = old
    x, y = int(x), int(y)

    def down(then):
        if not melodyne_in_front(pid) or not on_melodyne(pid, x, y):
            _clicks["busy"] = False
            return
        winUser.setCursorPos(x, y)
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        later(40, up, then)

    def up(then):
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        then()

    def second():
        later(70, down, finished)

    def finished():
        _clicks["busy"] = False
        later(300, _go_home)
        if on_done:
            later(60, on_done)

    winUser.setCursorPos(x, y)
    later(200, down, second)
    return old or True


def drag(pid, x1, y1, x2, y2, on_done=None):
    """Presses the left button at (x1, y1) in Melodyne, moves to (x2, y2)
    and lets go - a slider's knob moved in one go. The pointer stays at the
    end point (the caller puts it back: moved at once it dragged the knob
    along, seen 2026-10-21). False if refused."""
    if not melodyne_in_front(pid) or not on_melodyne(pid, x1, y1) or not on_melodyne(pid, x2, y2):
        return False
    if _clicks["busy"]:
        let_go()
        later(15, drag, pid, x1, y1, x2, y2, on_done)
        return True
    old = winUser.getCursorPos()
    x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)

    def press():
        if not melodyne_in_front(pid) or not on_melodyne(pid, x1, y1):
            return
        winUser.setCursorPos(x1, y1)
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        later(30, move)

    def move():
        winUser.setCursorPos(x2, y2)
        winUser.mouse_event(0x0001, 0, 0, 0, 0)     # MOUSEEVENTF_MOVE: Melodyne sees the move
        later(30, release)

    def release():
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        if on_done:
            later(20, on_done)

    winUser.setCursorPos(x1, y1)
    later(40, press)
    return old or True


def click(pid, x, y, restore=True, on_done=None, double=False, shift=False, quick=False, hold=0, ctrl=False,
          settle=0, guard=None, gap=0):
    """Left click at screen (x, y) in Melodyne. Returns False if Melodyne is not in front.

    With ctrl a Ctrl+click: a note is added to the chosen ones, or taken off.

    Melodyne reads the pointer position while it handles the click, so the
    pointer stays on the spot until the button is released (measured in 1.6).
    With restore=False the pointer stays there (used for menus: moving it back
    across the menu bar would switch menus); the caller restores it later.
    With shift the click is a Shift+click (Shift is pressed for it unless the
    user holds it still: let go by us, it would end the user's Shift+arrow
    repeats). quick: shorter waits, for clicks on notes (a note took the
    click after 20 ms on the spot and 30 ms down, 2026-10-28). hold: ms the
    button stays down - Melodyne sounds a note while it is held on it, and
    30 ms was too short to hear (2026-10-29); on_done comes as without it
    (the note is chosen as the button goes down), and the next key lets go
    of it at once (let_go). settle: ms the pointer rests on the spot, its move
    seen by Melodyne, before the button goes down (with the Tempo Editor open
    every other click on Tempo options was not taken, 2026-11-12). guard():
    looked at the moment before the button goes down; False: no click.
    """
    if not melodyne_in_front(pid):
        log.debugWarning("Melodyne Access: click refused, Melodyne is not in front")
        return False
    if not on_melodyne(pid, x, y):
        # A minimized window keeps its controls at -32000: the pointer would
        # stop at the screen's edge and the click land on another program
        # (seen 2026-10-21: the desktop got it).
        log.debugWarning("Melodyne Access: click at %d, %d refused, not on Melodyne" % (x, y))
        return False
    if _clicks["busy"]:
        # One click at a time: a second one started while the first one's
        # button was down would move the pointer with the button held - a
        # drag, which moves a note (keys pressed fast, 2026-10-28).
        let_go()
        later(15, click, pid, x, y, restore, on_done, double, shift, quick, hold, ctrl, settle, guard)
        return True
    _clicks["busy"] = True
    old = winUser.getCursorPos()
    if _clicks["home"] is None:
        _clicks["home"] = old
    x, y = int(x), int(y)
    own_shift = [False]

    def press():
        if not melodyne_in_front(pid) or not on_melodyne(pid, x, y):
            log.debugWarning("Melodyne Access: click at %d, %d refused, not on Melodyne" % (x, y))
            _clicks["busy"] = False
            return
        if guard is not None and not guard():
            _clicks["busy"] = False
            return
        winUser.setCursorPos(x, y)
        # Looked at just before the button goes down: the user's Shift of
        # Shift+arrow may be let go by now (the click was then a plain one,
        # 2026-10-28).
        if shift and not winapi.key_down(0x10):
            own_shift[0] = True
            winUser.keybd_event(0x10, 0x2A, 0, 0)
        if ctrl:
            winUser.keybd_event(0x11, 0x1D, 0, 0)
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        if hold and not double and not shift:
            _held["up"] = release
            if on_done:
                later(60, on_done)
            later(hold, release)
        else:
            later(30 if quick else 60, release)

    def release():
        if hold and not double and not shift:
            if _held["up"] is not release:
                return                  # let go of already (let_go)
            _held["up"] = None
        winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        _clicks["up_at"] = time.time()
        if own_shift[0]:
            # Melodyne looks at Shift again when the button comes up (a
            # chosen note is let go then): Shift stays down a while longer
            # (let go at once, Shift+click did not un-choose, 2026-10-28).
            later(80, winUser.keybd_event, 0x10, 0x2A, 2, 0)
        if ctrl:
            later(80, winUser.keybd_event, 0x11, 0x1D, 2, 0)
        if double and gap:
            # The second click `gap` ms later, as a hand makes it: in the
            # Tempo Editor's time signature strip a second click at once was
            # not taken for a double click (no field; 120 ms opened it,
            # 2026-11-13). The pointer stays on the spot all the while.
            def second():
                if melodyne_in_front(pid) and on_melodyne(pid, x, y):
                    winUser.setCursorPos(x, y)
                    winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                    later(40, second_up)
                else:
                    finish()

            def second_up():
                winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                _clicks["up_at"] = time.time()
                finish()
            later(gap, second)
            return
        if double:
            # Second click of a double click (Melodyne's text fields start
            # editing on a double click, verified 2026-10-20).
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            winUser.mouse_event(winUser.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        finish()

    def finish():
        _clicks["busy"] = False
        if restore and old:
            later(300, _go_home)
        else:
            _clicks["home"] = None
        if on_done and not (hold and not double and not shift):
            later(30 if quick else 80, on_done)

    winUser.setCursorPos(x, y)
    if settle:
        winUser.mouse_event(0x0001, 0, 0, 0, 0)     # MOUSEEVENTF_MOVE: Melodyne sees the pointer there
        later(settle, press)
    else:
        later(20 if quick else 80, press)
    return old or True


_clicks = {"busy": False, "home": None, "up_at": 0.0}     # a click under way; where the pointer was before the first; the last button up
_held = {"up": None}                        # the release of a click held down (hold), until it comes


def let_go():
    """A click held down to sound its note (click's hold) is let go of now:
    a key comes - it must not reach Melodyne with the button down."""
    up = _held["up"]
    if up is not None:
        up()


def ready_for_key():
    """No button down, and Melodyne has had a moment since it came up: an edit
    key may go. A held click was let go of when the key was pressed, but a key
    that waited for its note's click comes during that click's hold, and right
    after it: Delete and Ctrl+Up were lost so (2026-11-03). False: asked again."""
    if _held["up"] is not None:
        let_go()
        return False
    return not _clicks["busy"] and time.time() - _clicks["up_at"] >= 0.15


def _go_home():
    """The pointer back where it was before the clicks - unless another click
    is under way (moved while its button was down, that would be a drag)."""
    if _clicks["busy"] or _clicks["home"] is None:
        return
    winUser.setCursorPos(*_clicks["home"])
    _clicks["home"] = None
