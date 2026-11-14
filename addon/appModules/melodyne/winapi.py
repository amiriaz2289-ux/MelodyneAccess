"""
Small Win32 layer for the add-on.

Uses its own user32 handle so argtypes set here never affect NVDA's shared
ctypes.windll.user32.
"""

import ctypes
from ctypes import wintypes

_u = ctypes.WinDLL("user32", use_last_error=True)

_u.GetMenu.restype = wintypes.HMENU
_u.GetMenu.argtypes = [wintypes.HWND]
_u.GetMenuItemCount.restype = ctypes.c_int
_u.GetMenuItemCount.argtypes = [wintypes.HMENU]
_u.GetMenuStringW.restype = ctypes.c_int
_u.GetMenuStringW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]
_u.GetMenuItemRect.restype = wintypes.BOOL
_u.GetMenuItemRect.argtypes = [wintypes.HWND, wintypes.HMENU, wintypes.UINT, ctypes.POINTER(wintypes.RECT)]
_u.PostMessageW.restype = wintypes.BOOL
_u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_u.MapVirtualKeyW.restype = wintypes.UINT
_u.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
_u.GetWindowThreadProcessId.restype = wintypes.DWORD
_u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_u.GetClassNameW.restype = ctypes.c_int
_u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_u.GetWindowTextW.restype = ctypes.c_int
_u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_u.IsWindowVisible.restype = wintypes.BOOL
_u.IsWindowVisible.argtypes = [wintypes.HWND]
_u.GetForegroundWindow.restype = wintypes.HWND
_u.GetClientRect.restype = wintypes.BOOL
_u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_u.ClientToScreen.restype = wintypes.BOOL
_u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
_u.GetAsyncKeyState.restype = ctypes.c_short
_u.GetAsyncKeyState.argtypes = [ctypes.c_int]
_u.GetDpiForWindow.restype = wintypes.UINT
_u.GetDpiForWindow.argtypes = [wintypes.HWND]

_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_u.EnumThreadWindows.restype = wintypes.BOOL
_u.EnumThreadWindows.argtypes = [wintypes.DWORD, _EnumProc, wintypes.LPARAM]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


_u.GetGUIThreadInfo.restype = wintypes.BOOL
_u.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]

GUI_INMENUMODE = 0x0004
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CANCELMODE = 0x001F
MENU_POPUP_CLASS = "#32768"
_MF_BYPOSITION = 0x0400


def class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    _u.GetClassNameW(hwnd, buf, 256)
    return buf.value


def window_text(hwnd):
    buf = ctypes.create_unicode_buffer(512)
    _u.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def foreground():
    return _u.GetForegroundWindow() or 0


def thread_and_process(hwnd):
    pid = wintypes.DWORD()
    tid = _u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return tid, pid.value


def in_menu_mode(thread_id):
    """True while the thread runs a Windows menu (menu bar or pop-up)."""
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if not _u.GetGUIThreadInfo(thread_id, ctypes.byref(info)):
        return False
    return bool(info.flags & GUI_INMENUMODE)


def menu_popups(thread_id):
    """Visible pop-up menu windows of a thread (opened sub-menus), newest last."""
    found = []

    def callback(hwnd, _lparam):
        if _u.IsWindowVisible(hwnd) and class_name(hwnd) == MENU_POPUP_CLASS:
            found.append(hwnd)
        return True

    _u.EnumThreadWindows(thread_id, _EnumProc(callback), 0)
    return found


_u.EnumWindows.restype = wintypes.BOOL
_u.EnumWindows.argtypes = [_EnumProc, wintypes.LPARAM]
_u.GetWindowRect.restype = wintypes.BOOL
_u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
WM_CLOSE = 0x0010


def find_window(cls):
    """A top-level window of class `cls` (any process), or 0."""
    return _u.FindWindowW(cls, None) or 0


