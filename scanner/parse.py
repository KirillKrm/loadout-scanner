"""Turn captured pieces of the game screen (BGR images) into GOOD artifacts, weapons and characters.
An item card is 656x1125 at 1440p scale."""
import re
from pathlib import Path

import cv2
import numpy as np
from rapidfuzz import fuzz, process

from .gamedata import good_key

SLOTS = {
    "Flower of Life": "flower", "Plume of Death": "plume", "Sands of Eon": "sands",
    "Goblet of Eonothem": "goblet", "Circlet of Logos": "circlet",
}
# name -> (flat key, percent key)
STATS = {
    "HP": ("hp", "hp_"), "ATK": ("atk", "atk_"), "DEF": ("def", "def_"),
    "Elemental Mastery": ("eleMas", None), "Energy Recharge": (None, "enerRech_"),
    "CRIT Rate": (None, "critRate_"), "CRIT DMG": (None, "critDMG_"),
    "Healing Bonus": (None, "heal_"), "Physical DMG Bonus": (None, "physical_dmg_"),
    **{f"{e} DMG Bonus": (None, f"{e.lower()}_dmg_")
       for e in ("Pyro", "Hydro", "Cryo", "Electro", "Anemo", "Geo", "Dendro")},
}
SUB_NAMES = ["HP", "ATK", "DEF", "Elemental Mastery", "Energy Recharge", "CRIT Rate", "CRIT DMG"]
SUB_RE = re.compile(r"^[^A-Za-z]*([A-Za-z ]+?)\s*\+\s*([\d.,]+)\s*(%?)")

_ocr = None
THREADS = 0  # CPU threads per OCR engine; 0 = library default. Workers set this low so they don't fight.


def ocr_lines(img) -> list[tuple[float, float, str]]:
    """OCR an image -> [(x, y, text)] sorted top to bottom."""
    global _ocr
    if _ocr is None:
        import os
        import rapidocr_onnxruntime.utils as u
        from rapidocr_onnxruntime import RapidOCR
        make = u.InferenceSession

        def tuned(path, sess_options=None, **kw):
            # The library's defaults suit one process; several side by side fight each other.
            if THREADS:
                sess_options.intra_op_num_threads = THREADS
            if os.environ.get("SCAN_ARENA", "1") == "1":
                sess_options.enable_cpu_mem_arena = True      # reuse memory between cards
            if os.environ.get("SCAN_SPIN", "0") == "0":
                sess_options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            return make(path, sess_options=sess_options, **kw)
        u.InferenceSession = tuned
        _ocr = RapidOCR()
    res, _ = _ocr(img)
    return sorted(((b[0][0], b[0][1], t.strip()) for b, t, _c in res or []), key=lambda r: r[1])


def _best(text, choices, cutoff=75):
    m = process.extractOne(text, list(choices), scorer=fuzz.ratio, score_cutoff=cutoff)
    return m[0] if m else None


def _stat_key(name, percent):
    flat, pct = STATS[name]
    return pct if (percent or flat is None) else flat


def count_stars(card, s=1.0) -> int:
    row = card[int(337 * s), int(30 * s):int(290 * s)].astype(int)
    yellow = (row[:, 2] > 220) & (row[:, 1] > 160) & (row[:, 0] < 120)  # BGR
    return int(np.sum(yellow[1:] & ~yellow[:-1]) + yellow[0])


BADGE_TOP = 412  # y of the dark "+N" level badge on an ordinary card


def badge_shift(card, s=1.0):
    """How far (1440p px) the body sits below its usual place, or None if there is no level badge.
    Elixir-crafted artifacts carry an extra banner that pushes everything down; enhancement
    materials in the same tab have no badge at all."""
    strip = card[int(395 * s):int(560 * s), int(38 * s):int(120 * s)]
    rows = np.where((strip.max(axis=2) < 130).mean(axis=1) > 0.3)[0]
    return None if len(rows) < 20 * s else rows[0] / s + 395 - BADGE_TOP


def is_locked(card, s=1.0, dy=0) -> bool:
    return int(card[int((410 + dy) * s), int(501 * s)].sum()) < 400  # dark badge = locked


