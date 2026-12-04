"""
Melodyne Access 2 - NVDA app module for Celemony Melodyne 5 (Melodyne.exe).

  * Main window name: "Melodyne, <project>, modified" instead of "Untitled".
  * Menu bar: Alt, F10 and Alt+letter open Melodyne's real Windows menu,
    which NVDA then reads with its normal menu support (menubar.py).
  * Melodyne's own dialogs in the main window (Welcome, What you need to
    know now, save questions) become real dialogs (dialogs.py).
  * The Preferences window becomes a real dialog with all its pages and
    controls (prefswin.py, prefs.py).

forms.py holds the shared engine: NVDA objects for Melodyne's drawn controls.
See ROADMAP-fa.md and README-fa.md.
"""

import appModuleHandler
import controlTypes
import inputCore
import queueHandler
import ui
import winUser
from logHandler import log
from NVDAObjects.window import Window

from . import actuator, devlog, dialogs, forms, mainwin, menubar, ocr, options, prefswin, screen, winapi, windows

MAIN_CLASS = "GNWindowDoc"
SECONDARY_CLASS = "GNWindow"
SCAN_MS = 1500

VK_MENU, VK_LMENU, VK_RMENU = 0x12, 0xA4, 0xA5
# Keys passed to an open menu. Arrows, Home, End, Page Up/Down only as the
# dedicated (extended) keys: the numpad versions are NVDA's review commands.
_MENU_KEYS_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28}
_MENU_KEYS_ANY = {0x0D, 0x1B} | set(range(0x30, 0x3A)) | set(range(0x41, 0x5B))

_WINDOW_ROLES = {
    r for r in (
        getattr(controlTypes.Role, "WINDOW", None),
        getattr(controlTypes.Role, "PANE", None),
        getattr(controlTypes.Role, "FRAME", None),
        getattr(controlTypes.Role, "CLIENT", None),
    ) if r is not None
}


class MelodyneMainWindow(Window):
    """Melodyne's main window, named after the program and the project."""

    # MSAA gives the client area no usable role, so NVDA said "unknown".
    role = controlTypes.Role.PANE

    def _get_name(self):
        return screen.title_speech(winapi.window_text(self.windowHandle))

    def _get_description(self):
        return "Work area. F6: panels"

    def script_nextPanel(self, gesture):
        self.appModule.main.next_panel(self.windowHandle, 1)
    script_nextPanel.__doc__ = "Moves to the next panel of Melodyne's main window"

    def script_previousPanel(self, gesture):
        self.appModule.main.next_panel(self.windowHandle, -1)
    script_previousPanel.__doc__ = "Moves to the previous panel of Melodyne's main window"

    __gestures = {
        "kb:f6": "nextPanel",
        "kb:shift+f6": "previousPanel",
    }


