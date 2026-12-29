"""Recognise a stackable item by the picture in its inventory cell, so it needs no click.

The pictures are the game's own item icons, downloaded once and kept small in data/icons.npz.
A cell is accepted only when one icon fits clearly better than every other; anything else is
left to the caller, who clicks the cell and reads the name instead. The game draws some icons
a little off their place, so those never fit: what such a cell looked like is remembered with
the name that was read (data/learned.npz), and the next scan knows it by sight.
"""
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import requests
from PIL import Image

URL = "https://gi.yatta.moe/assets/UI/{}.png"
FILE = Path(__file__).resolve().parent.parent / "data" / "icons.npz"
SIZE = 64                                # icons are compared at this size, whatever the screen
# Where the icon sits in a cell, in 1440p units from the cell's top left corner: (x, y, side).
ICON_BOX = (3.0, 8.0, 165.0)
STARS = 150.0                            # below this line of the cell the quality stars cover the icon
LEARNED = FILE.with_name("learned.npz")
# Worst accepted difference and the lead needed over the runner-up: for a downloaded icon, and
# for a remembered cell, which looks the same but for where it falls between two screen pixels.
FIT, GAP = 20.0, 10.0
FIT_SEEN, GAP_SEEN = 10.0, 8.0


def _small(png: bytes) -> np.ndarray:
    """Icon file -> SIZE x SIZE BGRA. Colour is averaged by coverage, so see-through edges do not darken."""
    rgba = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"), np.float32)
    alpha = rgba[:, :, 3:] / 255
    pre = np.dstack([rgba[:, :, 2::-1] * alpha, alpha])           # BGR, premultiplied
    pre = cv2.resize(pre, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    a = pre[:, :, 3:]
    out = np.dstack([pre[:, :, :3] / np.maximum(a, 1e-3), a * 255])
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def _load() -> tuple[list, np.ndarray]:
    if FILE.exists():
        try:
            with np.load(FILE) as f:
                if f["pics"].shape[1:] == (SIZE, SIZE, 4):
                    return [str(n) for n in f["names"]], f["pics"]
        except Exception:
            pass
    return [], np.zeros((0, SIZE, SIZE, 4), np.uint8)


def update(wanted, log=print) -> None:
    """Download the icons that are not in the file yet. Failures are simply tried again next time."""
    names, pics = _load()
    missing = sorted(set(wanted) - set(names))
    if not missing:
        return
    log(f"Downloading {len(missing)} item icons...")

    def one(name):
        try:
            r = requests.get(URL.format(name), timeout=20, headers={"User-Agent": "loadout-scanner"})
            r.raise_for_status()
            return name, _small(r.content)
        except Exception:
            return name, None
    with ThreadPoolExecutor(8) as ex:
        got = [(n, p) for n, p in ex.map(one, missing) if p is not None]
    if len(got) < len(missing):
        log(f"[data] {len(missing) - len(got)} icons could not be downloaded; those items are read by name")
    if got:
        names += [n for n, _p in got]
        pics = np.concatenate([pics, np.stack([p for _n, p in got])])
        FILE.parent.mkdir(exist_ok=True)
        tmp = FILE.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, names=np.array(names), pics=pics)
        tmp.replace(FILE)


MARGIN = 24                              # a cell is captured with this much extra above and below
CELL_H, LABEL_H = 210, 33                # as in scan.py
BEIGE = np.array([220, 229, 233])


def align(img, s=1.0):
    """Cut the cell exactly out of a capture taken with MARGIN around where it was expected. The list
    may still be gliding to rest by a few pixels, and an icon is only recognised in its exact place.
    The cell ends where its beige label ends. Returns None when the label is not wholly in view."""
    strip = (np.abs(img[:, round(8 * s):round(30 * s)].astype(int) - BEIGE).max(axis=2) < 14).all(axis=1)
    ys = np.where(strip)[0]
    if not len(ys):
        return None
    bottom = ys[-1] + 1
    top = bottom - round(CELL_H * s)
    # a whole label is beige for at least this much of its height (quality stars reach into its top)
    if top < 0 or bottom >= img.shape[0] or not strip[bottom - round((LABEL_H - 6) * s):bottom].all():
        return None
    return img[top:bottom]