def is_marked(card, s=1.0, dy=0) -> bool:
    b, g, r = (int(v) for v in card[int((428 + dy) * s), int(595 * s)])  # favourite star: yellow when set
    return r > 220 and g > 160 and b < 120


def parse_card_full(card, data, s=1.0) -> tuple[dict, list[str]]:
    """Slow path: let the OCR engine find the text itself. Used when the fast path is unsure."""
    # Read only what matters: stats down to the set name, plus the "Equipped" bar.
    # Skipping the title and the set-bonus description makes recognition much faster.
    dy = badge_shift(card, s) or 0
    a0, a1, b0, b1 = (int(v * s) for v in (60, 800 + dy, 1052, 1112))
    lines = [(x, y + a0, t) for x, y, t in ocr_lines(np.vstack([card[a0:a1], card[b0:b1]]))]
    warn = []
    art = {"setKey": "", "slotKey": "", "level": 0, "rarity": count_stars(card, s), "mainStatKey": "",
           "location": "", "lock": is_locked(card, s, dy), "substats": []}
    unactivated = []
    top = [l for l in lines if l[1] < 300 * s]
    body = [l for l in lines if l[1] >= (300 + dy) * s]

    for _x, _y, t in top:
        if (m := _best(t, SLOTS, 70)):
            art["slotKey"] = SLOTS[m]
    for i, (_x, y, t) in enumerate(top):
        if y > 150 * s and (m := _best(t, STATS, 80)):
            value = next((v for _a, _b, v in top[i + 1:] if re.search(r"\d", v)), "")
            art["mainStatKey"] = _stat_key(m, "%" in value)
            break
    if art["slotKey"] == "flower":
        art["mainStatKey"] = "hp"
    elif art["slotKey"] == "plume":
        art["mainStatKey"] = "atk"

    seen_level = False
    for _x, _y, t in body:
        if not seen_level:
            if (m := re.fullmatch(r"\+\s*(\d{1,2})", t)):
                art["level"], seen_level = int(m.group(1)), True
            continue
        if t.lower().startswith("equipped"):
            name = t.split(":", 1)[-1].strip()
            m = _best(name, data["characters"], 80)
            art["location"] = data["characters"][m] if m else "Traveler"
            if not m:
                warn.append(f"unknown wearer '{name}', assumed Traveler")
            continue
        if not art["setKey"]:
            if (m := SUB_RE.match(t)) and (name := _best(m.group(1).strip(), SUB_NAMES, 75)):
                try:
                    sub = {"key": _stat_key(name, bool(m.group(3))),
                           "value": float(m.group(2).replace(",", ""))}
                except ValueError:
                    warn.append(f"bad substat '{t}'")
                    continue
                (unactivated if "unactivated" in t.lower() else art["substats"]).append(sub)
                continue
            name = t.rstrip(":： ").strip()
            if "piece set" in name.lower() or len(name) < 4:
                continue
            if (m := _best(name, data["sets"], 80)):
                art["setKey"] = data["sets"][m]
            elif t.endswith(":") and len(art["substats"]) + len(unactivated) >= 1:
                art["setKey"] = good_key(name)  # set newer than our data: derive the key
                warn.append(f"set '{name}' not in game data, key derived")
    if dy > 20:
        art["elixirCrafted"] = True
    if is_marked(card, s, dy):
        art["astralMark"] = True
    if unactivated:
        art["unactivatedSubstats"] = unactivated

    if not seen_level:
        warn.append("level not read")
    for field in ("setKey", "slotKey", "mainStatKey"):
        if not art[field]:
            warn.append(f"{field} not read")
    if not 1 <= art["rarity"] <= 5:
        warn.append(f"rarity {art['rarity']}")
    n = len(art["substats"]) + len(unactivated)
    if n > 4 or (art["rarity"] == 5 and n < 3) or (art["rarity"] == 5 and art["level"] >= 4 and n < 4):
        warn.append(f"{n} substats")
    return art, warn


