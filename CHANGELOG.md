# Changelog

All notable changes to Melodyne Access. Versions follow [Semantic Versioning](https://semver.org/);
the version in `addon/manifest.ini` is the single source of truth.

## [Unreleased]

- Clarified how to open the setup instructions and aligned bug-report guidance with Telegram support.
- Documented the release process for Store betas and updated the bug form's version example.

## [2.4.1] — Beta

This build uses a numeric package version for NVDA Add-on Store submission. It contains the same add-on code and bundled guide as the previous GitHub beta.

## [2.4.0-beta.2]

Melodyne Access started with a practical question: could I tune a vocal in Melodyne using NVDA and my keyboard?
I chose 5 December 2026 (14 Azar 1405), my birthday, to share it as a public beta. Thank you to everyone who
helped me get it here.

This beta brings the note navigation, editing, and tempo fixes made since beta.1 into a new installable
package. Try it with a copy of a project you know well. If a command behaves differently on your setup,
include the key you pressed, what NVDA said, and what you expected in your report.

### New in beta.2

- The installation guide, compatibility notes, and reporting instructions are easier to find. Telegram is
  the primary contact, and email is also available.
- Added contributor and supporter credits and a project support page.

### Changes in the 2.4 beta series

### Added
- **Tempo:** the tempo at the playhead (`Alt+Shift+P`) and of the whole song (`Alt+Shift+T`); the Tempo Editor
  opened and closed from Tempo options; a stretch of bars selected in the Tempo Editor (`Alt+Shift+S`, `Alt+Shift+E`)
  for a typed tempo or a tempo command; tempo commands undoable with `Ctrl+Z`.
- **Time signatures** from any bar (`Alt+Shift+B`): Melodyne's field as an edit box (digits, slash, Backspace, Delete,
  arrows, Home, End), the result read back from Melodyne's data, cancelling leaves nothing behind.
- **Tempo regions** in Assign Tempo (`Alt+Shift+R`): a region's tempo doubled, halved or set to another ratio; region
  boundaries added and removed.
- **Moving by notes with the Tempo Editor open**, in both modes and on any screen size.
- **Troubleshooting log** in the settings, with a chosen folder, size limits and a *Create a report* button.
- Sound Editor, metronome, master volume and audio device settings made accessible.

### Changed
- `Ctrl+Z` and Edit › Undo never reach Melodyne's import of the file; edits are remembered across a reload of the
  add-on, and forgotten when another file or project is opened.
- The speech log records only Melodyne's speech; every log line carries its date.

### Fixed
- Notes could not be found with the Tempo Editor open ("could not be brought into view").
- Too many wheel notches when scrolling to a note's row; slow first note after opening the Tempo Editor.
- A stale description of Tempo options right after choosing a mode.
- Bar numbers off by one in the time signature result right after a reload.
- Correct Pitch: a slider misread while the window was still being drawn ("-80%" for 82 %), and "not changed"
  said after it; a range of values (notes corrected differently) is read as a range.
- Correct Pitch: it is said when notes tuned by hand will be left out (Melodyne's *Include notes edited manually*).
- The speech log could record other programs' messages while the add-on was busy (during a sync).
- A time signature that is not one ("3/", "4/3") is no longer sent to Melodyne with Enter.
- The troubleshooting log's version header was written twice when a log file was full.
- Tempo regions: adding or removing a boundary was said as "nothing changed" with a screen scaling above 100 %;
  a choice in the list is now checked against Melodyne's data ("tempo region now 164 BPM" or "nothing changed").
- Tempo regions: `Alt+Shift+R` said "the Tempo Editor was not found" when the middle of the screen fell on a bar
  line or a region boundary (it now looks across the editor, as the note keys do).
- Tempo regions: a list row read in two pieces is joined again, and a row whose ratio was not read is no longer
  said as the current one.
- `Escape` (no note selected) with the Tempo Editor open said "still selected": no bare grid was found to click;
  it is now looked for in the whole notes' part, never in the tempo area.
- Notes drawn off their row (50 cents or more) or as a thin line, with small pitch rows (the Tempo and Sound
  Editors open), were "too short to select" even after `Alt+Z`; they are now found.
- A short note reached through Melodyne's own arrows: the note clicked first is clicked on its drawn body and checked
  to be chosen; before, a missed click let Melodyne's arrow start from the song's first note - the view jumped to the
  song's start and "too short to select" was said.
- A note starting a hair before a beat is said on that beat ("bar 59 beat 5", not "beat 4").
- A joined note cut again was taken back ("Melodyne changed it otherwise") when Melodyne gave the second part its
  old end; that cut is now kept.
- A key pressed again while the notes are read no longer ends in "the notes could not be read".
- `Alt+Shift+R` waits for a note key still at work; that key's work stops if a list or menu opens.
- No automatic note sync while `Alt+Shift+B`, `S`, `E` or `R` is at work or the time signature field is open.
- `Alt+Shift+B` looks for the time signature strip at several places in the bar (its middle could be a beat line).
- The time signature field speaks as NVDA's edit fields: digits always said, Backspace says what it deleted, the
  arrows the character at the cursor, Up and Down and NVDA's read-line keys the whole field; NVDA's keys no longer
  close it; Num Lock and Caps Lock are passed on without a message.
- Adding a tempo region boundary where the nearest beat has one says so.
- A tempo typed in the Transport panel counts as an undo step only once Melodyne has taken it (typed in Assign Tempo
  with no bars selected it is not taken, and that is said). Before, refused tempos were counted, and Edit › Undo then
  went past the user's edits into the file's import - the song's tempo did not come back.
- Edit › Undo and Edit › Redo work as `Ctrl+Z` and `Ctrl+Shift+Z`: what is undone is said, checked by the export, and a
  tempo change is refused with the Tempo Editor closed (Melodyne would take back another step).

## [2.3.x] — 2026-11

### Added
- Smart selection: the same note, every octave, fifths, the same beat, following notes, invert, the last selection,
  between the locators, hidden notes; notes chosen one by one.
- Cutting and joining notes, checked against Melodyne's data.
- Loudness and formants of notes; the macros Quantize Time and Note Leveling as dialogs.
- Metronome control (`M`, Transport dial).

### Fixed
- An automatic undo was not sent with a Persian keyboard layout.
- Keys pressed quickly one after another no longer run at once.

## [2.0 – 2.2] — 2026-10

- Note navigation from Melodyne's MIDI data; pitch, cents and timing edits; undo and redo with descriptions.
- Melodyne's menus, dialogs and Preferences as standard Windows controls; panels with `F6`.
- Zoom so that short notes can be selected; playback keys with spoken position.