def find_windows(pid, cls):
    """Visible top-level windows of class `cls` owned by process `pid`."""
    found = []

    def callback(hwnd, _lparam):
        if _u.IsWindowVisible(hwnd) and class_name(hwnd) == cls and thread_and_process(hwnd)[1] == pid:
            found.append(hwnd)
        return True

    _u.EnumWindows(_EnumProc(callback), 0)
    return found


def window_rect(hwnd):
    """(left, top, width, height) of a whole window on screen, or None."""
    rc = wintypes.RECT()
    if not _u.GetWindowRect(hwnd, ctypes.byref(rc)):
        return None
    return rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top


_u.SendMessageTimeoutW.restype = ctypes.c_ssize_t
_u.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR,
                                   wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]


def set_window_text(hwnd, text):
    """Sets a window's title (WM_SETTEXT), giving up if the program does not answer."""
    result = ctypes.c_size_t()
    _u.SendMessageTimeoutW(hwnd, 0x000C, 0, text, 0x0002, 300, ctypes.byref(result))   # SMTO_ABORTIFHUNG


_u.GetAncestor.restype = wintypes.HWND
_u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]


def root(hwnd):
    """The top-level window a control belongs to."""
    return _u.GetAncestor(hwnd, 2) or 0   # GA_ROOT


_u.GetSubMenu.restype = wintypes.HMENU
_u.GetSubMenu.argtypes = [wintypes.HMENU, ctypes.c_int]
_u.GetMenuItemID.restype = wintypes.UINT
_u.GetMenuItemID.argtypes = [wintypes.HMENU, ctypes.c_int]
_u.GetDlgItem.restype = wintypes.HWND
_u.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
WM_COMMAND = 0x0111
BM_CLICK = 0x00F5


def menu_command(hwnd, menu, prefix):
    """The command id of the item of menu bar entry `menu` (its position)
    whose text starts with `prefix` ("Export" in File: 9576 in 5.4.2), or 0."""
    bar = _u.GetMenu(hwnd)
    sub = _u.GetSubMenu(bar, menu) if bar else None
    if not sub:
        return 0
    buf = ctypes.create_unicode_buffer(256)
    for i in range(_u.GetMenuItemCount(sub)):
        _u.GetMenuStringW(sub, i, buf, 256, _MF_BYPOSITION)
        if buf.value.strip().startswith(prefix):
            item = _u.GetMenuItemID(sub, i)
            return item if item not in (0, 0xFFFFFFFF) else 0
    return 0


def menu_path_item(hwnd, path):
    """(submenu, command id) of a nested item by its texts from the menu bar
    (("Options", "Time Grid", "Active")), or (None, 0)."""
    menu = _u.GetMenu(hwnd)
    buf = ctypes.create_unicode_buffer(256)
    for depth, text in enumerate(path):
        if not menu:
            return None, 0
        for i in range(_u.GetMenuItemCount(menu)):
            _u.GetMenuStringW(menu, i, buf, 256, _MF_BYPOSITION)
            if buf.value.replace("&", "").split("\t")[0].strip() == text:
                if depth == len(path) - 1:
                    item = _u.GetMenuItemID(menu, i)
                    return (menu, item) if item not in (0, 0xFFFFFFFF) else (None, 0)
                menu = _u.GetSubMenu(menu, i)
                break
        else:
            return None, 0
    return None, 0


def submenu(hwnd, path):
    """The HMENU of a submenu by its texts from the menu bar (("File",
    "Open Recent")), or 0."""
    menu = _u.GetMenu(hwnd)
    buf = ctypes.create_unicode_buffer(256)
    for text in path:
        if not menu:
            return 0
        for i in range(_u.GetMenuItemCount(menu)):
            _u.GetMenuStringW(menu, i, buf, 256, _MF_BYPOSITION)
            if buf.value.replace("&", "").split("	")[0].strip() == text:
                menu = _u.GetSubMenu(menu, i)
                break
        else:
            return 0
    return int(menu or 0)


