"""Builds a copy of the program that needs nothing installed: dist/LoadoutScanner/ and a zip of it.

The copy carries the Python this environment was made from (folder "runtime") together with the
installed packages, so it can be unpacked anywhere and started with "Loadout Scanner.exe".
Run launcher\\release.bat.
"""
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "LoadoutScanner"
BASE = Path(sys.base_prefix)                      # the Python installation behind .venv
PACKAGES = Path(sys.prefix) / "Lib" / "site-packages"

skip_everywhere = shutil.ignore_patterns("__pycache__", "*.pyc")


def python_files(folder, names):
    """What to leave out of the Python installation: documentation, tests, headers, its own packages."""
    here = Path(folder)
    out = {n for n in names if n == "__pycache__" or n.endswith(".pyc")}
    if here == BASE:
        out |= {"Doc", "include", "libs", "Scripts", "Tools", "NEWS.txt"} & set(names)
    if here == BASE / "Lib":
        out |= {"site-packages", "test", "idlelib", "ensurepip", "venv", "turtledemo"} & set(names)
    return out


def package_files(folder, names):
    out = {n for n in names if n == "__pycache__" or n.endswith(".pyc")}
    if Path(folder) == PACKAGES:                  # installers are not needed to run
        out |= {n for n in names if n.split("-")[0] in ("pip", "setuptools", "wheel")}
    return out


def main():
    if BASE == Path(sys.prefix):
        sys.exit("Run this with the project's .venv Python (launcher\\release.bat).")
    exe = ROOT / "Loadout Scanner.exe"
    if not exe.exists():
        sys.exit("Build the launcher first: launcher\\build.bat")
    if OUT.exists():
        shutil.rmtree(OUT)
    print("Copying Python...")
    shutil.copytree(BASE, OUT / "runtime", ignore=python_files)
    print("Copying packages...")
    shutil.copytree(PACKAGES, OUT / "runtime" / "Lib" / "site-packages", ignore=package_files)
    print("Copying the program...")
    shutil.copytree(ROOT / "scanner", OUT / "scanner", ignore=skip_everywhere)
    shutil.copytree(ROOT / "assets", OUT / "assets")
    if (ROOT / "data").exists():                  # game data fetched so far: lets the first run work offline
        # without learned.npz: how cells looked on this computer's screen
        shutil.copytree(ROOT / "data", OUT / "data", ignore=shutil.ignore_patterns("learned.npz", "*.tmp*"))
    for name in ("Loadout Scanner.exe", "README.md", "LICENSE"):
        shutil.copy2(ROOT / name, OUT / name)

    archive = OUT.parent / "LoadoutScanner.zip"
    print("Packing...")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(OUT.rglob("*")):
            if f.is_file():
                z.write(f, Path("LoadoutScanner") / f.relative_to(OUT))
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"{OUT}  ({size / 2**20:.0f} MB)")
    print(f"{archive}  ({archive.stat().st_size / 2**20:.0f} MB)")


if __name__ == "__main__":
    main()
