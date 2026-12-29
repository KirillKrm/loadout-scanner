"""Scan characters, weapons and artifacts in the game and export GOOD JSON for import into an optimizer.

Run:  python -m scanner.scan [--scan characters,weapons,artifacts,development,materials] [--min-rarity 5] [--limit N] [--output FOLDER]
Stop: press F8, hold the right mouse button, or switch away from the game. What was scanned is still saved.
All coordinates below are for a 2560x1440 client area and are scaled to the real one (16:9 only).
"""
import argparse
import ctypes
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import mss
import numpy as np
import pydirectinput
import win32api
import win32con
import win32gui

from . import gamedata, icons, parse

ROOT = Path(__file__).resolve().parent.parent
CARD = (1744, 160, 2400, 1285)          # artifact details panel
CARD_WATCH = (1744, 160, 2400, 900)     # part of it that tells two artifacts apart
TITLE = (150, 30, 500, 95)              # "Artifacts" caption, top left
COUNT = (2050, 30, 2410, 95)            # "Artifacts 2587/2700"
TAB = {"weapons": (768, 64), "artifacts": (896, 64), "development": (1022, 64), "materials": (1278, 64)}   # tab icons
TAB_TITLE = {"weapons": "Weapons", "artifacts": "Artifacts", "development": "Character Development Items",
             "materials": "Materials"}
COUNTED = ("development", "materials")  # tabs of stackable items: only a name and a count each
SORT = (190, 1320, 610, 1390)           # "Quality" sort box under the weapon list
GRID_Y = (215, 1290)
COLS, COL0, COL_PITCH = 8, 153, 195.2   # left edge of first cell, distance between cells
CELL_W, CELL_H, LABEL_H = 170, 210, 33  # LABEL = beige "+20" strip at the bottom of a cell
BEIGE = np.array([220, 229, 233])       # BGR
FIRST_ROW_Y = {"artifacts": 335, "weapons": 259, "development": 259, "materials": 259}   # centre of the first row when the list is at its start
GRID_TOP = 224                          # rows are clipped above this line
LIST_BOTTOM = 1272                      # and below this one
ANCHOR_Y = 205                          # where the selected row's centre is scrolled to: only its
                                        # bottom stays visible, leaving room for 4 whole new rows
# Character screen (key C)
HEADER = (150, 30, 628, 95)             # "Cryo / Name", top left
PAGES = {"attributes": (300, 204), "constellation": (336, 484), "talents": (272, 576)}   # left menu
ATTR = (1940, 160, 2440, 330)           # name, stars and "Level 80 / 90" on the Attributes page
TALENTS = (1700, 120, 2440, 770)        # talent list: the first four rows hold every level
CONSTELLATIONS = (1900, 280, 2560, 1180)
INV_TABS = ["Weapons", "Artifacts", "Character Development Items", "Food", "Materials",
            "Gadgets", "Quest", "Precious Items", "Furnishings"]