def _text_lines(card, s, dy=0):
    """Find the text lines under the level badge without the OCR detector: text is darker
    than the beige panel. Returns [(crop, kind)], kind = "sub" | "unactivated" | "set"."""
    x0, x1 = int(30 * s), int(640 * s)
    top = int((465 + dy) * s)
    body = card[top:int((800 + dy) * s), x0:x1]
    mask = body.min(axis=2) < 190
    rows = np.append(mask.sum(axis=1) >= 3, False)
    out, start = [], None
    for y, on in enumerate(rows):
        if on and start is None:
            start = y
        elif not on and start is not None:
            if y - start >= 14 * s:
                m = mask[start:y]
                b, g, r = body[start:y][m].mean(axis=0)
                xs = np.where(m.any(axis=0))[0]
                gaps = np.where(np.diff(xs) > 30 * s)[0]     # "ATK+18    (unactivated)": keep the stat
                right = xs[gaps[0]] if len(gaps) else xs[-1]
                pad = int(6 * s)
                crop = card[max(top + start - pad, 0):top + y + pad, max(x0 + xs[0] - pad, 0):x0 + right + pad]
                green = g > r + 35 and g > b + 35
                out.append((crop, "set" if green else "unactivated" if min(b, g, r) > 145 else "sub"))
                if green or len(out) >= 6:
                    break
            start = None
    return out


def _tight(crop, light_text, s):
    """Trim a crop to its text. Recognition cost grows with the widest line in a batch."""
    mask = crop.min(axis=2) > 215 if light_text else crop.max(axis=2) < 150
    xs = np.where(mask.sum(axis=0) >= 2)[0]
    if not len(xs):
        return crop
    pad = int(8 * s)
    left = max(xs[0] - pad, 0)
    out = crop[:, left:max(xs[-1] + pad, left + int(200 * s))]   # very short crops read badly
    return out if out.shape[1] >= 100 * s else crop


BATCH = 2  # lines recognised together; the library sorts them by width first


def parse_card(card, data, s=1.0):
    """Return (GOOD artifact, warnings), or (None, []) for something that is not an artifact.
    `s` is the UI scale relative to 2560x1440. Reads fixed spots and colour-found lines, which is
    several times faster than full OCR; falls back to parse_card_full when the result looks wrong."""
    dy = badge_shift(card, s)
    if dy is None:
        return None, []
    ocr_lines(np.zeros((8, 8, 3), np.uint8)) if _ocr is None else None   # make sure the engine is loaded
    box = lambda x0, y0, x1, y1: card[int(y0 * s):int(y1 * s), int(x0 * s):int(x1 * s)]
    # slot name, main stat name, level badge. The main stat's value is not needed: flat HP/ATK
    # exist only on flower/plume, so the slot settles flat-or-percent.
    fixed = [_tight(box(30, 80, 420, 130), True, s), box(30, 188, 400, 236),
             box(36, 398 + dy, 130, 448 + dy)]
    lines = _text_lines(card, s, dy)
    b, g, r = (int(v) for v in card[int(1068 * s), int(620 * s)])
    equipped = r > 245 and b < 205           # the cream "Equipped: ..." bar is showing
    crops = fixed + [c for c, _k in lines] + ([_tight(box(96, 1052, 650, 1112), False, s)] if equipped else [])
    _ocr.text_recognizer.rec_batch_num = BATCH
    texts = [t.strip() for t, _score in _ocr.text_recognizer(crops)[0]]

    warn, note = [], None
    art = {"setKey": "", "slotKey": "", "level": 0, "rarity": count_stars(card, s), "mainStatKey": "",
           "location": "", "lock": is_locked(card, s, dy), "substats": []}
    unactivated = []
    if (m := _best(texts[0], SLOTS, 70)):
        art["slotKey"] = SLOTS[m]
    if (m := _best(texts[1], STATS, 75)):
        flat, pct = STATS[m]
        art["mainStatKey"] = pct or flat
    if art["slotKey"] == "flower":
        art["mainStatKey"] = "hp"
    elif art["slotKey"] == "plume":
        art["mainStatKey"] = "atk"
    if (m := re.search(r"(\d{1,2})", texts[2])):
        art["level"] = int(m.group(1))
    else:
        warn.append("level not read")
    for (_crop, kind), t in zip(lines, texts[3:]):
        if kind == "set":
            name = t.rstrip(":： ").strip()
            if (m := _best(name, data["sets"], 80)):
                art["setKey"] = data["sets"][m]
            elif len(name) >= 4:
                art["setKey"] = good_key(name)  # set newer than our data: derive the key
                warn.append(f"set '{name}' not in game data, key derived")
            continue
        m = SUB_RE.match(t)
        name = _best(m.group(1).strip(), SUB_NAMES, 75) if m else None
        if not name:
            if "unactivated" not in t.lower():   # the "(unactivated)" tag wraps onto its own line
                warn.append(f"unreadable line '{t}'")
            continue
        try:
            sub = {"key": _stat_key(name, bool(m.group(3))), "value": float(m.group(2).replace(",", ""))}
        except ValueError:
            warn.append(f"bad substat '{t}'")
            continue
        (unactivated if kind == "unactivated" or "unactivated" in t.lower() else art["substats"]).append(sub)
    if equipped:
        art["location"], note = _wearer(texts[-1], data)
    if dy > 20:
        art["elixirCrafted"] = True
    if is_marked(card, s, dy):
        art["astralMark"] = True
    if unactivated:
        art["unactivatedSubstats"] = unactivated
    for field in ("setKey", "slotKey", "mainStatKey"):
        if not art[field]:
            warn.append(f"{field} not read")
    if not 1 <= art["rarity"] <= 5:
        warn.append(f"rarity {art['rarity']}")
    n = len(art["substats"]) + len(unactivated)
    if n > 4 or (art["rarity"] == 5 and n < 3) or (art["rarity"] == 5 and art["level"] >= 4 and n < 4):
        warn.append(f"{n} substats")
    if warn:   # unsure: ask the slow, thorough reader and keep its answer if it is cleaner
        full, full_warn = parse_card_full(card, data, s)
        if len(full_warn) < len(warn):
            return full, full_warn
    return art, warn + ([note] if note else [])


