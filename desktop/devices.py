"""OS integration. All input is scoped to an authenticated, unlocked session."""

import ctypes as c
import math
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from keyboard_layout import Keyboard as KeyState, KeyLayers

WIN = sys.platform == "win32"


class InputRejected(OSError):
    """The OS did not accept an event. No assumption about the target application."""

    def __str__(self):
        return rejection_reason() if WIN else "系统未接受远程输入"


if WIN:
    from ctypes import wintypes as w

    user = c.WinDLL("user32")
    user.SetProcessDPIAware()
    user.GetAncestor.argtypes = [w.HWND, w.UINT]
    user.GetAncestor.restype = w.HWND
    user.SetWindowDisplayAffinity.argtypes = [w.HWND, w.DWORD]
    user.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
    user.GetWindowLongW.argtypes = [w.HWND, c.c_int]
    user.SetWindowLongW.argtypes = [w.HWND, c.c_int, w.LONG]
    user.SetLayeredWindowAttributes.argtypes = [w.HWND, w.DWORD, c.c_ubyte, w.DWORD]
    user.OpenInputDesktop.restype = w.HANDLE
    user.CloseDesktop.argtypes = [w.HANDLE]
    user.GetUserObjectInformationW.argtypes = [
        w.HANDLE,
        c.c_int,
        c.c_void_p,
        w.DWORD,
        c.POINTER(w.DWORD),
    ]

    class Keyboard(c.Structure):
        _fields_ = [
            ("vk", w.WORD),
            ("scan", w.WORD),
            ("flags", w.DWORD),
            ("time", w.DWORD),
            ("info", c.c_size_t),
        ]

    class Mouse(c.Structure):
        _fields_ = [
            ("x", w.LONG),
            ("y", w.LONG),
            ("data", w.DWORD),
            ("flags", w.DWORD),
            ("time", w.DWORD),
            ("info", c.c_size_t),
        ]

    class Data(c.Union):
        _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]

    class Input(c.Structure):
        _fields_ = [("type", w.DWORD), ("data", Data)]

    MOVE, VIRTUAL_DESK, ABSOLUTE = 0x0001, 0x4000, 0x8000
    user.SendInput.argtypes = [w.UINT, c.POINTER(Input), c.c_int]
    user.SendInput.restype = w.UINT
    user.GetForegroundWindow.restype = w.HWND
    user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
    kernel, security = c.WinDLL("kernel32"), c.WinDLL("advapi32")
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    security.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, c.POINTER(w.HANDLE)]
    security.GetTokenInformation.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.POINTER(w.DWORD)]
    security.GetSidSubAuthorityCount.argtypes = [c.c_void_p]
    security.GetSidSubAuthorityCount.restype = c.POINTER(c.c_ubyte)
    security.GetSidSubAuthority.argtypes = [c.c_void_p, w.DWORD]
    security.GetSidSubAuthority.restype = c.POINTER(w.DWORD)

    def integrity(pid):
        process = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not process:
            return None
        token = w.HANDLE()
        try:
            if not security.OpenProcessToken(process, 8, c.byref(token)):  # TOKEN_QUERY
                return None
            size = w.DWORD()
            security.GetTokenInformation(token, 25, None, 0, c.byref(size))  # TokenIntegrityLevel
            if not size.value:
                return None
            label = c.create_string_buffer(size.value)
            if not security.GetTokenInformation(token, 25, label, size, c.byref(size)):
                return None
            sid = c.c_void_p.from_buffer(label)
            count = security.GetSidSubAuthorityCount(sid)[0]
            return security.GetSidSubAuthority(sid, count - 1)[0] if count else None
        finally:
            if token:
                kernel.CloseHandle(token)
            kernel.CloseHandle(process)

    def rejection_reason():
        # SendInput cannot tell whether UIPI caused a denial. Compare only on failure.
        pid = w.DWORD()
        hwnd = user.GetForegroundWindow()
        if hwnd and user.GetWindowThreadProcessId(hwnd, c.byref(pid)):
            target, ours = integrity(pid.value), integrity(os.getpid())
            if target is not None and ours is not None and target > ours:
                return "前台窗口权限高于 EasyDesk，请用普通权限运行目标应用"
        return "Windows 未接受远程输入，请检查前台窗口和输入权限"

    def absolute_axis(pixel, origin, size):
        if size < 1:
            raise InputRejected()
        # Aim at the nearest representable centre, even on very wide virtual desktops.
        return min(65535, max(0, ((pixel - origin) * 65536 + 32768 + size // 2) // size))

    def inject(value):
        item = Input(int(isinstance(value, Keyboard)), Data())
        if item.type:
            item.data.keyboard = value
        else:
            item.data.mouse = value
        if user.SendInput(1, c.byref(item), c.sizeof(item)) != 1:
            raise InputRejected()

else:
    from Xlib import X, display
    from Xlib.ext import xtest


def unlocked():
    if WIN:
        handle = user.OpenInputDesktop(0, False, 1)
        if not handle:
            return False
        try:
            name = c.create_unicode_buffer(128)
            used = w.DWORD()
            return bool(
                user.GetUserObjectInformationW(handle, 2, name, c.sizeof(name), c.byref(used))
                and name.value.lower() == "default"
            )
        finally:
            user.CloseDesktop(handle)
    sid = os.environ.get("XDG_SESSION_ID", "auto")
    result = subprocess.run(
        ["loginctl", "show-session", sid, "-p", "LockedHint", "-p", "Active"],
        capture_output=True,
        text=True,
        timeout=2,
    )
    return {"LockedHint=no", "Active=yes"} <= set(result.stdout.splitlines())


class Controls:
    def __init__(self):
        home = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".config")) / "EasyDesk"
        self.keyboard = KeyLayers.load(KeyState(self.inject_key), home / "shortcuts.json")
        self.scroll = [0.0, 0.0]
        self.fraction = [0.0, 0.0]
        self.buttons = set()
        self.interrupted = False
        self.accepted = [0, 0]
        self.rejected = 0
        if not WIN:
            self.d = display.Display()
            self.root = self.d.screen().root

    def handle(self, op, m, box):
        if self.interrupted:
            self.release()
            if self.interrupted:
                raise InputRejected()
        if op == "key":
            self.keyboard.event(m["n"], m["phase"])
        elif op == "text":
            self.text(m["text"])
        elif op == "move":
            if box:
                self.move(box, m["x"], m["y"])
        elif op == "relative" and WIN:
            if box:
                self.relative(box, m.get("dx"), m.get("dy"))
        elif op == "button":
            self.button(m["n"], m["down"])
        elif op == "wheel":
            self.wheel(m["delta"], m.get("horizontal", False))
        else:
            raise ValueError("未知输入类型")

    def submit(self, value):
        try:
            inject(value)
        except InputRejected:
            self.interrupted = True
            self.rejected += 1
            raise
        self.accepted[int(isinstance(value, Mouse))] += 1

    def inject_key(self, entry, phase):
        if WIN:
            win = entry["win"]
            flags = (8 if "scan" in win else 0) | int(win.get("extended", False))
            self.submit(Keyboard(win.get("vk", 0), win.get("scan", 0), flags | (2 if phase == "up" else 0)))
        else:
            action = X.KeyRelease if phase == "up" else X.KeyPress
            xtest.fake_input(self.d, action, entry["id"] + 8)
            self.d.flush()

    def text(self, s):
        if len(s) > 2048:
            raise ValueError("文本过长")
        if WIN:
            raw = s.encode("utf-16-le")
            for i in range(0, len(raw), 2):
                for flag in (4, 6):
                    self.submit(Keyboard(0, int.from_bytes(raw[i : i + 2], "little"), flag))
        else:
            # Gtk hands the clipboard to the session clipboard manager.
            subprocess.run(
                [
                    "/usr/bin/python3",
                    "-c",
                    'import sys,gi;gi.require_version("Gtk","3.0");from gi.repository import Gtk,Gdk;'
                    "b=Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD);b.set_text(sys.stdin.read(),-1);b.store()",
                ],
                input=s,
                text=True,
                check=True,
                timeout=3,
            )
            self.keyboard.chord("ControlLeft", "KeyV")

    def pointer(self, box):
        x, y = self.position()
        return [(x - box["left"]) / box["width"], (y - box["top"]) / box["height"]]

    def position(self):
        if WIN:
            p = w.POINT()
            user.GetCursorPos(c.byref(p))
            return p.x, p.y
        q = self.root.query_pointer()
        return q.root_x, q.root_y

    def move(self, box, x, y):
        a, b = [
            round(box[o] + (box[size] - 1) * min(1, max(0, z)))
            for o, size, z in [("left", "width", x), ("top", "height", y)]
        ]
        if WIN:
            left, top, width, height = (user.GetSystemMetrics(i) for i in range(76, 80))
            x = absolute_axis(a, left, width)
            y = absolute_axis(b, top, height)
            self.submit(Mouse(x, y, 0, MOVE | ABSOLUTE | VIRTUAL_DESK))
        else:
            xtest.fake_input(self.d, X.MotionNotify, x=a, y=b)
            self.d.flush()

    def relative(self, box, dx, dy):
        delta = (dx, dy)
        if not all(type(v) in (float, int) and -1 <= v <= 1 for v in delta):
            raise ValueError("无效鼠标位移")
        pixels = [delta[i] * box[axis] + self.fraction[i] for i, axis in enumerate(("width", "height"))]
        x, y = (math.trunc(v) for v in pixels)
        if x or y:
            self.submit(Mouse(x, y, 0, MOVE))
        self.fraction[:] = [pixels[0] - x, pixels[1] - y]

    def button(self, n, down):
        if n not in (0, 1, 2) or type(down) is not bool:
            return
        if WIN:
            self.submit(Mouse(0, 0, 0, (2, 32, 8)[n] << int(not down)))
        else:
            xtest.fake_input(self.d, X.ButtonPress if down else X.ButtonRelease, n + 1)
            self.d.flush()
        (self.buttons.add if down else self.buttons.discard)(n)

    def wheel(self, delta, horizontal):
        axis = int(bool(horizontal))
        self.scroll[axis] += max(-12.0, min(12.0, float(delta)))
        units = 120 if WIN else 1
        delta = int(round(self.scroll[axis] * units, 6))
        self.scroll[axis] -= delta / units
        if not delta:
            return
        if WIN:
            self.submit(Mouse(0, 0, delta, 4096 if horizontal else 2048))
        else:
            button = (7 if delta > 0 else 6) if horizontal else (4 if delta > 0 else 5)
            for _ in range(abs(delta)):
                for action in (X.ButtonPress, X.ButtonRelease):
                    xtest.fake_input(self.d, action, button)
            self.d.flush()

    def release(self):
        # A rejected key-up stays held until it can be released on the interactive desktop.
        self.interrupted = False
        self.scroll[:] = [0.0, 0.0]
        self.fraction[:] = [0.0, 0.0]
        self.keyboard.release()
        for n in list(self.buttons):
            try:
                self.button(n, False)
            except OSError:
                pass

    def close(self):
        self.release()
        if not WIN:
            self.d.close()


class Privacy:
    def __init__(self):
        self.restore = []
        self.finish = threading.Event()
        self.thread = None

    def enable(self):
        if self.restore or self.thread:
            return
        if WIN:
            self.finish.clear()
            ready = threading.Event()
            self.error = None

            def shade():
                ui = None
                try:
                    import tkinter as tk

                    if sys.getwindowsversion().build < 19041:
                        raise OSError("需 Windows 10 2004 及以上")
                    ui = tk.Tk()
                    ui.withdraw()
                    ui.overrideredirect(True)
                    ui.configure(bg="black")
                    ui.attributes("-topmost", True)
                    ui.update_idletasks()
                    hwnd = user.GetAncestor(ui.winfo_id(), 2)
                    if not hwnd:
                        raise OSError("无法获取黑屏窗口")
                    style = user.GetWindowLongW(hwnd, -20)
                    user.SetWindowLongW(hwnd, -20, style | 0x080800A0)
                    if not user.SetLayeredWindowAttributes(hwnd, 0, 255, 2):
                        raise OSError("无法创建黑屏遮罩")
                    if not user.SetWindowDisplayAffinity(hwnd, 0x11):
                        raise OSError("系统无法从远程画面中排除黑屏遮罩")
                    x, y, width, height = (user.GetSystemMetrics(i) for i in range(76, 80))
                    ui.geometry(f"{width}x{height}+0+0")
                    ui.deiconify()
                    if not user.SetWindowPos(hwnd, -1, x, y, width, height, 0x50):
                        raise OSError("无法覆盖本机显示器")
                    ui.update()
                    ready.set()
                    while not self.finish.wait(0.08):
                        ui.update()
                except Exception as exc:
                    self.error = str(exc)
                finally:
                    if ui:
                        ui.destroy()
                    ready.set()

            self.thread = threading.Thread(target=shade, daemon=True)
            self.thread.start()
            if not ready.wait(4) or self.error:
                self.disable()
                raise OSError(self.error or "隐私层启动超时")
        else:
            details = subprocess.check_output(["xrandr", "--verbose"], text=True, timeout=3)
            for part in re.split(r"(?m)^(?=\S)", details):
                match = re.search(r"Brightness:\s*([\d.]+)", part)
                if " connected " in part and match:
                    self.restore.extend(["--output", part.split()[0], "--brightness", match[1]])
            if not self.restore:
                raise OSError("没有可调亮度的显示器")
            dark = self.restore.copy()
            dark[3::4] = ["0"] * (len(dark) // 4)
            # A separate process also restores outputs if the main process crashes.
            self.guard = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    'import sys,subprocess;sys.stdin.read();subprocess.run(["xrandr", *sys.argv[1:]],check=True)',
                    *self.restore,
                ],
                stdin=subprocess.PIPE,
            )
            try:
                subprocess.run(["xrandr", *dark], check=True, timeout=3)
            except Exception:
                self.disable()
                raise

    def disable(self):
        if self.thread:
            self.finish.set()
            self.thread.join(3)
            self.thread = None
        if self.restore:
            self.guard.stdin.close()
            self.restore.clear()
            if self.guard.wait(5):
                raise OSError("请检查亮度恢复")


def power(action):
    if action not in ("off", "reboot"):
        raise ValueError("未知操作")
    args = (
        ["shutdown.exe", "/s" if action == "off" else "/r", "/t", "0"]
        if WIN
        else ["systemctl", "poweroff" if action == "off" else "reboot"]
    )
    subprocess.run(args, check=True, timeout=5)
