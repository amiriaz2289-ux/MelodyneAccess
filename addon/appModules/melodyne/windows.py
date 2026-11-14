"""
Melodyne's small windows (Export, ...) as accessible dialogs.

Like Preferences, these are GNWindow windows Melodyne draws itself; Windows
sees no controls in them. Each one is described here by its title and the
rectangles of its controls in the client area at 96 DPI; values are read
from the screen.
"""

from . import actuator, devlog, forms, glyphdata, glyphs, ocr, prefs, screen, winapi

# title -> (fields, key of the default button, key of the cancel button)
# Measured on Melodyne 5.4.2.006, 2026-10-21.
WINDOWS = {
    # File > Export...: client area 528 x 114.
    "Export": (
        (
            (forms.COMBO, "Format", (100, 12, 199, 17)),
            (forms.COMBO, "Sample rate", (310, 12, 99, 17)),
            (forms.COMBO, "Bit depth", (420, 12, 99, 17)),
            (forms.COMBO, "Range", (100, 35, 199, 17)),
            (forms.COMBO, "Reference track", (420, 35, 99, 17)),
            (forms.CHECKBOX, "Include tails", (423, 61, 11, 11)),
            (forms.BUTTON, "Cancel", (310, 89, 99, 17)),
            (forms.BUTTON, "Export...", (420, 89, 99, 17)),
        ),
        "Export...",
        "Cancel",
    ),
    # Edit > Macros > Correct Pitch (key P): client area 435 x 112. A slider's
    # rectangle is its value ("51 %"); the track runs from x 158 (0 %) to
    # 344 (100 %) on its line.
    "Correct Pitch": (
        (
            (forms.SLIDER, "Pitch Center", (380, 11, 45, 17), (158, 344, 19)),
            (forms.SLIDER, "Pitch Drift", (380, 36, 45, 17), (158, 344, 44)),
            (forms.CHECKBOX, "Snap to chord scale", (10, 71, 11, 11)),
            (forms.CHECKBOX, "Include notes edited manually", (10, 89, 11, 11)),
            (forms.BUTTON, "Cancel", (256, 85, 78, 17)),
            (forms.BUTTON, "OK", (346, 85, 78, 17)),
        ),
        "OK",
        "Cancel",
    ),
    # Edit > Macros > Quantize Time (key Q): client area 504 x 136, 2026-11-03.
    # The target of the notes: one button of a row (Auto when opened), and
    # Track, whose list of tracks is not offered here (greyed with one track).
    "Quantize Time": (
        (
            (forms.RADIO, "1/4", (12, 31, 47, 18), "groove"),
            (forms.RADIO, "1/4 triplet", (60, 31, 47, 18), "groove"),
            (forms.RADIO, "1/8", (108, 31, 47, 18), "groove"),
            (forms.RADIO, "1/8 triplet", (156, 31, 47, 18), "groove"),
            (forms.RADIO, "1/16", (204, 31, 47, 18), "groove"),
            (forms.RADIO, "1/16 triplet", (252, 31, 47, 18), "groove"),
            (forms.RADIO, "1/32", (300, 31, 47, 18), "groove"),
            (forms.RADIO, "1/32 triplet", (348, 31, 47, 18), "groove"),
            (forms.RADIO, "Auto", (396, 31, 47, 18), "groove"),
            (forms.RADIO, "Track", (444, 31, 47, 18), "groove"),
            # (The knob's middle stops 8 px before the line's end.)
            (forms.SLIDER, "Intensity", (430, 77, 60, 17), (112, 397, 85)),
            (forms.CHECKBOX, "Include notes edited manually", (13, 111, 11, 11)),
            (forms.BUTTON, "Cancel", (324, 108, 79, 17)),
            (forms.BUTTON, "OK", (415, 108, 79, 17)),
        ),
        "OK",
        "Cancel",
    ),
    # Edit > Macros > Note Leveling (key N): client area 480 x 105, 2026-11-03.
    # The second slider runs the other way: 0 % at its right end.
    "Note Leveling": (
        (
            (forms.SLIDER, "Make quiet notes louder", (105, 54, 50, 17), (37, 223, 39)),
            (forms.SLIDER, "Make loud notes quieter", (325, 54, 50, 17), (442, 257, 39)),
            (forms.BUTTON, "Cancel", (294, 78, 79, 17)),
            (forms.BUTTON, "OK", (385, 78, 79, 17)),
        ),
        "OK",
        "Cancel",
    ),
}