def _wearer(text, data):
    """'Equipped: Name' -> (location key, note or None). Characters the player names themself
    (the Traveler, the Wanderer) are looked up among the names learnt from the character scan."""
    name = text.split(":", 1)[-1].strip()
    if (m := _best(name, data["characters"], 80)):
        return data["characters"][m], None
    aliases = data.get("aliases") or {}
    if (m := _best(name, aliases, 80)):
        return aliases[m], None
    return "Traveler", f"note: wearer '{name}' taken to be the Traveler"


def rec(crops) -> list[str]:
    """Recognise single-line crops (no text detection: fast)."""
    ocr_lines(np.zeros((8, 8, 3), np.uint8)) if _ocr is None else None
    _ocr.text_recognizer.rec_batch_num = BATCH
    return [t.strip() for t, _score in _ocr.text_recognizer(list(crops))[0]]


def _rows_of_text(crop, mask, s):
    """Split a crop that may hold several lines of text into one crop per line."""
    on = np.append(mask.sum(axis=1) >= 3, False)
    out, start = [], None
    for y, v in enumerate(on):
        if v and start is None:
            start = y
        elif not v and start is not None:
            if y - start >= 12 * s:
                pad = int(5 * s)
                out.append(crop[max(start - pad, 0):y + pad])
            start = None
    return out


def ascension(max_level: int) -> int:
    return sum(max_level > cap for cap in (20, 40, 50, 60, 70, 80))


def _level_pair(text):
    """'Lv. 80/90', 'Level 80 / 90' -> (80, 90)."""
    m = re.search(r"(\d{1,3})\s*/\s*(\d{2,3})", text)
    pair = (m.group(1), m.group(2)) if m else tuple(re.findall(r"\d+", text))
    if len(pair) != 2:
        return None
    lvl, cap = pair
    if len(cap) == 3 and cap != "100" and cap[0] == "1":   # the slash read as a 1
        cap = cap[1:]
    lvl, cap = int(lvl), int(cap)
    caps = [1, 20, 40, 50, 60, 70, 80, 90, 95, 100]
    if cap not in caps[1:] or not caps[caps.index(cap) - 1] <= lvl <= cap:
        return None          # e.g. 7/70: a level below the previous cap means a digit was lost
    return lvl, cap