class Game:
    def __init__(self, strict=True):
        self.hwnd = win32gui.FindWindow("UnityWndClass", "Genshin Impact")
        if not self.hwnd:
            sys.exit("Game window not found. Start the game first.")
        self.sct = mss.MSS()
        self.measure(strict)

    def measure(self, strict=True):
        """Where the game picture is on screen and how big (it changes with the display mode)."""
        _, _, w, h = win32gui.GetClientRect(self.hwnd)
        self.ox, self.oy = win32gui.ClientToScreen(self.hwnd, (0, 0))
        if strict and (not w or not 1.58 <= w / h <= 1.80):
            sys.exit(f"Game area is {w}x{h}; only 16:9 and 16:10 are supported.")
        self.w, self.h = w, h
        self.s = w / 2560
        # The interface is laid out by width. A taller picture (16:10) gets extra room in the middle:
        # what hangs at the bottom moves down by `extra`, what is centred by half of it.
        self.extra = max(0.0, h / self.s - 1440) if w else 0.0

    def park(self):
        """Put the pointer on the bottom bar: a hovered cell gets a frame like the selected one."""
        self.move(1500, 1365 + self.extra)

    def card(self):
        """The details panel, always in its 16:9 shape: on a taller screen the middle of the
        description is cut out, so the 'Equipped' bar at the bottom is where the readers expect it."""
        img = self.grab((CARD[0], CARD[1], CARD[2], CARD[3] + self.extra))
        if not self.extra:
            return img
        height = round(CARD[3] * self.s) - round(CARD[1] * self.s)
        cut = int(1040 * self.s)
        return np.ascontiguousarray(np.vstack([img[:cut], img[img.shape[0] - (height - cut):]]))

    def focus(self):
        if win32gui.GetForegroundWindow() != self.hwnd:
            win32gui.ShowWindow(self.hwnd, win32con.SW_RESTORE)
            # Windows only lets a program take focus right after input: tap Alt first
            win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
            win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32gui.SetForegroundWindow(self.hwnd)
            time.sleep(0.8)

    def aborted(self):
        """The user asked to stop: F8, a held right mouse button, or switching away from the game."""
        return bool(win32api.GetAsyncKeyState(win32con.VK_F8) & 0x8000
                    or win32api.GetAsyncKeyState(win32con.VK_RBUTTON) & 0x8000) or not self.focused()

    def focused(self):
        return win32gui.GetForegroundWindow() == self.hwnd

    def grab(self, box):
        x0, y0, x1, y1 = (round(v * self.s) for v in box)
        shot = self.sct.grab({"left": self.ox + x0, "top": self.oy + y0, "width": x1 - x0, "height": y1 - y0})
        return np.ascontiguousarray(np.asarray(shot)[:, :, :3])  # BGR

    def move(self, x, y):
        win32api.SetCursorPos((self.ox + round(x * self.s), self.oy + round(y * self.s)))
        win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, 1, 0)   # games ignore clicks without a real move
        win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, -1, 0)

    def click(self, x, y):
        self.move(x, y)
        time.sleep(0.008)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0)
        time.sleep(0.02)     # held for at least one game frame
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0)

    def scroll(self, ticks):
        """Positive = down the list."""
        self.move(900, 760)
        for _ in range(abs(ticks)):
            win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL, 0, 0, -120 if ticks > 0 else 120)
            time.sleep(0.008)
        self.park()   # park off the grid: a hovered cell gets a frame like the selected one

    def up(self, img):
        """Small text is read less reliably: enlarge a picture taken at a low resolution to the usual size."""
        if self.s >= 0.95:
            return img
        return cv2.resize(img, None, fx=1 / self.s, fy=1 / self.s, interpolation=cv2.INTER_CUBIC)

    def text(self, box):
        img = self.up(self.grab(box))
        lines = parse.ocr_lines(img)
        # nothing found: read the whole box as one line (enough for a caption)
        return " ".join(t for _x, _y, t in lines) if lines else parse.rec([img])[0]

    # ---- opening the tab -------------------------------------------------
    def inventory_tab(self):
        img = self.up(self.grab(TITLE))
        # the caption is one line (a long one is cut by the box): read it whole first
        return parse._best(parse.rec([img])[0], INV_TABS, 70) or parse._best(self.text(TITLE), INV_TABS, 70)

    def open_tab(self, kind, reopen=False):
        """Make sure Inventory > Weapons / Artifacts is showing. With `reopen`, close the inventory
        first: the game puts a freshly opened list back at its start."""
        want = TAB_TITLE[kind]
        if reopen and self.inventory_tab():
            pydirectinput.press("esc")
            time.sleep(1.5)
        for attempt in ("look", "b", "esc+b"):
            if attempt != "look":
                if attempt == "esc+b":
                    pydirectinput.press("esc")
                    time.sleep(1.2)
                pydirectinput.press("b")
                time.sleep(1.8)
            tab = self.inventory_tab()
            if tab and tab != want:
                self.click(*TAB[kind])
                time.sleep(1.0)
                tab = self.inventory_tab()
            if tab == want:
                return
        sys.exit(f"Could not open Inventory > {want}. Open it by hand and run again.")

    def header(self):
        return parse.read_header(self.grab(HEADER))

    def on_character_screen(self):
        """The white 'Q' key hint sits right of the caption only there."""
        return (self.grab((632, 44, 684, 80)).min(axis=2) > 225).mean() > 0.5

    def open_characters(self):
        """Show the character screen (the caption top left reads 'Element / Name')."""
        if self.inventory_tab():
            pydirectinput.press("esc")
            time.sleep(1.5)
        for attempt in ("look", "c", "esc+c"):
            if attempt != "look":
                if attempt == "esc+c":
                    pydirectinput.press("esc")
                    time.sleep(1.5)
                pydirectinput.press("c")
                time.sleep(2.5)
            if self.on_character_screen():
                return
        sys.exit("Could not open the character screen. Open it by hand (C) and run again.")

    # ---- grid ------------------------------------------------------------
    def _beige(self, px):
        return np.abs(px.astype(int) - BEIGE).max(axis=-1) < 14

    def rows(self):
        """Centre y (1440p units) of every row whose bottom strip is fully visible, and the grid image.
        The top one may be cut off: good enough to recognise the selected cell, not to click."""
        s = self.s
        grid = self.grab((0, GRID_Y[0], 1720, GRID_Y[1]))
        strip = self._beige(grid[:, round((COL0 + 8) * s):round((COL0 + 30) * s)]).all(axis=1)   # left of the level text
        out, start = [], None
        for y, on in enumerate(np.append(strip, False)):
            if on and start is None:
                start = y
            elif not on and start is not None:
                bottom = y / s + GRID_Y[0]
                centre = bottom - CELL_H / 2
                # the stars of a 5-star weapon reach a few pixels into the top of the label
                if y - start >= (LABEL_H - 14) * s:
                    out.append(centre)
                start = None
        return out, grid

    def cells(self, grid, centre):
        """Columns that hold an artifact in the row, and the selected column (or None)."""
        s = self.s
        gy = lambda y: round((y - GRID_Y[0]) * s)
        label_y = gy(centre + CELL_H / 2 - LABEL_H / 2)
        present, selected = [], None
        for c in range(COLS):
            left = COL0 + c * COL_PITCH
            if self._beige(grid[label_y, round((left + 8) * s):round((left + 30) * s)]).all():
                present.append(c)
                edge = grid[gy(max(centre - 40, GRID_TOP + 6)):gy(centre + 90),
                            round((left - 6) * s):round((left + 1) * s)]
                if (edge.min(axis=2) > 243).any(axis=1).mean() > 0.8:   # white frame on the left side
                    selected = c
        return present, selected

    def settle(self, timeout=1.5):
        """Wait until the list stops moving. The background behind the grid is animated,
        so compare row positions, not pixels. Returns (rows, grid)."""
        time.sleep(0.1)
        prev, end = None, time.time() + timeout
        while True:
            rows, grid = self.rows()
            if (prev is not None and len(rows) == len(prev) and np.allclose(rows, prev, atol=1.5)) \
                    or time.time() > end:
                return rows, grid
            prev = rows
            time.sleep(0.04)

    def to_top(self, first_row_y, log=lambda m: None):
        """Confirm the list is at its start (first row at first_row_y), as it is right after the
        inventory is reopened; otherwise scroll up until it is (slow, a fallback only)."""
        at_top = lambda rows: bool(rows) and abs(rows[0] - first_row_y) <= 8
        self.park()
        for n in range(150):
            if self.aborted():
                sys.exit("Stopped by user.")
            rows, _grid = self.settle()
            log(f"  to top #{n}: rows {[round(r) for r in rows]}")
            for _ in range(6):           # a freshly opened list takes a moment to draw its rows
                if at_top(rows):
                    return
                time.sleep(0.3)
                rows, _grid = self.settle()
            self.scroll(-40)
            time.sleep(0.8)              # the list bounces at its end; let it come to rest
        sys.exit("Could not scroll the list to the top.")

    def select(self, left, y):
        """Click a cell only to have the game frame it. Returns whether the frame appeared."""
        for _ in range(3):
            self.click(left + CELL_W / 2, y)
            time.sleep(0.06)             # moved away at once, the click would land at the new place
            self.park()
            end = time.time() + 0.5
            while time.time() < end:
                time.sleep(0.03)
                edge = self.grab((left - 6, max(y - 40, GRID_TOP + 6), left + 1, y + 90))
                if (edge.min(axis=2) > 243).any(axis=1).mean() > 0.8:
                    return True
        return False

    def selected_row(self):
        rows, grid = self.rows()
        for i, y in enumerate(rows):
            if self.cells(grid, y)[1] is not None:
                return rows, grid, i
        return rows, grid, None


