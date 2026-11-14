"""
Accessible forms over Melodyne's custom-drawn controls.

Melodyne draws its windows and dialogs itself; Windows' accessibility APIs see
no controls in them. A Form describes one such window or dialog as a set of
Fields (button, check box, drop-down, text field, read-only text). For every
field there is a real NVDA object, and the add-on moves NVDA's focus between
them with ordinary focus events, so NVDA presents everything itself: speech,
braille, NVDA+Tab, NVDA+B, object navigation, typed-character echo.

Interaction follows Windows conventions:
    Tab / Shift+Tab        next / previous control
    Space / Enter          press a button, toggle a check box
    Up / Down              change a drop-down's value directly
    Alt+Down, Enter, F4    open a drop-down's list (a real menu: arrows, Enter, Escape)
    Enter or F2            start editing a text field; Enter commits, Escape cancels
    Ctrl+Tab               next page (Preferences)
    Escape                 close the window or dialog

Actions are carried out the way a sighted user would: by clicking Melodyne's
controls (actuator.py), and Melodyne's own pop-up menus are driven with keys
posted to them (verified: they follow Up, Down, Enter and Escape). What NVDA
says afterwards is read back from the screen, never assumed.
"""

import difflib
import re
import time

import api
import controlTypes
import eventHandler
import ui
import winUser
from locationHelper import RectLTWH
from textInfos.offsets import OffsetsTextInfo
from logHandler import log
from NVDAObjects.window import Window

from . import actuator, devlog, lexicon, ocr, screen, settingsfile, winapi
from .editmodel import EditModel

BUTTON = "button"
CHECKBOX = "checkbox"
COMBO = "combo"
EDIT = "edit"
TEXT = "text"
TABS = "tabs"     # a drop-down that switches pages: shown as the tabs of a property sheet
KEYFIELD = "keyfield"   # a field that records the next key pressed (Shortcuts page)
TOGGLE = "toggle"       # a button that stays pressed (Mute, Cycle, ...)
RADIO = "radio"         # one of a group of buttons of which one is on (the editing tools)
SLIDER = "slider"       # a horizontal slider set by clicking on its track (percent)
DIAL = "dial"           # a button that switches on and off, with a volume (the metronome)
VOLUME = "volume"       # a level set by steps of the mouse wheel (the Master Volume)
STATEFUL = (CHECKBOX, TOGGLE, RADIO, DIAL)

VK_UP, VK_DOWN, VK_RETURN, VK_ESCAPE = 0x26, 0x28, 0x0D, 0x1B

POPUP_CLASS = "GNWindowMenu"


def open_lists(pid):
    """Melodyne's lists and menus open now - not its tool tips, windows of the
    same class (the Metronome dial's tip "Metronome: 0.00 dB", still shown
    after its volume was read, was taken for the Tempo options list: "already
    open, no click", a menu of one row, and the focus lost, 2026-11-12)."""
    return [hwnd for hwnd in winapi.find_windows(pid, POPUP_CLASS) if not _is_tip(hwnd)]


