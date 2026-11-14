"""Alt+4 Amplitude, Alt+3 Formants, Alt+1 back to the Main Tool: the chosen
notes' loudness and formants by the keys that move their pitch.

With Melodyne's Amplitude Tool on, its Move Up / Down (Ctrl+Up / Down) change a
note's loudness by 1 dB and its Nudge (Ctrl+Shift+Up / Down) by 0.1 dB; with the
Formant Tool on, by 100 and 1 cents - pitch and time stay (verified 2026-11-03,
by the Inspector and MIDI). The tool bar then shows that value, not the note's
name: the keys and what is said follow the tool that is on (`mode`).
"""

import time

import ui

from . import actuator, devlog, winapi

MODES = {"Amplitude Tool": "amplitude", "Formant Tool": "formant"}
HINTS = {
    "amplitude": "Ctrl+Up and Down change a decibel, with Shift a tenth. Alt+1 ends it",
    "formant": "Ctrl+Up and Down change 100 cents, with Shift 1 cent. Alt+1 ends it",
}


class NoteParams:
    mode = None        # "amplitude", "formant", None: the tool that is on
    _busy_at = 0.0     # since when a tool is being chosen
    _seen = None       # the tool the tool bar showed lit last
    _hinted = ()       # modes whose keys were told already

    def __init__(self, nav):
        self.nav = nav
        self.main = nav.main

    @property
    def busy(self):
        # (By the clock: a click refused half way never says it is over.)
        return time.time() - self._busy_at < 4.0

    @busy.setter
    def busy(self, on):
        self._busy_at = time.time() if on else 0.0

    def refresh(self, layout, bar):
        """As the tool bar shows it (a tool may also be chosen in its panel, or
        by the mouse). On every note key, so the tool seen last is looked at
        first: only one is ever lit, one look instead of six."""
        cutter = self.nav.cutter
        places = cutter._tool_places(layout, bar)
        if self._seen in places and cutter._lit(places[self._seen]):
            return
        tool = cutter._tool_now(places)
        if tool is not None:
            self._seen = tool
            self.mode = MODES.get(tool)

    def key(self, hwnd, tool):
        """The tool chosen, once Alt is let go, and seen to be chosen."""
        from .mainwin import Layout
        cutter = self.nav.cutter
        if self.busy:
            return
        if self.nav.occupied(but=self):
            actuator.later(100, self.key, hwnd, tool)    # (a cut gives its tool back first)
            return
        if any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10)):
            actuator.later(25, self.key, hwnd, tool)
            return
        if winapi.foreground() != hwnd:
            return
        layout = Layout(hwnd)
        bar = self.nav._editor_bar(layout)
        if bar is None:
            ui.message("the note editor was not found")
            return
        places = cutter._tool_places(layout, bar)
        if cutter._tool_now(places) == tool:
            self._said(layout, bar, tool)
            return
        self.busy = True

        def look(tries):
            if cutter._tool_now(places) == tool:
                self.busy = False
                self._said(layout, bar, tool)
            elif tries > 1:
                press(tries - 1)
            else:
                self.busy = False
                devlog.trace("params: the %s could not be chosen" % tool)
                ui.message("the %s could not be chosen" % tool)

        def press(tries):
            if not actuator.click(self.main.pid, *places[tool], on_done=lambda: actuator.later(250, look, tries)):
                self.busy = False
                ui.message("Melodyne is not in front")

        press(4)

    def _said(self, layout, bar, tool):
        self._seen = tool
        self.mode = MODES.get(tool)
        self.main.editor_focused = True
        words = tool
        if self.mode:
            value = self.main.param_text(layout, bar)
            if value and value != "-":
                words += ", " + self.spoken(value)
            if self.mode not in self._hinted:
                self._hinted = self._hinted + (self.mode,)
                words += ". " + HINTS[self.mode]
        devlog.trace("params: %s" % words)
        ui.message(words)

    @staticmethod
    def spoken(value):
        return value.replace(" ct", " cents")

    def several_words(self, up):
        """Several notes chosen: the tool bar shows no value."""
        nav = self.nav
        count = len(nav.selection.chosen)
        who = "all notes" if nav._all_chosen else ("the selected notes" if nav._extra or count < 2 else "%d notes" % count)
        if self.mode == "amplitude":
            return "%s, %s" % (who, "louder" if up else "quieter")
        return "%s, formants %s" % (who, "up" if up else "down")