def _worker_init():
    global _DATA
    if sys.stdout is None:   # started from the windowed app: no console to write to
        sys.stdout = sys.stderr = open(os.devnull, "w")
    parse.THREADS = 2
    parse.ocr_lines(np.zeros((8, 8, 3), np.uint8))   # load the recognition models now, not on the first card
    # Recognition must not starve the game or the click loop: run it at low priority.
    ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)  # BELOW_NORMAL
    _DATA = gamedata.load(refresh=False)


def _label(cell, s):
    """The strip with the count at the bottom of a cell."""
    return cell[round((CELL_H - LABEL_H + 1) * s):round((CELL_H - 2) * s), round(6 * s):round((CELL_W - 6) * s)]


def _worker(kind, idx, raw, shape, s, keep, aliases, key=None):
    """Read one captured picture: an item card, or (with `key`) the cell of a stackable item that was
    recognised by its icon. Returns the picture as PNG too when it is doubtful or `keep` is set."""
    img = np.frombuffer(raw, np.uint8).reshape(shape)
    _DATA["aliases"] = aliases
    if key:
        count, warn = parse.read_count(_label(img, s), s)
        item = (key, count)
    else:
        reader = {"weapons": parse.parse_weapon, "materials": parse.parse_material}.get(kind, parse.parse_card)
        item, warn = reader(img, _DATA, s)
    doubt = any(not w.startswith("note: ") for w in warn)
    png = cv2.imencode(".png", img)[1].tobytes() if (doubt or keep) and item is not None else None
    return kind, idx, item, warn, png