def post_command(hwnd, command):
    """Runs a menu command as if it had been chosen in the menu (no menu opens)."""
    _u.PostMessageW(hwnd, WM_COMMAND, command, 0)


def dialog_item(hwnd, item):
    return _u.GetDlgItem(hwnd, item) or 0


_u.EnumChildWindows.restype = wintypes.BOOL
_u.EnumChildWindows.argtypes = [wintypes.HWND, _EnumProc, wintypes.LPARAM]
_u.GetParent.restype = wintypes.HWND
_u.GetParent.argtypes = [wintypes.HWND]


def has_child(hwnd, cls):
    """True if a window of class `cls` is somewhere inside `hwnd`."""
    hit = []

    def each(child, _l):
        if class_name(child) == cls:
            hit.append(child)
            return False
        return True

    _u.EnumChildWindows(hwnd, _EnumProc(each), 0)
    return bool(hit)


def next_button(box, current, backwards=False):
    """Focus to the dialog's next push button (in the box's own order, the
    arrows' - Save, Cancel, Discard), round from the last to the first:
    Melodyne's own boxes take no Tab, and
    the arrow sent for it stopped at the last button ("Discard" of the Close
    box, 2026-10-29). By WM_NEXTDLGCTL, which the box's dialog code handles.
    True if one was found."""
    found = []

    def each(hwnd, _l):
        if class_name(hwnd) == "Button" and _u.IsWindowVisible(hwnd) and _u.IsWindowEnabled(hwnd):
            found.append(hwnd)
        return True

    _u.EnumChildWindows(box, _EnumProc(each), 0)
    order = found
    if current not in order or len(order) < 2:
        return False
    i = order.index(current)
    target = order[(i - 1) % len(order)] if backwards else order[(i + 1) % len(order)]
    _u.PostMessageW(box, 0x0028, target, 1)          # WM_NEXTDLGCTL, wParam a window
    return True


_u.IsWindowEnabled.restype = wintypes.BOOL
_u.IsWindowEnabled.argtypes = [wintypes.HWND]
_u.GetWindowLongW.restype = ctypes.c_long
_u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]


def default_button(box):
    """The box's default push button (BS_DEFPUSHBUTTON: "Save" in the Close
    box), else its first visible enabled button; 0 if it has none."""
    found = []

    def each(hwnd, _l):
        if class_name(hwnd) == "Button" and _u.IsWindowVisible(hwnd) and _u.IsWindowEnabled(hwnd):
            found.append(hwnd)
        return True

    _u.EnumChildWindows(box, _EnumProc(each), 0)
    for hwnd in found:
        if _u.GetWindowLongW(hwnd, -16) & 0x0F == 0x01:      # GWL_STYLE, BS_DEFPUSHBUTTON
            return hwnd
    return found[0] if found else 0


def focus_dialog_item(box, item):
    """Keyboard focus to a control of a dialog box (WM_NEXTDLGCTL)."""
    _u.PostMessageW(box, 0x0028, item, 1)


def save_name_field(box):
    """The file name field of a Windows Save As box: by its usual ids, else
    the visible Edit inside a combo box (the name field's own), else the
    first visible Edit. 0 if none (on one PC the usual ids were not there
    and the sync stopped: "the Save box has no name field", 2026-10-28)."""
    for item in (1148, 1152, 1001):
        found = dialog_item(box, item)
        if found:
            return found
    edits = []

    def each(hwnd, _l):
        if class_name(hwnd) == "Edit" and _u.IsWindowVisible(hwnd):
            edits.append(hwnd)
        return True

    _u.EnumChildWindows(box, _EnumProc(each), 0)
    for hwnd in edits:
        parent = _u.GetParent(hwnd)
        if parent and class_name(parent) in ("ComboBox", "ComboBoxEx32"):
            return hwnd
    return edits[0] if edits else 0


def click_button(hwnd):
    _u.PostMessageW(hwnd, BM_CLICK, 0, 0)


