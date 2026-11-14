"""Melodyne's Inspector (left) and Sound Editor (under the notes), shown as
on the PC everything was tested on - each time Melodyne starts and each time
a project is opened. Closed by the user while working, they stay closed until
then (asked so, 2026-10-29). (Melodyne's settings get them shown for its next
start too: mshortcuts.install_layout.)

The Sound Editor by its menu command (Options > Show Sound Editor, its tick
read as the menu would show it); the Inspector by the button at the left of
Melodyne's tool bar ("Info Pane Left"), it being shown when the Note Editor's
tool bar starts right of it (mainwin.Layout.editor_bar).
"""

from . import actuator, devlog, winapi

SOUND_EDITOR = ("Options", "Show Sound Editor")


def _inspector_shown(layout):
    bar = layout.editor_bar() if layout.ok else None
    if bar is None:
        return None
    return bar[0] - layout.origin[0] > int(100 * layout.scale)


def show(app, hwnd):
    """Both shown, if they are not (once now; the Inspector checked after)."""
    from .mainwin import Layout
    owner = winapi.root(hwnd) or hwnd
    try:
        menu, command = winapi.menu_path_item(owner, SOUND_EDITOR)
        if menu and not winapi.menu_checked(owner, menu, command):
            winapi.post_command(owner, command)
            devlog.trace("panels: the Sound Editor shown")
    except Exception:
        devlog.trace("panels: the Sound Editor not checked")
    layout = Layout(hwnd)
    if _inspector_shown(layout) is False and winapi.foreground() == owner:
        # Melodyne's tool bar button, top left (x 27, 23 px into the window).
        x = layout.origin[0] + int(27 * layout.scale)
        y = layout.origin[1] + int(23 * layout.scale)
        if actuator.click(app.processID, x, y, on_done=lambda: actuator.later(700, _check, hwnd)):
            devlog.trace("panels: the Inspector shown")


def _check(hwnd):
    from .mainwin import Layout
    devlog.trace("panels: the Inspector %s" % ("shown" if _inspector_shown(Layout(hwnd)) else "still hidden"))