MACROS = ("Correct Pitch", "Quantize Time", "Note Leveling")


def percent_text(text):
    """What a slider's letters say, if it is a percent: "82 %", or a range
    "0 to 80 %, the notes differ" (notes chosen with different settings -
    Melodyne shows the lowest and the highest, its help says); else None.
    Read while the window was still being drawn, "-80%" was given for 82 %
    (Correct Pitch, 2026-11-14)."""
    import re
    m = re.match(r"^\s*(\d{1,3})\s*%\s*$", text or "")
    if m and int(m.group(1)) <= 100:
        return "%d %%" % int(m.group(1))
    m = re.match(r"^\s*(\d{1,3})\s*-\s*(\d{1,3})\s*%\s*$", text or "")
    if m and int(m.group(1)) <= int(m.group(2)) <= 100:
        return "%d to %d %%, the notes differ" % (int(m.group(1)), int(m.group(2)))
    return None


def read_by_shapes(field):
    """A slider's percent by its letter shapes, if they read as one; else
    by the knob's place."""
    lum = ocr.luminance(*field.rect)
    text = glyphs.read(lum, glyphdata.TOOLBAR) if lum else None
    value = percent_text(text)
    if value:
        return value
    if text:
        devlog.trace("slider %s: %r is no percent, read by the knob" % (field.label, text))
    return read_by_knob(field) if field.track else None


def read_by_knob(field):
    """A slider's value by where its knob is. Note Leveling draws its numbers
    centred, each in other pixels: their shapes were not read, and the value
    was said "blank" (2026-11-03)."""
    x0, x100, y = field.track
    left = min(x0, x100) - 12
    row = ocr.luminance(left, y, abs(x100 - x0) + 24, 1)
    percent = screen.slider_knob_percent(row[0], left, x0, x100) if row else None
    return None if percent is None else "%d %%" % percent