class Run:
    """What one scan has gathered so far, and the file it is saved to."""

    def __init__(self, opts, log):
        self.opts, self.log = opts, log
        self.out_dir = Path(getattr(opts, "output", None) or ROOT / "output")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.stamp = time.strftime("%Y%m%d_%H%M%S")
        self.out = self.out_dir / f"loadout_{self.stamp}.json"
        self.flagged = self.out_dir / f"flagged_{self.stamp}"
        self.keep = getattr(opts, "save_cards", False)
        self.pool = ProcessPoolExecutor(max_workers=opts.workers, initializer=_worker_init)
        self.jobs, self.taken = [], 0
        self.items = {}                    # kind -> {index: GOOD item}; only kinds that were scanned
        self.pages = {"attr": {}, "talents": {}}
        self.notes, self.info, self.other = [], {}, 0
        self.aliases = {}                  # player-chosen character names -> location key
        self.matcher = None                # recognises stackable items by their icons
        self.unsure, self.learned, self.listed = {}, [], set()   # cells it did not know; what they turned out to be
        self.saved_at = time.time()

    def submit(self, kind, idx, img, key=None):
        self.jobs.append(self.pool.submit(_worker, kind, idx, img.tobytes(), img.shape, self.s, self.keep,
                                          self.aliases, key))

    def collect(self, wait=False, progress=lambda done, total: None):
        """Take in finished recognition jobs (they finish roughly in order)."""
        while self.taken < len(self.jobs) and (wait or self.jobs[self.taken].done()):
            kind, idx, item, warn, png = self.jobs[self.taken].result()
            self.taken += 1
            progress(self.taken, len(self.jobs))
            if item is None:           # an enhancement material lying in the same tab
                self.other += 1
                continue
            self.items[kind][idx] = item
            look = self.unsure.pop(idx, None) if kind == "materials" else None
            if look is not None and item[0] in self.listed and not warn:
                self.learned.append((item[0], look))     # a name from the game's list: no misreading to remember
            name = f"{ {'weapons': 'w', 'materials': 'm'}.get(kind, '') }{idx:04d}.png"
            if self.keep:
                (self.out_dir / f"cards_{self.stamp}").mkdir(exist_ok=True)
                (self.out_dir / f"cards_{self.stamp}" / name).write_bytes(png)
            for w in [w for w in warn if w.startswith("note: ")]:
                self.info[w[6:]] = self.info.get(w[6:], 0) + 1
            warn = [w for w in warn if not w.startswith("note: ")]
            if warn:
                self.flagged.mkdir(parents=True, exist_ok=True)
                (self.flagged / name).write_bytes(png)
                self.notes.append(f"{kind[:-1]} #{idx}: {'; '.join(warn)}  -> {json.dumps(item)}")

    def save(self, final=False):
        """Write everything recognised so far, so an interrupted scan still leaves a usable file."""
        self.collect()
        if not any(self.items.values()):
            return None
        bag, first = {}, {}
        for idx, (key, n) in sorted(self.items.get("materials", {}).items()):
            # A full stack (9999) is followed by another of the same item. Anything else found twice
            # was more likely read wrongly, or read twice.
            if final and key in first and 9999 not in (n, first[key][1]):
                self.notes.append(f"material #{idx % 100000}: {key} was already found as #{first[key][0] % 100000}")
            first.setdefault(key, (idx, n))
            bag[key] = bag.get(key, 0) + n
        if final:
            seen = {}
            arts = self.items.get("artifacts", {})
            for idx in sorted(arts):      # two truly identical artifacts practically never exist
                key = json.dumps(arts[idx], sort_keys=True)
                if key in seen:
                    self.notes.append(f"artifact #{idx}: identical to #{seen[key]} - possibly scanned twice")
                seen.setdefault(key, idx)
        good = {"format": "GOOD", "version": 3, "source": "loadout-scanner"}
        for kind in ("characters", "weapons", "artifacts"):
            if kind in self.items:
                good[kind] = [self.items[kind][i] for i in sorted(self.items[kind])]
        if "materials" in self.items:
            good["materials"] = bag
        tmp = self.out.with_suffix(".tmp")
        tmp.write_text(json.dumps(good, indent=1), encoding="utf-8")
        tmp.replace(self.out)
        if self.notes:
            (self.out_dir / f"warnings_{self.stamp}.txt").write_text("\n".join(self.notes), encoding="utf-8")
        self.saved_at = time.time()
        return self.out