def crop(cell, s=1.0):
    """The part of a cell that holds the icon, at the size icons are compared at (or None)."""
    x, y, side = (v * s for v in ICON_BOX)
    box = cell[max(0, round(y)):round(y + side), max(0, round(x)):round(x + side)]
    if box.shape[0] < 8 or box.shape[1] < 8:
        return None
    return cv2.resize(box, (SIZE, SIZE), interpolation=cv2.INTER_AREA)


def _seen() -> tuple[list, np.ndarray]:
    if LEARNED.exists():
        try:
            with np.load(LEARNED) as f:
                if f["pics"].shape[1:] == (SIZE, SIZE, 3):
                    return [str(k) for k in f["keys"]], f["pics"]
        except Exception:
            pass
    return [], np.zeros((0, SIZE, SIZE, 3), np.uint8)


def learn(pairs) -> int:
    """Remember what the cells of these items looked like: [(key, crop(cell))]. Returns how many are new."""
    keys, pics = _seen()
    new = [(k, p) for k, p in pairs if p is not None and keys.count(k) < 3]   # a few looks of one item are plenty
    if not new:
        return 0
    keys += [k for k, _p in new]
    pics = np.concatenate([pics, np.stack([p for _k, p in new])])
    LEARNED.parent.mkdir(exist_ok=True)
    tmp = LEARNED.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, keys=np.array(keys), pics=pics)
    tmp.replace(LEARNED)
    return len(new)


class Matcher:
    """`icons` maps an icon name to the item's key. Icons shared by several items are left out."""

    def __init__(self, icons: dict):
        names, pics = _load()
        keep = [i for i, n in enumerate(names) if n in icons]
        seen_keys, seen = _seen()
        self.keys = [icons[names[i]] for i in keep] + seen_keys
        self.fit = np.array([FIT] * len(keep) + [FIT_SEEN] * len(seen_keys))
        self.gap = np.array([GAP] * len(keep) + [GAP_SEEN] * len(seen_keys))
        opaque = np.full(seen.shape[:3] + (1,), 255, np.uint8)
        pics = np.concatenate([pics[keep], np.concatenate([seen, opaque], axis=3)]).astype(np.float32)
        keep = self.keys
        solid = pics[:, :, :, 3] > 250
        # leave out the rim of every icon: there the picture is blended with whatever lies behind it
        solid &= np.stack([cv2.erode(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0 for m in solid]) \
            if len(solid) else solid
        solid[:, int((STARS - ICON_BOX[1]) / ICON_BOX[2] * SIZE):] = False
        mask = np.repeat(solid[:, :, :, None], 3, axis=3).reshape(len(keep), -1).astype(np.float32)
        colour = pics[:, :, :, :3].reshape(len(keep), -1) * mask
        # sum over the icon's own pixels of (icon - cell)^2  =  a - 2 * (b @ cell) + mask @ cell^2
        self.a, self.b, self.mask = (colour * colour).sum(axis=1), colour, mask
        self.n = np.maximum(mask.sum(axis=1), 1)
        self.ok = mask.sum(axis=1) >= 3 * 150          # too little of the icon is solid to judge by

    def __len__(self):
        return len(self.keys)

    def scores(self, cell, s=1.0) -> np.ndarray:
        """Difference (0-255, lower is closer) between the cell's picture and every icon."""
        box = crop(cell, s)
        if box is None:
            return np.full(len(self.keys), 255.0)
        v = box.astype(np.float32).reshape(-1)
        d = self.a - 2 * (self.b @ v) + self.mask @ (v * v)
        return np.where(self.ok, np.sqrt(np.maximum(d, 0) / self.n), 255.0)

    def match(self, cell, s=1.0):
        """The key of the item pictured in the cell, or None when that is not certain."""
        if len(self.keys) < 2:
            return None
        d = self.scores(cell, s)
        first = int(np.argmin(d))
        if d[first] > self.fit[first]:
            return None
        key = self.keys[first]
        rival = min((d[i] for i in np.argsort(d)[1:12] if self.keys[i] != key), default=255.0)
        return key if rival - d[first] >= self.gap[first] else None