_SCANS = {0x11: 0x1D, 0x12: 0x38, 0x10: 0x2A}   # Ctrl, Alt, Shift (left)


def press_chord(mods, vk, extended=False, hold=200):
    """A key with modifiers (Ctrl+Alt+Right: Melodyne's zoom), the modifiers
    kept down `hold` ms after the key. NVDA's own send lets go of them at once;
    while Melodyne was busy (a click a moment before) the key came without
    them - a zoom changed nothing, the view scrolled instead (2026-11-06), and a
    note once moved (2026-10-29). Not taken by NVDA's own scripts."""
    import keyboardHandler
    from . import actuator

    def key(code, up, ext=False):
        _u.keybd_event(code, _SCANS.get(code) or (_u.MapVirtualKeyW(code, 0) & 0xFF),
                       (1 if ext else 0) | (2 if up else 0), 0)

    held = _held
    held["gen"] += 1
    gen = held["gen"]
    with keyboardHandler.ignoreInjection():
        # (Keys pressed fast, one after another: the modifiers of the one
        # before are let go of only if this one has others.)
        for m in reversed(held["mods"]):
            if m not in mods:
                key(m, True)
        for m in mods:
            key(m, False)
        key(vk, False, extended)
        key(vk, True, extended)
    held["mods"] = tuple(mods)

    def release():
        if held["gen"] != gen:
            return            # (a key since: it lets go of them)
        with keyboardHandler.ignoreInjection():
            for m in reversed(held["mods"]):
                key(m, True)
        held["mods"] = ()

    actuator.later(hold, release)


_held = {"gen": 0, "mods": ()}   # modifiers press_chord keeps down a moment


def send_gesture(gesture, hold=150):
    """The user's key, passed on to Melodyne: with Ctrl, Shift or Alt by
    press_chord (they are kept down a moment), else as NVDA sends it. (Ctrl+Up
    sent after a click to give the Note Editor the keys moved no note, twice -
    "nothing moved", a friend's PC 2026-11-06: the same loss as the zoom's.)"""
    try:
        mods = [vk for vk, _ext in gesture.generalizedModifiers]
        vk, ext = gesture.vkCode, gesture.isExtended
    except Exception:
        mods, vk = None, None
    if not mods or vk is None or any(m not in _SCANS for m in mods):
        gesture.send()
        return
    order = [m for m in (0x11, 0x10, 0x12) if m in mods]     # Ctrl, Shift, Alt
    press_chord(order, vk, extended=ext, hold=hold)


def press_key(vk, extended=False):
    """A real key press and release (to the window in front), sent the way
    NVDA sends keys itself, so NVDA's scripts do not take it again.
    Melodyne's transport ignores posted keys (a posted Num 0 did not stop
    it, 2026-10-22)."""
    from keyboardHandler import KeyboardInputGesture
    scan = _u.MapVirtualKeyW(vk, 0) & 0xFF
    KeyboardInputGesture(set(), vk, scan, extended).send()


_u.GetMenuItemID.restype = wintypes.UINT
_u.GetMenuItemID.argtypes = [wintypes.HMENU, ctypes.c_int]
_u.GetMenuState.restype = wintypes.UINT
_u.GetMenuState.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
_u.SendMessageW.restype = ctypes.c_ssize_t
_u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
MF_CHECKED = 0x0008
MF_POPUP = 0x0010
MF_GRAYED = 0x0003    # MF_GRAYED | MF_DISABLED


def popup_menu_handle(popup_hwnd):
    """The HMENU shown by a #32768 pop-up menu window (MN_GETHMENU)."""
    return _u.SendMessageW(popup_hwnd, 0x01E1, 0, 0) or 0