def parse_weapon(card, data, s=1.0):
    """Return (GOOD weapon, warnings), or (None, []) for an enhancement ore in the same tab."""
    if badge_shift(card, s) is None:
        return None, []
    box = lambda x0, y0, x1, y1: card[int(y0 * s):int(y1 * s), int(x0 * s):int(x1 * s)]
    title = box(36, 8, 610, 70)
    names = _rows_of_text(title, title.min(axis=2) > 225, s) or [title]   # long names take two lines
    b, g, r = (int(v) for v in card[int(1068 * s), int(620 * s)])
    equipped = r > 245 and b < 205
    crops = [box(36, 398, 240, 448), box(36, 462, 440, 512)] + names \
        + ([_tight(box(96, 1052, 650, 1112), False, s)] if equipped else [])
    texts = rec(crops)
    warn, note = [], None
    wpn = {"key": "", "level": 1, "ascension": 0, "refinement": 1, "location": "",
           "lock": int(card[int(410 * s), int(575 * s)].max()) < 150}
    name = " ".join(texts[2:2 + len(names)])
    if (m := _best(name, data["weapons"], 80)):
        wpn["key"] = data["weapons"][m]
    elif len(name) >= 4:
        wpn["key"] = good_key(name)
        warn.append(f"weapon '{name}' not in game data, key derived")
    else:
        warn.append("name not read")
    pair = _level_pair(texts[0])
    if not pair:      # ask the thorough reader
        pair = next((p for _x, _y, line in ocr_lines(box(0, 380, 656, 460)) if (p := _level_pair(line))), None)
    if pair:
        wpn["level"], wpn["ascension"] = pair[0], ascension(pair[1])
    else:
        warn.append(f"level not read ('{texts[0]}')")
    if (m := re.search(r"Rank\s*(\d)", texts[1])) and 1 <= int(m.group(1)) <= 5:
        wpn["refinement"] = int(m.group(1))
    elif count_stars(card, s) >= 3:      # 1-2 star weapons have no refinement line
        warn.append(f"refinement not read ('{texts[1]}')")
    if equipped:
        wpn["location"], note = _wearer(texts[-1], data)
    return wpn, warn + ([note] if note else [])


def parse_material(img, data, s=1.0):
    """A stackable item: `img` is the name bar of its card with the count label of its cell
    underneath. Returns ((GOOD key, count), warnings)."""
    split = int(70 * s) - int(8 * s)
    bar, label = img[:split], img[split:]
    names = _rows_of_text(bar, bar.min(axis=2) > 225, s) or [bar]     # long names take two lines
    texts = rec(names + [_tight(label, False, s)])
    name, warn = " ".join(texts[:-1]).strip(), []
    if (m := _best(name, data.get("materials", {}), 85)):
        key = data["materials"][m]
    elif len(name) >= 3:
        key = good_key(name)             # fish, gadgets and the like are not in the downloaded list
    else:
        return None, []
    count, note = _count(texts[-1])
    sure = read_digits(label, s)         # the shapes of the digits, when clear, beat the text reader
    return (key, count if sure is None else sure), warn + ([] if sure is not None else note)


