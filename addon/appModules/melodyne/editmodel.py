"""A text field's content and cursor while it is edited (pure Python, no NVDA imports)."""


class EditModel:
    """What a text field holds while it is being edited, and where the cursor is.

    Melodyne's text fields tell Windows nothing, so the add-on follows the
    editing itself: editing starts with the whole text selected (a double
    click in Melodyne, verified), typed characters replace the selection or go
    in at the cursor, and the arrows, Home, End, Backspace and Delete move and
    delete as in any Windows edit field. NVDA reads this model like a real
    field; the value Melodyne finally keeps is read back after Enter."""

    def __init__(self, text):
        self.text = text
        self.caret = len(text)
        self.all_selected = bool(text)

    def _drop_selection(self):
        if self.all_selected:
            self.text = ""
            self.caret = 0
            self.all_selected = False
            return True
        return False

    def type(self, ch):
        self._drop_selection()
        self.text = self.text[:self.caret] + ch + self.text[self.caret:]
        self.caret += len(ch)

    def backspace(self):
        """Returns what was deleted ("" if nothing)."""
        if self.all_selected:
            gone = self.text
            self._drop_selection()
            return gone
        if self.caret == 0:
            return ""
        gone = self.text[self.caret - 1]
        self.text = self.text[:self.caret - 1] + self.text[self.caret:]
        self.caret -= 1
        return gone

    def delete(self):
        if self.all_selected:
            gone = self.text
            self._drop_selection()
            return gone
        if self.caret >= len(self.text):
            return ""
        gone = self.text[self.caret]
        self.text = self.text[:self.caret] + self.text[self.caret + 1:]
        return gone

    def move(self, where):
        """"left", "right", "home", "end": as in Windows (an arrow first
        collapses the selection to its start or end)."""
        if self.all_selected:
            self.all_selected = False
            self.caret = 0 if where in ("left", "home") else len(self.text)
            return
        if where == "left":
            self.caret = max(0, self.caret - 1)
        elif where == "right":
            self.caret = min(len(self.text), self.caret + 1)
        elif where == "home":
            self.caret = 0
        elif where == "end":
            self.caret = len(self.text)

    def char_at_caret(self):
        return self.text[self.caret] if self.caret < len(self.text) else ""