class WindowsController(forms.FormController):
    def __init__(self, app):
        super().__init__(app)
        self.form = None
        self._hinted = set()     # files told of Correct Pitch's notes tuned by hand

    def title(self, hwnd):
        return screen.bare_title(winapi.window_text(hwnd))

    def owns(self, hwnd):
        return winapi.class_name(hwnd) == "GNWindow" and self.title(hwnd) in WINDOWS

    def parent_object(self, form):
        from NVDAObjects.IAccessible import getNVDAObjectFromEvent
        import winUser
        return getNVDAObjectFromEvent(form.hwnd, winUser.OBJID_CLIENT, 0)

    def enter(self, hwnd):
        """The window got the focus: build it and focus its first control."""
        if self.form is not None and self.form.hwnd == hwnd and winapi.is_visible(hwnd):
            self.form.focus(self.form.fields[0])
            return
        title = self.title(hwnd)
        rect = winapi.client_rect_on_screen(hwnd)
        if not rect:
            return
        scale = winapi.dpi_scale(hwnd)
        specs, default, cancel = WINDOWS[title]
        fields = []
        for spec in specs:
            kind, label, r = spec[:3]
            field = forms.Field(kind, label, prefs.to_screen(r, rect[:2], scale))
            if kind == forms.SLIDER:
                x0, x100, y = spec[3]
                field.track = (rect[0] + int(x0 * scale), rect[0] + int(x100 * scale), rect[1] + int(y * scale))
                # The value ("51 %") is read by its letter shapes: OCR gave
                # "O %" and "% 30" (2026-10-21).
                field.reader = read_by_knob if title == "Note Leveling" else read_by_shapes
                field.approx = title == "Note Leveling"
            if kind == forms.RADIO:
                from .mainwin import probe_lit
                field.group = spec[3]
                field.probe = probe_lit
            if title == "Correct Pitch" and label == "Include notes edited manually":
                # Its words, greyed by Melodyne while no note was tuned by hand.
                field.label_rect = prefs.to_screen((24, 86, 200, 16), rect[:2], scale)
            if title == "Export" and label in ("Format", "Range"):
                # Its lists are known: OCR's "MIDl" is said as MIDI (2026-10-22).
                from . import notesync
                field.items = list(notesync.FORMATS if label == "Format" else notesync.RANGES)
            fields.append(field)
        # What a macro will act on: with nothing chosen, on the whole song.
        about = self.app.main.nav.macro_scope(title) if title in MACROS else ""
        form = forms.Form(self, hwnd, "window:" + title, title, about, fields, default=default, cancel=cancel)
        self.form = form
        devlog.trace("window %s" % title)
        if title == "Export" and self.app.sync.restore:
            # The add-on's note sync chose MIDI here: the user's own format
            # and range come back first, then the window is said as usual.
            actuator.later(250, self.app.sync.restore_choices, form)
            return
        # Melodyne draws the window's contents a moment after it gets the focus.
        actuator.later(250, self.read_values, form, None, lambda: form.focus(form.fields[0]))
        # ... and may still be drawing them then: its sliders read once more
        # when it has settled ("-80%" was said for 82 %, 2026-11-14).
        actuator.later(1000, self._recheck_sliders, form)

    def _recheck_sliders(self, form):
        try:
            self._recheck(form)
        except Exception as e:
            devlog.trace("window: values not read again: %r" % (e,))

    def _recheck(self, form):
        if self.form is not form or not winapi.is_visible(form.hwnd):
            return
        import api
        import ui
        focus = getattr(api.getFocusObject(), "field", None)
        for field in form.fields:
            if field.kind != forms.SLIDER or field.reader is None or field.sliding:
                continue
            value = field.reader(field)
            if value and value != field.value:
                devlog.trace("slider %s: %r read again as %r" % (field.label, field.value, value))
                field.value = value
                if field is focus:
                    ui.message(value)
        self._manual_hint(form)

    def _manual_hint(self, form):
        """Correct Pitch leaves the notes tuned by hand as they are, unless
        "Include notes edited manually" is checked (Melodyne's help, Correct
        Pitch Macro). Not heard, it sounded like a bug: Ctrl+A, P, 100 % and
        the notes nudged by cents stayed at -40 (2026-11-14). Said when that
        box is available and not checked."""
        field = next((f for f in form.fields if getattr(f, "label_rect", None)), None)
        if field is None:
            return
        field.checked = self._probe_checkbox(field)
        lum = ocr.luminance(*field.label_rect)
        darkest = min((v for row in lum or [] for v in row), default=None)
        greyed = darkest is None or darkest > 80
        devlog.trace("correct pitch: manual box checked=%s, words darkest %s, greyed=%s"
                     % (field.checked, darkest, greyed))
        if greyed or field.checked:
            return
        # Once for each file: said at every opening it was too much
        # (2026-11-14), and not over what the user has moved on to.
        import api
        import ui
        key = getattr(self.app.sync, "_project_sig", None)
        if key in self._hinted:
            return
        if getattr(api.getFocusObject(), "field", None) is not form.fields[0]:
            devlog.trace("correct pitch: hint not said, the focus has moved")
            return
        self._hinted.add(key)
        ui.message("notes you tuned by hand stay as they are; to include them, check %s" % field.label)

    def after_press(self, field):
        # A button may close the window (Cancel) or open another (Export...).
        actuator.later(700, self._gone, field.form, field.label)

    def _gone(self, form, label):
        if self.form is form and not winapi.is_visible(form.hwnd):
            self.form = None
            if label == "OK" and form.id == "window:Correct Pitch":
                self.app.sync.edited()
                self.app.main.nav.nudged()      # the chosen notes' cents changed
                self.app.main.nav.other_edit()
                # The macro has changed the selected notes: say the result.
                main = winapi.foreground()
                if main and winapi.class_name(main) == "GNWindowDoc":
                    self.app.main.say_selected_note(main)
            elif label == "OK" and form.id in ("window:Quantize Time", "window:Note Leveling"):
                self.app.main.nav.macro_done(form.title)