def _count(text):
    digits = re.sub(r"[^0-9]", "", text.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1"))
    return int(digits or 0), ([] if digits else [f"count not read ('{text}')"])


DIGITS = Path(__file__).resolve().parent.parent / "assets" / "digits.npy"   # the ten digits of the game's font
GLYPH = (24, 20)                         # digits are compared at this height and width
SCALES = (0.5, 0.534, 0.6, 0.667, 0.75, 0.8, 1.0, 1.25, 1.5)   # one set of digit shapes per screen scale
_digits = None


def _glyphs(label, s=1.0):
    """The characters of a dark number on a light label, left to right, each at GLYPH size."""
    dark = label.max(axis=2) < 150
    ink = 255 - label.max(axis=2).astype(np.float32)
    runs, start = [], None
    for x, on in enumerate(np.append(dark.any(axis=0), False)):
        if on and start is None:
            start = x
        elif not on and start is not None:
            runs.append((start, x))
            start = None
    out = []
    for a, b in runs:
        rows = np.where(dark[:, a:b].any(axis=1))[0]
        if rows[-1] - rows[0] < 10 * s:              # a speck of the label's pattern, not a digit
            continue
        n = max(1, round((b - a) / (14.5 * s))) if b - a > 20 * s else 1    # digits that touch: cut evenly
        for i in range(n):
            x0, x1 = a + (b - a) * i // n, a + (b - a) * (i + 1) // n
            g = ink[rows[0]:rows[-1] + 1, x0:x1]
            w = min(GLYPH[1], max(1, round(g.shape[1] * GLYPH[0] / g.shape[0])))
            g = cv2.resize(g, (w, GLYPH[0]), interpolation=cv2.INTER_AREA if g.shape[0] > GLYPH[0] else cv2.INTER_LINEAR)
            canvas = np.zeros(GLYPH, np.float32)
            canvas[:, (GLYPH[1] - w) // 2:(GLYPH[1] - w) // 2 + w] = g
            out.append(canvas)
    return out


def read_digits(label, s=1.0):
    """The number on a cell's label, told by the shape of each digit; None when a shape is unclear.
    Far more dependable on these few small characters than general text recognition."""
    global _digits
    if _digits is None:
        _digits = np.load(DIGITS).astype(np.float32).reshape(len(SCALES), 10, -1) if DIGITS.exists() else False
    glyphs = _glyphs(label, s)
    if _digits is False or not 1 <= len(glyphs) <= 5:
        return None
    shapes = _digits[int(np.argmin([abs(s - v) for v in SCALES]))]
    text = ""
    for g in glyphs:
        d = np.sqrt(((shapes - g.reshape(-1)) ** 2).mean(axis=1))
        first, second = np.argsort(d)[:2]
        if d[first] > 45 or d[second] - d[first] < 5:
            return None
        text += str(first)
    return int(text)


def read_count(label, s=1.0):
    """The number on the label of an inventory cell -> (count, warnings)."""
    n = read_digits(label, s)
    return (n, []) if n is not None else _count(rec([_tight(label, False, s)])[0])


# ---- character screen ------------------------------------------------------------------------
ELEMENTS = ["Pyro", "Hydro", "Cryo", "Electro", "Anemo", "Geo", "Dendro"]
# Centres of the six constellation icons inside the CONSTELLATIONS capture (see scan.py)
STARS = [(126, 88), (198, 236), (246, 384), (246, 532), (198, 680), (102, 828)]


def read_header(img):
    """'Cryo / Name' caption -> (element or '', name)."""
    words = re.sub(r"[^A-Za-z0-9' \-]", " ", rec([img])[0]).split()
    element = _best(words[0], ELEMENTS, 70) if words else None
    if not element and words:        # "CryoiGanyu": the slash read as a letter, glued to both words
        element = next((e for e in ELEMENTS if words[0].lower().startswith(e.lower())), None)
        if element:
            words[0:1] = [element, words[0][len(element) + 1:]]
    if element:
        words = words[1:]
        if words and len(words[0]) == 1:      # the slash, read as I or l
            words = words[1:]
    return element or "", " ".join(words)


def count_constellations(img, s=1.0):
    """How many constellations are unlocked, or None while the page is still fading in.
    A locked one is a dark disc with a padlock; an unlocked one has a bright ring."""
    n = 0
    for x, y in STARS:
        size = int(48 * s)
        cx, cy = int(x * s), int(y * s)
        p = img[cy - size:cy + size + 1, cx - size:cx + size + 1].max(axis=2).astype(int)
        yy, xx = np.mgrid[-size:size + 1, -size:size + 1]
        r = np.hypot(yy, xx) / s
        ring = p[(r > 36) & (r < 46)].mean()
        if 75 < ring < 135:
            return None
        n += int(ring >= 135)
    return n


def parse_level(img):
    """The 'Level 80 / 90' line of the Attributes page -> (level, max level) or None."""
    pair = _level_pair(rec([img])[0])
    return pair or next((p for _x, _y, line in ocr_lines(img) if (p := _level_pair(line))), None)


def parse_talents(img):
    """Talents page -> (name of the first talent, levels of the talents that have one).
    The list is: normal attack, skill, (a levelless alternate sprint), burst, then passives."""
    name, first, levels = [], None, []
    for _x, _y, line in ocr_lines(img):
        line = line.strip(" .,·:")
        m = re.fullmatch(r"[Ll1I][vVyY][.,:]?\s*(\d{1,2})", line)
        if m:
            levels.append(int(m.group(1)))
            first = first if first is not None else " ".join(name)
            name = []
        else:
            name.append(line)
    return first or "", levels
