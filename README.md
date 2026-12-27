# Loadout Scanner

A scanner for **Genshin Impact**: it reads your characters, weapons and artifacts from the game screen
and saves them in GOOD format, ready to import into Genshin Optimizer and other tools that accept GOOD.
New artifact sets, weapons and characters are picked up automatically.

This is an unofficial fan-made tool, not affiliated with or endorsed by HoYoverse.

## Installation

Windows 10 or 11 with Python 3.13. In the program folder:

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
launcher\build.bat
```

The last line builds `Loadout Scanner.exe`; without it, start the program with `Loadout Scanner.bat`.

The scanner works by taking screenshots and sending clicks and key presses to the game. It does not read
or change the game's memory or files, but automated input is against the game's terms of service: use it
at your own risk.

## Running

1. Start Genshin Impact (16:9, English interface).
2. Double-click `Loadout Scanner.exe` (or `Loadout Scanner.bat`) and approve the administrator prompt
   (the game runs elevated, so Windows blocks clicks from ordinary programs).
3. Tick what to scan, choose the settings and press **Start scan**. The scanner opens the character
   screen and the inventory by itself.
4. Import `loadout_<date>.json` from the results folder into Genshin Optimizer. The file holds only the kinds
   you ticked, so importing an artifacts-only scan does not touch your characters and weapons.

To stop: press F8 (or hold the right mouse button, or switch away from the game). The result file is
written every 10 seconds during the scan, so what was scanned is kept.

Without the window: `scan.bat --scan weapons,artifacts --limit 40 --min-rarity 4 --output D:\scans --debug`.

## What is scanned

- **Characters** - level, ascension, constellations and the three talent levels. The scanner goes through
  everyone three times (Attributes, Constellation, Talents) with the "next character" key. Talent levels
  are saved without the +3 that constellations add, as GOOD expects.
- **Weapons** - name, level, ascension, refinement, lock and who holds it. With the list sorted by
  quality (the game's default) the scan stops as soon as the weapons drop below the minimum rarity.
- **Artifacts** - set, slot, level, rarity, main stat, substats (also unactivated ones), lock and wearer.

Characters are scanned first: a character you named yourself (the Traveler, the Wanderer, a Manekin) is
recognised by its talents, and the name is then understood on weapons and artifacts too. Without a
character scan such a wearer is taken to be the Traveler.

## Settings

- **Scan** - characters, weapons, artifacts.
- **Artifacts: minimum rarity**, **Weapons: minimum rarity** - items with fewer stars are skipped.
- **Items to visit** - of each kind, for a test run; 0 scans everything.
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
