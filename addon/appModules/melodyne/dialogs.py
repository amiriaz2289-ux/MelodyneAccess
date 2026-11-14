"""
Melodyne's own dialogs inside the main window (Welcome, What you need to know
now, save questions), as accessible forms.

They are drawn into the main window and are invisible to Windows'
accessibility APIs, so the add-on watches the middle of the window: when the
picture there changes it reads it with OCR, recognises a dialog from the
catalogue (catalog.py) and gives it to NVDA as a real dialog (forms.py).
"""

import time

import api
import eventHandler
import tones
from logHandler import log

from . import actuator, catalog, devlog, forms, ocr, screen, winapi


class DialogController(forms.FormController):
    def __init__(self, app):
        super().__init__(app)
        self.form = None            # forms.Form of the dialog on screen, or None
        self.hwnd = 0
        self._last_sig = None       # fingerprint of the dialog area at the last OCR
        self._scan_after = 0.0      # no scans before this time (a dialog is closing)

    # -- FormController -------------------------------------------------

    def parent_object(self, form):
        return self.app.main_window_object(form.hwnd)

    def after_press(self, field):
        # The dialog closes or changes: look again once it has settled.
        self._scan_after = time.time() + 0.9
        self._last_sig = None
        actuator.later(1100, self.scan, self.hwnd, True)

    # -- watching the main window --------------------------------------

    def _area(self, hwnd):
        """The middle of the client area, where Melodyne puts its dialogs."""
        rect = winapi.client_rect_on_screen(hwnd)
        if not rect or rect[2] < 100 or rect[3] < 100:
            return None
        left, top, width, height = rect
        return (left + width * 15 // 100, top, width * 70 // 100, height * 75 // 100)

    def refocus(self):
        """Back in the main window while a dialog is open: the dialog keeps the focus."""
        self._last_sig = None
        if self.form is not None:
            self.form.focus(self.form.first())

    def scan(self, hwnd, force=False):
        if not hwnd or time.time() < self._scan_after:
            return
        if self.form is not None and self.form.menu is not None:
            return
        area = self._area(hwnd)
        if not area:
            return
        sig = ocr.signature(*area)
        if not force and sig is not None and sig == self._last_sig:
            return
        started = ocr.recognize(*area, lambda lines: self._on_lines(hwnd, sig, lines))
        devlog.trace("scan: OCR %s (%s)" % ("started" if started else "busy", "forced" if force else "screen changed"))

    def _on_lines(self, hwnd, sig, lines):
        if lines is None:
            devlog.trace("scan: OCR gave no result")
            return
        self._last_sig = sig
        self.hwnd = hwnd
        text = screen.all_text(lines)
        spec = catalog.find_spec(text)
        if spec is not None:
            places = screen.place_controls(spec, lines, winapi.dpi_scale(hwnd))
        else:
            spec, places = self._generic(lines, text)
        devlog.trace("scan: %d lines, dialog=%s" % (len(lines), spec.id if spec else None))
        if spec is None or not places:
            if self.form is not None:
                devlog.trace("dialog %s closed" % self.form.id)
                self._gone(hwnd)
            return
        form = self._build(hwnd, spec, places)
        if self.form is not None and self.form.signature == form.signature:
            self._refresh(form)
            return
        self.form = form
        self.read_values(form, done=lambda: self._present(form))

    def _present(self, form):
        if self.form is not form:
            return
        devlog.trace("dialog %s: %s" % (form.id, [f.label for f in form.fields]))
        tones.beep(880, 40)
        form.focus(form.first())

    def _build(self, hwnd, spec, places):
        scale = winapi.dpi_scale(hwnd)
        fields = []
        for control in spec.controls:
            if control.caption not in places:
                continue
            x, y, _left = places[control.caption]
            if control.kind == catalog.CHECKBOX:
                half = int(6 * scale)
                rect = (x - half, y - half, 2 * half, 2 * half)
                kind = forms.CHECKBOX
            else:
                rect = (x - int(30 * scale), y - int(9 * scale), int(60 * scale), int(18 * scale))
                kind = forms.BUTTON
            fields.append(forms.Field(kind, control.label, rect, control.description,
                                      control.sensitive, key=control.caption))
        form = forms.Form(self, hwnd, spec.id, spec.title, spec.text, fields,
                          default=spec.default, cancel=spec.cancel or None)
        form.arrows_move = True    # a message box: the arrows go from button to button
        return form

    def _refresh(self, form):
        """Same dialog still open: report check boxes that changed behind our back."""
        for new in form.fields:
            if new.kind != forms.CHECKBOX:
                continue
            old = self.form.field(new.key)
            value = self._probe_checkbox(old)
            if old is not None and value != old.checked:
                old.checked = value
                eventHandler.queueEvent("stateChange", old.obj)

    def _generic(self, lines, text):
        """A dialog not in the catalogue yet: offer the buttons OCR can see."""
        if not any(m in text for m in catalog.GENERIC_MARKERS):
            return None, {}
        found = screen.generic_buttons(lines)
        if not found:
            return None, {}
        controls = tuple(
            catalog.Control(catalog.BUTTON, caption, caption.title(), "",
                            sensitive=caption in catalog.GENERIC_SENSITIVE)
            for caption, _x, _y in found
        )
        safe = next((c for c in catalog.GENERIC_SAFE if any(f[0] == c for f in found)), "")
        body = " ".join(
            screen.line_text(l) for l in lines
            if not any(screen.norm(screen.line_text(l)).startswith(f[0]) for f in found)
        )
        spec = catalog.DialogSpec(
            id="generic:" + "+".join(c.caption for c in controls),
            marker="", title="Melodyne", text=body[:600], controls=controls,
            default=safe or controls[0].caption, cancel=safe,
        )
        return spec, {caption: (x, y, x) for caption, x, y in found}

    def _gone(self, hwnd):
        focus = api.getFocusObject()
        had_focus = isinstance(focus, forms.MelodyneVirtual) and focus.windowHandle == hwnd
        self.form = None
        if had_focus:
            obj = self.app.main_window_object(hwnd)
            if obj is not None:
                eventHandler.queueEvent("gainFocus", obj)
