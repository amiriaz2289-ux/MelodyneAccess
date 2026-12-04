# Contributing to Melodyne Access

Thank you for helping. Reports, tests on other setups (another screen size or scaling, another Melodyne edition) and
ideas are as valuable as code.

## Reporting a bug

For help or a private report, message Amirali on Telegram at [@Amir20773](https://t.me/Amir20773). To track
a bug publicly, use the [Bug report form](../../issues/new/choose). Include your NVDA, Melodyne, and Melodyne
Access versions, the keys you pressed, what NVDA said, and what you expected.

A troubleshooting ZIP is optional. In Melodyne Access settings, choose **Create a report to send** to make one.
Review it before sharing because it may contain screenshots, file or project names, and the NVDA log.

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

Update the version in `addon/manifest.ini` and add a matching section to `CHANGELOG.md`. Run the tests on
Windows and build the package from the exact commit you intend to tag.

### NVDA Add-on Store beta

1. Use a numeric version in the manifest, such as `2.4.1`, and tag the verified commit with a matching Store
   tag, such as `store-2.4.1`. Push only that tag.
2. Create a GitHub **Pre-release** for that tag and attach the verified `.nvda-addon`. The Store tag keeps this
   release outside the automatic `v*` workflow, which treats numeric versions as stable.
3. In the [Add-on registration form](https://github.com/nvaccess/addon-datastore/issues/new?template=registerAddon.yml),
   select **beta** and provide the direct package URL and the source URL for that tag.
4. Keep submitted download URLs and their package contents intact. Use a new version, tag, and download URL
   for the next Store submission.

### Releases managed by the GitHub workflow

The *Release* workflow runs for `v*` tags. It checks the tag against the manifest, runs the tests, and builds and
publishes the add-on. It marks versions with a prerelease suffix as **Pre-release** and publishes plain numeric
`v*` versions as stable.

## Code of conduct

Be kind and patient; many of us test with a screen reader and a lot of concentration. Disagreement is welcome,
disrespect is not.
