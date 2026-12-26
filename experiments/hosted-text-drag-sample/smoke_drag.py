#!/usr/bin/env python3
"""Capture real-window pointer steps against Telegram's *offline sample* only.

Usage: python smoke_drag.py /path/to/Telegram output [--coordinates points.json]
Linux: run in private Xvfb; xdotool, ImageMagick `import` required.
Windows: interactive desktop and Pillow required. No OS clipboard calls.
This records actions/screenshots, not semantic assertions: inspect evidence.
"""
import argparse
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=30).stdout


class Linux:
    def __init__(self, pid):
        self.wid = None
        try:
            windows = run("xdotool", "search", "--onlyvisible", "--pid", str(pid)).split()
            for wid in windows:
                title = run("xdotool", "getwindowname", wid).strip()
                if title.startswith("Telegram"):
                    self.wid = wid
                    break
        except subprocess.CalledProcessError:
            return
        if self.wid is None:
            return
        run("xdotool", "windowfocus", "--sync", self.wid)
        if run("xdotool", "getwindowfocus").strip() != self.wid:
            raise RuntimeError("sample window is not focused")
        values = dict(line.split("=", 1) for line in run("xdotool", "getwindowgeometry", "--shell", self.wid).splitlines())
        self.size = (int(values["WIDTH"]), int(values["HEIGHT"]))

    def move(self, p):
        run("xdotool", "mousemove", "--sync", "--window", self.wid, *map(str, p))

    def button(self, down):
        run("xdotool", "mousedown" if down else "mouseup", "1")

    def key(self, key):
        run("xdotool", "key", key)

    def type(self, token):
        run("xdotool", "type", "--clearmodifiers", token)

    def shot(self, path):
        run("import", "-window", self.wid, "-depth", "8", f"png24:{path}")


class Windows:
    def __init__(self, pid):
        import ctypes
        from ctypes import wintypes as w
        self.user32 = u = ctypes.windll.user32
        self.wid = None
        try:
            u.SetProcessDPIAware()
        except AttributeError:
            pass
        callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.SetForegroundWindow.argtypes = [w.HWND]
        u.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.ClientToScreen.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]

        def visit(hwnd, _):
            owner = w.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value != pid or not u.IsWindowVisible(hwnd):
                return True
            title = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, title, 256)
            if title.value.startswith("Telegram"):
                self.wid = hwnd
                return False
            return True

        u.EnumWindows(callback_type(visit), 0)
        if self.wid is None:
            return
        u.SetForegroundWindow(self.wid)
        time.sleep(.3)
        if u.GetForegroundWindow() != self.wid:
            raise RuntimeError("sample window is not focused; requires an interactive desktop")
        rect, origin = w.RECT(), w.POINT(0, 0)
        if not u.GetClientRect(self.wid, ctypes.byref(rect)) or not u.ClientToScreen(self.wid, ctypes.byref(origin)):
            raise RuntimeError("unable to get sample client bounds")
        self.origin, self.size = (origin.x, origin.y), (rect.right, rect.bottom)

    def move(self, p):
        if not self.user32.SetCursorPos(self.origin[0] + p[0], self.origin[1] + p[1]):
            raise RuntimeError("cannot move cursor")

    def button(self, down):
        self.user32.mouse_event(0x0002 if down else 0x0004, 0, 0, 0, 0)

    def _code(self, code, release=False):
        self.user32.keybd_event(code, 0, 2 if release else 0, 0)
        time.sleep(.03)

    def key(self, key):
        control = key.startswith("ctrl+")
        code = {"a": 0x41, "z": 0x5A, "Escape": 0x1B}[key.removeprefix("ctrl+")]
        if control:
            self._code(0x11)
        try:
            self._code(code)
            self._code(code, True)
        finally:
            if control:
                self._code(0x11, True)

    def type(self, token):
        for c in token:
            code = ord(c.upper())
            self._code(code)
            self._code(code, True)

    def shot(self, path):
        from PIL import ImageGrab
        x, y = self.origin
        w, h = self.size
        ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).save(path)