def all_greyed(hmenu):
    """True if every command of an open menu is greyed (separators and
    submenus aside); False if one is not; None if there is none."""
    seen = False
    for i in range(max(_u.GetMenuItemCount(hmenu), 0)):
        command, state = menu_item(hmenu, i)
        if state == 0xFFFFFFFF or state & MF_POPUP or command in (0, 0xFFFFFFFF):
            continue
        seen = True
        if not state & MF_GRAYED:
            return False
    return True if seen else None


def menu_item(hmenu, position):
    """(command id, state) of a menu item by position."""
    return _u.GetMenuItemID(hmenu, position), _u.GetMenuState(hmenu, position, _MF_BYPOSITION)


def menu_checked(owner, hmenu, command):
    """Whether a menu command is checked now (the owner is asked to bring the
    menu up to date first, as it does when the menu opens)."""
    _u.SendMessageW(owner, 0x0117, hmenu, 0)   # WM_INITMENUPOPUP
    state = _u.GetMenuState(hmenu, command, 0)  # MF_BYCOMMAND
    return state != 0xFFFFFFFF and bool(state & MF_CHECKED)


def menu_enabled(owner, menu, command):
    """Whether command `command` of menu bar entry `menu` (its position) can
    be chosen now (Edit > Undo greyed when there is nothing to undo), or
    None if the menu is not there."""
    bar = _u.GetMenu(owner)
    sub = _u.GetSubMenu(bar, menu) if bar else None
    if not sub:
        return None
    _u.SendMessageW(owner, 0x0117, sub, 1)     # WM_INITMENUPOPUP: brought up to date
    state = _u.GetMenuState(sub, command, 0)   # MF_BYCOMMAND
    if state == 0xFFFFFFFF:
        return None
    return not state & MF_GRAYED


def checked_item(owner, path):
    """The text of the ticked item of a menu reached by `path` from the menu
    bar (("Algorithm",)), brought up to date first; None if none or not found."""
    menu = _u.GetMenu(owner)
    if not menu:
        return None
    _u.SendMessageW(owner, 0x0116, menu, 0)        # WM_INITMENU
    buf = ctypes.create_unicode_buffer(256)
    for depth, text in enumerate(path):
        for i in range(_u.GetMenuItemCount(menu)):
            _u.GetMenuStringW(menu, i, buf, 256, _MF_BYPOSITION)
            if buf.value.replace("&", "").split("\t")[0].strip() == text:
                menu = _u.GetSubMenu(menu, i)
                _u.SendMessageW(owner, 0x0117, menu, depth)   # WM_INITMENUPOPUP
                break
        else:
            return None
    if not menu:
        return None
    for i in range(_u.GetMenuItemCount(menu)):
        if _u.GetMenuState(menu, i, _MF_BYPOSITION) & MF_CHECKED:
            _u.GetMenuStringW(menu, i, buf, 256, _MF_BYPOSITION)
            return buf.value.replace("&", "").split("\t")[0].strip() or None
    return None


def post_fresh_command(owner, path):
    """A nested menu command (("Edit", "Select Special", "Invert Note
    Selection")) posted, with the menus on its way brought up to date first:
    Melodyne greys its items when they are last looked at and ignores a command
    while it stays grey (Select Same Note did nothing after an undo, 2026-11-03).
    True if posted; False if it cannot be chosen now; None if not found."""
    menu = _u.GetMenu(owner)
    if not menu:
        return None
    _u.SendMessageW(owner, 0x0116, menu, 0)        # WM_INITMENU
    buf = ctypes.create_unicode_buffer(256)
    for depth, text in enumerate(path):
        for i in range(_u.GetMenuItemCount(menu)):
            _u.GetMenuStringW(menu, i, buf, 256, _MF_BYPOSITION)
            if buf.value.replace("&", "").split("\t")[0].strip() != text:
                continue
            if depth == len(path) - 1:
                state = _u.GetMenuState(menu, i, _MF_BYPOSITION)
                if state == 0xFFFFFFFF:
                    return None
                if state & MF_GRAYED:
                    return False
                post_command(owner, _u.GetMenuItemID(menu, i))
                return True
            menu = _u.GetSubMenu(menu, i)
            _u.SendMessageW(owner, 0x0117, menu, depth)   # WM_INITMENUPOPUP
            break
        else:
            return None
    return None


