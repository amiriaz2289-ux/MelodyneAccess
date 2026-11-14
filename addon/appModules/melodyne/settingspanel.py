"""
"Melodyne Access" in NVDA's Settings dialog (NVDA menu, Preferences,
Settings): the add-on's options as ordinary check boxes and a spin box.
"""

import wx
from gui import guiHelper
from gui.settingsDialogs import NVDASettingsDialog, SettingsPanel

from . import options

# The steps of mainwin.MainController.STEPS, in its order.
BAR_STEPS = ("1 beat", "1 bar", "2 bars", "4 bars", "8 bars", "16 bars")

TONE_VALUES = options.TONE_VALUES
TONE_CHOICES = ("Off",
                "Only for notes Melodyne does not sound (too short to click, or note monitoring off)",
                "For every note (with Melodyne's sound when note monitoring is on)")



class MelodyneAccessPanel(SettingsPanel):
    title = "Melodyne Access"

    def makeSettings(self, sizer):
        helper = guiHelper.BoxSizerHelper(self, sizer=sizer)
        self.maximize = helper.addItem(wx.CheckBox(self, label="Keep Melodyne's main window &maximized"))
        self.maximize.SetValue(options.get("maximize"))
        self.auto_sync = helper.addItem(wx.CheckBox(
            self, label="&Automatic note sync (Melodyne's MIDI export, after opening and after edits)"))
        self.auto_sync.SetValue(options.get("auto_sync"))
        self.sync_wait = helper.addLabeledControl(
            "Seconds of &quiet before an automatic note sync", wx.SpinCtrl, min=2, max=15,
            initial=options.get("sync_wait"))
        self.skip_faint = helper.addItem(wx.CheckBox(
            self, label="Left and Right &skip faint notes (the quietest, often breath or a sound's tail)"))
        self.skip_faint.SetValue(options.get("skip_faint"))
        self.say_number = helper.addItem(wx.CheckBox(self, label="Say each note's &number (\"note 12 of 1469\")"))
        self.say_number.SetValue(options.get("say_number"))
        self.say_time = helper.addItem(wx.CheckBox(
            self, label="Say each note's &time in the song (\"1:23\": which part of the song it is in)"))
        self.say_time.SetValue(options.get("say_time"))
        self.scrub_unit = helper.addLabeledControl(
            "Alt+Left and Alt+Right move the playhead &by", wx.Choice, choices=["Seconds", "Bars and beats"])
        self.scrub_unit.SetSelection(0 if options.get("scrub_unit") == "seconds" else 1)
        self.scrub_seconds = helper.addLabeledControl(
            "Secon&ds for each Alt+Left or Alt+Right (Alt+Up and Alt+Down change it too)", wx.SpinCtrl,
            min=1, max=60, initial=options.get("scrub_seconds"))
        self.scrub_bars = helper.addLabeledControl(
            "Ba&rs for each Alt+Left or Alt+Right, when moving by bars", wx.Choice, choices=list(BAR_STEPS))
        self.scrub_bars.SetSelection(max(0, min(len(BAR_STEPS) - 1, options.get("scrub_bars"))))
        self.note_monitoring = helper.addItem(wx.CheckBox(
            self, label="&Hear notes when editing (Melodyne's note monitoring: a note sounds when its pitch, "
                        "cents or time is changed; kept on, Alt+Shift+A switches it)"))
        self.note_monitoring.SetValue(options.get("note_monitoring"))
        self.note_tone = helper.addLabeledControl(
            "A &tone of the note's pitch when the arrows come to a note", wx.Choice, choices=list(TONE_CHOICES))
        self.note_tone.SetSelection(max(0, TONE_VALUES.index(options.tone_mode())))
        self.block_a = helper.addItem(wx.CheckBox(
            self, label="&Block Melodyne's A key in the work area (it switches note monitoring off by accident; "
                        "Alt+Shift+A does it instead)"))
        self.block_a.SetValue(options.get("block_a"))
        self._make_troubleshooting(helper)

    # -- Troubleshooting: the log to send when something goes wrong ---------

    def _make_troubleshooting(self, helper):
        from . import devlog
        box = wx.StaticBoxSizer(wx.VERTICAL, self, label="Troubleshooting (Melodyne Access %s)" % devlog.addon_version())
        group = guiHelper.BoxSizerHelper(self, sizer=box)
        helper.addItem(group)
        self.debug_log = group.addItem(wx.CheckBox(
            self, label="Record a troubleshooting &log (what the add-on does in Melodyne; switch it on before "
                        "trying again what went wrong)"))
        self.debug_log.SetValue(bool(options.get("debug_log")))
        self.debug_speech = group.addItem(wx.CheckBox(
            self, label="Include what NVDA &says in Melodyne (only Melodyne's and the add-on's speech; other "
                        "programs are never recorded)"))
        self.debug_speech.SetValue(bool(options.get("debug_speech")))
        self.debug_folder = group.addLabeledControl("Log &folder", wx.TextCtrl,
                                                    value=options.get("debug_folder") or devlog.folder())
        buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
        browse = buttons.addButton(self, label="&Browse...")
        browse.Bind(wx.EVT_BUTTON, self._on_browse)
        open_folder = buttons.addButton(self, label="&Open the log folder")
        open_folder.Bind(wx.EVT_BUTTON, self._on_open_folder)
        report = buttons.addButton(self, label="Create a &report to send")
        report.Bind(wx.EVT_BUTTON, self._on_report)
        clear = buttons.addButton(self, label="&Clear the log")
        clear.Bind(wx.EVT_BUTTON, self._on_clear)
        group.addItem(buttons)

    def _apply_folder(self):
        """The folder as typed (empty: the default one)."""
        from . import devlog
        typed = self.debug_folder.GetValue().strip()
        options.put("debug_folder", "" if typed in ("", devlog.default_folder()) else typed)

    def _on_browse(self, event):
        from . import devlog
        with wx.DirDialog(self, "Folder for the Melodyne Access log",
                          defaultPath=self.debug_folder.GetValue().strip() or devlog.default_folder()) as dialog:
            if dialog.ShowModal() == wx.ID_OK:
                self.debug_folder.SetValue(dialog.GetPath())

    def _on_open_folder(self, event):
        import os
        from . import devlog
        self._apply_folder()
        path = devlog.folder()
        os.makedirs(path, exist_ok=True)
        os.startfile(path)

    def _on_report(self, event):
        import os
        from . import devlog
        self._apply_folder()
        path = devlog.make_report()
        if not path:
            wx.MessageBox("The report could not be made. Is the log folder writable?", "Melodyne Access",
                          wx.OK | wx.ICON_ERROR, self)
            return
        wx.MessageBox("The report is ready:\n%s\n\nPlease send this file with a few words about what you did "
                      "and what went wrong. It holds the add-on's log, what NVDA said in Melodyne, small pictures "
                      "of Melodyne's screen, NVDA's log and the versions of NVDA, Melodyne and Windows."
                      % path, "Melodyne Access", wx.OK | wx.ICON_INFORMATION, self)
        os.startfile(os.path.dirname(path))

    def _on_clear(self, event):
        from . import devlog
        self._apply_folder()
        devlog.clear()
        wx.MessageBox("The log was cleared (reports already made are kept).", "Melodyne Access",
                      wx.OK | wx.ICON_INFORMATION, self)

    def onSave(self):
        options.put("scrub_bars", max(0, self.scrub_bars.GetSelection()))
        options.put("say_time", self.say_time.GetValue())
        options.put("scrub_unit", "seconds" if self.scrub_unit.GetSelection() == 0 else "bars")
        options.put("scrub_seconds", int(self.scrub_seconds.GetValue()))
        options.put("maximize", self.maximize.GetValue())
        options.put("auto_sync", self.auto_sync.GetValue())
        options.put("sync_wait", int(self.sync_wait.GetValue()))
        options.put("skip_faint", self.skip_faint.GetValue())
        options.put("say_number", self.say_number.GetValue())
        options.put("note_monitoring", self.note_monitoring.GetValue())
        options.put("block_a", self.block_a.GetValue())
        options.put("note_tone", TONE_VALUES[max(0, self.note_tone.GetSelection())])
        options.put("silent_note_tone", False)        # (replaced by note_tone)
        options.put("debug_log", self.debug_log.GetValue())
        options.put("debug_speech", self.debug_speech.GetValue())
        self._apply_folder()


def register():
    if MelodyneAccessPanel not in NVDASettingsDialog.categoryClasses:
        NVDASettingsDialog.categoryClasses.append(MelodyneAccessPanel)


def unregister():
    if MelodyneAccessPanel in NVDASettingsDialog.categoryClasses:
        NVDASettingsDialog.categoryClasses.remove(MelodyneAccessPanel)
