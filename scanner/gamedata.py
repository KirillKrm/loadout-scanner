"""Artifact set and character names, fetched live so new patches need no code change.

GOOD keys are the English name in PascalCase ("Gladiator's Finale" -> "GladiatorsFinale"),
so a key can always be derived from a name, even for a set this code has never seen.
"""
import json
import re
import time
from pathlib import Path

import requests

API = "https://gi.yatta.moe/api/v2/en/{}"
CACHE = Path(__file__).resolve().parent.parent / "data" / "names.json"


def good_key(name: str) -> str:
    words = re.sub(r"[^A-Za-z0-9 \-]", "", name).replace("-", " ").split()
    return "".join(w[0].upper() + w[1:] for w in words)


def _get(path: str) -> dict:
    r = requests.get(API.format(path), timeout=20, headers={"User-Agent": "loadout-scanner"})
    r.raise_for_status()
    return r.json()["data"]


def _fetch(kind: str) -> list[str]:
    return sorted({v["name"] for v in _get(kind)["items"].values() if v.get("name")})


def _icons(materials: list[dict]) -> dict:
    """{icon name: item key} for the stackable items. An icon that several items share tells nothing."""
    owners = {}
    for v in materials:
        if v.get("name") and v.get("icon"):
            owners.setdefault(v["icon"], set()).add(good_key(v["name"]))
    return {icon: keys.pop() for icon, keys in sorted(owners.items()) if len(keys) == 1}


def load(refresh: bool = True) -> dict:
    """Return {"sets": {name: key}, "characters": {name: key}, "weapons": {name: key},
    "materials": {name: key}, "icons": {icon name: material key}}; falls back to the cache offline."""
    if refresh:
        try:
            materials = list(_get("material")["items"].values())
            data = {
                "fetched": time.strftime("%Y-%m-%d %H:%M"),
                "sets": {n: good_key(n) for n in _fetch("reliquary")},
                "characters": {n: good_key(n) for n in _fetch("avatar")},
                "weapons": {n: good_key(n) for n in _fetch("weapon")},
                "materials": {n: good_key(n) for n in sorted({v["name"] for v in materials if v.get("name")})},
                "icons": _icons(materials),
            }
            CACHE.parent.mkdir(exist_ok=True)
            CACHE.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            return data
        except Exception as e:  # offline or API changed: use what we have
            if not CACHE.exists():
                raise RuntimeError(f"Cannot download game data and no cache exists: {e}") from e
            print(f"[data] download failed ({e}); using cache")
    data = json.loads(CACHE.read_text(encoding="utf-8"))
    data.setdefault("weapons", {})
    data.setdefault("materials", {})
    data.setdefault("icons", {})
    return data


TALENTS = CACHE.with_name("talents.json")
_plain = lambda text: re.sub(r"<[^>]+>|\{[^}]+\}", "", text or "")
_bare = lambda name: re.sub(r"^Normal Attack:\s*", "", name or "").strip()


def _talents(avatar_id: str) -> dict:
    """What the character screen needs for one character: the name of the normal attack (it
    identifies a character whose shown name is the player's own choice) and which talents
    constellations 3 and 5 raise by three levels (the game shows the raised level)."""
    d = _get(f"avatar/{avatar_id}")
    talents = [d["talent"][k] for k in sorted(d["talent"], key=int)]
    names = {"auto": talents[0]["name"], "skill": talents[1]["name"],
             "burst": next((t["name"] for t in talents if t.get("type") == 1), "")}
    key = good_key(d["name"])
    if d["name"] == "Traveler":
        key += avatar_id.split("-")[-1].capitalize() if "-" in avatar_id else ""
    out = {"key": key, "auto": _bare(names["auto"]), "c3": None, "c5": None}
    norm = lambda text: re.sub(r"[^a-z0-9]", "", _bare(text).lower())
    for slot, n in (("c3", "2"), ("c5", "4")):
        # "Increases the Level of X by 3. Maximum upgrade level is 15." - the wording varies a little
        first = _plain(((d.get("constellation") or {}).get(n) or {}).get("description")).split("Maximum")[0]
        if "3" in first and "evel" in first:
            hits = [k for k, v in names.items() if v and norm(v) in norm(first)]
            out[slot] = max(hits, key=lambda k: len(names[k])) if hits else None
    return out


def load_talents(log=print) -> dict:
    """{avatar id: {"key", "auto", "c3", "c5"}} for every character; downloads only what is new."""
    from concurrent.futures import ThreadPoolExecutor
    have = json.loads(TALENTS.read_text(encoding="utf-8")) if TALENTS.exists() else {}
    try:
        ids = [i for i in _get("avatar")["items"] if i not in have]
        if ids:
            log(f"Downloading talent data for {len(ids)} characters...")

            def one(i):
                try:
                    return i, _talents(i)
                except Exception:
                    return i, None
            with ThreadPoolExecutor(8) as ex:
                have.update({i: v for i, v in ex.map(one, ids) if v})
            TALENTS.write_text(json.dumps(have, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log(f"[data] talent data download failed ({e}); using what is cached")
    return have


if __name__ == "__main__":
    d = load()
    print(len(d["sets"]), "sets,", len(d["characters"]), "characters")
    print(list(d["sets"].items())[-8:])
    print(list(d["characters"].items())[-8:])