def scan_grid(g, run, kind, min_rarity, progress, stopped):
    """Walk a list of the inventory, clicking every item and handing its card to the readers.
    Stackable items are told by their icons where possible, without a click. Returns why it ended."""
    opts, log = run.opts, run.log
    g.open_tab(kind, reopen=True)
    m = re.search(r"(\d+)\s*/\s*\d+", g.text(COUNT))
    total = int(m.group(1)) if m and kind not in COUNTED else None    # those tabs show the whole bag's size
    if opts.limit:
        total = min(total or opts.limit, opts.limit)
    log(f"{TAB_TITLE[kind]} to visit: {total or 'unknown'}")
    # Weapons sorted by quality come best first: once they drop below the wanted rarity, the rest do too.
    by_quality = kind == "weapons" and bool(parse._best(g.text((SORT[0], SORT[1] + g.extra, SORT[2], SORT[3] + g.extra)), ["Quality"], 70))
    g.to_top(FIRST_ROW_Y[kind], log if opts.debug else lambda m: None)

    visited = skipped = low_run = wanted = twins = by_name = 0
    prev = last_look = None
    framed_at = last_cell = None         # the cell the game has framed, and the last one handled
    watch = round((CARD_WATCH[3] - CARD_WATCH[1]) * g.s)
    lag = 0.05
    px_per_tick, stop = 24.0, ""         # measured: one wheel tick = 24 px at 1440p; refined as we go
    skip = getattr(opts, "skip_rows", 0)
    if skip:                             # testing aid: start part-way down the list
        g.scroll(round(skip * 233.7 / 24))
        time.sleep(0.5)
        g.park()
    rows, grid = g.settle()
    start = 0
    t0 = time.time()
    counted = kind in COUNTED
    store = "materials" if counted else kind
    offset = 100000 if kind == "materials" else 0     # both stackable tabs go into one list
    run.items.setdefault(store, {})

    while not stop:
        for ri, y in enumerate(rows[start:], start):
            if y < GRID_TOP + 20:        # cut off at the top: cannot be clicked
                continue
            present, _sel = g.cells(grid, y)
            if counted and ri == len(rows) - 1 and last_cell and y + CELL_H / 2 > LIST_BOTTOM - 2:
                # The bottom row is cut off by the edge of the list, its counts with it. Leave it for
                # the next page, where it is whole (unless this page would then be empty).
                break
            for c in present:
                if stopped():
                    stop = "stopped by user"
                    break
                left = COL0 + c * COL_PITCH
                # The cell's own picture (level label included), taken before the click frames it.
                look = g.grab((left + 12, y - CELL_H / 2 + 12, left + CELL_W - 12, y + CELL_H / 2 - 6)).astype(np.int16)
                h, w = look.shape[0] - 2, look.shape[1] - 2
                same = last_look is not None and look.shape == last_look.shape and min(
                    # cells sit at fractional positions: allow one pixel of shift either way
                    int((np.abs(look[1:-1, 1:-1] - last_look[dy:h + dy, dx:w + dx]).max(axis=2) > 40).sum())
                    for dx in (0, 1, 2) for dy in (0, 1, 2)) <= 40 * g.s * g.s
                last_look = look
                last_cell = (left, y)
                cell = None
                if counted:
                    box = (left, y - CELL_H / 2 - icons.MARGIN, left + CELL_W, y + CELL_H / 2 + icons.MARGIN)
                    cell = icons.align(g.grab(box), g.s)
                    # The icon may say what it is; then only the count is read.
                    key = run.matcher.match(cell, g.s) if run.matcher and cell is not None else None
                    if key is None and run.matcher:      # icons are drawn a moment after a scroll: look once more
                        time.sleep(0.1)
                        cell = icons.align(g.grab(box), g.s)
                        key = run.matcher.match(cell, g.s) if cell is not None else None
                    if run.keep and cell is not None:
                        (run.out_dir / f"cells_{run.stamp}").mkdir(exist_ok=True)
                        cv2.imwrite(str(run.out_dir / f"cells_{run.stamp}" / f"m{offset + visited + 1:04d}.png"), cell)
                    if key:
                        visited, wanted, last_look = visited + 1, wanted + 1, None
                        run.submit(store, offset + visited, cell, key)
                        progress(visited, total)
                        if visited % 20 == 0:
                            log(f"  {visited}/{total or '?'}  ({visited / (time.time() - t0):.1f}/s)")
                        if total and visited >= total:
                            stop = "done"
                            break
                        continue
                if counted:              # the count is written on the cell, not on the card
                    label = _label(cell, g.s) if cell is not None else \
                        g.grab((left + 6, y + CELL_H / 2 - LABEL_H + 1, left + CELL_W - 6, y + CELL_H / 2 - 2))
                    prev = g.card()[:watch].copy()   # cells in between were not clicked: this is what the panel shows now
                    by_name += 1
                    if run.matcher and cell is not None:
                        run.unsure[offset + visited + 1] = icons.crop(cell, g.s)
                g.click(left + CELL_W / 2, y)
                framed_at = (left, y)
                clicked = time.time()            # wait for the panel to show the new item...
                end = clicked + 0.7
                card = g.card()
                parked, framed, twin = None, 0, False
                while prev is not None and np.array_equal(card[:watch], prev) and time.time() < end:
                    # Still the old picture. Copies of one weapon have identical cards, so the panel
                    # may never change: then the white frame around the clicked cell says the game
                    # took the click. The pointer is moved away first - a cell under it is framed
                    # too - but not at once, or the game takes the click at the new place. A cell
                    # that looks like the previous one is given less time than any other.
                    if parked is None:
                        if time.time() - clicked > (0.045 if same else max(0.05, 1.5 * lag)):
                            g.park()
                            parked = time.time()
                    elif time.time() - parked > (0.035 if same else 0.05):
                        edge = g.grab((left - 6, max(y - 40, GRID_TOP + 6), left + 1, y + 90))
                        framed = framed + 1 if (edge.min(axis=2) > 243).any(axis=1).mean() > 0.8 else 0
                        if framed >= 2:
                            twin = True
                            twins += 1
                            break
                    time.sleep(0.008)
                    card = g.card()
                if prev is not None and not np.array_equal(card[:watch], prev):
                    lag = 0.8 * lag + 0.2 * (time.time() - clicked)     # how long the game usually takes
                end = time.time() + 0.4          # ...and to finish drawing it: two equal frames
                while not twin and time.time() < end:
                    time.sleep(0.016)
                    again = g.card()
                    same = np.array_equal(again[:watch], card[:watch])
                    card = again
                    if same:
                        break
                prev = card[:watch].copy()
                visited += 1
                if counted:              # the name bar of the card, with the cell's count under it
                    bar = card[int(8 * g.s):int(70 * g.s), int(36 * g.s):int(610 * g.s)]
                    pad = np.full((label.shape[0], bar.shape[1], 3), BEIGE, np.uint8)
                    pad[:, :label.shape[1]] = label
                    run.submit(store, offset + visited, np.vstack([bar, pad]))
                    wanted += 1
                elif parse.count_stars(card, g.s) >= min_rarity:
                    run.submit(kind, visited, card)
                    wanted, low_run = wanted + 1, 0
                else:
                    skipped, low_run = skipped + 1, low_run + 1
                progress(visited, total)
                if visited % 20 == 0:
                    log(f"  {visited}/{total or '?'}  ({visited / (time.time() - t0):.1f}/s)")
                if total and visited >= total:
                    stop = "done"
                    break
                if by_quality and wanted and low_run >= 3:   # three in a row: one misread card must not end the scan
                    stop = f"the rest is below {min_rarity}*"
                    break
            if stop:
                break
        if stop:
            break

        if time.time() - run.saved_at > 10:
            run.save()

        if last_cell and last_cell != framed_at:       # nothing was clicked lately: frame the last cell to find it after the scroll
            if not g.select(*last_cell):
                stop = "could not select a cell"
                break
            framed_at, last_look = last_cell, None

        # Scroll on. The last clicked cell keeps its white frame, so we find it again afterwards
        # instead of trusting the wheel. It is scrolled almost out of view (ANCHOR_Y) so that
        # four whole new rows fit below it.
        g.park()
        time.sleep(0.12)
        _r, _g, i = g.selected_row()
        if i is None:
            stop = "lost the selected cell"
            break
        y_before = _r[i]
        ticks = max(1, round((y_before - ANCHOR_Y) / px_per_tick))
        g.scroll(ticks)
        g.settle()
        rows, grid, i = g.selected_row()
        back = 0
        while i is None and back < 12:   # overshot: come back a little
            g.scroll(-2)
            g.settle()
            rows, grid, i = g.selected_row()
            back += 2
        if i is None:
            stop = "lost the selected cell after scrolling"
            break
        moved = y_before - rows[i]
        if opts.debug:
            log(f"  scroll {ticks} (back {back}), moved {moved:.0f}: rows {[round(r) for r in rows]}, selected {i}")
        if ticks - back > 0 and moved > 2:
            px_per_tick = min(max(moved / (ticks - back), 20.0), 26.0)
        start, framed_at, last_cell = i + 1, None, None     # the cells have moved
        gaps = np.diff(rows[i:])
        if len(gaps) and np.abs(gaps - 234).max() > 12:
            log(f"  warning: uneven rows after #{visited}: {[round(r) for r in rows]}")
        if start >= len(rows) and moved <= 2:
            stop = "done"                # nothing below and the list no longer moves

    if opts.debug:
        log(f"  {twins} items had the same card as the one before; usual panel delay {lag * 1000:.0f} ms")
    what = f"{TAB_TITLE[kind].lower()} ({by_name} read by name)" if counted else f"{kind} ({skipped} below {min_rarity}*)"
    log(f"Visited {visited} {what}, {stop}, {time.time() - t0:.0f}s")
    return stop


