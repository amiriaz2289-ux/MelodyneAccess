# Melodyne Access

Edit vocals in Celemony Melodyne 5 Studio with NVDA. Move through detected notes with the keyboard, hear their pitch and timing, and make changes to pitch, timing, loudness, and formants.

**Public beta.** Download the `.nvda-addon` from [GitHub Releases](../../releases). Start with an English Melodyne interface, the default appearance, and Windows display scaling at 100%.

[Donations](SUPPORT.md)

## What you can do

- Navigate and select notes by time or pitch. Hear note names, cents, bars, and beats.
- Adjust pitch and timing, change loudness and formants, and cut or join notes.
- Read the song's tempo, select bars in the Tempo Editor, and edit time signatures.
- Use Melodyne's menus, selected dialogs, and editing panels with NVDA.

## Get started

1. Download the beta package from [Releases](../../releases). Open it while NVDA is running, confirm installation, and restart NVDA.
2. Close and reopen Melodyne if it was already running. The add-on prepares the settings it relies on while Melodyne is closed. The [User Guide](addon/doc/en/readme.html#setup) lists these settings and explains where the backup is saved.
3. Open a vocal recording, press `Alt+M` to sync the notes, and press `Right Arrow` to hear a note.

Try the beta with a copy of a project before using it for important edits. The [User Guide](addon/doc/en/readme.html) covers commands, setup, and troubleshooting. You can also open it with **Help** for Melodyne Access in NVDA's Add-on Store.

## Compatibility and known limitations

- Windows 10 or 11 and [NVDA](https://www.nvaccess.org/) 2024.1 or later. The documented test setup uses NVDA 2026.3 and Melodyne 5 Studio 5.4.2.6.
- The add-on reads parts of Melodyne's interface from the screen. The documented test setup uses the English interface, the default look, and 100% Windows display scaling at 1920 × 1080.
- In Assign Tempo mode, moving single beats and bar lines and placing bar starts in free tempo are still unavailable through the add-on.

## Get help and report a problem

- **Telegram is where I'm most active.** Contact me at [@Amir20773](https://t.me/Amir20773). You can also email [amiriaz2289@gmail.com](mailto:amiriaz2289@gmail.com).
- **For a bug we can track**, [open a GitHub issue](../../issues/new/choose). Include your NVDA, Melodyne, and Melodyne Access versions, the keys you pressed, what NVDA said, and what you expected to happen. For a control that could not be found or read, include your Windows display scaling.
- **If you need to share a report privately**, contact me through Telegram or email. Review the report ZIP before sharing it. It may include screenshots, file or project names, and the NVDA log.

Troubleshooting logs are off by default. The add-on creates report files on your computer when you request one. You choose where to send them.

See [Contributing](CONTRIBUTING.md) to build the add-on or run the tests, and the [Changelog](CHANGELOG.md) for recent changes.

## Project story

Melodyne Access started with a practical question: could I tune a vocal in Melodyne using NVDA and my keyboard? Testing and feedback helped turn note navigation into a workflow for editing pitch, timing, and tempo. I chose 5 December 2026 (14 Azar 1405), my birthday, as the date to share the first public beta.

## Credits

### Project lead

Amirali Amiri ([@amiriaz2289-ux](https://github.com/amiriaz2289-ux)) — project design, testing, and documentation.

### Contributors

- Abolfazl Ghasemi — project contributor.
- Mehdi Farahmand ([@mmfarahmand](https://github.com/mmfarahmand)) — contributor and tester. His testing on a second Windows setup helped uncover issues we had missed.

### Project supporter

Thank you to Mahdi Ghaderi for financially supporting the development of Melodyne Access.

The add-on was developed with Claude Code, guided by Amirali's design, testing, and feedback.

## Donations

If Melodyne Access helps you work in Melodyne, you can [support its development](SUPPORT.md) with a voluntary donation. Testing on a different setup and sending a clear bug report are also valuable ways to help.

## License

Melodyne Access is free software under the [GNU General Public License, version 2](LICENSE).

Melodyne is a trademark of Celemony Software GmbH. Melodyne Access is an independent project with no affiliation with Celemony.
