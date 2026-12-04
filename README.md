# Melodyne Access

**Vocal editing in Celemony Melodyne 5 Studio with NVDA.** Navigate detected notes by keyboard, hear their pitch and timing, and adjust pitch, timing, loudness, and formants.

**Public beta 2.4.1 · Windows · English Melodyne interface**

[Download the NVDA add-on](../../releases/download/store-2.4.1/melodyneAccess-2.4.1.nvda-addon) · [Release notes](../../releases/tag/store-2.4.1) · [User guide](#user-guide) · [Get help on Telegram](https://t.me/Amir20773) · [Donations](SUPPORT.md)

## What you can do

- Navigate and select notes by time or pitch. Hear note names, cents, bars, and beats.
- Adjust pitch and timing, change loudness and formants, and cut or join notes.
- Read the song's tempo, select bars in the Tempo Editor, and edit time signatures.
- Use Melodyne's menus, selected dialogs, and editing panels with NVDA.

## Get started

1. [Download the beta](../../releases/tag/store-2.4.1). Open the `.nvda-addon` while NVDA is running, confirm installation, and restart NVDA.
2. Close and reopen Melodyne if it was already running. The add-on prepares the settings it relies on while Melodyne is closed. The [User guide](#user-guide) explains which settings change and where the backup is saved.
3. Open a vocal recording, press `Alt+M` to sync the notes, and press `Right Arrow` to hear a note.

Try the beta with a copy of a project before using it for important edits.

### User guide

In NVDA's Add-on Store, select Melodyne Access and choose **Help**. The guide covers commands, setup, and troubleshooting. For the settings backup, open **What the add-on sets up in Melodyne** in the guide. The [HTML source](addon/doc/en/readme.html) is also in this repository.

## Compatibility and known limitations

- Windows 10 or 11 and [NVDA](https://www.nvaccess.org/) 2024.1 or later. The documented test setup uses NVDA 2026.3 and Melodyne 5 Studio 5.4.2.6.
- The add-on reads parts of Melodyne's interface from the screen. The documented test setup uses the English interface, the default look, and 100% Windows display scaling at 1920 × 1080.
- In Assign Tempo mode, moving single beats and bar lines and placing bar starts in free tempo are still unavailable through the add-on.

## Get help and report a problem

Message Amirali on Telegram at [@Amir20773](https://t.me/Amir20773).

Include your NVDA, Melodyne, and Melodyne Access versions, the keys you pressed, what NVDA said, and what you expected. If a control could not be found or read, include your Windows display scaling.

A short description is enough to start. If you send a troubleshooting ZIP, review it first. It may include screenshots, file or project names, and the NVDA log.

See [Contributing](CONTRIBUTING.md) to build the add-on or run the tests, and the [Changelog](CHANGELOG.md) for recent changes.

## Project story

Melodyne Access started with a practical question: could I tune a vocal in Melodyne using NVDA and my keyboard? Testing and feedback helped turn note navigation into a workflow for editing pitch, timing, and tempo. I chose 5 December 2026 (14 Azar 1405), my birthday, as the date to share the first public beta.

## Credits

### Project lead

Amirali Amiri ([@amiriaz2289-ux](https://github.com/amiriaz2289-ux)) — project design, testing, and documentation.

### Contributors

- Abolfazl Ghasemi ([@abolfazlghasemi0033](https://github.com/abolfazlghasemi0033)) — project contributor.
- Mehdi Farahmand ([@mmfarahmand](https://github.com/mmfarahmand)) — contributor and tester. His testing on a second Windows setup helped uncover issues we had missed.

### Project supporter

Thank you to Mahdi Ghaderi for financially supporting the development of Melodyne Access.

The add-on was developed with Claude Code, guided by Amirali's design, testing, and feedback.

## Donations

If Melodyne Access helps you work in Melodyne, you can [support its development](SUPPORT.md) with a voluntary donation. Testing on a different setup and sending a clear bug report are also valuable ways to help.

## License

Melodyne Access is free software under the [GNU General Public License, version 2](LICENSE).

Melodyne is a trademark of Celemony Software GmbH. Melodyne Access is an independent project with no affiliation with Celemony.
