"""
Catalogue of Melodyne's custom-drawn dialogs (pure Python, no NVDA imports).

Melodyne draws these dialogs into its main window, so neither UIA nor MSAA
sees them. Each entry says how to recognise a dialog in OCR text, its exact
text (copied from the real dialog, so the user never hears OCR mistakes), and
its controls. OCR is only used to recognise the dialog and to find where each
control is on screen.

All texts were read from Melodyne 5.4.2.006 on 2026-10-20.
"""

from collections import namedtuple

BUTTON = "button"
CHECKBOX = "checkbox"

# caption: what OCR reads (lower case, words separated by single spaces)
# label:   what NVDA says
# sensitive: pressing it changes something hard to undo (needs Enter twice)
# offset:  (dx, dy) of the control's centre from the dialog's anchor, the left
#          edge / vertical centre of the first word of the marker, at 96 DPI.
#          Windows OCR does not read the small button captions reliably, but it
#          always reads the dialog's heading, so positions come from there.
Control = namedtuple(
    "Control", "kind caption label description sensitive offset", defaults=("", False, None)
)

# marker: lower-case phrase that identifies the dialog in OCR text
# default: caption of the control that gets focus first
# cancel:  caption of the control Escape presses ("" = Escape does nothing)
DialogSpec = namedtuple("DialogSpec", "id marker title text controls default cancel")

WELCOME = DialogSpec(
    id="welcome",
    marker="welcome",
    title="Welcome",
    text=(
        'Please click on "Activate" to activate Melodyne on this computer or to try '
        'the program out. If you do not wish to perform the activation now, click on '
        '"Melodyne player". In that case, you will still be able to open and play back '
        "projects but not edit them."
    ),
    # Measured 2026-10-20: "Welcome!" starts at x 706, centre y 166; the
    # buttons are centred at (1000, 278) and (1151, 278).
    controls=(
        Control(BUTTON, "melodyne player", "Melodyne player",
                "Without activation: play only, no editing",
                offset=(294, 112)),
        Control(BUTTON, "activate", "Activate",
                "Activation or trial", sensitive=True,
                offset=(445, 112)),
    ),
    default="melodyne player",
    # Escape = "not now": continue as Melodyne player, which changes nothing.
    cancel="melodyne player",
)

INTRO = DialogSpec(
    id="intro",
    marker="what you need to know",
    title="What you need to know now",
    text=(
        "Essential information, tricks and tips to get you started with Melodyne 5. "
        "A quick, easy-to-understand summary. A few minutes well spent."
    ),
    # Measured 2026-10-20: "What" starts at x 729, centre y 301; Quick Start
    # button (960, 491), check box (639, 589), Close (1253, 589).
    controls=(
        Control(BUTTON, "to the quick start guide", "To the Quick Start guide",
                "Opens in your browser", offset=(231, 190)),
        Control(CHECKBOX, "show this window when melodyne opens",
                "Show this window when Melodyne opens", offset=(-90, 288)),
        Control(BUTTON, "close", "Close", offset=(524, 288)),
    ),
    default="close",
    cancel="close",
)

KNOWN_DIALOGS = (WELCOME, INTRO)

# Dialogs not in the catalogue yet (save questions, alerts) are still offered
# when OCR finds one of these phrases together with button captions.
GENERIC_MARKERS = ("do you want", "save changes", "don't save", "are you sure")
GENERIC_BUTTONS = ("don't save", "cancel", "save", "yes", "no", "ok", "close")
GENERIC_SAFE = ("cancel", "no", "close", "ok")
GENERIC_SENSITIVE = ("don't save",)


def find_spec(text):
    """The catalogue entry whose marker occurs in the (normalised) text, or None."""
    for spec in KNOWN_DIALOGS:
        if spec.marker in text:
            return spec
    return None