class AppModule(appModuleHandler.AppModule):
    scriptCategory = "Melodyne"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._alive = True
        self.menu = menubar.NativeMenu(self.processID)
        self.dialogs = dialogs.DialogController(self)
        self.prefs = prefswin.PrefsController(self)
        self.main = mainwin.MainController(self)
        self.windows = windows.WindowsController(self)
        from . import notesync
        self.sync = notesync.NoteSync(self)
        self._alt_serial = 0        # counts gestures, to tell a tap of Alt from Alt+key
        inputCore.decide_executeGesture.register(self._on_gesture)
        devlog.start(self.processID)
        devlog.trace("loaded (Melodyne Access 2)")
        actuator.later(1000, self._tick)
        # The developer's test channel: only with a "remote" file in the debug folder.
        try:
            from . import remotetest
            if remotetest.active():
                remotetest.start(self)
        except Exception:
            log.debugWarning("Melodyne Access: remote test not started", exc_info=True)
        # The add-on's options in NVDA's Settings dialog (wx: main thread).
        actuator.later(0, self._register_settings)

    @staticmethod
    def _register_settings():
        try:
            from . import settingspanel
            settingspanel.register()
        except Exception:
            log.error("Melodyne Access: settings panel not registered", exc_info=True)

    def event_appModule_gainFocus(self):
        from . import magnifier
        if magnifier.turn_off():
            ui.message("NVDA magnifier turned off: Melodyne Access cannot read the screen with it")
        actuator.later(800, self._keep_monitoring)
        actuator.later(1500, self._tell_shortcuts)
        if not self._panels_done:
            self._panels_done = True        # once a Melodyne start; again for each project opened
            actuator.later(2500, self.show_panels)
        if not options.get("melodic_default_set"):
            actuator.later(3500, self._melodic_default)

    _panels_done = False

    def _melodic_default(self, tries=20):
        """Once, ever: Algorithm > Set Default > Melodic, for the vocals the
        add-on is for. Automatic had chosen Polyphonic Sustain for a voice -
        1616 overlapping notes, Alt+J joined nothing; with Melodic 522 notes,
        and joins worked (2026-11-08). Set once and remembered: a user's own
        choice later stays."""
        try:
            hwnd = self.sync._main_in_front()
            if not hwnd or self.sync.busy or self.menu.is_open:
                if tries > 0:
                    actuator.later(1000, self._melodic_default, tries - 1)
                return
            owner = winapi.root(hwnd) or hwnd
            if winapi.post_fresh_command(owner, ("Algorithm", "Set Default", "Melodic")):
                options.put("melodic_default_set", True)
                devlog.trace("algorithm: Set Default > Melodic")
        except Exception:
            log.error("Melodyne Access: default algorithm not set", exc_info=True)

    def show_panels(self, tries=30):
        """The Inspector and the Sound Editor shown, as tested (panels.py) -
        once Melodyne's main window is in front (a Close box was, and they
        stayed hidden, 2026-10-29)."""
        try:
            hwnd = self.sync._main_in_front()
            if not hwnd or self.sync.busy or self.menu.is_open:
                if tries > 0:
                    actuator.later(1000, self.show_panels, tries - 1)
                return
            if hwnd:
                from . import panels
                panels.show(self, hwnd)
                self.main.editor_focused = False       # a click on the tool bar took the keys
        except Exception:
            log.error("Melodyne Access: panels not shown", exc_info=True)

    _shortcuts_told = False

    def _tell_shortcuts(self):
        """Once a session: Melodyne's shortcuts are not yet the add-on's
        (mshortcuts.py) - they are written when Melodyne is closed."""
        if AppModule._shortcuts_told:
            return
        try:
            from . import mshortcuts
            now = mshortcuts.state()
        except Exception:
            log.error("Melodyne Access: Melodyne's shortcuts not checked", exc_info=True)
            return
        if now in ("factory", "unknown"):
            # ("unknown": a Melodyne just installed has written no settings
            # yet - it does when it closes, and they are set up then.)
            AppModule._shortcuts_told = True
            ui.message("Melodyne Access sets up Melodyne's shortcuts for cents and zoom when Melodyne closes: "
                       "close Melodyne once and open it again")
        elif now == "own":
            AppModule._shortcuts_told = True
            ui.message("Melodyne has shortcuts of your own: for cents and zoom, Melodyne Access needs Nudge Up and "
                       "Down on Ctrl+Shift+Up and Down, Zoom In and Out Horizontally on Ctrl+Alt+Right and Left")

    def _keep_monitoring(self):
        """Melodyne's note monitoring back on if it was switched off (monitoring.py)."""
        try:
            hwnd = self.sync._main_in_front()
            if hwnd:
                from . import monitoring
                monitoring.keep_on(hwnd)
        except Exception:
            log.error("Melodyne Access: note monitoring not checked", exc_info=True)

    def terminate(self):
        self._alive = False
        try:
            self.main.nav.keep()          # (a reload: Ctrl+Z still knows the edits)
        except Exception:
            pass
        # Melodyne has quit (and written its settings): the add-on's shortcuts
        # can go in now, for its next start.
        try:
            import wx
            from globalPlugins.melodyneAccessSettings import setup_melodyne
            wx.CallLater(3000, setup_melodyne, 15)
        except Exception:
            pass
        try:
            inputCore.decide_executeGesture.unregister(self._on_gesture)
        except Exception:
            pass
        devlog.stop(self.processID)
        ocr.shutdown()
        try:
            self.sync.terminate()
        except Exception:
            pass
        # (The settings panel stays: the global plugin keeps it while NVDA
        # runs - taken away here, it was gone after Melodyne closed.)
        super().terminate()

    # ------------------------------------------------------------------
    # Objects and focus
    # ------------------------------------------------------------------

    def chooseNVDAObjectOverlayClasses(self, obj, clsList):
        if isinstance(obj, forms.MelodyneVirtual):
            return
        try:
            if obj.windowClassName == MAIN_CLASS and obj.role in _WINDOW_ROLES:
                clsList.insert(0, MelodyneMainWindow)
        except Exception:
            pass

    def main_window_object(self, hwnd):
        from NVDAObjects.IAccessible import getNVDAObjectFromEvent
        return getNVDAObjectFromEvent(hwnd, winUser.OBJID_CLIENT, 0)

    def _main_hwnd_in_front(self):
        """Melodyne's main window handle if it is the foreground window, else 0."""
        hwnd = winapi.foreground()
        if hwnd and winapi.class_name(hwnd) == MAIN_CLASS and winapi.thread_and_process(hwnd)[1] == self.processID:
            return hwnd
        return 0

    def event_foreground(self, obj, nextHandler):
        if self.sync.hushed():
            return     # the note sync's Export and Save windows are not said
        nextHandler()

    # Nothing of the note sync's windows is said: "File name: combo box
    # collapsed" came through focusEntered (2026-10-22).
    def _quiet(self, obj, nextHandler):
        if self.sync.hushed() and not isinstance(obj, forms.MelodyneVirtual):
            return
        nextHandler()

    event_focusEntered = _quiet
    event_nameChange = _quiet
    event_valueChange = _quiet
    event_stateChange = _quiet
    event_show = _quiet
    event_alert = _quiet

    def event_gainFocus(self, obj, nextHandler):
        if self.sync.hushed() and not isinstance(obj, forms.MelodyneVirtual):
            # The note sync's windows (Export, its lists, Save As): silent.
            devlog.trace("sync: focus not said: %s" % getattr(obj, "windowClassName", ""))
            return
        if devlog.enabled() and not isinstance(obj, forms.MelodyneVirtual):
            devlog.trace("native focus: %s %s %r" % (getattr(obj, "windowClassName", ""), obj.role, obj.name))
        if not isinstance(obj, forms.MelodyneVirtual) and self.menu.hush(obj):
            return
        if not isinstance(obj, forms.MelodyneVirtual) and self._silent_box_part(obj):
            return
        if not isinstance(obj, forms.MelodyneVirtual):
            cls = getattr(obj, "windowClassName", "")
            hwnd = getattr(obj, "windowHandle", 0)
            if cls == MAIN_CLASS and obj.role in _WINDOW_ROLES and self.dialogs.form is not None:
                # Back in the main window while one of Melodyne's dialogs is
                # open: the dialog keeps the focus, as in any program.
                devlog.trace("main window focused; dialog %s keeps the focus" % self.dialogs.form.id)
                self.dialogs.refocus()
                return
            if cls == SECONDARY_CLASS and not winapi.is_visible(hwnd):
                # Closing Preferences only hides it; Windows may still report
                # it focused (seen 2026-10-21 while a menu was open): ignore.
                devlog.trace("hidden Preferences focused: ignored")
                # NVDA has already taken that window as its focus; go back to
                # where the user was, or every key would go nowhere.
                self._refocus_main()
                return
            if cls == SECONDARY_CLASS and self.windows.owns(hwnd):
                self.windows.enter(hwnd)
                return
            if cls == SECONDARY_CLASS and self.prefs.owns(hwnd):
                devlog.trace("Preferences focused")
                self.prefs.enter(hwnd)
                return
            if cls == MAIN_CLASS and hwnd:
                import time
                self.main.activated_at = time.time()
                self._keep_maximized(hwnd)
                # Back from another window (Alt+Tab, a dialog, Preferences):
                # Melodyne's keyboard focus may not be in the Note Editor any
                # more, so the next note key puts it there first (arrows then
                # selected nothing, 2026-10-22).
                self.main.editor_focused = False
                # The work area itself has the focus (Alt+Tab back, Escape):
                # no panel is open any more, so F6 starts from the first one -
                # it went on from the panel left before Alt+Tab (Tracks, then
                # after Escape the Transport, 2026-11-10). (Not seen while a
                # panel or its menus are used: checked in the trace.)
                self.main.form = None
        nextHandler()

    @staticmethod
    def _keep_maximized(hwnd):
        """Melodyne's main window maximized (an option, on by default): with a
        window half the screen wide 7 rows of notes were in view, maximized
        33, and every note's place was found (2026-10-22)."""
        from . import options
        if not options.get("maximize"):
            return
        top = winapi.root(hwnd) or hwnd
        rect = winapi.window_rect(top)
        off = rect is not None and (rect[0] <= -20000 or rect[2] < 200 or rect[3] < 150)
        if winapi.class_name(top) == MAIN_CLASS and (not winapi.is_maximized(top) or off):
            # Minimized too (while it has the focus): Melodyne closed when
            # minimized keeps that place (-32000, size 0) and opens there
            # again, where nothing of it can be read - "the format could not
            # be chosen", "note not read" (2026-10-28).
            devlog.trace("main window maximized%s" % (" (it was minimized)" if winapi.is_minimized(top) else ""))
            winapi.maximize_window(top)

    def _refocus_main(self):
        import eventHandler
        hwnd = winapi.foreground()
        if not hwnd or winapi.class_name(hwnd) != MAIN_CLASS:
            return
        form = self.main.form
        if form is not None and form.hwnd == hwnd:
            key = self.main._last.get(form.id)
            form.focus(form.field(key) or form.fields[0])
            return
        obj = self.main_window_object(hwnd)
        if obj is not None:
            eventHandler.queueEvent("gainFocus", obj)

    # ------------------------------------------------------------------
    # Menu bar
    # ------------------------------------------------------------------

    def _on_gesture(self, gesture):
        """Watches every gesture (keyboard thread) to recognise a tap of Alt.
        A key pressed while a note sync runs stops it and is carried out
        afterwards (it must not land in Melodyne's Export or Save window)."""
        try:
            if str((getattr(gesture, "identifiers", ()) or ("",))[0]).startswith("kb"):
                # A click held down so its note is heard: let go before the
                # key reaches Melodyne.
                actuator.let_go()
        except Exception:
            log.error("Melodyne Access: held click not let go", exc_info=True)
        try:
            # (Alt, Shift or Ctrl alone pass: held back and replayed, the Alt
            # of the next Alt+M opened Melodyne's menu bar, 2026-10-22.)
            if str((getattr(gesture, "identifiers", ()) or ("",))[0]).startswith("kb") and \
                    not self.sync.key_pressed(getattr(gesture, "isModifier", False)):
                queueHandler.queueFunction(queueHandler.eventQueue, self._replay, gesture, 25)
                return False
        except Exception:
            log.error("Melodyne Access: note sync key guard failed", exc_info=True)
        try:
            self._alt_serial += 1
            ids = getattr(gesture, "identifiers", ())
            if ids and str(ids[0]).startswith("kb") and not getattr(gesture, "isModifier", False):
                from . import tempoedit
                tempoedit.user_key()             # (a time signature search stops)
            if ids and str(ids[-1]).lower().replace("kb:", "") in self._NEW_DOCUMENT_KEYS and                     devlog.melodyne_in_front():
                # (Ctrl+N, Ctrl+O...: another document - the undo record is old.)
                queueHandler.queueFunction(queueHandler.eventQueue, self.main.nav.new_document,
                                           str(ids[-1]))
            if devlog.enabled() and devlog.melodyne_in_front():
                devlog.key_pressed()             # (the speech after it is Melodyne's: logged)
                ids = getattr(gesture, "identifiers", ())
                if ids and str(ids[0]).startswith("kb"):
                    queueHandler.queueFunction(queueHandler.eventQueue, devlog.trace, "key: %s" % ids[-1])
            if getattr(gesture, "vkCode", None) in (VK_MENU, VK_LMENU, VK_RMENU) and not self.sync.hushed() and not (
                set(getattr(gesture, "modifierNames", ()) or ()) - {"alt", "leftAlt", "rightAlt"}
            ):
                serial = self._alt_serial
                # Whether the menu was open when Alt went down (Melodyne gets
                # the Alt too, which may already change the menu by the time
                # the tap is recognised).
                was_open = self.menu.is_open
                queueHandler.queueFunction(queueHandler.eventQueue, self._alt_down, serial, was_open)
        except Exception:
            log.error("Melodyne Access: gesture watch failed", exc_info=True)
        return True  # never blocks anything

    def _replay(self, gesture, tries):
        """A key held back during a note sync, carried out once it has stopped."""
        if self.sync.busy and tries > 0:
            actuator.later(40, self._replay, gesture, tries - 1)
            return
        try:
            inputCore.manager.executeGesture(gesture)
        except Exception:
            log.debugWarning("Melodyne Access: held key not replayed", exc_info=True)

    def _alt_down(self, serial, was_open=False):
        actuator.later(40, self._alt_check, serial, 15, was_open)

    def _alt_check(self, serial, tries, was_open=False):
        """Alt was pressed and released alone: toggle the menu bar, like Windows does.
        Checked every 40 ms, so the menu comes as soon as Alt is let go (a
        fixed 250 ms wait made it feel slow)."""
        if serial != self._alt_serial:
            return  # another key came with it (Alt+Tab, Alt+F, ...)
        if winapi.key_down(VK_MENU):
            if tries > 1:
                actuator.later(40, self._alt_check, serial, tries - 1, was_open)
            return  # held down longer than a tap: not a tap
        if was_open or self.menu.is_open:
            devlog.trace("alt tap: close menu")
            self.menu.close()
            return
        hwnd = self._main_hwnd_in_front()
        if hwnd:
            devlog.trace("alt tap: open menu bar")
            self.menu.bind(hwnd)
            self.menu.open(0, bar_only=True)

    def _forward_to_menu(self, gesture):
        try:
            vk = gesture.vkCode
        except AttributeError:
            return False
        if not self.menu.is_open:
            return False
        names = {n.lower() for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names - {"shift"}:
            return False
        if vk in _MENU_KEYS_EXTENDED:
            return bool(getattr(gesture, "isExtended", False))
        return vk in _MENU_KEYS_ANY

    # While a time signature is typed into Melodyne's field (Alt+Shift+B): the
    # digits go in as plain digits (whatever the keyboard's language), "/"
    # too; Backspace and the arrows edit; Enter takes it, Escape cancels.
    # (Not the add-on's keys: Backspace would delete notes.)
    _SIG_KEYS = dict([(0x30 + d, 0x60 + d) for d in range(10)] + [(0x60 + d, 0x60 + d) for d in range(10)]
                     + [(0xBF, 0x6F), (0x6F, 0x6F), (0x08, 0x08), (0x25, 0x25), (0x27, 0x27),
                        (0x2E, 0x2E), (0x24, 0x24), (0x23, 0x23), (0x0D, 0x0D), (0x1B, 0x1B),
                        (0x26, 0x26), (0x28, 0x28)])
    # Measured in Melodyne's field 2026-11-14: Backspace, Delete, Left, Right
    # take one step each; Home and End do nothing there (sent as Lefts and
    # Rights instead).
    _SIG_MOVES = (0x25, 0x27, 0x24, 0x23, 0x2E)
    # Num Lock, Caps Lock, Scroll Lock: they go on, nothing said (held, each
    # repeat said the field's keys - eight times in 0.3 s, 2026-11-16).
    _SIG_PASS = (0x90, 0x14, 0x91)
    # NVDA's keys that read the field, as in an edit field: read the line
    # (desktop, laptop) and say the focus.
    _SIG_READ = ("nvda+uparrow", "nvda+l", "nvda+tab")
    _sig_hint_at = 0.0

    def _signature_key(self, gesture):
        import time
        from . import tempoedit
        typing = tempoedit.typing
        if time.time() > typing["until"]:
            if typing.get("home") and tempoedit.field_open():
                # Still open: the typing goes on. (Timed out, the next Escape
                # went to the notes, whose click made Melodyne take what the
                # field held - "88/4", 2026-11-14.)
                typing["until"] = time.time() + 120
            else:
                if typing.get("home"):
                    tempoedit.typing_over()    # (closed: the pointer back)
                return False
        front = winapi.foreground()
        if front not in (typing["hwnd"], typing.get("window")) and winapi.root(front) != typing["hwnd"]:
            tempoedit.typing_over()
            return False
        if getattr(gesture, "isModifier", False):
            return False
        if getattr(gesture, "vkCode", None) in self._SIG_PASS:
            return False
        ids = [str(i).lower() for i in (getattr(gesture, "identifiers", ()) or ())]
        if any(i.endswith("alt+tab") for i in ids):
            # Away from Melodyne: the field closed first (a new time
            # signature taken out again).
            tempoedit.cancel(self.main, "time signature cancelled")
            return False
        if any("nvda" in i for i in ids):
            # NVDA's own keys work as anywhere and the field stays open (they
            # closed it before); those that read a line or the focus read it.
            return any(i.endswith(k) for i in ids for k in self._SIG_READ)
        return True

    def script_signatureKey(self, gesture):
        import time
        from . import forms, tempoedit
        typing = tempoedit.typing
        vk = getattr(gesture, "vkCode", None)
        names = {n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ())}
        if "nvda" in names:
            # Read line / report focus: the field as an edit field is said.
            ui.message("time signature edit, %s" % tempoedit._spell(tempoedit.field_now()))
            return
        if names and vk in self._SIG_KEYS or names - {"shift"}:
            # Ctrl+Z, Alt+arrows... with the field open: cancelled (Shift with a
            # number pad key is a Melodyne shortcut: Shift+0 is Undo All Changes).
            tempoedit.cancel(self.main, "time signature cancelled")
            return
        if vk not in self._SIG_KEYS:
            # Any other key: the field stays open, and what it takes is said
            # (once in a while: a key held said it again and again).
            if time.time() - self._sig_hint_at > 1.5:
                self._sig_hint_at = time.time()
                ui.message("digits and slash only; Enter applies, Escape cancels")
            return
        if vk == 0x1B:
            tempoedit.cancel(self.main)
            return
        if not tempoedit.field_open():
            # Closed (a click elsewhere, Melodyne took it): the key is not sent
            # - in the main window number pad keys are transport and edit keys.
            tempoedit.typing_over()
            ui.message("the time signature field is closed; nothing typed")
            return
        if vk in (0x26, 0x28):
            # Up and Down: a one-line field reads its line, as in Windows
            # (nothing sent to Melodyne).
            ui.message(tempoedit._spell(tempoedit.field_now()))
            return
        if vk == 0x0D and not typing.get("text"):
            # Enter with nothing typed: Melodyne would keep its new mark with
            # the old value - nothing to change; taken out as for Escape.
            tempoedit.cancel(self.main, "nothing typed; cancelled")
            return
        if vk == 0x0D and not tempoedit.signature_valid(typing.get("text")):
            # Not a time signature ("3/", "33", "4/3"): not sent - Melodyne
            # takes what the field holds as it comes. The field stays open
            # to fix it.
            ui.message("%s is not a time signature: type it as 3/4 or 6/8, or Escape cancels"
                       % tempoedit._spell(typing.get("text") or ""))
            return
        sent = self._SIG_KEYS[vk]
        if sent in (0x24, 0x23):
            # Home and End do nothing in Melodyne's field (measured: End left
            # the cursor where it was, and a Backspace then took the wrong
            # digit - "4/434" became 4/32, 2026-11-14): as many Lefts or Rights
            # as the cursor is from the start or the end.
            text = typing.get("text")
            whole = len(text if text is not None else (typing.get("orig") or ""))
            pos = typing.get("pos", 0) if text is not None else (whole if sent == 0x24 else 0)
            steps = pos if sent == 0x24 else whole - pos
            for _i in range(max(1, steps)):
                winapi.post_key(typing["hwnd"], 0x25 if sent == 0x24 else 0x27, extended=True)
        else:
            winapi.post_key(typing["hwnd"], sent, extended=sent in self._SIG_MOVES)
        if vk == 0x0D:
            tempoedit.typing_over()
            ui.message("checking")
            actuator.later(500, tempoedit.signature_typed, self.main, typing["hwnd"])
            return
        # As NVDA's other edit fields here (forms.EditObject): the character
        # typed, the one deleted by Backspace, the one at the cursor after an
        # arrow, Home, End or Delete; "blank" at the end. Always said: the key
        # never reaches a field NVDA knows, so with "speak typed characters"
        # on NVDA said nothing either (2026-11-16).
        said = tempoedit.typing_key(sent)
        if said is not None:
            forms.speak_character(said)

    def _region_key(self, gesture):
        """While the tempo region list (Alt+Shift+R) is open: its keys."""
        from . import temporegion
        if not temporegion.state["open"]:
            return False
        if not temporegion.still_open():
            temporegion.state["open"] = False
            return False
        if getattr(gesture, "isModifier", False):
            return False
        names = {n.lower() for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names:
            # (Alt+Tab, NVDA's keys...: the list closed, the key goes on.)
            if not temporegion.state.get("virtual") and temporegion.state["hwnd"]:
                winapi.post_key(temporegion.state["hwnd"], 0x1B)
            temporegion.state["open"] = False
            return False
        return True

    def script_regionKey(self, gesture):
        from . import temporegion
        temporegion.key(self.main, getattr(gesture, "vkCode", None))

    def getScript(self, gesture):
        if self._region_key(gesture):
            return self.script_regionKey
        if self._signature_key(gesture):
            return self.script_signatureKey
        if self.menu.is_open and getattr(gesture, "vkCode", None) in (0x0D, 0x20) and \
                not set(n.lower() for n in getattr(gesture, "modifierNames", ())):
            return self.script_menuActivate
        if self._forward_to_menu(gesture):
            return self.script_menuKey
        # Before the panels' own keys: Alt+arrows move the playhead there too.
        if self._playhead_key(gesture):
            return self.script_playhead
        if self._sync_key(gesture):
            return self.script_noteSync
        if self._tempo_key(gesture):
            return self.script_tempoInfo
        if self._zoom_key(gesture):
            return self.script_noteZoom
        if self._cut_key(gesture):
            return self.script_noteCut
        if self._param_key(gesture):
            return self.script_noteParam
        if self._level_key(gesture):
            return self.script_level
        if self._pick_key(gesture):
            return self.script_notePick
        if self._monitor_key(gesture):
            return self.script_noteMonitoring
        if self._metronome_key(gesture):
            return self.script_metronome
        special = self._preferences_key(gesture)
        if special is not None:
            return special
        if self._transport_key(gesture):
            return self.script_transport
        if self._note_key(gesture):
            return self.script_noteKey
        if self._dialog_tab(gesture):
            return self.script_dialogTab
        return super().getScript(gesture)

    def _message_box(self, hwnd):
        """The Windows dialog box (#32770) that `hwnd` is in, if it is one of
        Melodyne's own message boxes (the Close box: Save, Discard, Cancel) -
        not Windows' Open and Save windows; else 0."""
        root = winapi.root(hwnd)
        if not root or winapi.class_name(root) != "#32770":
            return 0
        if any(winapi.has_child(root, cls) for cls in ("DUIViewWndClassName", "SHELLDLL_DefView", "DirectUIHWND")):
            return 0
        return root

    def _silent_box_part(self, obj):
        """Focus on a part of a message box that says nothing (its warning
        icon, an unnamed Static): Alt+Tab back to the Close box left the focus
        there - nothing was said and Tab did nothing (2026-11-10). The focus
        goes to the box's default button instead (NVDA then says it).
        True if it was moved."""
        if getattr(obj, "windowClassName", "") != "Static" or (obj.name or "").strip():
            return False
        box = self._message_box(getattr(obj, "windowHandle", 0))
        if not box:
            return False
        button = winapi.default_button(box)
        if not button:
            return False
        devlog.trace("message box: focus on its icon, moved to %r" % winapi.window_text(button))
        winapi.focus_dialog_item(box, button)
        return True

    def _dialog_tab(self, gesture):
        """Tab in one of Melodyne's standard Windows dialogs ("Short Cuts").

        Measured 2026-10-20: Melodyne gives these dialogs no Tab handling -
        Tab does nothing, only the arrow keys move between the buttons."""
        import api
        try:
            vk = gesture.vkCode
        except AttributeError:
            return False
        if vk != 0x09:
            return False
        names = {n.lower() for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names - {"shift"}:
            return False
        focus = api.getFocusObject()
        if isinstance(focus, forms.MelodyneVirtual) or getattr(focus, "windowClassName", "") not in ("Button", "Static"):
            return False
        # Not Windows' own Open and Save windows: their Tab works, made an
        # arrow it stopped on Cancel - Tab and Shift+Tab moved nowhere, only
        # Escape got out (2026-10-29).
        return bool(self._message_box(focus.windowHandle))

    def script_dialogTab(self, gesture):
        import api
        from keyboardHandler import KeyboardInputGesture
        backwards = "shift" in {n.lower() for n in gesture.modifierNames}
        focus = api.getFocusObject()
        hwnd = getattr(focus, "windowHandle", 0)
        # Round from the last button to the first, as Tab goes in Windows.
        if hwnd and winapi.next_button(winapi.root(hwnd), hwnd, backwards):
            return
        if getattr(focus, "windowClassName", "") == "Static":
            # On the box's text or icon: to its default button.
            box = self._message_box(hwnd)
            button = winapi.default_button(box) if box else 0
            if button:
                winapi.focus_dialog_item(box, button)
                return
        KeyboardInputGesture.fromName("leftArrow" if backwards else "rightArrow").send()

    # Numpad keys without NumLock arrive as arrows, Home, ... (not extended):
    # those are NVDA's review commands and are never touched.
    _NUMPAD_LIKE = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x0C}

    def _preferences_key(self, gesture):
        """Keys in Preferences that need special care.

        Melodyne records the next key pressed as the shortcut of the selected
        command on the Shortcuts page (verified), so a key nobody asked for
        could change a shortcut. While a control of Preferences has the focus,
        keys it has no use for are therefore kept from Melodyne - as in any
        Windows dialog, where they simply do nothing. NVDA's own keys, Alt and
        Windows key combinations are never held back. While a shortcut is being
        recorded on purpose, the next key goes to Melodyne."""
        import api
        try:
            vk = gesture.vkCode
        except AttributeError:
            return None
        focus = api.getFocusObject()
        if not isinstance(focus, forms.MelodyneVirtual):
            return None
        in_panel = self.main.owns(focus.windowHandle) and getattr(focus, "field", None) is not None
        if not in_panel and not self.prefs.owns(focus.windowHandle) and not self.windows.owns(focus.windowHandle):
            return None
        names = {n.lower() for n in (getattr(gesture, "modifierNames", ()) or ())}
        if "nvda" in names or getattr(gesture, "isNVDAModifierKey", False):
            return None
        if in_panel:
            if vk == 0x75 and not (names - {"shift"}):
                return self.script_panelKey        # F6, Shift+F6
            if vk == 0x5A and names in ({"control"}, {"control", "shift"}):
                return self.script_panelUndo       # Ctrl+Z, Ctrl+Shift+Z
            if "control" in names or 0x70 <= vk <= 0x87:
                return None    # Melodyne's own commands (Ctrl+S, ...) work everywhere
        field = getattr(focus, "field", None)
        if field is not None and getattr(field, "capturing", False):
            if getattr(gesture, "isModifier", False):
                return None
            if vk == 0x1B and not names:
                return None   # Escape cancels (the field's own script)
            return self.script_searchKey
        tree = getattr(focus, "tree", None)
        if tree is not None and tree.capturing is not None:
            if getattr(gesture, "isModifier", False):
                return None
            if vk == 0x1B and not names:
                return None   # Escape cancels (the tree item's own script)
            return self.script_shortcutKey
        if getattr(gesture, "isModifier", False) or "alt" in names or any("windows" in n for n in names):
            return None
        if field is not None and field.numeric and not (names - {"shift"}) and 0x41 <= vk <= 0x5A:
            # A letter never goes into a number field, editing or not: Shift+P
            # (the Alt of Alt+Shift+P a moment late) began editing the Tempo
            # field while it played, "P" went into it - and Melodyne crashed
            # with "Unhandled exception" (2026-11-12).
            return self.script_holdKey
        if field is not None and field.numeric and not names and vk in self._NUMBER_KEYS:
            # With a Persian (or Arabic) keyboard the digit keys type "۱۰",
            # which Melodyne refuses ("0 GB", seen 2026-10-21): a number
            # field always gets the plain digit.
            return self.script_typeNumber
        if 0x60 <= vk <= 0x6F or (vk in self._NUMPAD_LIKE and not getattr(gesture, "isExtended", True)):
            return None
        if focus.getScript(gesture) is not None:
            return None
        field = getattr(focus, "field", None)
        if field is not None and getattr(field, "editing", False):
            if vk in self._EDIT_KEYS and getattr(gesture, "isExtended", False) and not (names - {"shift"}):
                return self.script_editNav
            return None
        if field is not None and field.kind == forms.EDIT and not (names - {"shift"}) \
                and self._starts_typing(vk, gesture):
            # A text field, as in Windows: typing (or Backspace, Delete, Home,
            # End, Left, Right) goes into it; editing starts by itself.
            return self.script_typeIntoField
        return self.script_holdKey

    def script_panelUndo(self, gesture):
        """Undo / redo in a panel: Melodyne does it; the panel is read again
        and the control's new value said (Inspector boxes, 2026-10-21)."""
        import api
        import eventHandler
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        gesture.send()
        self.sync.edited()      # an undo may change notes
        if field is None:
            return
        old = field.value

        def done():
            if field.value != old:
                eventHandler.queueEvent("valueChange", field.obj)
            else:
                import ui
                ui.message("undone" if "shift" not in {n.lower() for n in gesture.modifierNames} else "redone")

        actuator.later(350, field.form.controller.read_values, field.form, None, done)

    def script_panelKey(self, gesture):
        import api
        focus = api.getFocusObject()
        backwards = "shift" in {n.lower() for n in gesture.modifierNames}
        field = getattr(focus, "field", None)
        if field is not None and field.editing:
            field.form.controller.end_edit(field, cancelled=True)
        self.main.next_panel(focus.windowHandle, -1 if backwards else 1)

    # Melodyne's transport keys in the work area (Shortcuts page: Pause = Space
    # Bar, Stop = 0 (Num), Start = Return (Num)). They go to Melodyne as
    # always; the add-on then says what happened.
    def _transport_key(self, gesture):
        import api
        focus = api.getFocusObject()
        if not isinstance(focus, MelodyneMainWindow) or self.menu.is_open:
            return None
        names = {n.lower() for n in (getattr(gesture, "modifierNames", ()) or ())}
        vk = getattr(gesture, "vkCode", None)
        if vk == 0x20 and names == {"control"}:
            # Ctrl+Space plays too: watched like Space, so the add-on knows
            # it plays (unseen, the typed positions of Alt+arrows were lost,
            # 2026-10-28).
            return "play"
        if names:
            return None
        if vk == 0x20:
            return "pause"
        if vk == 0x60:
            return "stop"
        if vk == 0x6A:
            # Num *: Melodyne's Record (Shortcuts page, 2026-10-22), said
            # like the Record button: "Recording" or why nothing happened.
            return "record"
        if vk == 0x0D and getattr(gesture, "isExtended", False):
            return "start"
        return None

    # Melodyne's note commands (Shortcuts page, "Select Notes" and "Edit"):
    # arrows select, Ctrl+arrows move, Ctrl+Shift+arrows nudge, Shift+arrows
    # extend; Ctrl+Z / Ctrl+Shift+Z undo and redo; Delete.
    def _note_key(self, gesture):
        import api
        focus = api.getFocusObject()
        if not isinstance(focus, MelodyneMainWindow) or self.menu.is_open:
            return False
        vk = getattr(gesture, "vkCode", None)
        names = {n.lower() for n in (getattr(gesture, "modifierNames", ()) or ())}
        extended = getattr(gesture, "isExtended", False)
        if vk in (0x25, 0x26, 0x27, 0x28) and extended:
            return names in (set(), {"shift"}, {"control"}, {"control", "shift"})
        if vk == 0x5A:
            return names in ({"control"}, {"control", "shift"})
        if vk == 0x2E:
            # Delete, and the number pad's Delete (its "." with Num Lock off:
            # it deleted a note unsaid, 2026-10-28).
            return not names
        if vk in (0x24, 0x23) and extended:
            return not names                     # Home / End: the first / last note (notenav)
        if vk == 0x41:
            return names == {"control"}          # Select All
        if vk == 0x1B:
            return not names                     # let go of the chosen notes (notenav)
        if vk == 0x53:
            return names in ({"alt"}, {"leftalt"}, {"rightalt"})   # Alt+S: what is chosen
        return False

    # The playhead (Melodyne has no keys for it): Alt+Left / Alt+Right move it
    # one step, Alt+Up / Alt+Down choose the step, Alt+Home goes to the start,
    # Alt+P says where it is with the time gone and left.
    _PLAYHEAD_KEYS = {0x25: "back", 0x27: "on", 0x26: "bigger", 0x28: "smaller", 0x24: "start", 0x23: "end",
                      0x50: "say"}

    def _playhead_key(self, gesture):
        import api
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        # In the work area and in the main window's panels (F6) alike.
        in_panel = field is not None and field.form.controller is self.main and not field.editing
        if not (isinstance(focus, MelodyneMainWindow) or in_panel) or self.menu.is_open:
            return None
        names = {n.lower() for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names not in ({"alt"}, {"leftalt"}, {"rightalt"}):
            return None
        vk = getattr(gesture, "vkCode", None)
        if vk in (0x25, 0x26, 0x27, 0x28, 0x24, 0x23) and not getattr(gesture, "isExtended", False):
            return None       # number pad keys stay Melodyne's
        return self._PLAYHEAD_KEYS.get(vk)

    # Alt+M: the notes synced from Melodyne's MIDI export now; Alt+Shift+M:
    # the automatic sync on / off. (Neither is a Melodyne shortcut nor a menu
    # letter: File, Edit, Algorithm, Track, Options, Window, Help.)
    def _sync_key(self, gesture):
        import api
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        in_main = isinstance(focus, MelodyneMainWindow) or (
            field is not None and field.form.controller is self.main and not field.editing)
        if not in_main or self.menu.is_open or getattr(gesture, "vkCode", None) != 0x4D:
            return None
        names = {n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names == {"alt"}:
            return "now"
        if names == {"alt", "shift"}:
            return "toggle"
        return None

    # Alt+Shift+P: the tempo at the playhead; Alt+Shift+T: the song's tempo
    # (tempomap.py). Not Melodyne's keys; Alt+P alone is the position.
    def _tempo_key(self, gesture):
        import api
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        in_main = isinstance(focus, MelodyneMainWindow) or (
            field is not None and field.form.controller is self.main and not field.editing)
        if not in_main or self.menu.is_open:
            return None
        names = {n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names != {"alt", "shift"}:
            return None
        return {0x50: "here", 0x54: "summary", 0x53: "first", 0x45: "last",
                0x42: "signature", 0x52: "region"}.get(getattr(gesture, "vkCode", None))

    def script_tempoInfo(self, gesture):
        import api
        what = self._tempo_key(gesture)
        if not what:
            return
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        hwnd = field.form.hwnd if field is not None else focus.windowHandle
        if what == "region":
            # Alt+Shift+R: the tempo region's list at the playhead (Assign Tempo).
            from . import temporegion
            if self.main.playing:
                ui.message("stop playback first")
            else:
                temporegion.region_here(self.main, hwnd)
            return
        if what in ("first", "last", "signature"):
            # Alt+Shift+S / E: a stretch of bars selected in the Tempo Editor;
            # Alt+Shift+B: a time signature at the playhead's bar.
            from . import tempoedit
            if self.main.playing:
                ui.message("stop playback first")
            elif what == "signature":
                tempoedit.signature_here(self.main, hwnd)
            elif what == "first":
                tempoedit.mark_first(self.main, hwnd)
            else:
                tempoedit.select_to_here(self.main, hwnd)
            return
        self.main.say_tempo_info(hwnd, what)

    # Alt+Z: zoomed in until the note too short to select can be chosen;
    # Alt+Shift+Z: one step out. (Z is no menu letter of Melodyne's.)
    def _zoom_key(self, gesture):
        import api
        focus = api.getFocusObject()
        if not isinstance(focus, MelodyneMainWindow) or self.menu.is_open or \
                getattr(gesture, "vkCode", None) != 0x5A:
            return None
        names = {n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names == {"alt"}:
            return "in"
        if names == {"alt", "shift"}:
            return "out"
        return None

    # Alt+X cuts the chosen note, Alt+J joins it to the next (notecut.py).
    def _cut_key(self, gesture):
        import api
        focus = api.getFocusObject()
        if not isinstance(focus, MelodyneMainWindow) or self.menu.is_open:
            return None
        names = {n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names != {"alt"}:
            return None
        return {0x58: "cut", 0x4A: "join"}.get(getattr(gesture, "vkCode", None))

    # Alt+1 the Main Tool, Alt+3 the Formant Tool, Alt+4 the Amplitude Tool
    # (noteparams.py; Melodyne's own order of its tools).
    def _param_key(self, gesture):
        import api
        focus = api.getFocusObject()
        if not isinstance(focus, MelodyneMainWindow) or self.menu.is_open:
            return None
        names = {n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names != {"alt"}:
            return None
        return {0x31: "Main Tool", 0x33: "Formant Tool", 0x34: "Amplitude Tool"}.get(getattr(gesture, "vkCode", None))

    # Smart selection (notepick.py): Melodyne's Select Special by keys - its own
    # I, Shift+F, Shift+P and Alt+L among them, so the list follows them too -
    # and notes chosen one by one.
    def _pick_key(self, gesture):
        import api
        focus = api.getFocusObject()
        if not isinstance(focus, MelodyneMainWindow) or self.menu.is_open:
            return None
        names = frozenset(n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ()))
        vk = getattr(gesture, "vkCode", None)
        if vk in (0x25, 0x27) and not getattr(gesture, "isExtended", False):
            return None       # number pad keys stay Melodyne's
        return {
            (frozenset({"alt"}), 0x4E): "same",
            (frozenset({"alt", "shift"}), 0x4E): "octaves",
            (frozenset({"alt", "shift"}), 0x46): "fifths",
            (frozenset({"shift"}), 0x50): "beat",
            (frozenset({"shift"}), 0x46): "following",
            (frozenset(), 0x49): "invert",
            (frozenset({"alt"}), 0x4C): "restore",
            (frozenset({"alt"}), 0x42): "locators",
            (frozenset({"shift"}), 0x48): "hidden",
            (frozenset({"alt", "shift"}), 0x25): "back",
            (frozenset({"alt", "shift"}), 0x27): "on",
            (frozenset({"alt", "shift"}), 0x0D): "toggle",
        }.get((names, vk))

    def script_notePick(self, gesture):
        import api
        what = self._pick_key(gesture)
        if not what:
            return
        hwnd = api.getFocusObject().windowHandle
        picker = self.main.nav.picker
        if what == "toggle":
            picker.toggle(hwnd)
        elif what in ("back", "on"):
            picker.walk(hwnd, 1 if what == "on" else -1)
        else:
            picker.command(hwnd, what)

    def script_noteParam(self, gesture):
        import api
        tool = self._param_key(gesture)
        if tool:
            self.main.nav.params.key(api.getFocusObject().windowHandle, tool)

    def script_noteCut(self, gesture):
        import api
        what = self._cut_key(gesture)
        if what:
            self.main.nav.cutter.key(api.getFocusObject().windowHandle, what == "join")

    # Alt+Shift+A: Melodyne's note monitoring on / off (monitoring.py); A
    # alone is Melodyne's own key for it: it goes to Melodyne and is said.
    def _monitor_key(self, gesture):
        import api
        focus = api.getFocusObject()
        if not isinstance(focus, MelodyneMainWindow) or self.menu.is_open or \
                getattr(gesture, "vkCode", None) != 0x41:
            return None
        names = {n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names == {"alt", "shift"}:
            return "toggle"
        if not names:
            return "a"
        return None

    # Alt+Shift+Up / Down: the Master Volume a step; Alt+Shift+Page Up / Page
    # Down: the metronome's volume a step - from the work area and the
    # panels alike (neither is a key of Melodyne's nor of the add-on's).
    _LEVEL_KEYS = {0x26: ("master", 1), 0x28: ("master", -1), 0x21: ("metronome", 1), 0x22: ("metronome", -1)}

    def _level_key(self, gesture):
        import api
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        in_main = isinstance(focus, MelodyneMainWindow) or (
            field is not None and field.form.controller is self.main and not field.editing)
        if not in_main or self.menu.is_open or not getattr(gesture, "isExtended", False):
            return None
        names = {n.lower().replace("left", "").replace("right", "") for n in (getattr(gesture, "modifierNames", ()) or ())}
        if names != {"alt", "shift"}:
            return None
        return self._LEVEL_KEYS.get(getattr(gesture, "vkCode", None))

    def script_level(self, gesture):
        import api
        what = self._level_key(gesture)
        if not what:
            return
        target, step = what
        hwnd = api.getFocusObject().windowHandle
        if target == "master":
            from . import mastervol
            mastervol.turn(self.main, hwnd, step, label="Master")
        else:
            from . import metronome
            metronome.turn(self.main, hwnd, step, label="Metronome")

    # M: Melodyne's own Toggle Click (its Shortcuts set, 2026-11-08) - the
    # metronome on or off; the add-on says which, as the dial shows it.
    def _metronome_key(self, gesture):
        import api
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        # In the work area, or on a panel of the main window (not typing in a field).
        in_main = isinstance(focus, MelodyneMainWindow) or (
            field is not None and field.form.controller is self.main and not field.editing)
        if not in_main or self.menu.is_open or getattr(gesture, "vkCode", None) != 0x4D:
            return False
        return not (getattr(gesture, "modifierNames", ()) or ())

    def script_metronome(self, gesture):
        import api
        from . import metronome
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        dial = field if field is not None and field.kind == forms.DIAL else None
        metronome.toggle(self.main, focus.windowHandle, gesture=gesture, field=dial)

    def script_noteMonitoring(self, gesture):
        import api
        from . import monitoring
        what = self._monitor_key(gesture)
        hwnd = api.getFocusObject().windowHandle
        if what == "toggle":
            monitoring.toggle(hwnd)
        elif what == "a":
            from . import options
            if options.get("block_a"):
                ui.message("A is blocked: Alt+Shift+A switches note monitoring")
                return
            gesture.send()
            monitoring.a_pressed(hwnd)

    def script_noteZoom(self, gesture):
        import api
        what = self._zoom_key(gesture)
        if what:
            self.main.nav.zoom(api.getFocusObject().windowHandle, what == "in")

    def script_noteSync(self, gesture):
        import ui
        from . import options
        what = self._sync_key(gesture)
        if what == "toggle":
            on = not options.get("auto_sync")
            options.put("auto_sync", on)
            ui.message("Automatic note sync %s" % ("on" if on else "off"))
        elif what == "now":
            if self.main.nav.occupied():
                actuator.later(100, self.script_noteSync, gesture)    # (its windows would take their clicks)
                return
            self.sync.run(manual=True)

    def script_playhead(self, gesture):
        import api
        what = self._playhead_key(gesture)
        if what in ("back", "on", "start", "end") and self.main.nav.occupied():
            # (Its double click on the Position field, in the middle of another
            # key's clicks and drags: in Melodyne's crash, 2026-11-03.)
            actuator.later(100, self.script_playhead, gesture)
            return
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        hwnd = field.form.hwnd if field is not None else focus.windowHandle
        if what in ("back", "on", "start", "end"):
            self.main.nav.playhead_moved()
        if what in ("bigger", "smaller"):
            self.main.change_step(1 if what == "bigger" else -1)
        elif what in ("back", "on"):
            self.main.scrub(hwnd, 1 if what == "on" else -1)
        elif what == "start":
            self.main.go_to_start(hwnd)
        elif what == "end":
            self.main.go_to_end(hwnd)
        elif what == "say":
            self.main.say_position(hwnd)

    def script_noteKey(self, gesture):
        import api
        names = {n.lower() for n in (getattr(gesture, "modifierNames", ()) or ())}
        if "control" in names or getattr(gesture, "vkCode", None) == 0x2E:
            # Moved, nudged, deleted, undone: the synced notes are out of date.
            self.sync.edited()
            if getattr(gesture, "vkCode", None) == 0x5A and ("shift" in names or self.main.nav.has_edits()):
                # (An undo may take back a tempo command - only one that is
                # sent: a refused Ctrl+Z marked the map old, and bars without
                # a number could not be placed, 2026-11-12.)
                self.main.tempo_changed()
        self.main.note_key(api.getFocusObject().windowHandle, gesture)

    def script_transport(self, gesture):
        import api
        import time
        what = self._transport_key(gesture)
        hwnd = api.getFocusObject().windowHandle
        # Just back in Melodyne (Alt+Tab), a key sent at once was lost - Space
        # 52 and 121 ms after it did not stop the playback, and "Playing" was
        # rightly said (2026-11-11): sent once its window has settled.
        wait = 0.3 - (time.time() - self.main.activated_at)
        if wait > 0:
            actuator.later(int(wait * 1000), self._send_transport, gesture, what, hwnd)
            return
        self._send_transport(gesture, what, hwnd)

    def _send_transport(self, gesture, what, hwnd, waits=40):
        # (Sent later: only into Melodyne - the user may have left it - and with
        # Alt, Ctrl and Shift let go, or Space would be Alt+Space.)
        if not actuator.melodyne_in_front(self.processID):
            devlog.trace("transport key dropped: Melodyne no longer in front")
            return
        if waits > 0 and any(winapi.key_down(vk) for vk in (0x12, 0x11, 0x10)):
            actuator.later(25, self._send_transport, gesture, what, hwnd, waits - 1)
            return
        # What moves is looked at just before the key, then watched (no fixed
        # waits: "Playing" came a second late before, 2026-10-22).
        before = self.main.motion_sig(hwnd)
        gesture.send()
        self.main.nav.playhead_moved()
        if what == "record":
            self.main._after_record(hwnd, before)
            return
        self.main.say_transport(hwnd, what, before)

    @staticmethod
    def _starts_typing(vk, gesture):
        if vk in (0x08, 0x2E, 0x24, 0x23, 0x25, 0x27):       # Backspace Delete Home End Left Right
            return vk in (0x08,) or getattr(gesture, "isExtended", False)
        return vk == 0x20 or 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A or 0xBA <= vk <= 0xDF

    _EDIT_KEYS = {0x25: "left", 0x27: "right", 0x24: "home", 0x23: "end", 0x2E: "delete",
                  0x26: "up", 0x28: "down"}

    def script_editNav(self, gesture):
        import api
        focus = api.getFocusObject()
        if hasattr(focus, "navigate"):
            focus.navigate(self._EDIT_KEYS[gesture.vkCode], gesture)

    _NUMBER_KEYS = dict(
        [(0x30 + d, str(d)) for d in range(10)] + [(0x60 + d, str(d)) for d in range(10)]
        + [(0xBE, "."), (0x6E, "."), (0xBD, "-"), (0x6D, "-"), (0x6F, "/")]
    )
    # Number pad keys type plain digits whatever the layout is.
    _NUMPAD_FOR = dict([(str(d), 0x60 + d) for d in range(10)] + [(".", 0xBE), ("-", 0x6D), ("/", 0x6F)])

    def script_typeNumber(self, gesture):
        import api
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        if field is None:
            return
        ch = self._NUMBER_KEYS[gesture.vkCode]

        def put():
            # NVDA hears the character Melodyne gets (typedCharacter), which
            # echoes it and updates the field's text model.
            winapi.post_key(winapi.foreground(), self._NUMPAD_FOR[ch])

        if field.editing:
            put()
        else:
            field.form.controller.begin_edit(field, then=put)

    def script_typeIntoField(self, gesture):
        import api
        focus = api.getFocusObject()
        field = getattr(focus, "field", None)
        if field is None:
            return
        where = self._EDIT_KEYS.get(gesture.vkCode) if getattr(gesture, "isExtended", False) else None
        if where:
            # Left, Right, Home, End, Delete: editing starts, then the key acts.
            field.form.controller.begin_edit(field, then=lambda: focus.navigate(where, gesture))
        else:
            field.form.controller.begin_edit(field, then=gesture.send)

    _KEY_NAMES = {
        "space": "Space Bar", "enter": "Return", "numpadenter": "Return (Num)", "return": "Return",
        "leftarrow": "Left", "rightarrow": "Right", "uparrow": "Up", "downarrow": "Down",
        "delete": "Delete", "backspace": "Backspace", "tab": "Tab", "home": "Home", "end": "End",
        "pageup": "Page Up", "pagedown": "Page Down", "insert": "Insert",
    }
    _MOD_NAMES = {"control": "Ctrl", "shift": "Shift", "alt": "Alt"}

    def _melodyne_key_name(self, gesture):
        """A key the way Melodyne writes it: "F9", "Ctrl-Shift-S", "Alt-Space Bar"."""
        try:
            main = gesture.mainKeyName
        except AttributeError:
            return None
        key = self._KEY_NAMES.get(main.lower())
        if key is None:
            key = main.upper() if len(main) == 1 or (main[0] in "fF" and main[1:].isdigit()) else main
        mods = [self._MOD_NAMES[m.lower()] for m in gesture.modifierNames if m.lower() in self._MOD_NAMES]
        order = {"Ctrl": 0, "Alt": 1, "Shift": 2}
        mods.sort(key=lambda m: order.get(m, 3))
        return "-".join(mods + [key])

    def script_searchKey(self, gesture):
        import api
        field = getattr(api.getFocusObject(), "field", None)
        gesture.send()
        if field is not None:
            field.form.controller.key_captured(field, self._melodyne_key_name(gesture))

    def script_holdKey(self, gesture):
        devlog.trace("key kept from Melodyne: %s" % gesture.identifiers[-1])

    def script_shortcutKey(self, gesture):
        import api
        tree = getattr(api.getFocusObject(), "tree", None)
        gesture.send()
        if tree is not None:
            tree.captured()

    def script_menuKey(self, gesture):
        self.menu.send(gesture.vkCode, gesture.isExtended)

    _NEW_DOCUMENT = ("New", "Open...", "Close", "Revert to Version Last Saved", "Import Audio...",
                     "Import Tempo...")

    def _new_document_item(self, hmenu, name):
        """True if this item of the File menu (or of Open Recent) brings
        another file or project in: the add-on's undo record is old then."""
        owner = winapi.root(winapi.foreground()) or winapi.foreground()
        if not owner or not hmenu:
            return False
        if int(hmenu) == winapi.submenu(owner, ("File",)):
            return name in self._NEW_DOCUMENT
        return int(hmenu) == winapi.submenu(owner, ("File", "Open Recent")) and name != "Clear Entries"

    # Their shortcuts: (modifiers, key) as NVDA names them.
    _NEW_DOCUMENT_KEYS = {"control+n", "control+o", "control+shift+o", "control+w", "control+shift+i"}

    class _UndoKey:
        """Ctrl+Z (Ctrl+Shift+Z) as the add-on's undo takes it: Edit > Undo
        chosen in the menu goes the same way (mainwin.note_key). Its own
        send() does nothing - the undo goes by the menu's command there."""

        def __init__(self, redo):
            self.mainKeyName = "z"
            self.vkCode = 0x5A
            self.isExtended = False
            self.isModifier = False
            self.modifierNames = ("control", "shift") if redo else ("control",)
            self.generalizedModifiers = [(0x11, False)] + ([(0x10, False)] if redo else [])
            self.identifiers = ("kb:control+shift+z",) if redo else ("kb:control+z",)

        fallback = None

        def send(self):
            # (Only where note_key cannot take it - no Note Editor in view.)
            if self.fallback is not None:
                self.fallback()

    def _menu_undo(self, redo):
        """Edit > Undo / Redo by Enter. True if held back. Taken as Ctrl+Z
        (Ctrl+Shift+Z) is: the same refusals (no edit of the user's left - the
        file's import would be undone; a tempo change with the Tempo Editor
        closed - Melodyne would take back another step), the same words
        ("undo, D 3 joined with D 3") and the same check by the export. Let
        through as it was, three menu Undos with the Tempo Editor closed went
        past the user's edits into the import: its tempo came back as
        detected, and nothing was said (2026-11-16)."""
        import ui
        nav = self.main.nav
        if not redo and not nav.has_edits():
            ui.message("no edit of yours to undo: Melodyne would undo the file's import and lose the notes")
            return True
        self.menu.close()
        key = self._UndoKey(redo)

        def direct():
            # No Note Editor in view: Melodyne's command itself, with the same
            # tempo rule as Ctrl+Z.
            from . import tempo
            hwnd = self._main_hwnd_in_front()
            if not hwnd:
                return
            kind = nav.step_kind(redo)
            if kind and kind[0] == "tempo" and tempo.editor_open(hwnd) is False:
                ui.message("a tempo change is undone with the Tempo Editor open: "
                           "Tempo options, Edit Tempo, then Ctrl+Z")
                return
            command = "Redo" if redo else "Undo"
            if winapi.post_fresh_command(winapi.root(hwnd) or hwnd, ("Edit", command)) is not True:
                ui.message("nothing to redo" if redo else "nothing to undo")
                return
            words = nav.undo_words(redo)
            nav.undone(redo)
            self.main.tempo_changed()
            if self.sync is not None:
                self.sync.edited()
            ui.message("%s, %s" % ("redo" if redo else "undo", words) if words else ("redo" if redo else "undo"))

        key.fallback = direct

        def go(tries=20):
            hwnd = self._main_hwnd_in_front()
            if (self.menu.is_open or not hwnd) and tries > 0:
                actuator.later(50, go, tries - 1)
                return
            if not hwnd:
                ui.message("Melodyne's main window must be in front")
                return
            self.main.note_key(hwnd, key)

        actuator.later(100, go)
        return True

    def script_menuActivate(self, gesture):
        """Enter or Space on a menu item. Space works like Enter (Windows menus
        ignore it, which closed the menu without doing anything). On an item
        with a check mark the new state is said once the command has run."""
        import api
        focus = api.getFocusObject()
        info = None
        try:
            if getattr(focus, "windowClassName", "") == "#32768":
                hmenu = winapi.popup_menu_handle(focus.windowHandle)
                position = focus.IAccessibleChildID - 1
                command, state = winapi.menu_item(hmenu, position)
                if hmenu and state != 0xFFFFFFFF and state & winapi.MF_GRAYED:
                    # Windows would close the menu and do nothing (no audio
                    # loaded, for instance): say so and leave the menu open.
                    import ui
                    from . import tempo
                    name = (focus.name or "").split("\t")[0].strip()
                    if name in tempo.TEMPO_COMMANDS and winapi.all_greyed(hmenu):
                        # (All of Edit > Tempo is greyed only while the Tempo
                        # Editor is closed - it had closed, 2026-11-12. One
                        # greyed alone has another reason: nothing selected,
                        # constant already.)
                        ui.message("unavailable: the Tempo Editor is closed. Tempo options opens it")
                    else:
                        ui.message("unavailable")
                    return
                name = (focus.name or "").split("	")[0].strip()
                if name in ("Undo", "Redo") and not state & winapi.MF_POPUP and self._menu_undo(name == "Redo"):
                    return
                if not state & winapi.MF_POPUP and self._new_document_item(hmenu, name):
                    self.main.nav.new_document("menu: %s" % name)
                if hmenu and not state & winapi.MF_POPUP and command not in (0, 0xFFFFFFFF):
                    info = (hmenu, command, bool(state & winapi.MF_CHECKED), focus.name)
                elif state & winapi.MF_POPUP and gesture.vkCode == 0x20:
                    self.menu.send(0x27, True)   # Space on a submenu opens it, like Right
                    return
        except Exception:
            log.debugWarning("Melodyne Access: menu item not identified", exc_info=True)
        self.menu.send(0x0D)
        if info is not None:
            actuator.later(400, self._report_menu_check, info)
            # (The list has to know what such a command chose, too.)
            actuator.later(250, self._menu_chose, info[3].split("\t")[0].strip())

    @staticmethod
    def _tempo_state(song):
        return (list(song.tempos), list(song.signatures), song.notes[0].start if song.notes else None)

    def _check_tempo_step(self, title, before):
        """A tempo command recorded as an undo step: taken off the record if
        the export shows nothing changed. A step Melodyne never made, left on
        the record, lets one Ctrl+Z too many through - to the file's import,
        which loses the notes (2026-11-12). (Taken off by mistake: Ctrl+Z
        only refuses that one - the safe side.)"""
        nav = self.main.nav
        entry = nav._undo[-1] if nav._undo else None

        def got(song):
            if song is None or entry is None:
                return
            if self._tempo_state(song) == before and nav._undo and nav._undo[-1] is entry:
                nav._undo.pop()
                devlog.trace("tempo: %r changed nothing in the export: not an undo step" % title)

        slow = title.startswith(("Detect", "Enhanced"))
        actuator.later(2500 if slow else 800, self.sync.check_now, got, 400, None, True)

    def _menu_chose(self, title):
        hwnd = self._main_hwnd_in_front()
        if hwnd and not self.menu.is_open:
            from . import tempo
            tempo.after_command(hwnd, title)     # (tempo commands: what they did, said)
            song = self.sync.song
            # The map as it was (only if not already old: compared after).
            before = self._tempo_state(song) if song is not None and song is not self.main._tempo_dirty else None
            if title in tempo.TEMPO_COMMANDS or title.startswith(("Undo", "Redo")):
                self.sync.edited()               # (the synced tempo map is old now)
                self.main.tempo_changed()
            if title in tempo.TEMPO_COMMANDS:
                # One of the user's own steps: Ctrl+Z takes it back (it said "no
                # edit of yours to undo" after Make Tempo Constant, 2026-11-12).
                # (Only commands that ran: a greyed one never comes here.)
                self.main.nav.step_edit_once("tempo", title)
                if before is not None:
                    self._check_tempo_step(title, before)
        if not hwnd or self.menu.is_open or self.main.nav._song is None:
            return
        if title == "Select All":
            self.main.nav.selected_all(hwnd)
        else:
            self.main.nav.picker.from_menu(hwnd, title)

    def _report_menu_check(self, info):
        hmenu, command, before, name = info
        from . import tempo
        if name.split("	")[0].strip() in tempo.EDITOR_COMMANDS:
            return       # (tempo.py says "Tempo Editor open / closed" instead)
        try:
            now = winapi.menu_checked(self.menu.hwnd, hmenu, command)
        except Exception:
            return
        if now != before:
            import ui
            ui.message("%s %s" % (name.split("\t")[0], "checked" if now else "not checked"))

    def _open_menu(self, gesture, index, bar_only=False):
        hwnd = self._main_hwnd_in_front()
        if not hwnd:
            gesture.send()
            return
        self.menu.bind(hwnd)
        if self.menu.is_open:
            self.menu.close()
            return
        if index is None or not self.menu.open(index, bar_only=bar_only):
            gesture.send()

    def script_menuBar(self, gesture):
        self._open_menu(gesture, 0, bar_only=True)
    script_menuBar.__doc__ = "Opens or closes Melodyne's menu bar"

    def script_menuByLetter(self, gesture):
        hwnd = self._main_hwnd_in_front()
        if hwnd:
            self.menu.bind(hwnd)
        letter = chr(gesture.vkCode).lower()
        self._open_menu(gesture, self.menu.index_of(letter))
    script_menuByLetter.__doc__ = "Opens a Melodyne menu by its first letter (Alt+F File, Alt+E Edit, ...)"

    __gestures = {
        "kb:f10": "menuBar",
        "kb:alt+f": "menuByLetter",
        "kb:alt+e": "menuByLetter",
        "kb:alt+a": "menuByLetter",
        "kb:alt+t": "menuByLetter",
        "kb:alt+o": "menuByLetter",
        "kb:alt+w": "menuByLetter",
        "kb:alt+h": "menuByLetter",
    }

    # ------------------------------------------------------------------
    # Focus
    # ------------------------------------------------------------------

    _behind_since = 0.0

    def _sync_focus(self):
        """Windows has put a Melodyne window in front but NVDA's focus stayed in
        the previous program (seen after Alt+Tab and when a window came to the
        front by itself): then NVDA says nothing and no key of the add-on
        works. After a short wait the focus is moved to Melodyne's window."""
        import api
        import time as _time
        hwnd = winapi.foreground()
        if not hwnd or winapi.thread_and_process(hwnd)[1] != self.processID \
                or winapi.class_name(hwnd) not in (MAIN_CLASS, SECONDARY_CLASS):
            self._behind_since = 0.0
            return
        focus = api.getFocusObject()
        if focus is not None and getattr(focus, "processID", None) == self.processID:
            self._behind_since = 0.0
            return
        now = _time.time()
        if not self._behind_since:
            self._behind_since = now
            return
        if now - self._behind_since < 1.0:
            return
        self._behind_since = 0.0
        import eventHandler
        popup = getattr(focus, "popup", None)
        field = getattr(popup, "field", None)
        if field is not None and getattr(field, "obj", None) is not None and field.form is not None \
                and winapi.is_visible(field.form.hwnd):
            # One of Melodyne's lists closed by itself under NVDA's focus: back
            # to its control, not into the work area - there the next Down and
            # Up moved notes (2026-11-12).
            devlog.trace("the list of %s closed by itself; back to it" % field.label)
            field.form.menu = None
            eventHandler.queueEvent("gainFocus", field.obj)
            return
        devlog.trace("NVDA's focus stayed behind; moving it to %s" % winapi.class_name(hwnd))
        obj = self.main_window_object(hwnd)
        if obj is not None:
            eventHandler.queueEvent("gainFocus", obj)

    # ------------------------------------------------------------------
    # Window titles
    # ------------------------------------------------------------------

    def _keep_titles(self):
        """Gives Melodyne's windows the program's name in their titles
        ("Untitled - Melodyne"), so Alt+Tab and the taskbar say what they are.
        Melodyne may set its own title again (a new project, a change): it is
        put right on the next round."""
        for cls in (MAIN_CLASS, SECONDARY_CLASS):
            for hwnd in winapi.find_windows(self.processID, cls):
                wanted = screen.window_title(winapi.window_text(hwnd))
                if wanted:
                    devlog.trace("title -> %r" % wanted)
                    winapi.set_window_text(hwnd, wanted)

    # ------------------------------------------------------------------
    # Watching the main window for Melodyne's dialogs
    # ------------------------------------------------------------------

    def _tick(self):
        if not self._alive:
            return
        actuator.later(SCAN_MS, self._tick)
        try:
            self._keep_titles()
            self._sync_focus()
            hwnd = self._main_hwnd_in_front()
            if not hwnd:
                return
            if hwnd != self.menu.hwnd:
                self.menu.bind(hwnd)
            if self.menu.is_open or self.sync.busy:
                return
            self.dialogs.scan(hwnd)
        except Exception:
            log.error("Melodyne Access: scan failed", exc_info=True)
