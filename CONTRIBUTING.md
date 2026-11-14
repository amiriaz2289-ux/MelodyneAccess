# Contributing to Melodyne Access

Thank you for helping. Reports, tests on other setups (another screen size or scaling, another Melodyne edition) and
ideas are as valuable as code.

## Reporting a bug

Please use the **Bug report** issue form and attach a report zip (Melodyne Access settings → *Create a report to
send*). Say what you did, what you heard, and what you expected. A report from the moment the problem happens is
usually enough to find the cause.

## Building

The add-on is plain Python; no build tools are needed beyond Python 3.11+.

```bash
python build.py
```

The package is written to `dist/melodyneAccess-<version>.nvda-addon`. The version comes from `addon/manifest.ini`.

## Tests

The tests run without NVDA or Melodyne:

```bash
for t in tests/test_*.py; do python "$t" || exit 1; done
```

They are run on every push and pull request (see `.github/workflows/ci.yml`).

## How the code is organised

| Path | What it holds |
|---|---|
| `addon/appModules/melodyne/__init__.py` | The app module: keys, focus, menus, dispatch |
| `mainwin.py` | Melodyne's main window: panels, layout, ruler, pitch rows |
| `notenav.py`, `navmodel.py` | Note navigation and selection |
| `notesync.py`, `midifile.py` | Reading the notes from Melodyne's MIDI export |
| `tempo.py`, `tempomap.py`, `tempoedit.py`, `temporegion.py` | Tempo, time signatures, tempo regions |
| `actuator.py` | Clicks, wheel turns and keys sent to Melodyne |
| `ocr.py`, `glyphs.py`, `screen.py` | Reading Melodyne's screen |
| `devlog.py` | The troubleshooting log and reports |
| `settingspanel.py`, `options.py` | The settings page and stored options |

A few principles the code follows:

- **Say only what is verified.** A change is announced from Melodyne's data or the screen, never from what the
  add-on intended.
- **Never act blind.** Keys and clicks go to Melodyne only while it is in front, and every click is placed by what is
  seen on the screen at that moment.
- **Leave the user's project as it was** when something cannot be done safely, and say why.

## Releasing

1. Update the version in `addon/manifest.ini` and add a section to `CHANGELOG.md`.
2. Commit, then tag the commit: `git tag v2.4.0` and `git push --tags`.
3. The *Release* workflow checks that the tag matches the manifest, runs the tests, builds the add-on and publishes a
   GitHub release with the package attached and the changelog section as its notes.

## Code of conduct

Be kind and patient; many of us test with a screen reader and a lot of concentration. Disagreement is welcome,
disrespect is not.