def close_window(hwnd):
    _u.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def is_visible(hwnd):
    return bool(_u.IsWindowVisible(hwnd))


def menu_bar_titles(hwnd):
    """Titles of the window's menu bar entries ("File", "Edit", ...), without '&'."""
    hmenu = _u.GetMenu(hwnd)
    if not hmenu:
        return []
    titles = []
    for i in range(max(_u.GetMenuItemCount(hmenu), 0)):
        buf = ctypes.create_unicode_buffer(256)
        _u.GetMenuStringW(hmenu, i, buf, 256, _MF_BYPOSITION)
        titles.append(buf.value.replace("&", "").strip())
    return titles


def menu_bar_item_rect(hwnd, index):
    """Screen rectangle (left, top, right, bottom) of a menu bar entry, or None."""
    hmenu = _u.GetMenu(hwnd)
    rc = wintypes.RECT()
    if not hmenu or not _u.GetMenuItemRect(hwnd, hmenu, index, ctypes.byref(rc)):
        return None
    return rc.left, rc.top, rc.right, rc.bottom


def post_key(hwnd, vk, extended=False):
    """Posts a key press and release to a window (no global keyboard input)."""
    scan = _u.MapVirtualKeyW(vk, 0) & 0xFF
    lparam = 1 | (scan << 16) | ((1 << 24) if extended else 0)
    _u.PostMessageW(hwnd, WM_KEYDOWN, vk, lparam)
    _u.PostMessageW(hwnd, WM_KEYUP, vk, lparam | 0xC0000000)


_u.WindowFromPoint.restype = wintypes.HWND
_u.WindowFromPoint.argtypes = [wintypes.POINT]
_u.GetSystemMetrics.restype = ctypes.c_int
_u.GetSystemMetrics.argtypes = [ctypes.c_int]
_u.IsIconic.restype = wintypes.BOOL
_u.IsIconic.argtypes = [wintypes.HWND]
_u.ShowWindow.restype = wintypes.BOOL
_u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]


def window_at(x, y):
    """The window shown at screen point (x, y), or 0 if the point is off every screen."""
    left, top = _u.GetSystemMetrics(76), _u.GetSystemMetrics(77)      # virtual screen
    width, height = _u.GetSystemMetrics(78), _u.GetSystemMetrics(79)
    if not (left <= x < left + width and top <= y < top + height):
        return 0
    return _u.WindowFromPoint(wintypes.POINT(x, y)) or 0


def is_minimized(hwnd):
    return bool(_u.IsIconic(hwnd))


def restore_window(hwnd):
    _u.ShowWindow(hwnd, 9)   # SW_RESTORE


def is_maximized(hwnd):
    return bool(_u.IsZoomed(hwnd))


def maximize_window(hwnd):
    _u.ShowWindow(hwnd, 3)   # SW_MAXIMIZE


def cancel_menu(hwnd):
    _u.PostMessageW(hwnd, WM_CANCELMODE, 0, 0)


def client_rect_on_screen(hwnd):
    """(left, top, width, height) of the window's client area in screen pixels, or None."""
    pt = wintypes.POINT(0, 0)
    rc = wintypes.RECT()
    if not _u.ClientToScreen(hwnd, ctypes.byref(pt)) or not _u.GetClientRect(hwnd, ctypes.byref(rc)):
        return None
    return pt.x, pt.y, rc.right, rc.bottom


def key_down(vk):
    return bool(_u.GetAsyncKeyState(vk) & 0x8000)


def dpi_scale(hwnd):
    try:
        dpi = _u.GetDpiForWindow(hwnd)
        return dpi / 96.0 if dpi else 1.0
    except Exception:
        return 1.0