def scan_characters(g, run, progress, stopped):
    """Go through every character three times - Attributes, Constellation, Talents - switching
    with the 'next character' key. Returns [(element, caption name, constellations)] in order."""
    opts, log = run.opts, run.log
    g.open_characters()
    chars, full, halted = [], False, []

    ink = lambda img: img.min(axis=2) > 200      # where the white text is
    spent = {"switch": 0.0, "read": 0.0}

    def still(box, timeout=0.8):
        """Wait until the text in `box` stops moving (pages slide and fade in after a switch);
        returns the last picture. Looks at text pixels only: the background is animated."""
        end, prev = time.time() + timeout, None
        while True:
            img = g.grab(box)
            now = ink(img)
            if prev is not None and (now ^ prev).sum() <= 0.03 * now.sum() + 40 * g.s * g.s:
                return img
            if time.time() > end:
                return img
            prev = now
            time.sleep(0.045)

    def tap(key):
        pydirectinput.keyDown(key, _pause=False)
        time.sleep(0.03)                 # held for a couple of game frames
        pydirectinput.keyUp(key, _pause=False)

    def one_pass(page, handle, expect):
        nonlocal full
        g.click(*PAGES[page])
        time.sleep(2.0)
        g.move(1280, 1390)               # keep the pointer off anything that reacts to it
        first, i = None, 0
        while True:
            for _ in range(3):           # not the character screen? look again before giving up
                if g.on_character_screen() or stopped():
                    break
                time.sleep(0.3)
            if stopped() or not g.on_character_screen():
                # Stopped, or this is not the character screen any more: press nothing further.
                if not halted:
                    log("  stopped" if stopped() else "  the character screen closed unexpectedly")
                halted.append(True)
                return i
            head = g.header() if expect is None else ("", "")    # the caption is only needed once
            if expect is None and first and parse.fuzz.ratio(head[1], first[1]) >= 90:
                full = True              # back at the first character: everyone has been seen
                break
            first = first or head
            mark = time.time()
            seen = handle(i, head) == "seen"
            spent["read"] += time.time() - mark
            if seen:
                full = True
                break
            i += 1
            progress(i, expect or len(_DATA_NAMES))
            if (opts.limit and i >= opts.limit) or (expect and i >= expect) or i >= 300:
                break
            before = ink(g.grab(HEADER))
            tap("e")
            end = time.time() + 2.0      # the caption changes as soon as the game has switched
            mark = time.time()
            while time.time() < end:
                time.sleep(0.02)
                if (ink(g.grab(HEADER)) ^ before).sum() > 0.2 * before.sum():
                    break
            spent["switch"] += time.time() - mark
        if expect and full and i >= expect:
            tap("e")                     # round to the first character again
            time.sleep(0.6)
        elif not full:
            for _ in range(i - 1):       # a partial run: walk back
                if stopped():
                    halted.append(True)
                    break
                tap("q")
                time.sleep(0.25)
            time.sleep(0.5)
        return i

    def attributes(i, head):
        chars.append([head[0], head[1], None])
        img = g.up(still(ATTR))
        s = g.s if g.s >= 0.95 else 1.0
        name, text = parse.rec([parse._tight(img[:int(75 * s)], True, s), img[int(105 * s):]])
        level = parse._level_pair(text)
        for _ in range(4):               # not readable: ask the thorough reader, on a fresh picture
            if level:
                break
            level = next((p for _x, _y, line in parse.ocr_lines(g.up(g.grab(ATTR))) if (p := parse._level_pair(line))), None)
        name = name.strip()
        while name and not name[-1].isalnum():       # decoration read as punctuation
            name = name[:-1].rstrip()
        page = (name, level)
        if i and page[0] and page == run.pages["attr"][0]:
            chars.pop()                  # the first character again (its caption was misread)
            return "seen"
        run.pages["attr"][i] = page

    def constellation(i, head):
        end = time.time() + 1.5
        n = last = None
        while time.time() < end:         # two looks in a row must agree: the icons fade in
            n = parse.count_constellations(g.grab((CONSTELLATIONS[0], CONSTELLATIONS[1] + g.extra / 2, CONSTELLATIONS[2], CONSTELLATIONS[3] + g.extra / 2)), g.s)
            if n is not None and n == last:
                break
            last = n
            time.sleep(0.045)
        if i < len(chars):
            chars[i][2] = n

    def talent_levels(i, head):
        now = parse.parse_talents(g.up(still(TALENTS)))
        for _ in range(4):               # three levels are expected; otherwise look again
            if len(now[1]) == 3:
                break
            now = parse.parse_talents(g.up(g.grab(TALENTS)))
        run.pages["talents"][i] = now

    def timed(page, handle, expect):
        t = time.time()
        count = one_pass(page, handle, expect)
        if opts.debug:
            log(f"  {page}: {count} in {time.time() - t:.0f}s (waiting for the switch {spent['switch']:.0f}s, "
                f"reading {spent['read']:.0f}s)")
        spent.update(switch=0.0, read=0.0)
        return count

    t0 = time.time()
    n = timed("attributes", attributes, None)
    log(f"Characters: {n}")
    if not halted:
        timed("constellation", constellation, n)
    if not halted:
        timed("talents", talent_levels, n)
    if g.focused() and g.on_character_screen():
        pydirectinput.press("esc")
        time.sleep(1.5)
    log(f"Visited {n} characters, {time.time() - t0:.0f}s")
    return chars, bool(halted)


