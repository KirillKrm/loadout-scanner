# Loadout Scanner

A scanner for **Genshin Impact**: it reads your characters, weapons and artifacts from the game screen
and saves them in GOOD format, ready to import into Genshin Optimizer and other tools that accept GOOD.
New artifact sets, weapons and characters are picked up automatically.

This is an unofficial fan-made tool, not affiliated with or endorsed by HoYoverse.

## Installation

**Ready-made copy (no Python needed).** Download `LoadoutScanner.zip` from the
[Releases](https://github.com/KirillKrm/loadout-scanner/releases) page, unpack it anywhere and start
`Loadout Scanner.exe`. The archive carries its own Python and all packages. It is built from this
repository with `launcher\release.bat` (result: `dist\LoadoutScanner.zip`).

**From source.** Windows 10 or 11 with Python 3.13: double-click `install.bat`. It creates `.venv`,
installs the packages from `requirements.txt` and builds `Loadout Scanner.exe`. By hand:

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
launcher\build.bat
```

The scanner works by taking screenshots and sending clicks and key presses to the game. It does not read
or change the game's memory or files, but automated input is against the game's terms of service: use it
at your own risk.

## Running

1. Start Genshin Impact with the English interface (see *Display modes* below).
2. Double-click `Loadout Scanner.exe` (or `Loadout Scanner.bat`) and approve the administrator prompt
   (the game runs elevated, so Windows blocks clicks from ordinary programs).
3. Tick what to scan, choose the settings and press **Start scan**. The scanner opens the character
   screen and the inventory by itself.
4. Import `loadout_<date>.json` from the results folder into Genshin Optimizer. The file holds only the kinds
   you ticked, so importing an artifacts-only scan does not touch your characters and weapons.

To stop: press F8 (or hold the right mouse button, or switch away from the game). The result file is
written every 10 seconds during the scan, so what was scanned is kept.

Without the window: `scan.bat --scan weapons,artifacts --limit 40 --min-rarity 4 --output D:\scans --debug`.

## Display modes

The game picture must be 16:9 or 16:10, fullscreen, borderless or windowed. Checked on 2560x1440,
1920x1080, 1366x768 (16:9) and 1920x1200, 1280x800 (16:10); other sizes of the same shapes, such as
1600x900, 1280x720 or 1680x1050, use the same layout. 4:3 and 5:4 modes and ultrawide screens are not supported.

## What is scanned

- **Characters** - level, ascension, constellations and the three talent levels. The scanner goes through
  everyone three times (Attributes, Constellation, Talents) with the "next character" key. Talent levels
  are saved without the +3 that constellations add, as GOOD expects.
- **Weapons** - name, level, ascension, refinement, lock and who holds it. With the list sorted by
  quality (the game's default) the scan stops as soon as the weapons drop below the minimum rarity.
- **Artifacts** - set, slot, level, rarity, main stat, substats (also unactivated ones), lock and wearer.
  Artifacts made with a Sanctifying Elixir are marked `elixirCrafted`.
- **Character development items**, **Materials** - every item and its count on the inventory tab of
  that name. Both go into the `materials` list of the result file. Items are told by their icons, so
  most need no click: the icons are downloaded once (about 4 MB). An item whose icon is not recognised
  is clicked and read by name, and what its cell looked like is remembered for the next scan. Items
  missing from the downloaded list (fish, bait) are clicked every time.

Characters are scanned first: a character you named yourself (the Traveler, the Wanderer, a Manekin) is
recognised by its talents, and the name is then understood on weapons and artifacts too. Without a
character scan such a wearer is taken to be the Traveler.

## Settings

- **Scan** - characters, weapons, artifacts, character development items, materials.
- **Artifacts: minimum rarity**, **Weapons: minimum rarity** - items with fewer stars are skipped.
- **Save results to** - folder for the result file (default: `output` next to the program).

## New sets, weapons and characters

Names are downloaded from gi.yatta.moe on every run and cached in `data\names.json`; talent data is in
`data\talents.json` and only new characters are downloaded. The GOOD key is derived from the English name,
so new content works without updating the program. If a set or weapon is not in the downloaded data yet,
its key is taken from the text on screen and the item is listed in the warnings.

## Warnings

Entries that were read with doubt are listed in `warnings_<date>.txt` in the results folder, and
screenshots of doubtful item cards are saved in `flagged_<date>\` there.

## Development

The launcher `Loadout Scanner.exe` only starts the settings window with administrator rights, so that the
Windows prompt shows the program name and icon. Its source is in `launcher\`; rebuild with `launcher\build.bat`.

## License

[MIT](LICENSE). The ready-made copy also contains Python and third-party packages under their own
licenses, kept next to each of them in the `runtime` folder.