def point(value, size):
    if not isinstance(value, list) or len(value) != 2 or not all(type(n) is int for n in value):
        raise ValueError("point must be two integer client coordinates")
    if not 3 <= value[0] < size[0] - 3 or not 3 <= value[1] < size[1] - 3:
        raise ValueError("point is outside sample window")
    return tuple(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("out", type=Path, help="new path; refuses existing output/sample data")
    parser.add_argument("--coordinates", type=Path, help="JSON with source, dragStart, lift, target (client pixels)")
    parser.add_argument("--direction", choices=("field-to-editor", "editor-to-field"), default="field-to-editor")
    parser.add_argument("--cancel", action="store_true", help="press Escape instead of committing drop")
    args = parser.parse_args()
    if not args.program.is_file() or args.program.name not in ("Telegram", "Telegram.exe"):
        parser.error("expected full Telegram executable")
    if args.out.exists():
        parser.error("use a fresh output directory")
    args.out.mkdir(parents=True)
    root, fixtures = args.out.resolve() / "sample-profile", args.out.resolve() / "empty-fixtures"
    root.mkdir()
    fixtures.mkdir()
    desktop = {"Linux": Linux, "Windows": Windows}.get(platform.system())
    if desktop is None:
        parser.error("supported only on Linux and Windows")
    if desktop is Linux and not os.getenv("DISPLAY"):
        parser.error("need private X server DISPLAY")
    with (args.out / "app.log").open("wb") as log:
        process = subprocess.Popen([str(args.program.resolve()), "--root", str(root), "--sample", str(fixtures), "--open", "chat.screen", "--peer", "7770002", "--day", "--size", "1200x780"], cwd=args.program.resolve().parent, stdout=log, stderr=subprocess.STDOUT)
        dev, held = None, False
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"app exited: {process.returncode}")
                dev = desktop(process.pid)
                if dev.wid is not None:
                    break
                time.sleep(1)
            else:
                raise RuntimeError("no visible Telegram window")
            # Only capture after the app itself confirms the offline sample account.
            seed_deadline = time.monotonic() + 75
            while time.monotonic() < seed_deadline:
                if process.poll() is not None:
                    raise RuntimeError("sample app exited before the offline seed")
                if "OfflineAccountSeed: switched to the offline account" in (args.out / "app.log").read_text(errors="replace"):
                    break
                time.sleep(1)
            else:
                raise RuntimeError("offline sample seed was not confirmed; no screenshot")
            time.sleep(8)  # settle layout; the screenshot still needs independent inspection
            dev = desktop(process.pid)
            if dev.wid is None:
                raise RuntimeError("no visible sample window after seed")
            dev.shot(args.out / "00-initial.png")
            print(f"PID {process.pid}, sample window {dev.wid}, client {dev.size}")
            if args.coordinates is None:
                print("Discovery screenshot captured; no interaction performed")
                return
            raw = json.loads(args.coordinates.read_text())
            if tuple(raw["size"]) != dev.size:
                raise RuntimeError("window size differs from discovery; no interaction performed")
            source, start, lift, target = (point(raw[name], dev.size) for name in ("source", "dragStart", "lift", "target"))
            if abs(lift[0] - start[0]) + abs(lift[1] - start[1]) < 10:
                raise RuntimeError("first drag movement must clearly exceed threshold")
            token = {"field-to-editor": "loomfieldtoken", "editor-to-field": "loomeditortoken"}[args.direction]
            dev.move(source)
            dev.button(True)
            dev.button(False)
            dev.type(token)
            dev.key("ctrl+a")
            time.sleep(.8)
            dev.shot(args.out / "01-selected.png")
            dev.move(start)
            dev.button(True)
            held = True
            dev.move(lift)
            time.sleep(.4)
            for k in range(1, 13):
                at = tuple(a + round((b - a) * k / 12) for a, b in zip(lift, target))
                dev.move(at)
                time.sleep(.08)
            time.sleep(.5)
            dev.shot(args.out / "02-hover.png")
            if args.cancel:
                dev.key("Escape")
            dev.button(False)
            held = False
            time.sleep(.8)
            dev.shot(args.out / "03-release.png")
            if not args.cancel:
                dev.key("ctrl+z")
                time.sleep(.8)
                dev.shot(args.out / "04-undo.png")
            print("Recorded pointer steps and sample screenshots; inspect source/target text, hover and undo. No pass asserted.")
        finally:
            if held and dev is not None:
                dev.button(False)
            # Worker has a fresh offline profile solely for this test, not a real account.
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()
