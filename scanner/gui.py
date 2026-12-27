"""Settings window for the scanner. Run:  pythonw -m scanner.gui  (or double-click "Loadout Scanner.bat")."""
import ctypes
import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, ttk
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS = os.path.join(ROOT, "settings.json")
LOG = os.path.join(ROOT, "output", "last_run.log")
DEFAULT_OUTPUT = os.path.join(ROOT, "output")
DEFAULTS = {"targets": ["characters", "weapons", "artifacts"], "min_rarity": 5, "weapon_min_rarity": 4,
            "limit": 0, "workers": 2, "debug": False, "output": ""}  # output "" = DEFAULT_OUTPUT
KINDS = ("characters", "weapons", "artifacts", "materials")


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return {**DEFAULTS, **json.load(f)}
    except (OSError, ValueError):
        return dict(DEFAULTS)


class App:
    def __init__(self, root):
        self.root, self.q, self.stop, self.thread, self.last = root, queue.Queue(), threading.Event(), None, None
        root.title("Loadout Scanner")
        try:                             # our own icon in the title bar and on the taskbar
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LoadoutScanner")
            icon = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "icon.ico")
            root.iconbitmap(default=icon)
            # The taskbar shows the window's "big" icon at 3/4 of its nominal size. Hand it the picture
            # drawn for exactly that size (24 px at 100% scaling) instead of a shrunken 32 px one.
            root.update_idletasks()
            user32 = ctypes.windll.user32
            user32.LoadImageW.restype = user32.GetParent.restype = ctypes.c_void_p
            user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
            hwnd = user32.GetParent(root.winfo_id())
            for which, size in ((1, user32.GetSystemMetrics(11) * 3 // 4), (0, user32.GetSystemMetrics(49))):
                handle = user32.LoadImageW(None, icon, 1, size, size, 0x10)      # IMAGE_ICON, LR_LOADFROMFILE
                if handle:
                    user32.SendMessageW(hwnd, 0x80, which, handle)               # WM_SETICON
        except Exception:
            pass
        root.minsize(680, 560)
        s = load_settings()
        pad = {"padx": 10, "pady": 4}
        box = ttk.LabelFrame(root, text="Settings")
        box.pack(fill="x", padx=10, pady=(10, 4))
        box.columnconfigure(2, weight=1)
        self.targets = {k: tk.BooleanVar(value=k in s["targets"]) for k in KINDS}
        what = ttk.Frame(box)
        for k in KINDS:
            ttk.Checkbutton(what, text=k.capitalize(), variable=self.targets[k]).pack(side="left", padx=(0, 14))
        self.rarity = tk.IntVar(value=s["min_rarity"])
        self.weapon_rarity = tk.IntVar(value=s["weapon_min_rarity"])
        self.limit = tk.IntVar(value=s["limit"])
        self.output = tk.StringVar(value=s["output"] or DEFAULT_OUTPUT)
        stars = lambda var: ttk.Combobox(box, textvariable=var, values=(3, 4, 5), width=6, state="readonly")
        rows = [
            ("Scan", what, ""),
            ("Artifacts: minimum rarity", stars(self.rarity), "artifacts with fewer stars are skipped"),
            ("Weapons: minimum rarity", stars(self.weapon_rarity), "weapons with fewer stars are skipped"),
            ("Items to visit", ttk.Entry(box, textvariable=self.limit, width=9),
             "of each kind; 0 = everything"),
        ]
        for r, (label, widget, hint) in enumerate(rows):
            ttk.Label(box, text=label).grid(row=r, column=0, sticky="w", **pad)
            # the row of checkboxes spans both columns, so the hints stay right beside their fields
            widget.grid(row=r, column=1, columnspan=1 if hint else 2, sticky="w", **pad)
            if hint:
                # across the Browse column too, or that column cuts the text off in a narrow window
                ttk.Label(box, text=hint, foreground="#666").grid(row=r, column=2, columnspan=2, sticky="w",
                                                                  padx=(0, 10), pady=4)
        r = len(rows)
        ttk.Label(box, text="Save results to").grid(row=r, column=0, sticky="w", **pad)
        ttk.Entry(box, textvariable=self.output).grid(row=r, column=1, columnspan=2, sticky="ew", **pad)
        ttk.Button(box, text="Browse...", command=self.browse).grid(row=r, column=3, **pad)

        bar = ttk.Frame(root)
        bar.pack(fill="x", padx=10, pady=4)
        self.start_btn = ttk.Button(bar, text="Start scan", command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(bar, text="Stop", command=self.stop.set, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        ttk.Button(bar, text="Open results folder", command=self.open_output).pack(side="right")
        self.copy_btn = ttk.Button(bar, text="Copy file path", command=self.copy_path, state="disabled")
        self.copy_btn.pack(side="right", padx=6)

        note = ttk.Label(root, foreground="#666", justify="left", text=(
            "The game must be running (16:9, English). Do not switch away from it during a scan: that stops "
            "the scan, like F8 or holding the right mouse button. What was scanned is kept."))
        note.pack(fill="x", padx=10)
        note.bind("<Configure>", lambda e: note.configure(wraplength=e.width))
        self.status = tk.StringVar(value="Ready")
        ttk.Label(root, textvariable=self.status).pack(fill="x", padx=10, pady=(6, 0))
        self.bar = ttk.Progressbar(root, maximum=100)
        self.bar.pack(fill="x", padx=10, pady=4)
        self.log = tk.Text(root, height=12, state="disabled", wrap="word", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        # a click anywhere that is not a field takes the cursor out of the field
        root.bind_all("<Button-1>", lambda e: None if isinstance(e.widget, (ttk.Entry, tk.Text, str))
                      else root.focus_set(), add="+")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)

    def options(self):
        def num(var, lo, hi, default):
            try:
                return max(lo, min(hi, int(var.get())))
            except (tk.TclError, ValueError):
                return default
        return {"targets": [k for k in KINDS if self.targets[k].get()],
                "min_rarity": num(self.rarity, 1, 5, 5), "weapon_min_rarity": num(self.weapon_rarity, 3, 5, 4),
                "limit": num(self.limit, 0, 99999, 0),
                "workers": 2, "debug": False,
                "output": os.path.normpath(self.output.get().strip() or DEFAULT_OUTPUT)}

    def browse(self):
        folder = filedialog.askdirectory(initialdir=self.output.get() or ROOT, title="Folder for scan results")
        if folder:
            self.output.set(os.path.normpath(folder))

    def start(self):
        opts = self.options()
        if not opts["targets"]:
            self.status.set("Tick at least one thing to scan.")
            return
        try:
            os.makedirs(opts["output"], exist_ok=True)
        except OSError as e:
            self.status.set(f"Cannot use that folder: {e}")
            return
        self.output.set(opts["output"])
        with open(SETTINGS, "w", encoding="utf-8") as f:
            # the default folder is stored as "" so it follows the program if its folder is moved
            json.dump({**opts, "output": "" if opts["output"] == DEFAULT_OUTPUT else opts["output"]}, f, indent=1)
        self.stop.clear()
        self.start_btn["state"], self.stop_btn["state"] = "disabled", "normal"
        self.bar["value"] = 0
        self.status.set("Scanning...")
        self.thread = threading.Thread(target=self.run, args=(SimpleNamespace(**opts),), daemon=True)
        self.thread.start()

    def run(self, opts):
        try:
            from . import scan
            out = scan.scan(opts, log=lambda m: self.q.put(("log", m)),
                            progress=lambda d, t: self.q.put(("progress", d, t)), should_stop=self.stop.is_set)
            self.q.put(("done", str(out) if out else None))
        except SystemExit as e:
            self.q.put(("log", f"Error: {e}"))
            self.q.put(("done", None))
        except Exception:
            import traceback
            self.q.put(("log", traceback.format_exc()))
            self.q.put(("done", None))

    def poll(self):
        try:
            while True:
                kind, *rest = self.q.get_nowait()
                if kind == "log":
                    self.log["state"] = "normal"
                    self.log.insert("end", rest[0] + "\n")
                    self.log.see("end")
                    self.log["state"] = "disabled"
                    with open(LOG, "a", encoding="utf-8") as f:
                        f.write(rest[0] + "\n")
                elif kind == "progress":
                    done, total = rest
                    self.bar["value"] = 100 * done / total if total else 0
                    self.status.set(f"{done} / {total or '?'}")
                else:
                    self.last = rest[0]
                    self.start_btn["state"], self.stop_btn["state"] = "normal", "disabled"
                    self.copy_btn["state"] = "normal" if self.last else "disabled"
                    self.status.set(f"Saved: {self.last}" if self.last else "Finished without a result")
                    self.root.deiconify()
                    self.root.lift()
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def open_output(self):
        folder = self.options()["output"]
        os.makedirs(folder, exist_ok=True)
        os.startfile(folder)

    def copy_path(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.last)

    def close(self):
        self.stop.set()
        self.root.destroy()


def main():
    if sys.stdout is None:   # pythonw has no console
        sys.stdout = sys.stderr = open(os.devnull, "w")
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    if not ctypes.windll.shell32.IsUserAnAdmin():
        # The game runs elevated and Windows drops input from non-elevated programs.
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, "-m scanner.gui", ROOT, 1)
        return
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    open(LOG, "w").close()
    root = tk.Tk()
    root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
