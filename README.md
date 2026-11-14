# Melodyne Access

**An NVDA add-on that makes Celemony Melodyne 5 usable with a screen reader.**

Melodyne is one of the most widely used tools for tuning and editing vocals, but almost all of it is drawn on the screen
rather than built from standard controls, so a screen reader sees next to nothing. Melodyne Access closes that gap: it
lets blind and visually impaired singers, producers and engineers move through the notes of a recording, hear their
pitch, cents and timing, correct them, and undo safely — with every action spoken, and every change checked against
Melodyne's own data before it is reported.

[![License: GPL v2](https://img.shields.io/badge/License-GPL_v2-blue.svg)](LICENSE)
![NVDA 2024.1+](https://img.shields.io/badge/NVDA-2024.1%2B-purple.svg)
![Melodyne 5 Studio](https://img.shields.io/badge/Melodyne-5%20Studio-orange.svg)

---

## Contents

- [What it does](#what-it-does)
- [Requirements](#requirements)
- [Installation](#installation)
- [Getting started](#getting-started)
- [Keyboard reference](#keyboard-reference)
- [Settings](#settings)
- [Reporting a problem](#reporting-a-problem)
- [Privacy](#privacy)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [The story](#the-story)
- [Credits](#credits)
- [License](#license)

---

## What it does

**Notes**
- Move between notes in time (Left / Right) and by pitch (Up / Down), with each note spoken as name, cents and place:
  *"C sharp 4, -20 cents, bar 15 beat 3"*.
- Select notes one by one, in ranges, or by what they are: the same note through the song, in every octave, fifths,
  the same beat in every bar, everything after a note, the notes between the locators.
- Change pitch by semitones and cents, move notes in time, change loudness and formants, cut and join notes, delete —
  each change read back from Melodyne's data, so what you hear is what actually happened.
- Melodyne's macros (Correct Pitch, Quantize Time, Note Leveling) as ordinary dialogs with spoken sliders.

**Safe undo**
- `Ctrl+Z` and `Ctrl+Shift+Z` with a description of what is undone (*"undo, 32 notes, down 5 semitones"*).
- Undo never reaches Melodyne's import of the file, which would remove all detected notes.

**Playback and navigation**
- Play, pause, stop and record with spoken state; move the playhead by seconds or bars and hear where you are.
- Zoom so that very short notes can be selected; the add-on scrolls the view to every note it selects.

**Tempo**
- Hear the tempo at the playhead and a summary of the whole song.
- Open the Tempo Editor, select a stretch of bars, give it a new tempo or apply Melodyne's tempo commands.
- Insert or change a time signature from any bar, through Melodyne's own field, made into a real edit box.
- In Assign Tempo mode: double or halve the tempo of a tempo region, add or remove region boundaries.

**The rest of Melodyne**
- Melodyne's menu bar as a normal Windows menu; its windows and Preferences as normal dialogs.
- Panels (Transport, Tracks, Inspector, Note Editor tools, Sound Editor) reachable with `F6`.
- Master volume, metronome, audio device settings and the Sound Editor (Melodyne studio).

## Requirements

- Windows 10 or 11
- [NVDA](https://www.nvaccess.org/) 2024.1 or later (tested with 2026.3)
- Celemony Melodyne 5 Studio (tested with 5.4.2.6), English user interface
- Windows display scale at **100 %** (tested at 1920 × 1080); other screen sizes work, other scales are not tested yet

## Installation

1. Download the latest `melodyneAccess-x.y.z.nvda-addon` from the
   [Releases](../../releases) page.
2. Open the file and confirm the installation; restart NVDA when asked.
3. Close Melodyne once (if it is running) and open it again. While Melodyne is closed, the add-on adds a few
   keyboard shortcuts to Melodyne's settings that it relies on.

## Getting started

Open a vocal file in Melodyne, wait until you hear that the notes are synced, then press `Right Arrow`: you hear the
first note. The full user guide is in NVDA's add-on store window (*Help* for Melodyne Access) and in
[`addon/doc/en/readme.html`](addon/doc/en/readme.html).

## Keyboard reference

The most used keys, in Melodyne's work area. The user guide lists all of them.

| Keys | Action |
|---|---|
| `Right` / `Left` | Next / previous note |
| `Up` / `Down` | Note above / below at that point |
| `Home` / `End` | First / last note |
| `Shift+arrows` | Extend the selection |
| `Ctrl+Up` / `Ctrl+Down` | Up / down a semitone |
| `Ctrl+Shift+Up` / `Ctrl+Shift+Down` | Up / down in cents |
| `Ctrl+Left` / `Ctrl+Right` | Move in time |
| `Alt+X` / `Alt+J` | Cut a note / join two notes |
| `Delete` | Delete the selected notes |
| `Ctrl+Z` / `Ctrl+Shift+Z` | Undo / redo, with what was undone |
| `Space` | Play / pause |
| `Alt+Left` / `Alt+Right` | Move the playhead |
| `Alt+P` | Where the playhead is |
| `Alt+Z` / `Alt+Shift+Z` | Zoom in on a short note / zoom out |
| `Alt+M` | Sync the notes now |
| `Alt+Shift+P` / `Alt+Shift+T` | Tempo at the playhead / of the whole song |
| `Alt+Shift+S`, then `Alt+Shift+E` | Select a stretch of bars in the Tempo Editor |
| `Alt+Shift+B` | Time signature from the playhead's bar |
| `Alt+Shift+R` | Tempo region list (Assign Tempo) |
| `F6` / `Shift+F6` | Move between panels |
| `Alt` or `F10` | Melodyne's menu bar |

## Settings

NVDA menu → Preferences → Settings → **Melodyne Access**: note sync, what is said for each note, the playhead step,
hearing notes while editing, a pitch tone for notes Melodyne does not sound, and the troubleshooting log.

## Reporting a problem

1. In the Melodyne Access settings, check **Record a troubleshooting log**.
2. Do again in Melodyne what went wrong.
3. Press **Create a report to send** in the same settings page. A zip file is made in the log folder.
4. [Open an issue](../../issues/new/choose) and attach the zip, or send it by e-mail or Telegram (see [Contact](#contact)).

A report holds the add-on's log, what NVDA said in Melodyne, small pictures of Melodyne's screen where something could
not be read, NVDA's log, and the versions of the add-on, NVDA, Melodyne and Windows.

## Privacy

The add-on sends nothing anywhere. The troubleshooting log is off by default, stays on your computer, records only
what happens in Melodyne (speech of other programs is never recorded), and is kept to a few megabytes. Reports are
created only when you ask for one, and you decide whether to send them.

## Known limitations

- Melodyne's user interface is drawn, not built from standard controls; the add-on reads it from the screen. It is
  tuned for the default look and English pitch names (Preferences → User Interface).
- In Assign Tempo mode, moving single beats and bar lines and placing bar starts in a free tempo are not yet
  accessible.
- Melodyne 5 Studio is the edition tested; other editions may work in part.

## Roadmap

- Moving beats and bar lines in Assign Tempo, and free-tempo bar placement.
- More languages for the user guide.
- A stable release in the **NVDA Add-on Store**.

## Contributing

Reports, tests and ideas are as valuable as code. See [CONTRIBUTING.md](CONTRIBUTING.md) for how to build the add-on,
run the tests and propose changes, and [CHANGELOG.md](CHANGELOG.md) for what changed in each version.

## The story

Melodyne Access began in October 2026 with a simple wish: to tune a vocal in Melodyne without asking anyone to look at
the screen. Over about a month of daily work — designing, testing every key with a screen reader, reading trace logs,
and fixing what did not hold up on a second computer — it grew from reading a single note into a tool for real
production work: notes, pitch, timing, macros, tempo and time signatures.

The first public release is set for **5 December 2026 (14 Azar 1405)** — Amirali's birthday. A stable version will
follow in the NVDA Add-on Store.

The code was written by **Claude**, Anthropic's AI model, working in Claude Code from Amirali's design, his tests in
Melodyne and his feedback, line by line. Every behaviour was checked in Melodyne itself before it was kept.

## Credits

- **Amirali Amiri** ([@amiriaz2289-ux](https://github.com/amiriaz2289-ux)) — project lead, design, testing and documentation
- **Mehdi Farahmand** ([@mmfarahmand](https://github.com/mmfarahmand)) — testing on a second computer, which found the problems a single setup never shows. Thank you,
  Mehdi.
- **Claude (Anthropic)** — code, written with Amirali in Claude Code

Thanks also to everyone who tests the add-on and reports what does not work yet.

### Contact

- E-mail: [amiriaz2289@gmail.com](mailto:amiriaz2289@gmail.com)
- Telegram: [@Amir20773](https://t.me/Amir20773)
- Issues and ideas: [GitHub issues](../../issues)

## License

Melodyne Access is free software, released under the [GNU General Public License, version 2](LICENSE) — the license
of NVDA itself.

Melodyne is a trademark of Celemony Software GmbH. This add-on is an independent project and is not made by,
endorsed by or affiliated with Celemony.
