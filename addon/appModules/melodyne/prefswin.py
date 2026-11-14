"""
Melodyne's Preferences window as an accessible dialog.

The window (class GNWindow, title "Preferences") is drawn by Melodyne and
shows no controls to Windows. Its pages and controls come from the catalogue
(prefs.py); values are read from the screen. The page selector is a drop-down
like the others; Ctrl+Tab and Ctrl+Shift+Tab move between pages as in any
Windows property sheet.
"""

import time

from logHandler import log

from . import actuator, devlog, forms, ocr, prefs, screen, settingsfile, shortcuts, winapi

PAGE_KEY = "page"


class PrefsController(forms.FormController):
    def __init__(self, app):
        super().__init__(app)
        self.form = None
        self._last_focus = None   # key of the field that had the focus
        self._loading = 0.0      # when a load started (one at a time)
        self._switching = False  # Melodyne is being switched to another page
        self._wanted = -1        # the page last asked for

    def owns(self, hwnd):
        return (
            winapi.class_name(hwnd) == "GNWindow"
            and screen.bare_title(winapi.window_text(hwnd)) == prefs.WINDOW_TITLE
        )

    def _geometry(self, hwnd):
        rect = winapi.client_rect_on_screen(hwnd)
        if not rect:
            return None, 1.0
        return rect[:2], winapi.dpi_scale(hwnd)

    def _field(self, spec, origin, scale, key=None):
        field = forms.Field(spec.kind, spec.label, prefs.to_screen(spec.rect, origin, scale),
                            spec.description, key=key, menu=spec.menu)
        if spec.items:
            field.items = list(spec.items)
        if spec.kind == "tree":
            field.tree = shortcuts.Tree(field, origin, scale)
        if spec.label == "Audio cache":
            # Shortened on screen; the settings file has the whole path.
            field.fixed_value = settingsfile.audio_cache_folder()
        elif spec.label == "Audio cache size":
            field.exact = settingsfile.audio_cache_size
            field.numeric = True
        elif spec.label == "Default input":
            # Verified 2026-10-21 with the mouse: with the DirectX device the
            # field shows "-" and clicking it opens nothing.
            field.empty_message = "No inputs offered for this audio device"
            # What "1", "2" and "1-2" are: Realtek ASIO's inputs are the
            # channels of Windows' Realtek recording device (on this PC its
            # Microphone Array, 2 channels, 2026-11-12).
            field.description = self._inputs_note(settingsfile.audio_device())
        elif spec.label == "Default tuning":
            field.exact = settingsfile.default_tuning
            field.numeric = True
        return field

    def enter(self, hwnd, focus_key=None):
        """The Preferences window got the focus: build its current page and focus a control."""
        if self.form is not None and self.form.hwnd == hwnd and winapi.is_visible(hwnd):
            key = focus_key or self._last_focus or PAGE_KEY
            self.form.focus(self.form.field(key) or self.form.first())
            return
        self.load(hwnd, focus_key or PAGE_KEY)

    def load(self, hwnd, focus_key=PAGE_KEY, tries=4):
        if tries == 4:
            if time.time() - self._loading < 3:
                return  # NVDA reports the window's focus more than once
            self._loading = time.time()
        origin, scale = self._geometry(hwnd)
        if origin is None:
            return
        selector = self._field(prefs.PAGE_SELECTOR, origin, scale, key=PAGE_KEY)
        selector.items = list(prefs.PAGE_NAMES)
        client = winapi.client_rect_on_screen(hwnd)

        def got_lines(lines):
            text = screen.all_text(lines or [])
            page = prefs.page_from_content(text) or prefs.match_page(
                screen.words_in(lines or [], selector.value_rect())) or ""
            selector.value = page
            got_page(page, text)

        def got_page(page, text):
            devlog.trace("preferences page: %r" % page)
            if not page and tries > 1:
                # Just opened or switched: Melodyne may not have drawn it yet.
                actuator.later(300, self.load, hwnd, focus_key, tries - 1)
                return
            self._loading = 0.0
            selector.value = page or selector.value
            form = self._make_form(hwnd, page, selector)

            def ready():
                if self.form is form:
                    form.focus(form.field(focus_key) or form.first())

            self.read_values(form, form.fields[1:], ready)

        if not ocr.recognize(*client, got_lines):
            actuator.later(300, self.load, hwnd, focus_key, tries)

    def _make_form(self, hwnd, page, selector):
        origin, scale = self._geometry(hwnd)
        fields = [selector] + [self._field(s, origin, scale) for s in prefs.page_specs(page)]
        form = forms.Form(self, hwnd, "prefs:" + (page or "unknown"), prefs.WINDOW_TITLE,
                          "", fields, identity="prefs")
        self.form = form
        return form

    def go_to_page(self, form, index):
        """Shows page `index` at once (NVDA announces it straight away) while
        Melodyne switches in the background; the page's values follow."""
        selector = form.field(PAGE_KEY)
        if selector is None:
            return
        selector.items = list(prefs.PAGE_NAMES)
        page = prefs.PAGE_NAMES[index]
        hwnd = form.hwnd
        selector.value = page
        new = self._make_form(hwnd, page, selector)
        new.focus(selector)
        self._wanted = index
        if self._switching:
            return  # quick presses: Melodyne goes straight to the last one asked for
        self._switch(new, selector, index)

    def _switch(self, form, selector, index):
        self._switching = True

        def switched(ok):
            self._switching = False
            if self._wanted != index:
                self._switch(self.form, selector, self._wanted)
                return
            if not ok:
                devlog.trace("page switch to %d failed; reading the window again" % index)
                self.load(form.hwnd, PAGE_KEY)
                return
            current = self.form
            actuator.later(150, self.read_values, current, current.fields[1:], None)

        self.select_index(selector, index, switched)

    def _page_index(self, form):
        selector = form.field(PAGE_KEY)
        value = selector.value if selector is not None else ""
        return prefs.PAGE_NAMES.index(value) if value in prefs.PAGE_NAMES else -1

    def step(self, field, direction):
        if field.key != PAGE_KEY:
            super().step(field, direction)
            return
        index = self._page_index(field.form)
        target = index + direction
        if index < 0:
            super().step(field, direction)
        elif 0 <= target < len(prefs.PAGE_NAMES):
            self.go_to_page(field.form, target)
        # First or last page: nothing happens, as with the tabs of a Windows dialog.

    def remember(self, field):
        self._last_focus = field.key

    def park(self, form):
        """Keyboard to the command search field, where typing is harmless
        (Melodyne records keys into a selected command or the key search)."""
        search = form.field("Search commands")
        if search is not None:
            actuator.click(self.pid, *search.center)

    # -- FormController -------------------------------------------------

    def parent_object(self, form):
        from NVDAObjects.IAccessible import getNVDAObjectFromEvent
        import winUser
        return getNVDAObjectFromEvent(form.hwnd, winUser.OBJID_CLIENT, 0)

    def escape(self, form):
        self.form = None
        winapi.close_window(form.hwnd)

    def read_values(self, form, fields=None, done=None, _waited=0):
        def then():
            self._note_device(form)
            if done:
                done()

        super().read_values(form, fields, then, _waited)

    @staticmethod
    def _note_device(form):
        """The audio device shown, for Record Enable's hint (the settings
        file has it only after Melodyne quits)."""
        field = next((f for f in form.fields if f.label == "Audio device"), None)
        if field is not None and field.value and field.value in (field.items or [field.value]):
            settingsfile.LIVE["audio_device"] = field.value

    # Their lists depend on the audio device (DirectX: no inputs; Realtek
    # ASIO: "1-2", "1", "2"): seen with another device, they are read anew.
    DEVICE_LISTS = ("Sample rate", "Buffer size", "Master output", "Default input")

    def value_changed(self, field, old):
        if field.label == "Audio device" and field.value and field.value != old:
            for f in field.form.fields:
                if f.label in self.DEVICE_LISTS:
                    f.items = []
                    self._lists.pop((field.form.identity, f.key), None)
                if f.label == "Default input":
                    f.description = self._inputs_note(field.value)
            # The tracks' Input and Output lists (Inspector) too.
            main = getattr(self.app, "main", None)
            if main is not None:
                for key in [k for k in main._lists if k[1] in ("Input", "Output")]:
                    main._lists.pop(key, None)
        if field.label == "Audio device" and field.value:
            settingsfile.LIVE["audio_device"] = field.value
            if field.value.strip().lower().startswith("realtek asio") and                     not str(old or "").strip().lower().startswith("realtek asio"):
                actuator.later(1500, self._realtek_hint, field.form)
        if field.key != PAGE_KEY:
            return False
        # Melodyne redraws the new page; read it once it is there.
        actuator.later(250, self.load, field.form.hwnd, PAGE_KEY)
        return True

    def switch_page(self, form, step):
        """Ctrl+Tab / Ctrl+Shift+Tab: next / previous page, wrapping as in Windows."""
        index = self._page_index(form)
        if index < 0:
            selector = form.field(PAGE_KEY)
            if selector is not None:
                super().step(selector, step)
            return
        self.go_to_page(form, (index + step) % len(prefs.PAGE_NAMES))

    def after_press(self, field):
        # Buttons in Preferences (Check Now, device settings) may change values.
        if field.label == "Check Now":
            last = self._labelled(field.form, "Last check")
            actuator.later(1000, self._check_result, field.form, last.value if last else "", 10)
            return
        actuator.later(1200, self.read_values, field.form, None, None)
        if field.label == "Audio device settings":
            actuator.later(1500, self._device_panel_check, field)

    @staticmethod
    def _labelled(form, label):
        return next((f for f in form.fields if f.label == label), None)

    def _check_result(self, form, before, tries):
        """Check Now: once "Last check" shows a new time, say the result."""
        def got():
            version = self._labelled(form, "Version installed")
            last = self._labelled(form, "Last check")
            if last is not None and last.value == before and tries > 1:
                actuator.later(1000, self._check_result, form, before, tries - 1)
                return
            if winapi.foreground() != form.hwnd:
                return   # Melodyne opened a window of its own (an update offer)
            import ui
            ui.message("%s, last check %s" % (version.value if version else "", last.value if last else ""))

        self.read_values(form, None, got)

    @staticmethod
    def _inputs_note(device):
        """What Realtek ASIO's inputs are, said with Default input ("" for
        other devices)."""
        if not str(device or "").strip().lower().startswith("realtek asio"):
            return ""
        from . import mshortcuts
        inputs = mshortcuts.windows_inputs("realtek")
        if not inputs:
            return ""
        name, channels = inputs[0]
        if channels >= 2:
            return "1 and 2 are the channels of %s; 1-2 both, in stereo" % name
        return "1 is %s" % name

    def _realtek_hint(self, form):
        """Realtek ASIO chosen: its sample rate must be the one Windows plays
        at, or it plays nothing (44.1 kHz against Windows' 48, 2026-11-11)."""
        from . import mshortcuts
        import ui
        if not settingsfile.LIVE.get("audio_device", "").strip().lower().startswith("realtek asio") or                 not winapi.is_visible(form.hwnd):
            return      # (changed again meanwhile, or Preferences left)
        rate = mshortcuts.windows_playback_rate() or 48000
        shown = next((f.value for f in form.fields if f.label == "Sample rate"), "") or ""
        digits = "".join(c for c in shown if c.isdigit())
        if digits.startswith(str(rate)[:2]):
            return
        ui.message("Realtek ASIO plays only at Windows' rate: choose %s kHz in Sample rate. "
                   "It also needs the sound card for itself: with NVDA or TeamTalk using it, "
                   "nothing plays" % ("%g" % (rate / 1000.0)))

    def _device_panel_check(self, field):
        """The settings come from the audio driver; some drivers have none
        (Realtek ASIO: nothing opens, not even with the mouse - verified)."""
        if winapi.foreground() == field.form.hwnd:
            import ui
            device = settingsfile.LIVE.get("audio_device") or "this audio device"
            ui.message("No settings window: %s has none of its own. Its inputs are chosen "
                       "here, in Default input" % device)