def _is_tip(hwnd):
    """True if the window is one of Melodyne's tool tips: a pale yellow box
    (the colour the tips are read by, soundeditor.read_tip)."""
    rect = winapi.window_rect(hwnd)
    if not rect or rect[2] <= 6 or rect[3] <= 6:
        return False
    left, top, width, height = rect
    # Several rows: the text covers much of one (41 % yellow in the middle of
    # the Metronome tip); its margins are all yellow (255, 255, 204).
    best = 0.0
    for y in sorted({top + 2, top + height // 4, top + height // 2, top + 3 * height // 4, top + height - 3}):
        pixels = ocr.colours(left + 3, y, width - 6, 1)
        if pixels:
            yellow = sum(1 for r, g, b in pixels if r > 240 and g > 240 and b < 235)
            best = max(best, yellow / float(len(pixels)))
    return best >= 0.6
NOTHING_SHOWN = "none"   # said for a drop-down that shows only "-"


# ----------------------------------------------------------------------
# Model
# ----------------------------------------------------------------------

class Field:
    """One control of a form. `rect` is (left, top, width, height) on screen;
    for a check box it is the box itself."""

    def __init__(self, kind, label, rect, description="", sensitive=False, key=None, menu=False):
        self.kind = kind
        self.menu = menu       # a button that opens one of Melodyne's menus
        self.tree = None       # shortcuts.Tree for a tree view field
        self.capturing = False # a key field waiting for its key
        self.edit = None       # EditModel while the text field is being edited
        self.label = label
        self.rect = rect
        self.description = description
        self.sensitive = sensitive
        self.key = key or label
        self.value = ""
        self.checked = False
        self.items = []        # texts seen in this drop-down's list
        self.fixed_value = ""  # value known exactly from another source (not OCR)
        self.exact = None      # callable giving the value from Melodyne's settings file, or None
        self.numeric = False   # a number field: digit keys always type plain digits
        self.empty_message = ""  # said when the drop-down shows "-" and has no list
        self.approx = False    # a slider read by its knob's place: a percent either way
        self.sliding = False   # a slider's knob is on its way
        self.slide_at = 0.0    # ... since then
        self.goal = None       # ... to this value
        self.want = None       # ... and keys have sent it on to this
        self.probe = None      # callable(field) -> on/off, for buttons that show their state
        self.group = ""        # radio buttons with the same group exclude each other
        self.digits = False    # OCR of the value: letters that look like digits are digits
        self.correct = None    # callable(text) -> text putting right a known OCR misreading
        self.zoom = False      # always read enlarged (small text OCR gets wrong at 2x)
        self.reader = None     # callable(field) -> text read without OCR (letter shapes), or None
        self.track = None      # slider: (x at 0, x at 100, y) on screen
        self.typed = ""        # slider: digits typed, set with Enter
        self.volatile = False  # a value that follows the playhead (Tempo, Position): not said old
        self.read_at = 0.0     # when the value was last read
        self.greyable = False  # an icon button Melodyne greys out when it is unavailable
        self.why_no_change = ""  # said after "no change" when a toggle did not switch
        self.bang = ""           # said for a leading "!" (kept, not cleaned away)
        self.unavailable = False
        self.editing = False
        self.form = None
        self.index = 0
        self.obj = None

    @property
    def center(self):
        left, top, width, height = self.rect
        return left + width // 2, top + height // 2

    def value_rect(self):
        left, top, width, height = self.rect
        if self.kind in (COMBO, TABS):
            return (left + 2, top, max(8, width - 16), height)   # without the arrows
        if self.label.startswith("Search"):
            # Melodyne's search fields: a magnifier at the left, a clear button at the right.
            return (left + 16, top, max(8, width - 32), height)
        return self.rect

    def clean(self, text):
        """OCR text of the value, corrected; snapped to a known list item if close."""
        text = " ".join(text.split())
        if self.bang and re.match(r"^!\s*\S", text):
            # Melodyne's own "!" before the value (the Inspector's Input "! 1-2"
            # with the DirectX device, 2026-11-11): said, not dropped as a
            # stroke of the frame.
            return "%s, %s" % (re.sub(r"^!\s*", "", text), self.bang)
        # A stroke OCR makes of a field's frame ("\ 440.0 Hz"), not text.
        text = re.sub(r"^[\\|/!l]\s+(?=\S)", "", text)
        text = re.sub(r"[_|]+$", "", text).strip()      # the text cursor
        text = lexicon.correct(text)
        if self.digits:
            text = screen.as_digits(text)
        if self.correct is not None:
            text = self.correct(text)
        if self.items and text not in self.items:
            return screen.closest(text, self.items) or text
        return text


class Form:
    """A window or dialog: title, text and fields; `controller` performs the actions."""

    def __init__(self, controller, hwnd, form_id, title, description, fields, default=None, cancel=None,
                 identity=None):
        self.controller = controller
        self.hwnd = hwnd
        self.id = form_id
        # Forms with the same identity are one dialog to NVDA (the pages of
        # Preferences): moving between them does not announce the dialog again.
        self.identity = identity or form_id
        self.title = title
        self.description = description
        self.fields = list(fields)
        self.default = default      # key of the field Enter on a check box presses
        self.cancel = cancel        # key of the field Escape presses (None: close the window)
        self.menu = None            # Popup while a drop-down list is open
        self.opening = False        # a drop-down list is being opened and read
        self.arrows_move = False    # arrows go from control to control (message boxes)
        self.role = controlTypes.Role.DIALOG   # a panel of the main window is a tool bar
        self.dialog = FormObject(chooseBestAPI=False, form=self)
        for i, field in enumerate(self.fields):
            field.form = self
            field.index = i
            field.obj = OBJECT_CLASSES[field.kind](chooseBestAPI=False, field=field)

    def field(self, key):
        for f in self.fields:
            if f.key == key:
                return f
        return None

    def first(self):
        return self.field(self.default) if self.default else (self.fields[0] if self.fields else None)

    def focus(self, field):
        if field is None:
            return
        if field.volatile and field.edit is None and time.time() - field.read_at > 0.5 and                 hasattr(self.controller, "read_values"):
            # It follows the playhead (Tempo, Position): read afresh first, so
            # focus says the value now - an old tempo was said, then the new
            # one ("about 60.83", "about 78.83", 2026-11-08). At most 600 ms.
            field.read_at = time.time()
            gone = [False]

            def go():
                if not gone[0]:
                    gone[0] = True
                    eventHandler.queueEvent("gainFocus", field.obj)

            self.controller.read_values(self, [field], go)
            actuator.later(600, go)
            return
        eventHandler.queueEvent("gainFocus", field.obj)

    def move(self, field, step):
        if self.fields:
            self.focus(self.fields[(field.index + step) % len(self.fields)])

    @property
    def signature(self):
        return (self.id, tuple(f.key for f in self.fields))


def _tidy_list(field, names):
    """Rows of a list read by OCR, put right in place (`names` changed):
    the tick of the chosen row read as a letter ("V 48.000 kHz", 2026-10-29),
    and a number lost before its unit ("Samples" for 512 Samples, the rows
    after it 1024, 2048 ...: Buffer size doubles, 2026-10-21)."""
    for i, n in enumerate(names):
        if n:
            names[i] = re.sub(r"^[Vv✓√]\s+(?=\d)", "", n)
    if field.label == "Buffer size":
        for i, n in enumerate(names):
            if n and not re.search(r"\d", n):
                after = re.match(r"(\d+)\s", names[i + 1] or "") if i + 1 < len(names) else None
                before = re.match(r"(\d+)\s", names[i - 1] or "") if i > 0 else None
                if after and int(after.group(1)) % 2 == 0:
                    names[i] = "%d Samples" % (int(after.group(1)) // 2)
                elif before:
                    names[i] = "%d Samples" % (int(before.group(1)) * 2)


class Popup:
    """An open pop-up menu of Melodyne (a drop-down's list)."""

    def __init__(self, field, hwnd, rect, rows, checked, highlight):
        self.field = field
        self.hwnd = hwnd
        self.rect = rect            # screen (left, top, width, height)
        self.rows = rows            # [(text, cy relative to the top)]
        self.checked = checked
        self.highlight = highlight
        self.checked_rows = set()   # a menu of options: all rows with a tick
        # Rows Melodyne's highlight skips (greyed: Paste Settings before any
        # Copy Settings, 2026-11-12), and the one of them said last (-1: none).
        self.greyed = set()
        self.virtual = -1
        self.layout = None
        self.offset = 0
        self.visible = rect
        self.menu = MenuObject(chooseBestAPI=False, popup=self)
        self.items = [MenuItemObject(chooseBestAPI=False, popup=self, index=i) for i in range(len(rows))]


# ----------------------------------------------------------------------
# NVDA objects
# ----------------------------------------------------------------------

class MelodyneVirtual(Window):
    """Base: a control drawn by Melodyne inside one of its windows."""

    def __init__(self, hwnd):
        super().__init__(windowHandle=hwnd)

    def event_gainFocus(self):
        devlog.trace("focus: %s %s" % (self.role.name if hasattr(self.role, "name") else self.role, self.name))
        super().event_gainFocus()


    def _states(self):
        return {controlTypes.State.FOCUSABLE}

    def _get_states(self):
        # Real controls report FOCUSED while they have the focus, and NVDA
        # relies on it: without it "not checked" is never announced.
        states = set(self._states())
        if api.getFocusObject() is self:
            states.add(controlTypes.State.FOCUSED)
        field = getattr(self, "field", None)
        if field is not None and field.unavailable:
            states.add(controlTypes.State.UNAVAILABLE)
        return states

    isFocusable = True

    def _get_processID(self):
        return winapi.thread_and_process(self.windowHandle)[1]

    def _get_isInForeground(self):
        return True

    def _get_hasFocus(self):
        return api.getFocusObject() == self

    def _get_keyboardShortcut(self):
        return None

    def _get_firstChild(self):
        return None


class FormObject(MelodyneVirtual):
    def __init__(self, form):
        self.form = form
        super().__init__(form.hwnd)

    def _get_role(self):
        return self.form.role

    def _isEqual(self, other):
        return other.form.identity == self.form.identity

    def _get_name(self):
        return self.form.title

    def _get_description(self):
        return self.form.description or None

    def _states(self):
        return set()

    def _get_parent(self):
        return self.form.controller.parent_object(self.form)

    def _get_children(self):
        return [f.obj for f in self.form.fields]

    def _get_childCount(self):
        return len(self.form.fields)

    def _get_firstChild(self):
        return self.form.fields[0].obj if self.form.fields else None

    def _get_lastChild(self):
        return self.form.fields[-1].obj if self.form.fields else None

    def _get_next(self):
        return None

    def _get_previous(self):
        return None

    def _get_location(self):
        return winapi.window_rect(self.form.hwnd) and RectLTWH(*winapi.window_rect(self.form.hwnd))


class FieldObject(MelodyneVirtual):
    def __init__(self, field):
        self.field = field
        super().__init__(field.form.hwnd)

    def _isEqual(self, other):
        return other.field.form.id == self.field.form.id and other.field.key == self.field.key

    def _get_name(self):
        return self.field.label

    def _get_description(self):
        return self.field.description or None

    def _get_parent(self):
        return self.field.form.dialog

    def _states(self):
        return {controlTypes.State.FOCUSABLE}

    def _sibling(self, step):
        fields = self.field.form.fields
        i = self.field.index + step
        return fields[i].obj if 0 <= i < len(fields) else None

    def _get_next(self):
        return self._sibling(1)

    def _get_previous(self):
        return self._sibling(-1)

    def _get_location(self):
        return RectLTWH(*self.field.rect)

    @property
    def _controller(self):
        return self.field.form.controller

    def event_gainFocus(self):
        super().event_gainFocus()
        self._controller.remember(self.field)

    def script_next(self, gesture):
        self.field.form.move(self.field, 1)

    def script_previous(self, gesture):
        self.field.form.move(self.field, -1)

    def script_escape(self, gesture):
        if self.field.form.opening:
            self.field.form.opening = False   # the list is closed as soon as it is there
            return
        self._controller.escape(self.field.form)

    def script_nextPage(self, gesture):
        self._controller.switch_page(self.field.form, 1)

    def script_previousPage(self, gesture):
        self._controller.switch_page(self.field.form, -1)

    def script_activate(self, gesture):
        self._controller.press(self.field)

    __gestures = {
        "kb:tab": "next",
        "kb:shift+tab": "previous",
        "kb:escape": "escape",
        "kb:control+tab": "nextPage",
        "kb:control+shift+tab": "previousPage",
    }


class ButtonObject(FieldObject):
    role = controlTypes.Role.BUTTON

    def _states(self):
        states = {controlTypes.State.FOCUSABLE}
        if self.field.menu:
            states.add(controlTypes.State.HASPOPUP)
        return states

    def script_arrow(self, gesture):
        # In a message box the arrows go from button to button; in a settings
        # window they do nothing (only Tab moves), as the user asked.
        if self.field.form.arrows_move:
            step = 1 if gesture.mainKeyName.lower() in ("downarrow", "rightarrow") else -1
            self.field.form.move(self.field, step)

    __gestures = {
        "kb:enter": "activate",
        "kb:numpadEnter": "activate",
        "kb:space": "activate",
        "kb:downArrow": "arrow",
        "kb:rightArrow": "arrow",
        "kb:upArrow": "arrow",
        "kb:leftArrow": "arrow",
    }


class CheckBoxObject(FieldObject):
    role = controlTypes.Role.CHECKBOX

    def _states(self):
        states = {controlTypes.State.FOCUSABLE, controlTypes.State.CHECKABLE}
        if self.field.checked:
            states.add(controlTypes.State.CHECKED)
        return states

    def script_enter(self, gesture):
        # As in Windows dialogs: Enter presses the default button, Space toggles.
        form = self.field.form
        default = form.field(form.default) if form.default else None
        if default is not None and default is not self.field:
            self._controller.press(default)

    def script_arrow(self, gesture):
        if self.field.form.arrows_move:
            step = 1 if gesture.mainKeyName.lower() in ("downarrow", "rightarrow") else -1
            self.field.form.move(self.field, step)

    __gestures = {
        "kb:space": "activate",
        "kb:enter": "enter",
        "kb:numpadEnter": "enter",
        "kb:downArrow": "arrow",
        "kb:rightArrow": "arrow",
        "kb:upArrow": "arrow",
        "kb:leftArrow": "arrow",
    }


class ToggleButtonObject(FieldObject):
    """A button that stays pressed: NVDA says "pressed" / "not pressed"."""

    role = controlTypes.Role.TOGGLEBUTTON

    def _states(self):
        states = {controlTypes.State.FOCUSABLE}
        if self.field.checked:
            states.add(controlTypes.State.PRESSED)
        return states

    def script_arrow(self, gesture):
        if self.field.form.arrows_move:
            step = 1 if gesture.mainKeyName.lower() in ("downarrow", "rightarrow") else -1
            self.field.form.move(self.field, step)

    __gestures = {
        "kb:space": "activate",
        "kb:enter": "activate",
        "kb:numpadEnter": "activate",
        "kb:rightArrow": "arrow",
        "kb:leftArrow": "arrow",
    }


class DialObject(ToggleButtonObject):
    """The metronome: Space switches it, Up / Down turn its volume a step
    (0.7 dB), Page Up / Page Down 5 steps, Home / End to the loudest and
    softest. The controller does it (turn_dial, toggle_dial)."""

    def _get_value(self):
        return self.field.value or None

    def event_gainFocus(self):
        super().event_gainFocus()
        ready = getattr(self._controller, "dial_focused", None)
        if ready is not None:
            ready(self.field)

    def _turn(self, notches=0, end=None):
        self._controller.turn_dial(self.field, notches, end)

    def script_up(self, gesture):
        self._turn(1)

    def script_down(self, gesture):
        self._turn(-1)

    def script_pageUp(self, gesture):
        self._turn(5)

    def script_pageDown(self, gesture):
        self._turn(-5)

    def script_home(self, gesture):
        self._turn(end="top")

    def script_end(self, gesture):
        self._turn(end="bottom")

    __gestures = {
        "kb:upArrow": "up",
        "kb:downArrow": "down",
        "kb:pageUp": "pageUp",
        "kb:pageDown": "pageDown",
        "kb:home": "home",
        "kb:end": "end",
    }


class VolumeObject(FieldObject):
    """The Master Volume: Up / Down a step, Page Up / Page Down 5 steps,
    Home / End the loudest and softest, 0 back to 0 dB. The controller does
    it (turn_volume, reset_volume)."""

    role = controlTypes.Role.SLIDER

    def _get_value(self):
        return self.field.value or None

    def event_gainFocus(self):
        super().event_gainFocus()
        ready = getattr(self._controller, "volume_focused", None)
        if ready is not None:
            ready(self.field)

    def _turn(self, notches=0, end=None):
        self._controller.turn_volume(self.field, notches, end)

    def script_up(self, gesture):
        self._turn(1)

    def script_down(self, gesture):
        self._turn(-1)

    def script_pageUp(self, gesture):
        self._turn(5)

    def script_pageDown(self, gesture):
        self._turn(-5)

    def script_home(self, gesture):
        self._turn(end="top")

    def script_end(self, gesture):
        self._turn(end="bottom")

    def script_arrow(self, gesture):
        step = 1 if gesture.mainKeyName.lower() == "rightarrow" else -1
        side = getattr(self._controller, "volume_side", None)
        if side is not None and side(self.field, step):
            return
        if self.field.form.arrows_move:
            self.field.form.move(self.field, step)

    def script_zero(self, gesture):
        self._controller.reset_volume(self.field)

    def _extra(self, gesture, key):
        """Keys some sliders use (the Sound Editor's: fine steps, choosing
        bars, the envelope ruler); elsewhere they go on to Melodyne as before."""
        hook = getattr(self._controller, "volume_key", None)
        if hook is not None and hook(self.field, key):
            return
        gesture.send()

    def script_fineUp(self, gesture):
        self._extra(gesture, "fine_up")

    def script_fineDown(self, gesture):
        self._extra(gesture, "fine_down")

    def script_select(self, gesture):
        self._extra(gesture, "select")

    def script_octaves(self, gesture):
        self._extra(gesture, "octaves")

    def script_clear(self, gesture):
        self._extra(gesture, "clear")

    def script_zoomIn(self, gesture):
        self._extra(gesture, "zoom_in")

    def script_zoomOut(self, gesture):
        self._extra(gesture, "zoom_out")

    __gestures = {
        "kb:upArrow": "up",
        "kb:downArrow": "down",
        "kb:shift+upArrow": "fineUp",
        "kb:shift+downArrow": "fineDown",
        "kb:space": "select",
        "kb:shift+space": "octaves",
        "kb:backspace": "clear",
        "kb:control+pageUp": "zoomIn",
        "kb:control+pageDown": "zoomOut",
        "kb:pageUp": "pageUp",
        "kb:pageDown": "pageDown",
        "kb:home": "home",
        "kb:end": "end",
        "kb:rightArrow": "arrow",
        "kb:leftArrow": "arrow",
        "kb:0": "zero",
        "kb:numLockNumpad0": "zero",
        "kb:۰": "zero",       # the Persian keyboard's zero key
        "kb:٠": "zero",       # the Arabic one
    }


class RadioButtonObject(ToggleButtonObject):
    """One of a group of buttons of which one is chosen (the editing tools)."""

    role = controlTypes.Role.RADIOBUTTON

    def _states(self):
        states = {controlTypes.State.FOCUSABLE, controlTypes.State.CHECKABLE}
        if self.field.checked:
            states.add(controlTypes.State.CHECKED)
        return states

    def script_arrow(self, gesture):
        form = self.field.form
        step = 1 if gesture.mainKeyName.lower() in ("downarrow", "rightarrow") else -1
        if form.arrows_move:
            form.move(self.field, step)
            return
        # As in Windows: the arrows go round the group and choose. (They did
        # nothing at all in Quantize Time, 2026-11-03.)
        group = self._group()
        if len(group) > 1:
            target = group[(group.index(self.field) + step) % len(group)]
            form.focus(target)
            self._controller.press(target)

    __gestures = {
        "kb:upArrow": "arrow",
        "kb:downArrow": "arrow",
    }

    def _group(self):
        return [f for f in self.field.form.fields if f.kind == RADIO and f.group == self.field.group]

    def _get_positionInfo(self):
        group = self._group()
        return {"indexInGroup": group.index(self.field) + 1, "similarItemsInGroup": len(group)}


class SliderObject(FieldObject):
    """A slider in percent: arrows 1 step, Page Up/Down 10, Home/End the
    ends; or type the number and press Enter."""

    role = controlTypes.Role.SLIDER

    def _get_value(self):
        return self.field.value or None

    def _states(self):
        return {controlTypes.State.FOCUSABLE}

    def _step(self, delta=None, to=None):
        self.field.typed = ""
        self._controller.set_slider(self.field, delta=delta, to=to)

    def script_up(self, gesture):
        self._step(delta=1)

    def script_down(self, gesture):
        self._step(delta=-1)

    def script_pageUp(self, gesture):
        self._step(delta=10)

    def script_pageDown(self, gesture):
        self._step(delta=-10)

    def script_home(self, gesture):
        self._step(to=0)

    def script_end(self, gesture):
        self._step(to=100)

    def script_digit(self, gesture):
        ch = gesture.mainKeyName[-1]
        if ch.isdigit() and len(self.field.typed) < 3:
            self.field.typed += ch
            speak_character(ch)

    def script_enter(self, gesture):
        if self.field.typed:
            value = int(self.field.typed)
            self.field.typed = ""
            self._controller.set_slider(self.field, to=value)
        else:
            form = self.field.form
            default = form.field(form.default) if form.default else None
            if default is not None:
                self._controller.press(default)

    def script_backspace(self, gesture):
        if self.field.typed:
            gone, self.field.typed = self.field.typed[-1], self.field.typed[:-1]
            speak_character(gone)

    __gestures = dict(
        [("kb:%d" % d, "digit") for d in range(10)]
        + [("kb:numLockNumpad%d" % d, "digit") for d in range(10)]
        + [
            ("kb:rightArrow", "up"), ("kb:upArrow", "up"),
            ("kb:leftArrow", "down"), ("kb:downArrow", "down"),
            ("kb:pageUp", "pageUp"), ("kb:pageDown", "pageDown"),
            ("kb:home", "home"), ("kb:end", "end"),
            ("kb:enter", "enter"), ("kb:numpadEnter", "enter"),
            ("kb:backspace", "backspace"),
        ]
    )


class ComboBoxObject(FieldObject):
    role = controlTypes.Role.COMBOBOX

    def _get_value(self):
        return self.field.value or None

    def _states(self):
        return {controlTypes.State.FOCUSABLE, controlTypes.State.COLLAPSED}

    def script_open(self, gesture):
        self._controller.open_list(self.field)

    def script_down(self, gesture):
        self._controller.step(self.field, 1)

    def script_up(self, gesture):
        self._controller.step(self.field, -1)

    __gestures = {
        "kb:alt+downArrow": "open",
        "kb:f4": "open",
        "kb:enter": "open",
        "kb:numpadEnter": "open",
        "kb:space": "open",
        "kb:downArrow": "down",
        "kb:upArrow": "up",
    }


class FieldTextInfo(OffsetsTextInfo):
    """The text of a Melodyne text field for NVDA's review cursor, NVDA+Up and
    the like: what is being typed while editing, else the field's value."""

    def _getStoryText(self):
        return self.obj.review_text()

    def _getStoryLength(self):
        return len(self._getStoryText())

    def _getCaretOffset(self):
        return min(self.obj.review_caret(), self._getStoryLength())

    def _setCaretOffset(self, offset):
        pass

    def _getSelectionOffsets(self):
        offset = self._getCaretOffset()
        return offset, offset


def speak_character(ch):
    """What NVDA says when the cursor lands on a character ("blank" at the end)."""
    import speech
    if ch:
        speech.speakSpelling(ch)
    else:
        ui.message("blank")


class EditObject(FieldObject):
    """A Melodyne text field presented as a Windows edit field (see EditModel)."""

    role = controlTypes.Role.EDITABLETEXT
    TextInfo = FieldTextInfo

    def review_text(self):
        edit = self.field.edit
        return edit.text if edit is not None else (self.field.value or "")

    def review_caret(self):
        edit = self.field.edit
        return edit.caret if edit is not None else 0

    def _get_value(self):
        text = self.review_text()
        return text or None

    def _states(self):
        states = {controlTypes.State.FOCUSABLE, controlTypes.State.EDITABLE}
        if self.field.edit is not None and self.field.edit.all_selected:
            states.add(controlTypes.State.SELECTED)
        return states

    def event_typedCharacter(self, ch):
        edit = self.field.edit
        if edit is not None:
            if ch == "\b":
                gone = edit.backspace()
                if not edit.text:
                    ui.message("blank")
                elif gone:
                    speak_character(gone[-1])
                return
            if ch >= " ":
                edit.type(ch)
        super().event_typedCharacter(ch)

    def navigate(self, where, gesture=None):
        """Left, Right, Home, End, Delete, Up, Down while editing."""
        edit = self.field.edit
        if edit is None:
            return
        if where in ("up", "down"):
            # A one-line field: Up and Down read the line, as in Windows.
            if edit.text:
                import speech
                speech.speakText(edit.text)
            else:
                ui.message("blank")
            return
        if where == "delete":
            edit.delete()
        else:
            edit.move(where)
        if gesture is not None:
            gesture.send()
        speak_character(edit.char_at_caret())

    def script_enter(self, gesture):
        if self.field.editing:
            before = self._controller.face(self.field)
            gesture.send()
            self._controller.end_edit(self.field, before=before)
        else:
            self._controller.begin_edit(self.field)

    def script_edit(self, gesture):
        if not self.field.editing:
            self._controller.begin_edit(self.field)

    def script_escape(self, gesture):
        if self.field.editing:
            gesture.send()
            self._controller.end_edit(self.field, cancelled=True)
        else:
            self._controller.escape(self.field.form)

    def script_next(self, gesture):
        if self.field.editing:
            self._controller.commit_edit(self.field, then=lambda: self.field.form.move(self.field, 1))
        else:
            self.field.form.move(self.field, 1)

    def script_previous(self, gesture):
        if self.field.editing:
            self._controller.commit_edit(self.field, then=lambda: self.field.form.move(self.field, -1))
        else:
            self.field.form.move(self.field, -1)

    __gestures = {
        "kb:enter": "enter",
        "kb:numpadEnter": "enter",
        "kb:f2": "edit",
        "kb:escape": "escape",
    }


class TextObject(FieldObject):
    """Information Melodyne shows as plain text: a read-only edit field, as in
    Windows - the arrows walk through its characters."""

    role = controlTypes.Role.EDITABLETEXT
    TextInfo = FieldTextInfo
    _caret = 0

    def review_text(self):
        return self.field.value or ""

    def review_caret(self):
        return self._caret

    def _get_value(self):
        return self.field.value or None

    def _states(self):
        return {controlTypes.State.FOCUSABLE, controlTypes.State.READONLY}

    def script_char(self, gesture):
        text = self.review_text()
        key = gesture.mainKeyName.lower()
        if key == "leftarrow":
            self._caret = max(0, self._caret - 1)
        elif key == "rightarrow":
            self._caret = min(len(text), self._caret + 1)
        elif key == "home":
            self._caret = 0
        elif key == "end":
            self._caret = len(text)
        speak_character(text[self._caret] if self._caret < len(text) else "")

    def script_line(self, gesture):
        import speech
        if self.review_text():
            speech.speakText(self.review_text())
        else:
            ui.message("blank")

    __gestures = {
        "kb:leftArrow": "char",
        "kb:rightArrow": "char",
        "kb:home": "char",
        "kb:end": "char",
        "kb:upArrow": "line",
        "kb:downArrow": "line",
    }

class TabObject(FieldObject):
    """A page selector, presented like the tabs of a Windows property sheet:
    NVDA says only the page ("Audio tab 4 of 5")."""

    role = controlTypes.Role.TAB

    def _get_name(self):
        return self.field.value or self.field.label

    def _states(self):
        return {controlTypes.State.FOCUSABLE}

    def _get_positionInfo(self):
        items = self.field.items
        if self.field.value in items:
            return {"indexInGroup": items.index(self.field.value) + 1, "similarItemsInGroup": len(items)}
        return {}

    def script_forward(self, gesture):
        self._controller.step(self.field, 1)

    def script_back(self, gesture):
        self._controller.step(self.field, -1)

    __gestures = {
        "kb:rightArrow": "forward",
        "kb:downArrow": "forward",
        "kb:leftArrow": "back",
        "kb:upArrow": "back",
    }


class KeyFieldObject(FieldObject):
    """A field that takes a key, not text (Melodyne's "search by key"):
    Enter, then the key; Delete clears it."""

    role = controlTypes.Role.EDITABLETEXT

    def _get_value(self):
        return self.field.value or None

    def _states(self):
        return {controlTypes.State.FOCUSABLE, controlTypes.State.READONLY}

    def script_record(self, gesture):
        self._controller.capture_key(self.field)

    def script_clear(self, gesture):
        self._controller.clear_key(self.field)

    def script_escape(self, gesture):
        if self.field.capturing:
            self._controller.end_capture(self.field, cancelled=True)
            return
        self._controller.escape(self.field.form)

    __gestures = {
        "kb:enter": "record",
        "kb:numpadEnter": "record",
        "kb:delete": "clear",
        "kb:backspace": "clear",
    }


OBJECT_CLASSES = {
    KEYFIELD: KeyFieldObject,
    TABS: TabObject,
    BUTTON: ButtonObject,
    CHECKBOX: CheckBoxObject,
    TOGGLE: ToggleButtonObject,
    DIAL: DialObject,
    VOLUME: VolumeObject,
    RADIO: RadioButtonObject,
    SLIDER: SliderObject,
    COMBO: ComboBoxObject,
    EDIT: EditObject,
    TEXT: TextObject,
}


class MenuObject(MelodyneVirtual):
    role = controlTypes.Role.POPUPMENU

    def __init__(self, popup):
        self.popup = popup
        super().__init__(popup.hwnd)

    def _isEqual(self, other):
        return other.popup is self.popup

    def _get_name(self):
        return self.popup.field.label

    def _states(self):
        return set()

    def _get_parent(self):
        return self.popup.field.obj

    def _get_children(self):
        return list(self.popup.items)

    def _get_firstChild(self):
        return self.popup.items[0] if self.popup.items else None

    def _get_location(self):
        return RectLTWH(*self.popup.rect)


class MenuItemObject(MelodyneVirtual):
    role = controlTypes.Role.MENUITEM

    def __init__(self, popup, index):
        self.popup = popup
        self.index = index
        super().__init__(popup.hwnd)

    def _isEqual(self, other):
        return other.popup is self.popup and other.index == self.index

    def _get_name(self):
        return self.popup.rows[self.index][0]

    def _states(self):
        states = {controlTypes.State.FOCUSABLE}
        rows = self.popup.checked_rows
        if rows or getattr(self.popup, "checkable", False):
            states.add(controlTypes.State.CHECKABLE)
            if self.index in rows:
                states.add(controlTypes.State.CHECKED)
        elif self.index == self.popup.checked:
            states.add(controlTypes.State.CHECKED)
        if self.index in self.popup.greyed:
            states.add(controlTypes.State.UNAVAILABLE)
        return states

    def _get_positionInfo(self):
        return {"indexInGroup": self.index + 1, "similarItemsInGroup": len(self.popup.rows)}

    def _get_parent(self):
        return self.popup.menu

    def _get_next(self):
        items = self.popup.items
        return items[self.index + 1] if self.index + 1 < len(items) else None

    def _get_previous(self):
        return self.popup.items[self.index - 1] if self.index > 0 else None

    def _get_location(self):
        left, top, width, _height = self.popup.rect
        return RectLTWH(left, top + self.popup.rows[self.index][1] - 8, width, 16)

    @property
    def _controller(self):
        return self.popup.field.form.controller

    def script_down(self, gesture):
        self._controller.menu_move(self.popup, VK_DOWN)

    def script_up(self, gesture):
        self._controller.menu_move(self.popup, VK_UP)

    def script_choose(self, gesture):
        self._controller.menu_choose(self.popup)

    def script_cancel(self, gesture):
        self._controller.menu_cancel(self.popup)

    __gestures = {
        "kb:downArrow": "down",
        "kb:upArrow": "up",
        "kb:enter": "choose",
        "kb:numpadEnter": "choose",
        "kb:space": "choose",
        "kb:tab": "choose",
        "kb:escape": "cancel",
        "kb:alt+upArrow": "cancel",
        "kb:f4": "cancel",
    }


# ----------------------------------------------------------------------
# Actions
# ----------------------------------------------------------------------

class FormController:
    """Carries out what the user asks a form to do, and reads the result back.

    Subclasses say which windows hold the form (`parent_object`), what Escape
    and Ctrl+Tab do, and how a form is (re)built.
    """

    def __init__(self, app):
        self.app = app
        self._confirm = (None, 0.0)
        self._parked = None      # pointer position to put back after a drop-down
        self._lists = {}         # (form identity, field key) -> items seen in that list

    @property
    def pid(self):
        return self.app.processID

    # -- to override ----------------------------------------------------

    def parent_object(self, form):
        from NVDAObjects.IAccessible import getNVDAObjectFromEvent
        return getNVDAObjectFromEvent(form.hwnd, winUser.OBJID_CLIENT, 0)

    def escape(self, form):
        cancel = form.field(form.cancel) if form.cancel else None
        if cancel is not None:
            self.press(cancel)
        else:
            winapi.close_window(form.hwnd)

    def switch_page(self, form, step):
        pass

    def after_press(self, field):
        """A button was clicked: the window will change; subclasses look again."""

    def value_changed(self, field, old):
        """A drop-down's value changed. Return True if the form is rebuilt and
        focused again (the Preferences page), so nothing else is announced."""
        return False

    def value_committed(self, field):
        """Enter or Tab took a typed value (before it is read back)."""

    def value_taken(self, field, old):
        """A typed value read back, different from before (Melodyne took it)."""

    def value_typed(self, field, typed, old):
        """Enter or Tab took `typed` into the field (`old`: its value before)."""

    def value_changed_handles(self, field):
        """True if value_changed rebuilds the form for this field (no verification needed here)."""
        return False

    def remember(self, field):
        """The field got the focus."""

    # -- reading values -------------------------------------------------

    def read_values(self, form, fields=None, done=None, _waited=0):
        """Reads values (OCR) and check marks (pixels) of the fields, then calls done()."""
        if form.menu is None and winapi.find_windows(self.pid, POPUP_CLASS) and _waited < 20:  # (tips too)
            # One of Melodyne's lists is open over the window: what is under it
            # would be read as values (seen 2026-10-21). Wait for it to close.
            actuator.later(100, self.read_values, form, fields, done, _waited + 1)
            return
        fields = [f for f in (fields or form.fields)]
        for f in fields:
            if f.kind in STATEFUL:
                f.checked = self._probe_checkbox(f)
            if f.greyable:
                f.unavailable = screen.is_greyed(ocr.luminance(*f.rect))
        wanted = [f for f in fields if f.kind in (COMBO, EDIT, TEXT, KEYFIELD, SLIDER)]
        if not wanted:
            if done:
                done()
            return
        rects = [f.value_rect() for f in wanted]
        left = min(r[0] for r in rects) - 4
        top = min(r[1] for r in rects) - 4
        right = max(r[0] + r[2] for r in rects) + 4
        bottom = max(r[1] + r[3] for r in rects) + 4

        def got(lines):
            missing = []
            for f in wanted:
                if f.reader is not None:
                    value = f.reader(f)
                    # Nothing at all: not drawn yet - unread, not "none".
                    if value == "" and f.kind == SLIDER:
                        value = None
                    if value is not None:
                        f.value = value if value not in ("", "-") else NOTHING_SHOWN
                        continue
                text = screen.words_in(lines or [], f.value_rect())
                if text and screen.sane(text):
                    f.value = f.clean(text)
                elif f.kind != COMBO or f.value not in f.items:
                    # A drop-down keeps a value taken from its own list (exact);
                    # anything else unread is better left blank than guessed.
                    f.value = ""
                exact = f.exact() if f.exact else ""
                if exact:
                    f.value = exact
                elif (not text or len(text.strip()) <= 2 or not any(c.isalnum() for c in text)) \
                        and f.kind in (COMBO, TEXT, EDIT) and self._shows_dash(f):
                    # Melodyne shows "-" when there is nothing to choose
                    # (Default input with the DirectX device - seen 2026-10-21).
                    f.value = NOTHING_SHOWN
                elif not (text and screen.sane(text)) and not f.fixed_value and f.kind != KEYFIELD:
                    missing.append(f)
                if f.fixed_value:
                    f.value = f.fixed_value
                elif f.zoom and f not in missing:
                    missing.append(f)     # small text read badly at the normal size
            now = time.time()
            for f in wanted:
                f.read_at = now
            devlog.trace("values: %s" % [(f.label, f.value) for f in wanted])
            self._zoom_read(missing, done)

        if not self._ocr(left, top, right - left, bottom - top, got, margin=6):
            actuator.later(300, self.read_values, form, fields, done)

    @staticmethod
    def _shows_dash(field):
        """True if the box shows only Melodyne's "-": by its shape, with the
        box's frame left out (the Inspector's boxes, read 2 px larger, have
        their frame in the picture: some said "blank" for "-", 2026-10-22)."""
        from . import glyphs
        lum = ocr.luminance(*field.value_rect())
        if not lum:
            return False
        return screen.lone_dash(lum) or glyphs.read(lum, {}) == "-"

    def face(self, field):
        """A fingerprint of what the control shows (to see when Melodyne redraws it)."""
        return ocr.signature(*field.value_rect(), step=1)

    def read_after_redraw(self, field, before, done, tries=15):
        """Reads the field once Melodyne has redrawn it (its picture differs from
        `before`), or after 1.5 s. Measured 2026-10-21: reading 150-450 ms after
        a choice could still show the old value."""
        if tries > 0 and self.face(field) == before:
            actuator.later(100, self.read_after_redraw, field, before, done, tries - 1)
            return
        actuator.later(80, self.read_values, field.form, [field], done)

    def _zoom_read(self, fields, done):
        """Values the overall reading missed, read again one by one at 3x.

        Measured 2026-10-20: Windows OCR never reads a lone short value ("m")
        and reads "WAV" only from 3x up, but it reads "Minor: m" when the
        label is on the same line. So the zoomed area reaches left over the
        label, and only the words inside the control are kept.
        """
        if not fields:
            if done:
                done()
            return
        field, rest = fields[0], fields[1:]
        left, top, width, height = field.value_rect()
        reach = min(120, left - winapi.window_rect(field.form.hwnd)[0] - 4) if winapi.window_rect(field.form.hwnd) else 0
        area = (left - max(0, reach), top - 2, width + max(0, reach), height + 4)

        def got(lines):
            text = screen.words_in(lines or [], field.value_rect(), pad=6)
            devlog.trace("zoom %s area=%s read=%r -> %r" % (
                field.label, area, [screen.line_text(l) for l in lines or []], text))
            if text and screen.sane(text):
                field.value = field.clean(text)
                self._zoom_read(rest, done)
                return
            self._anchored_read(field, lambda: self._zoom_read(rest, done))

        # A white margin around it: without one Windows OCR missed "1-2" next to
        # "Default input:" (measured 2026-10-21).
        if not self._ocr(*area, got, factor=3, margin=8):
            actuator.later(300, self._zoom_read, fields, done)

    def _anchored_read(self, field, then, tries=5):
        """Last try for a short value: OCR with a known word put in front of it
        ("4/4" is read only like that, 2026-10-21). The control's frame is
        left out (3 px all round)."""
        left, top, width, height = field.value_rect()
        inset = 3
        area = (left + inset, top + inset, width - 2 * inset, height - 2 * inset)

        def got(text):
            devlog.trace("anchored %s -> %r" % (field.label, text))
            if text and screen.sane(text):
                field.value = field.clean(text)
            then()

        if area[2] <= 0 or area[3] <= 0:
            then()
        elif not ocr.recognize_value(*area, got):
            if tries > 0:
                actuator.later(200, self._anchored_read, field, then, tries - 1)
            else:
                then()

    def _ocr(self, left, top, width, height, on_lines, factor=None, light_text=False, margin=0):
        return ocr.recognize(left, top, width, height, on_lines, factor=factor,
                             light_text=light_text, margin=margin)

    def _probe_checkbox(self, field):
        if field.probe is not None:
            return field.probe(field)
        left, top, width, height = field.rect
        lum = ocr.luminance(left, top, width + 1, height + 1)
        return screen.tick_in_box(lum)

    # -- buttons and check boxes ---------------------------------------

    def press(self, field, _restored=False):
        if field.unavailable:
            ui.message("unavailable")
            return
        if any(f.sliding and time.time() - f.slide_at < 2.0 for f in field.form.fields):
            # A key held on a slider, then Enter: OK takes the value asked for.
            actuator.later(50, self.press, field, _restored)
            return
        top = winapi.root(field.form.hwnd) or field.form.hwnd
        if winapi.is_minimized(top) and not _restored:
            # Minimized (Win+D, seen 2026-10-21) its controls are off screen:
            # bring the window back, as Windows does when it is chosen.
            winapi.restore_window(top)
            actuator.later(500, self.press, field, True)
            return
        if field.kind == COMBO or field.menu:
            self.open_list(field)
            return
        if field.kind == TABS:
            return
        if field.kind == EDIT:
            self.begin_edit(field)
            return
        if field.kind == TEXT:
            return
        if field.kind == DIAL and hasattr(self, "toggle_dial"):
            self.toggle_dial(field)
            return
        if field.sensitive:
            pending, until = self._confirm
            if pending != field.key or time.time() > until:
                self._confirm = (field.key, time.time() + 6)
                ui.message("%s: press again to confirm." % field.label)
                return
        self._confirm = (None, 0.0)
        x, y = field.center
        if not actuator.click(self.pid, x, y):
            ui.message("Melodyne is not in front")
            return
        devlog.trace("pressed %s (%s)" % (field.label, field.form.id))
        if field.kind == RADIO and field.checked:
            ui.message("checked")   # already the chosen one: nothing changes
        elif field.kind in STATEFUL:
            actuator.later(150, self._after_toggle, field, field.checked, 20)
        else:
            self.after_press(field)

    # -- sliders ----------------------------------------------------------

    @staticmethod
    def slider_percent(field):
        # The last number: "0 to 80 %" (notes with different settings) is
        # where the knob is, at the highest.
        import re
        numbers = re.findall(r"\d+", field.value or "")
        return int(numbers[-1]) if numbers else None

    def set_slider(self, field, delta=None, to=None):
        """A key on a slider. Keys that come while the knob is on its way (a
        key held down) only move where it is going: each started a move of its
        own from a value not read yet, and presses were lost. The last value is
        said, when the keys stop."""
        current = self.slider_percent(field)
        sliding = field.sliding and time.time() - field.slide_at < 2.0
        if to is None:
            # (From where the knob is going: the value shown is the one it left.)
            base = (field.goal if field.want is None else field.want) if sliding else (current or 0)
            to = base + (delta or 0)
        to = max(0, min(100, to))
        if sliding:
            field.want = to
            return
        if current == to:
            if delta is None:
                ui.message(field.value or "")    # (Home at the start, End at the end)
            return                               # at the end: nothing happens, as in Windows
        field.sliding, field.slide_at, field.goal, field.want = True, time.time(), to, None
        self._slide(field, to)

    def _slid(self, field, to, old):
        """The knob has come to `to`: on to where keys sent it meanwhile, else
        the value said."""
        want, field.want = field.want, None
        field.slide_at = time.time()
        # (Not once the window is closed or behind another: the track's place
        # would be a click on whatever is there now.)
        if want is not None and want != to and winapi.foreground() == field.form.hwnd:
            field.goal = want
            self._slide(field, want)
            return
        field.sliding = False
        self._restore_pointer()
        if field.value != old:
            eventHandler.queueEvent("valueChange", field.obj)
        elif self.slider_percent(field) != to:
            ui.message("%s, not changed" % (field.value or ""))
        else:
            ui.message(field.value or "")

    def _slide(self, field, to, tries=3):
        """Sets a slider by clicking on its track: Melodyne's sliders jump to
        where the track is clicked (verified 2026-10-21 on Correct Pitch:
        x 1000 of 905..1091 gave 51 %). The value shown afterwards is read
        and, if a step off, put right with another click."""
        current = self.slider_percent(field)
        x0, x100, y = field.track

        def at(value):
            # The middle of the value's pixels: aiming at their start gave
            # one less now and then (13 % for 14 %, 2026-10-22). (x100 may be
            # left of x0: Note Leveling's second slider, 2026-11-03.)
            at_x = x0 + (x100 - x0) * (value + 0.5) / 100.0
            return int(round(min(max(x0, x100), max(min(x0, x100), at_x))))

        x = at(to)
        if current is not None and abs(to - current) < 10 and tries == 3:
            # A small step: the knob is dragged there in one go (two clicks,
            # away and back, took twice as long).
            before = self.face(field)
            old = field.value

            def dragged():
                def check():
                    self._near_enough(field, to, before)
                    if self.slider_percent(field) != to:
                        self._slide(field, to, tries=2)   # the sure way
                        return
                    self._slid(field, to, old)
                self._slider_redrawn(field, before, check, 40)

            moved = actuator.drag(self.pid, at(current), y, x, y, on_done=dragged)
            if isinstance(moved, tuple) and self._parked is None:
                self._parked = moved
            if not moved:
                field.sliding = False
                ui.message("Melodyne is not in front")
            return
        if current is not None and abs(to - current) < 10:
            # The target is under the knob (about 12 px wide), and a click on
            # the knob does not move it: jump away first, then to the target.
            away = to + 25 if to < 75 else to - 25
            far = int(round(x0 + (x100 - x0) * away / 100.0))
            first = self.face(field)
            if not self._slider_click(far, y):
                field.sliding = False
                ui.message("Melodyne is not in front")
                return
            # The target is clicked as soon as Melodyne shows the first jump
            # (fixed waits made a step take 830 ms, 2026-10-22; clicking too
            # early made the jump's value read as the result).
            def jumped():
                if self.face(field) == first:
                    # Not even a jump far off: a greyed slider (Note Leveling
                    # with one note), and no use trying on for seconds.
                    field.want = None
                    self._slid(field, to, field.value)
                    return
                self._set_slider_at(field, to, x, y, tries)

            actuator.later(20, self._slider_redrawn, field, first, jumped, 40, False)
            return
        self._set_slider_at(field, to, x, y, tries)

    def _near_enough(self, field, to, before):
        """A value read by the knob's place is a percent either way (2 px a
        percent): the one asked for, when it is that near - and the slider was
        seen to change: "1 %" was said for a greyed one that stayed at 0 (Note
        Leveling with one note, 2026-11-03)."""
        got = self.slider_percent(field)
        if field.approx and got is not None and abs(got - to) <= 1 and self.face(field) != before:
            field.value = "%d %%" % to

    def _slider_click(self, x, y):
        """A click on a slider's track. The pointer is not put back at once:
        moved too soon, it dragged the knob along (47 % instead of 0 %,
        seen 2026-10-21); it goes back when the value has been read."""
        old = actuator.click(self.pid, x, y, restore=False)
        if isinstance(old, tuple) and self._parked is None:
            self._parked = old
        return bool(old)

    def _set_slider_at(self, field, to, x, y, tries):
        before = self.face(field)
        if not self._slider_click(x, y):
            field.sliding = False
            ui.message("Melodyne is not in front")
            return
        old = field.value

        def check():
            self._near_enough(field, to, before)
            got = self.slider_percent(field)
            if got is not None and got != to and tries > 1:
                # A pixel off: away, then one pixel further or back (a click
                # straight beside it would land on the knob).
                x0, x100, _y = field.track
                away = to + 25 if to < 75 else to - 25
                far = int(round(x0 + (x100 - x0) * away / 100.0))
                nx = x + (1 if (got < to) == (x100 > x0) else -1)
                first = self.face(field)
                if self._slider_click(far, y):
                    actuator.later(20, self._slider_redrawn, field, first,
                                   lambda: self._set_slider_at(field, to, nx, y, tries - 1), 40, False)
                else:
                    field.sliding = False
                return
            self._slid(field, to, old)

        actuator.later(25, self._slider_redrawn, field, before, check, 40)

    def _slider_redrawn(self, field, before, then, tries, read=True):
        """then() as soon as Melodyne has redrawn the slider (its picture
        differs from `before`), or after a second - with its value read first
        (by letter shapes: no OCR wait) unless `read` is False."""
        if tries > 0 and self.face(field) == before:
            actuator.later(25, self._slider_redrawn, field, before, then, tries - 1, read)
            return
        if read:
            self.read_values(field.form, [field], then)
        else:
            then()

    def _after_toggle(self, field, before, tries):
        value = self._probe_checkbox(field)
        if value == before and tries > 1:
            actuator.later(60, self._after_toggle, field, before, tries - 1)
            return
        field.checked = value
        devlog.trace("check box %s: %s" % (field.label, value))
        if value == before:
            # Melodyne did not take the click (Note Assignment Mode without
            # activation, seen 2026-10-21): say so rather than nothing.
            why = field.why_no_change() if callable(field.why_no_change) else field.why_no_change
            ui.message("no change" + (". " + why if why else ""))
            return
        if field.kind == RADIO:
            for other in field.form.fields:
                if other is not field and other.kind == RADIO and other.group == field.group:
                    other.checked = self._probe_checkbox(other)
        field.obj.invalidateCache()
        eventHandler.queueEvent("stateChange", field.obj)
        if field.kind != CHECKBOX:
            self.after_press(field)

    # -- drop-downs -----------------------------------------------------

    _popup_gen = 0

    def _open_popup(self, field, then):
        """Clicks the drop-down and calls then(popup_hwnd) once its list is open.

        One list at a time: a newer Enter ends the wait of the one before.
        (Enter pressed again while the Tempo options list was slow to come:
        both waits took the list, and it closed by itself under Down and Up -
        the arrows then moved notes, 2026-11-12.)"""
        FormController._popup_gen += 1
        gen = FormController._popup_gen
        x, y = field.center
        if open_lists(self.pid):
            # The list of the Enter before came meanwhile: taken as it is. A
            # click now would land on its first row - "Edit Tempo", checked,
            # which closes the Tempo Editor.
            devlog.trace("list %s: already open, no click" % field.label)
        else:
            old = actuator.click(self.pid, x, y, restore=False, settle=200 if field.menu else 0,
                                 guard=lambda: gen == FormController._popup_gen
                                 and not open_lists(self.pid))
            if not old:
                ui.message("Melodyne is not in front")
                return
            if isinstance(old, tuple) and self._parked is None:
                self._parked = old
        again = [field.menu]       # one more click allowed (a menu button's, see wait)

        def wait(tries):
            if gen != FormController._popup_gen:
                return             # (a newer Enter waits for the list now)
            # (No second click by itself any more: with the Tempo Editor open
            # the list came late - after 1.5 s, after 2.5 s too - and the
            # second click landed on its first row, the checked "Edit Tempo",
            # which closed the Tempo Editor (2026-11-12, twice). Enter again
            # is the user's: by then a late list has come or will not.)
            found = open_lists(self.pid)
            if not found and again[0] and tries == 25:
                # Nothing after 1.5 s: the click was not taken (the Tempo Editor
                # open). Once more - safe now: a list open the moment before
                # the button goes down stops this click (guard), so it can never
                # land on a row ("Edit Tempo", which closes the editor).
                again[0] = False
                devlog.trace("list %s: not open after 1.5 s, clicked again (guarded)" % field.label)
                actuator.click(self.pid, x, y, restore=False, settle=200,
                               guard=lambda: gen == FormController._popup_gen
                               and not open_lists(self.pid))
                actuator.later(40, wait, 40)
                return
            if found:
                # The list opens with the current value under the pointer, and
                # Melodyne highlights what the pointer is over (white text on
                # grey, which OCR misreads). Moving the pointer onto the
                # window's title bar, clear of the list, removes that.
                win = winapi.window_rect(field.form.hwnd)
                if win:
                    winUser.setCursorPos(win[0] + win[2] - 50, win[1] + 12)
                actuator.later(60, settle, found[-1], None, 12)
            elif tries > 0:
                actuator.later(40, wait, tries - 1)
            else:
                self._restore_pointer()
                devlog.trace("list %s: not open after 2.5 s" % field.label)
                if field.value == NOTHING_SHOWN and field.empty_message:
                    ui.message(field.empty_message)
                elif field.menu:
                    ui.message("The list did not open; press Enter again")
                else:
                    ui.message("The list did not open")

        def settle(hwnd, last, tries):
            # Melodyne slides its lists in; read only once the picture holds still.
            if gen != FormController._popup_gen:
                return
            rect = winapi.window_rect(hwnd)
            sig = (rect, ocr.signature(*rect, step=2)) if rect else None
            if sig is not None and sig == last or tries <= 0:
                then(hwnd)
            else:
                actuator.later(50, settle, hwnd, sig, tries - 1)

        # Up to 2.5 s: with the Tempo Editor open Melodyne took 0.96 s to show
        # the Tempo options list, and 1 s was too short ("The list did not
        # open", 2026-11-08). A list there sooner is taken at once.
        actuator.later(60, wait, 60)

    def _restore_pointer(self):
        if self._parked:
            try:
                winUser.setCursorPos(*self._parked)
            except Exception:
                pass
            self._parked = None

    def before_list(self, field):
        """True if the controller handles opening this list itself."""
        return False

    def open_list(self, field, found=None):
        """Alt+Down: the drop-down's list as a menu NVDA can walk. `found`: a
        list already open (its window), taken as it is."""
        if found is None and self.before_list(field):
            return
        field.form.opening = True
        face_before = self.face(field)

        def opened(hwnd):
            if not field.form.opening:   # cancelled (Escape) while it opened
                winapi.post_key(hwnd, VK_ESCAPE)
                self._restore_pointer()
                return

            def show(popup):
                if not field.form.opening:
                    winapi.post_key(hwnd, VK_ESCAPE)
                    self._restore_pointer()
                    return
                field.form.opening = False
                popup.face_before = face_before
                self._show_popup(popup)

            self._read_popup(field, hwnd, show)

        if found is not None:
            opened(found)
            return
        self._open_popup(field, opened)

    def _read_popup(self, field, hwnd, then):
        """Reads an open list: its rows, which one is checked (the current
        value) and which one Melodyne highlights; then(popup)."""
        rect = winapi.window_rect(hwnd)
        if not rect:
            return
        # Part of the list may be above the top of the screen (see PopupLayout).
        offset = max(0, -rect[1])
        visible = (rect[0], rect[1] + offset, rect[2], rect[3] - offset)
        scale = winapi.dpi_scale(field.form.hwnd)
        row_h = 15 * scale
        if not field.items:
            field.items = list(self._lists.get((field.form.identity, field.key), ()))
        if screen.uniform_height(rect[3], row_h):
            # A plain list (measured: rows of 15 px from the top, 2026-10-20).
            # Rows come from geometry; names from the list seen before, or
            # read row by row - OCR of the whole list runs rows together and
            # misplaces them.
            count = int(round(rect[3] / row_h))
            if len(field.items) == count:
                layout = screen.PopupLayout([], rect[3], row_h, known=field.items, pad=0)
                self._finish_popup(field, hwnd, rect, offset, visible, layout, then)
                return

            def got_all(lines):
                # One pass over the whole list; rows it ran together or
                # missed are read again one by one in _finish_popup.
                texts = [(lexicon.correct(t), cy - rect[1]) for t, cy in screen.popup_rows(lines or [])]
                texts = [(t, cy) for t, cy in texts if screen.sane(t)]
                layout = screen.PopupLayout(texts, rect[3], row_h, pad=0)
                self._finish_popup(field, hwnd, rect, offset, visible, layout, then)

            if not self._ocr(*visible, got_all, factor=2, margin=8):
                actuator.later(200, self._read_popup, field, hwnd, then)
            return

        def got(lines):
            texts = [(lexicon.correct(t), cy - rect[1]) for t, cy in screen.popup_rows(lines or [])]
            if not texts:
                ui.message("The list could not be read")
                self._restore_pointer()
                return
            if screen.regular_rows([cy for _t, cy in texts], row_h):
                layout = screen.PopupLayout(texts, rect[3], row_h, known=field.items)
            else:
                layout = screen.RowsLayout(texts, rect[3])
            self._finish_popup(field, hwnd, rect, offset, visible, layout, then)

        if not self._ocr(*visible, got, factor=3):
            actuator.later(300, self._read_popup, field, hwnd, then)

    def _finish_popup(self, field, hwnd, rect, offset, visible, layout, then):
        lum = ocr.luminance(*visible)
        rows = [(n, layout.center(i)) for i, n in enumerate(layout.names)]
        popup = Popup(field, hwnd, rect, rows,
                      screen.layout_checked(lum, offset, layout),
                      screen.layout_highlight(lum, offset, layout))
        popup.layout, popup.offset, popup.visible = layout, offset, visible
        if field.menu:
            # A menu of options: every ticked row is "checked", the others
            # "not checked" (a drop-down has one chosen value only).
            popup.checked_rows = set(screen.layout_checked_all(lum, offset, layout))
            if len(popup.checked_rows) == layout.count:
                # Every row "ticked": a menu without a tick column, whose text
                # starts where ticks would be (Tempo options, 2026-10-21).
                popup.checked_rows = set()
                popup.checked = -1
        # (Not "none", the word for a drop-down showing "-": with DirectX
        # Default input showed "-", then with Realtek ASIO its list's checked
        # row "1-2" was named "none" - and that list kept, 2026-11-12.)
        if 0 <= popup.checked < layout.count and field.value and field.kind == COMBO \
                and field.value != NOTHING_SHOWN and not (field.bang and field.bang in field.value) \
                and screen.sane(field.value) and not (field.items and len(field.items) == layout.count):
            # The checked row is the value the drop-down shows, which reads
            # far better than the same text white on grey in the list.
            layout.names[popup.checked] = field.value
        missing = [i for i, n in enumerate(layout.names) if not n and layout.band(i)[0] >= offset]

        def ready():
            _tidy_list(field, layout.names)
            if all(layout.names) and NOTHING_SHOWN not in layout.names:
                field.items = list(layout.names)
                self._lists[(field.form.identity, field.key)] = list(layout.names)
            popup.rows = [(n or "unnamed item", layout.center(i)) for i, n in enumerate(layout.names)]
            known = getattr(self, "menu_checked_rows", None)
            if field.menu and not popup.checked_rows and known is not None:
                # A menu Melodyne draws without ticks (Tempo options): which
                # row is on, from elsewhere - "checked" / "not checked".
                try:
                    rows = known(field, list(layout.names))
                except Exception:
                    rows = None
                if rows is not None:
                    popup.checked_rows = set(rows)
                    popup.checkable = True
            devlog.trace("list %s: %s checked=%s highlight=%s" % (
                field.label, layout.names, popup.checked, popup.highlight))
            then(popup)

        self._fill_names(popup, missing, ready)
    def _fill_names(self, popup, rows, done):
        """Reads rows the first OCR pass missed (often the highlighted row:
        white text on grey) one by one, enlarged, and names them."""
        if not rows:
            done()
            return
        i, rest = rows[0], rows[1:]
        y0, y1 = popup.layout.band(i)
        left, top, width, _h = popup.rect
        skip = int(16 * winapi.dpi_scale(popup.field.form.hwnd))   # the check-mark column
        area = (left + skip, top + y0, max(8, width - skip), max(8, y1 - y0))
        grey = i == popup.highlight

        def got(lines):
            text = " ".join(screen.line_text(l) for l in lines or []).strip()
            if text and screen.sane(text):
                popup.layout.names[i] = lexicon.correct(text)
                devlog.trace("list row %d read: %r" % (i, text))
                self._fill_names(popup, rest, done)
                return

            # A short item ("! 1") is read only with a word in front of it.
            def anchored(text):
                devlog.trace("list row %d anchored: %r" % (i, text))
                if text and screen.sane(text):
                    popup.layout.names[i] = lexicon.correct(text)
                self._fill_names(popup, rest, done)

            if not ocr.recognize_value(*area, anchored):
                self._fill_names(popup, rest, done)

        if not self._ocr(*area, got, factor=3, light_text=grey, margin=12):
            actuator.later(200, self._fill_names, popup, rows, done)

    def _show_popup(self, popup):
        popup.field.form.menu = popup
        index = popup.highlight if popup.highlight >= 0 else max(popup.checked, 0)
        eventHandler.queueEvent("gainFocus", popup.items[index])

    def _popup_highlight(self, popup):
        lum = ocr.luminance(*popup.visible)
        return screen.layout_highlight(lum, popup.offset, popup.layout)

    def _goto(self, popup, target, then, tries=3):
        """Moves Melodyne's highlight to row `target`, then calls then().

        Measured 2026-10-20: a freshly opened list may have no highlight, and
        its first Down then goes to the top row whatever the current value
        is. So from no highlight one Down is pressed and the row it reached
        is read from the pixels; from there the add-on steps to the target,
        reading the result back each time.
        """
        if tries <= 0:
            then()
            return
        if popup.highlight < 0:
            presses = [VK_DOWN]
        else:
            delta = target - popup.highlight
            if delta == 0:
                then()
                return
            presses = [VK_DOWN if delta > 0 else VK_UP] * abs(delta)
        for i, vk in enumerate(presses):
            actuator.later(15 * i, winapi.post_key, popup.hwnd, vk)

        def check():
            popup.highlight = self._popup_highlight(popup)
            if popup.highlight < 0:
                then()
                return
            self._goto(popup, target, then, tries - 1)

        actuator.later(15 * len(presses) + 110, check)
    def _base(self, popup):
        """The row a move starts from: highlighted, else the current value (checked)."""
        if popup.virtual >= 0:
            return popup.virtual
        if popup.highlight >= 0:
            return popup.highlight
        if popup.checked >= 0:
            return popup.checked
        if popup.field.menu:
            return 0      # a menu opens on its first row (that is the one said)
        values = [t for t, _cy in popup.rows]
        return values.index(popup.field.value) if popup.field.value in values else -1

    def menu_move(self, popup, vk):
        base = self._base(popup)
        target = max(0, min(len(popup.rows) - 1, base + (1 if vk == VK_DOWN else -1)))
        if base >= 0 and target == base:
            return  # first or last row: stay silent, as Windows lists do

        def moved():
            index = popup.highlight if popup.highlight >= 0 else target
            if 0 <= popup.highlight != target:
                # Melodyne's highlight did not reach the row - it skips greyed
                # ones (Down stayed on Copy Settings: Paste Settings, "2 of 3",
                # was never said, 2026-11-12). The row is said, unavailable;
                # Enter on it chooses nothing.
                popup.greyed.add(target)
                popup.virtual = index = target
            else:
                popup.virtual = -1
            eventHandler.queueEvent("gainFocus", popup.items[index])

        self._goto(popup, target, moved)

    def menu_choose(self, popup, _moved=False):
        field = popup.field
        import time as _time
        self._list_chosen_at = _time.time()
        if getattr(field, "label", "") == "Tempo options":
            # Its state, kept from when the list opened ("Tempo Editor closed"),
            # was said as the focus came back - just before the editor opened
            # (2026-11-14). The change itself is said.
            field.description = ""
        if popup.virtual >= 0:
            # (Melodyne's highlight is on another row: Enter would choose that.)
            ui.message("unavailable")
            return
        if popup.highlight < 0 and field.menu and not _moved:
            # A menu said its first row ("Edit Tempo 1 of 2") but Melodyne
            # highlights none until a key moves it: Enter then did nothing
            # (Tempo options, 2026-11-08). The row is highlighted first.
            base = self._base(popup)
            if 0 <= base < len(popup.rows):
                def moved():
                    if popup.highlight < 0 and base == 0:
                        # The highlight not seen in the pixels (2026-11-10), but
                        # from no highlight Melodyne's first Down goes to the
                        # top row (measured 2026-10-20): that row it is.
                        popup.highlight = 0
                    self.menu_choose(popup, _moved=True)
                self._goto(popup, base, moved)
                return
        instead = getattr(self, "menu_command_instead", None)
        if field.menu and instead is not None and 0 <= popup.highlight < len(popup.rows):
            try:
                handled = instead(field, popup.rows[popup.highlight][0])
            except Exception:
                handled = False
                log.debugWarning("Melodyne Access: menu command not taken over", exc_info=True)
            if handled:
                # The controller does it another way: the list is closed.
                field.form.menu = None
                winapi.post_key(popup.hwnd, VK_ESCAPE)
                actuator.later(450, self._after_menu_command, field)
                return
        old = field.value
        field.form.menu = None
        if popup.highlight < 0:
            # Enter on the current value: nothing to change.
            winapi.post_key(popup.hwnd, VK_ESCAPE)
            actuator.later(200, self._back_to_field, field)
            return
        winapi.post_key(popup.hwnd, VK_RETURN)
        before = getattr(popup, "face_before", None)
        if field.menu:
            # A menu command may open a window of its own (Open..., Save...):
            # the focus goes there; only if nothing opened does it come back.
            actuator.later(450, self._after_menu_command, field)
            told = getattr(self, "menu_command_chosen", None)
            if told is not None:
                try:
                    told(field, popup.rows[popup.highlight][0])
                except Exception:
                    log.debugWarning("Melodyne Access: menu command not followed", exc_info=True)
            return
        field.value = popup.rows[popup.highlight][0]
        actuator.later(150, self._after_choice, field, old, before)

    def _after_menu_command(self, field):
        self._restore_pointer()
        if winapi.foreground() == field.form.hwnd:
            field.form.focus(field)

    def menu_cancel(self, popup):
        winapi.post_key(popup.hwnd, VK_ESCAPE)
        popup.field.form.menu = None
        actuator.later(200, self._back_to_field, popup.field)

    def _back_to_field(self, field):
        self._restore_pointer()
        field.form.focus(field)

    def _after_choice(self, field, old, before=None):
        self._restore_pointer()
        chosen = field.value          # the row chosen in the list (exact)

        def done(again=True):
            # A reading that still shows another item of the list may be from
            # before Melodyne redrew: it is believed only if it holds.
            if chosen and field.value != chosen and field.value in field.items and again:
                field.value = chosen
                actuator.later(500, self.read_values, field.form, [field], lambda: done(again=False))
                return
            if field.value not in field.items and chosen:
                field.value = chosen
            if field.value != old and self.value_changed(field, old):
                return
            field.form.focus(field)

        if before is not None and chosen != old:
            self.read_after_redraw(field, before, done)
        else:
            actuator.later(250, self.read_values, field.form, [field], done)

    def select_index(self, field, index, done=None):
        """Chooses row `index` of a drop-down whose items are known, without OCR.

        The list is opened, its rows are taken from geometry (height / number
        of items), Melodyne's highlight is read from the pixels and moved to
        the row with posted keys, and Enter chooses it. done(ok) follows.
        """
        count = len(field.items)

        def opened(hwnd):
            rect = winapi.window_rect(hwnd)
            if not rect:
                finish(False)
                return
            row_h = 15 * winapi.dpi_scale(field.form.hwnd)
            if field.kind == COMBO and not field.menu and screen.uniform_height(rect[3], row_h)                     and int(round(rect[3] / row_h)) != count:
                # The list is not the one known: another audio device offers
                # other sample rates and inputs (DirectX 7 rates, Realtek ASIO
                # 6). Its rows taken from the old count would be the wrong
                # ones: closed, forgotten, and read anew on the next press.
                devlog.trace("select %s: the list has %d rows, %d known - read anew" % (
                    field.label, int(round(rect[3] / row_h)), count))
                field.items = []
                self._lists.pop((field.form.identity, field.key), None)
                winapi.post_key(hwnd, VK_ESCAPE)
                actuator.later(120, finish, False)
                return
            offset = max(0, -rect[1])
            visible = (rect[0], rect[1] + offset, rect[2], rect[3] - offset)
            layout = screen.PopupLayout([], rect[3], rect[3] / float(count), known=field.items)
            lum = ocr.luminance(*visible)
            rows = [(n, layout.center(i)) for i, n in enumerate(layout.names)]
            popup = Popup(field, hwnd, rect, rows, screen.layout_checked(lum, offset, layout),
                          screen.layout_highlight(lum, offset, layout))
            popup.layout, popup.offset, popup.visible = layout, offset, visible

            def confirm():
                ok = popup.highlight == index
                winapi.post_key(hwnd, VK_RETURN if ok else VK_ESCAPE)
                actuator.later(120, finish, ok)

            self._goto(popup, index, confirm)

        def finish(ok):
            self._restore_pointer()
            devlog.trace("select %s row %d: %s" % (field.label, index, "ok" if ok else "failed"))
            if done:
                done(ok)

        self._open_popup(field, opened)

    def step(self, field, direction):
        """Up / Down on a closed drop-down: the previous / next value, as in Windows."""
        old = field.value
        before = self.face(field)
        if not field.items:
            field.items = list(self._lists.get((field.form.identity, field.key), ()))
        if field.items and old in field.items:
            # Items known from an earlier look at the list: answer at once,
            # let Melodyne follow, then check what it shows.
            target = field.items.index(old) + direction
            if not 0 <= target < len(field.items):
                return  # first or last value: nothing happens, as in Windows
            field.value = field.items[target]
            if not self.value_changed(field, old):
                eventHandler.queueEvent("valueChange", field.obj)
            self._want_row(field, target)
            return

        self._step_by_list(field, direction, old, before)

    # One choice at a time per drop-down: quick Up / Down presses each opened
    # Melodyne's list over the last one's, most failed, and the value stayed
    # on another item than the one said (Audio file format, 2026-11-12). Now
    # the newest wish is chosen once the choice under way has ended.
    _choosing = {}

    def _want_row(self, field, index):
        key = (field.form.identity, field.key)
        run = self._choosing.get(key)
        if run is not None and run["busy"] and time.time() - run["since"] < 8:
            run["want"] = index
            return
        run = {"busy": False, "want": index, "since": 0.0}
        self._choosing[key] = run
        self._run_choice(field, run, 2)

    def _run_choice(self, field, run, tries):
        run["busy"], run["since"] = True, time.time()
        index = run["want"]
        before = self.face(field)

        def after(ok):
            if not field.items:
                # (The list turned out other than known: what Melodyne shows
                # is said; the next press reads the list.)
                run["busy"] = False
                self.read_values(field.form, [field],
                                 lambda: eventHandler.queueEvent("valueChange", field.obj))
                return
            if run["want"] != index:
                self._run_choice(field, run, 2)        # a newer press: that one
                return
            if not ok and tries > 1:
                actuator.later(150, self._run_choice, field, run, tries - 1)
                return
            run["busy"] = False
            if self.value_changed_handles(field):
                return
            expected = field.items[index]
            field.value = expected

            def checked(again=True):
                # Only a different item of the list is news; an OCR misreading
                # ("+101ø" for "+/o/ø") is not, and the selection stands.
                # Melodyne may not have redrawn yet (seen 2026-10-21: the old
                # value read back 150 ms after the choice), so a different
                # value counts only when a second reading agrees.
                if field.value not in field.items or field.value == expected:
                    field.value = expected
                    return
                if again:
                    field.value = expected
                    actuator.later(500, self.read_values, field.form, [field],
                                   lambda: checked(again=False))
                    return
                eventHandler.queueEvent("valueChange", field.obj)

            self.read_after_redraw(field, before, checked)

        self.select_index(field, index, after)

    def _step_by_list(self, field, direction, old, before):
        """Up / Down with the items not known yet: the list opened and read."""
        def opened(hwnd):
            self._read_popup(field, hwnd, chosen)

        def chosen(popup):
            base = self._base(popup)
            target = base + direction
            if base < 0 or not 0 <= target < len(popup.rows):
                winapi.post_key(popup.hwnd, VK_ESCAPE)
                actuator.later(300, finish)
                return

            def confirm():
                winapi.post_key(popup.hwnd, VK_RETURN if popup.highlight == target else VK_ESCAPE)
                actuator.later(150, finish)

            self._goto(popup, target, confirm)

        def finish():
            self._restore_pointer()

            def done():
                if field.value != old:
                    if not self.value_changed(field, old):
                        eventHandler.queueEvent("valueChange", field.obj)

            self.read_after_redraw(field, before, done)

        self._open_popup(field, opened)

    # -- key fields -----------------------------------------------------

    def park(self, form):
        """Takes the keyboard away from a field that records keys."""

    def capture_key(self, field):
        if not actuator.click(self.pid, *field.center):
            return
        field.capturing = True
        ui.message("Press the key to search for. Escape cancels.")

    def key_captured(self, field, name=None):
        """The key went to Melodyne: stop recording; the field shows that key."""
        self.end_capture(field, name=name)

    def end_capture(self, field, cancelled=False, name=None):
        field.capturing = False
        actuator.later(250, self.park, field.form)
        if name:
            # The key pressed is known exactly; short names such as "F9" are
            # what OCR reads worst.
            field.value = name
            eventHandler.queueEvent("valueChange", field.obj)
            return

        def done():
            eventHandler.queueEvent("valueChange", field.obj)

        actuator.later(650, self.read_values, field.form, [field], done)

    def clear_key(self, field):
        """The clear button at the right end of the field."""
        left, top, width, height = field.rect
        actuator.click(self.pid, left + width - int(9 * winapi.dpi_scale(field.form.hwnd)), top + height // 2)
        actuator.later(250, self.park, field.form)

        def done():
            ui.message(field.value or "blank")

        actuator.later(600, self.read_values, field.form, [field], done)

    # -- text fields ----------------------------------------------------

    def begin_edit(self, field, then=None):
        """Starts editing a text field (Melodyne: a double click, which selects
        the whole text - verified). With `then`, nothing is said and then() runs
        once the field is ready, to pass on the key that started the editing."""
        if field.editing:
            if then:
                then()
            return
        x, y = field.center
        field.editing = True
        text = field.value or ""
        if field.numeric and text != NOTHING_SHOWN:
            # The number only: the Tempo field's value is said "about 75.01"
            # (Melodyne shows "~ 75.01"), and Backspace went through
            # "1 0 dot 5 7 space t u o b" of words that are not in it (2026-11-12).
            text = re.sub(r"^[^\d\-.]+", "", text).strip()
        elif text == NOTHING_SHOWN:
            text = ""
        field.edit = EditModel(text)
        if not actuator.click(self.pid, x, y, double=True,
                              on_done=(lambda: actuator.later(60, then)) if then else None):
            field.editing = False
            field.edit = None
            ui.message("Melodyne is not in front")
            return
        devlog.trace("editing %s" % field.label)
        if not then:
            ui.message("editing, %s selected" % (field.value or "blank"))

    def _finish_edit(self, field, cancelled, before, then=None):
        """After Enter, Tab or Escape: the value Melodyne keeps is read back and
        said (it may format it, "12" -> "12 GB", or refuse it, "zzz")."""
        edit, field.edit = field.edit, None
        field.editing = False
        old = field.value
        if not cancelled:
            try:
                self.value_committed(field)
                if edit is not None:
                    self.value_typed(field, edit.text, old)
            except Exception:
                log.debugWarning("Melodyne Access: value_committed failed", exc_info=True)
        if field.label.startswith("Search") and not cancelled and edit is not None:
            # A search field keeps what was typed (and OCR misreads short words).
            field.value = edit.text
            if then:
                then()
            elif field.value != old:
                eventHandler.queueEvent("valueChange", field.obj)
            else:
                ui.message(field.value or "blank")
            return

        def done():
            if not cancelled and field.value != old:
                try:
                    self.value_taken(field, old)
                except Exception:
                    log.debugWarning("Melodyne Access: value_taken failed", exc_info=True)
            if then:
                then()
                return
            if field.value != old:
                eventHandler.queueEvent("valueChange", field.obj)
            else:
                ui.message(field.value or "blank")

        if field.exact and not cancelled:
            # Melodyne saves its settings file the moment the value is taken:
            # wait for that save, then say the exact value from the file.
            self._await_saved(field, settingsfile.saved_at(), done, 12)
        elif before is not None:
            actuator.later(100, self.read_after_redraw, field, before, done, 6)
        else:
            actuator.later(300, self.read_values, field.form, [field], done)

    def _await_saved(self, field, since, done, tries):
        if tries > 0 and settingsfile.saved_at() == since:
            actuator.later(100, self._await_saved, field, since, done, tries - 1)
            return
        # An unchanged value (or a refused one Melodyne puts back) is not
        # saved again: then the file still holds the value on screen.
        field.value = field.exact() or field.value
        devlog.trace("exact %s = %r (%s)" % (field.label, field.value, "saved" if tries else "not saved"))
        done()

    def end_edit(self, field, cancelled=False, before=None):
        """Enter or Escape went to the field."""
        self._finish_edit(field, cancelled, before)

    def commit_edit(self, field, then=None):
        """Tab while editing: commit (Enter to the field), then move on."""
        before = self.face(field)
        winapi.post_key(winapi.foreground(), VK_RETURN)
        self._finish_edit(field, False, before, then)