_DATA_NAMES = range(100)   # rough number of characters, for the progress bar only


def build_characters(run, chars, data, talents):
    """Combine what the three passes saw into GOOD characters; learn player-chosen names."""
    by_key = {v["key"]: v for v in talents.values()}
    by_auto, used = {}, set()            # normal attack name -> keys (twins share one)
    for v in talents.values():
        if v["key"] not in by_auto.setdefault(v["auto"], []):
            by_auto[v["auto"]].append(v["key"])
    out = run.items.setdefault("characters", {})
    for i, (element, caption, cons) in enumerate(chars):
        if i not in run.pages["talents"]:     # the scan was stopped before this one was complete
            continue
        shown, level = run.pages["attr"].get(i) or ("", None)
        auto, levels = run.pages["talents"][i]
        warn = []
        if run.opts.debug:
            run.log(f"  #{i + 1}: caption {element} / {caption}; page '{shown}' {level}; C{cons}; talents '{auto}' {levels}")
        hits = [h for text in (shown, caption) if (h := parse.process.extractOne(
            text, list(data["characters"]), scorer=parse.fuzz.ratio, score_cutoff=85))]
        m = max(hits, key=lambda h: h[1])[0] if hits else None
        key = data["characters"][m] if m else None
        if key in (None, "Traveler"):     # a name the player chose: the normal attack tells who it is
            hit = parse._best(auto, by_auto, 85)
            keys = by_auto[hit] if hit else (["Traveler" + element] if key else [])
            key = next((k for k in keys if k not in used), keys[0] if keys else None)
            if key and not m:
                run.aliases[shown or caption] = "Traveler" if key.startswith("Traveler") else key
        used.add(key)
        if not key:
            run.notes.append(f"character #{i + 1}: '{shown or caption}' not recognised, skipped")
            continue
        char = {"key": key, "level": 1, "constellation": cons or 0, "ascension": 0,
                "talent": {"auto": 1, "skill": 1, "burst": 1}}
        if level:
            char["level"], char["ascension"] = level[0], parse.ascension(level[1])
        else:
            warn.append("level not read")
        if cons is None and not key.startswith("Manekin"):   # they have no constellations
            warn.append("constellations not read")
        if len(levels) == 3:
            info = by_key.get(key, {})
            for slot, need in (("c3", 3), ("c5", 5)):       # the game shows the raised level
                if info.get(slot) and (cons or 0) >= need:
                    levels[("auto", "skill", "burst").index(info[slot])] -= 3
            if key == "Tartaglia":                          # his own passive adds one
                levels[0] -= 1
            char["talent"] = dict(zip(("auto", "skill", "burst"), (max(v, 1) for v in levels)))
            if max(char["talent"].values()) > 10:
                warn.append(f"talent levels look too high: {levels}")
        else:
            warn.append(f"talent levels not read ({levels})")
        out[i + 1] = char
        if warn:
            run.notes.append(f"character #{i + 1} {key}: {'; '.join(warn)}  -> {json.dumps(char)}")


def scan(opts, log=print, progress=lambda done, total: None, should_stop=lambda: False):
    """Run a scan. `opts` has targets, min_rarity, weapon_min_rarity, limit, workers, debug, output.
    Returns the saved file path (or None)."""
    pydirectinput.PAUSE = 0.05
    targets = [k for k in ("characters", "weapons", "artifacts", "development", "materials")
               if k in (getattr(opts, "targets", None) or ["artifacts"])]
    data = gamedata.load()
    log(f"Game data: {len(data['sets'])} sets, {len(data['characters'])} characters, {len(data['weapons'])} weapons")
    talents = gamedata.load_talents(log) if "characters" in targets else {}
    g = Game()
    g.focus()
    run = Run(opts, log)
    run.s = g.s
    if any(k in COUNTED for k in targets) and not getattr(opts, "no_icons", False):
        try:
            icons.update(data["icons"], log)
            run.matcher = icons.Matcher(data["icons"])
            run.listed = set(data["materials"].values())
        except Exception as e:           # every item is then clicked and read by name, as before
            log(f"[data] item icons are not available ({e})")
    stopped = lambda: should_stop() or g.aborted()
    t0 = time.time()
    stop = ""
    for kind in targets:
        if stop == "stopped by user":
            break
        log(f"--- {TAB_TITLE[kind] if kind in COUNTED else kind.capitalize()} ---")
        if kind == "characters":
            chars, halted = scan_characters(g, run, progress, stopped)
            run.collect(wait=True)       # only a few seconds; later items need the learnt names
            build_characters(run, chars, data, talents)
            for name, key in run.aliases.items():
                log(f"Note: '{name}' is {key}")
            stop = "stopped by user" if halted else ""
            run.save()
        elif kind in COUNTED:
            stop = scan_grid(g, run, kind, 0, progress, stopped)
        else:
            rarity = opts.min_rarity if kind == "artifacts" else getattr(opts, "weapon_min_rarity", 4)
            stop = scan_grid(g, run, kind, rarity, progress, stopped)
    log("Reading text...")
    run.collect(wait=True, progress=progress)
    run.pool.shutdown()
    out = run.save(final=True)
    learned = icons.learn(run.learned) if run.learned else 0
    if learned:
        log(f"Remembered the look of {learned} items: they will not need a click next time")
    if not out:
        log("Nothing scanned.")
        return None
    counts = ", ".join(f"{len(v)} {k}" for k, v in run.items.items())
    log(f"Saved {counts} to {out}" + (f" ({run.other} items that are not equipment skipped)" if run.other else ""))
    for text, n in run.info.items():
        log(f"Note: {text} ({n} items)")
    if run.notes:
        log(f"{len(run.notes)} entries need a look: see warnings_{run.stamp}.txt"
            + (f" and {run.flagged.name}\\" if run.flagged.exists() else ""))
    log(f"Total time {time.time() - t0:.0f}s")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scan", default="characters,weapons,artifacts",
                    help="what to scan, comma separated: characters, weapons, artifacts, development, materials "
                         "(default: characters,weapons,artifacts)")
    ap.add_argument("--min-rarity", type=int, default=5, help="skip artifacts below this many stars (default 5)")
    ap.add_argument("--weapon-min-rarity", type=int, default=4, help="skip weapons below this many stars (default 4)")
    ap.add_argument("--limit", type=int, default=0, help="visit only the first N of each kind (for a test run)")
    ap.add_argument("--workers", type=int, default=2, help="text-recognition processes (default 2)")
    ap.add_argument("--output", default="", help="folder for the result file (default: output next to the program)")
    ap.add_argument("--save-cards", action="store_true", help="also save a picture of every scanned card")
    ap.add_argument("--skip-rows", type=int, default=0, help="testing: start this many rows down the list")
    ap.add_argument("--debug", action="store_true", help="print details of every scroll")
    ap.add_argument("--no-icons", action="store_true", help="click every material instead of telling it by its icon")
    ap.add_argument("--pause", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    args.targets = [k.strip().lower() for k in args.scan.split(",")]
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    if not ctypes.windll.shell32.IsUserAnAdmin():
        # The game runs elevated and Windows drops input from non-elevated programs.
        params = " ".join(["-m", "scanner.scan", *sys.argv[1:], "--pause"])
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, str(ROOT), 1)
        print("Asked Windows for administrator rights; the scan continues in the new window.")
        return
    pydirectinput.PAUSE = 0.05
    (ROOT / "output").mkdir(exist_ok=True)
    log = open(ROOT / "output" / "last_run.log", "w", encoding="utf-8")
    out = sys.stdout

    class Tee:
        def write(self, text):
            out.write(text)
            log.write(text)
            log.flush()

        def flush(self):
            out.flush()
    sys.stdout = Tee()
    try:
        scan(args)
    except SystemExit as e:
        print(f"Error: {e}")
    except Exception:
        import traceback
        print(traceback.format_exc())
    if args.pause:
        input("Press Enter to close...")


if __name__ == "__main__":
    main()
