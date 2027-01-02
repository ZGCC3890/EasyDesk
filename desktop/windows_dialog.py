"""EasyDesk dialogs. Keep consent in native controls owned by the local process."""
import ctypes as ct
from ctypes import wintypes as wt
import math
from pathlib import Path
import re
import sys
import time

from PIL import Image, ImageDraw, ImageWin
import win32api
import win32con as c
import win32gui as gui

from keyboard_layout import ASSETS


# Use the same palette as the dashboard, without loading any web content here.
COLORS = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6});",
                         (ASSETS / "ui.css").read_text(encoding="utf-8")))
ICON = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "EasyDesk.ico"
HEADER, MESSAGE, CODE, CLOCK, CLOSE = range(100, 105)
CANCEL, ONCE, ACCEPT = c.IDCANCEL, 110, 111
TIMEOUT = 30
USER = ct.windll.user32


class DrawItem(ct.Structure):
    _fields_ = [
        ("kind", wt.UINT), ("id", wt.UINT), ("index", wt.UINT), ("action", wt.UINT), ("state", wt.UINT),
        ("hwnd", wt.HWND), ("dc", wt.HDC), ("rect", wt.RECT), ("data", ct.c_size_t),
    ]


def text(dc, rect, value, size, color, bold=False, align=c.DT_LEFT, face="Microsoft YaHei UI"):
    font = gui.LOGFONT()
    font.lfFaceName, font.lfHeight = face, -size
    font.lfWeight = 700 if bold else 400
    handle = gui.CreateFontIndirect(font)
    old = gui.SelectObject(dc, handle)
    try:
        gui.SetBkMode(dc, c.TRANSPARENT)
        gui.SetTextColor(dc, win32api.RGB(*bytes.fromhex(color[1:])))
        gui.DrawTextW(dc, value, -1, rect, c.DT_SINGLELINE | c.DT_VCENTER | c.DT_NOPREFIX | align)
    finally:
        gui.SelectObject(dc, old)
        gui.DeleteObject(handle)


def paint(dc, width, height, draw):
    """Antialias the small rounded surfaces; leave text rasterization to Windows."""
    image = Image.new("RGB", (width * 3, height * 3), "white")
    draw(ImageDraw.Draw(image), width * 3, height * 3)
    ImageWin.Dib(image.resize((width, height), Image.Resampling.LANCZOS)).draw(dc, (0, 0, width, height))


class Prompt:
    def __init__(self, title, message, buttons, *, code=None, active=None, timed=True, request=False):
        self.title, self.code, self.request = title, code, request
        self.buttons = dict(buttons)
        self.active, self.timed = active, timed
        self.seconds = TIMEOUT
        self.hover = None
        self.width = 480 if code else 448
        self.height = 186 + 24 * len(message.splitlines()) + (110 if code else 0)
        self.subtitle = "EasyDesk · 管理员桌面" if request else "EasyDesk"
        self.controls = {
            HEADER: (self.subtitle + "   " + title, (24, 22, self.width - 168, 52)),
            MESSAGE: (message, (26, 92 + (110 if code else 0), self.width - 52, 24 * len(message.splitlines()))),
        }
        if code:
            self.controls[CODE] = ("设备校验码  " + code, (24, 92, self.width - 48, 94))
        if timed:
            self.controls[CLOCK] = ("剩余确认时间", (self.width - 138, 29, 76, 34))
        x = 20
        sizes = {1: (408,), 2: (165, 239), 3: (96, 139, 197)}[len(buttons)]
        for (key, label), width in zip(buttons, sizes):
            self.controls[key] = label, (x, self.height - 72, width, 52)
            x += width + 4
        self.controls[CLOSE] = "关闭", (self.width - 55, 27, 38, 38)
        self.buttons[CLOSE] = "关闭"

    def show(self):
        style = c.WS_POPUP | c.WS_CLIPCHILDREN | c.DS_CENTER
        dlg = [["EasyDesk · " + self.title, (0, 0, 1, 1), style, c.WS_EX_TOPMOST | c.WS_EX_APPWINDOW]]
        for key, (label, _) in self.controls.items():
            is_button = key in self.buttons
            item = c.WS_CHILD | c.WS_VISIBLE
            item |= c.WS_TABSTOP | c.BS_OWNERDRAW if is_button else c.SS_OWNERDRAW
            dlg.append(["Button" if is_button else "Static", label, key, (0, 0, 1, 1), item])
        self.icon = gui.LoadImage(0, str(ICON), c.IMAGE_ICON, 0, 0, c.LR_LOADFROMFILE | c.LR_DEFAULTSIZE)
        self.deadline = time.monotonic() + TIMEOUT
        try:
            return gui.DialogBoxIndirect(0, dlg, 0, self.handle)
        finally:
            gui.DestroyIcon(self.icon)

    def layout(self, hwnd):
        monitor = win32api.MonitorFromWindow(hwnd, c.MONITOR_DEFAULTTONEAREST)
        left, top, right, bottom = win32api.GetMonitorInfo(monitor)["Work"]
        dpi = USER.GetDpiForWindow(ct.c_void_p(hwnd)) if hasattr(USER, "GetDpiForWindow") else 96
        self.scale = min(dpi / 96, (right - left) / self.width, (bottom - top) / self.height)
        px = self.px
        w, h = px(self.width), px(self.height)
        gui.SetWindowPos(hwnd, c.HWND_TOPMOST, (right + left - w) // 2, (bottom + top - h) // 2, w, h, 0)
        region = gui.CreateRoundRectRgn(0, 0, w + 1, h + 1, px(38), px(38))
        gui.SetWindowRgn(hwnd, region, True)
        region.Detach()  # the OS owns the region after SetWindowRgn
        gui.SendMessage(hwnd, c.WM_SETICON, c.ICON_BIG, self.icon)
        for key, (_, rect) in self.controls.items():
            gui.SetWindowPos(gui.GetDlgItem(hwnd, key), 0, *map(px, rect), c.SWP_NOZORDER | c.SWP_NOACTIVATE)

    def px(self, value):
        return round(value * self.scale)

    def draw(self, item):
        key, dc = item.id, item.dc
        label, _ = self.controls[key]
        w, h = item.rect.right, item.rect.bottom
        px = self.px
        color = COLORS
        if key == HEADER:
            gui.FillRect(dc, (0, 0, w, h), gui.GetStockObject(c.WHITE_BRUSH))
            with Image.open(ICON) as logo:
                icon = logo.convert("RGBA").resize((px(46), px(46)), Image.Resampling.LANCZOS)
            bg = Image.new("RGB", icon.size, "white")
            bg.paste(icon, mask=icon.getchannel("A"))
            ImageWin.Dib(bg).draw(dc, (0, px(3), px(46), px(49)))
            text(dc, (px(60), 0, w, px(20)), self.subtitle, px(13), color["muted"])
            text(dc, (px(59), px(20), w, h), self.title, px(21), color["ink"], True)
        elif key == MESSAGE:
            gui.FillRect(dc, (0, 0, w, h), gui.GetStockObject(c.WHITE_BRUSH))
            for i, line in enumerate(label.splitlines()):
                text(dc, (0, px(i * 24), w, px((i + 1) * 24)), line, px(14), color["body"])
        elif key == CODE:
            paint(dc, w, h, lambda d, x, y: d.rounded_rectangle((0, 0, x-1, y-1), px(42), color["tint"]))
            text(dc, (0, px(10), w, px(36)), "请核对两端的设备校验码", px(13), color["deep"], align=c.DT_CENTER)
            text(dc, (0, px(34), w, px(80)), self.code, px(31), color["deep"], True, c.DT_CENTER, "Consolas")
        elif key == CLOCK:
            def clock(d, x, y):
                ring = (px(12), px(27), px(60), px(75))
                d.ellipse(ring, outline=color["line"], width=px(6))
                d.arc(ring, -90, -90 + self.seconds * 360 / TIMEOUT, fill=color["accent"], width=px(6))
                d.line((px(36), px(37), px(36), px(51), px(45), px(56)), color["deep"], width=px(4))
            paint(dc, w, h, clock)
            text(dc, (px(27), 0, w, h), f"{self.seconds} 秒", px(13), color["muted"])
        else:
            focus = item.state & c.ODS_FOCUS and not item.state & 0x100  # ODS_NOFOCUSRECT
            hot = item.hwnd == self.hover or item.state & c.ODS_SELECTED
            fill, ink = color["hover" if hot else "button"], color["body"]
            if key == ACCEPT:
                fill, ink = color["deep" if hot else "accent"], "#ffffff"
            elif key == CANCEL and self.request:
                fill, ink = color["danger-hover" if hot else "danger-bg"], color["danger"]
            elif key == CLOSE:
                fill = color["paper"] if hot else "white"

            def button(d, x, y):
                p = px(12)
                if focus:
                    d.rounded_rectangle((1, 1, x-2, y-2), px(42), outline=color["focus"], width=px(6))
                d.rounded_rectangle((p, p, x-p-1, y-p-1), px(30), fill)
                if key == CLOSE:
                    r = px(15)
                    for sign in (-1, 1):
                        d.line((x//2-r, y//2-sign*r, x//2+r, y//2+sign*r), fill=color["muted"], width=px(5))
            paint(dc, w, h, button)
            if key != CLOSE:
                text(dc, (0, 0, w, h), label, px(14), ink, align=c.DT_CENTER)

    def expired(self):
        return ((self.timed and time.monotonic() >= self.deadline)
                or (self.active is not None and not self.active()))

    def handle(self, hwnd, msg, wparam, lparam):
        if msg == c.WM_INITDIALOG:
            self.layout(hwnd)
            gui.SendMessage(hwnd, c.DM_SETDEFID, CANCEL, 0)
            if not USER.SetTimer(ct.c_void_p(hwnd), 1, 100, None):
                gui.EndDialog(hwnd, CANCEL)
            return True
        if msg == c.WM_ERASEBKGND:
            w, h = self.px(self.width), self.px(self.height)
            paint(wparam, w, h, lambda d, x, y: d.rounded_rectangle(
                (0, 0, x-1, y-1), self.px(57), outline=COLORS["line"], width=self.px(3)))
            return True
        if msg == c.WM_DRAWITEM:
            self.draw(DrawItem.from_address(lparam))
            return True
        if msg == c.WM_LBUTTONDOWN and (lparam >> 16) < self.px(78):
            gui.SendMessage(hwnd, c.WM_NCLBUTTONDOWN, c.HTCAPTION, win32api.MAKELONG(*gui.GetCursorPos()))
            return True
        if msg == c.WM_SETCURSOR and wparam != hwnd and gui.GetDlgCtrlID(wparam) in self.buttons:
            gui.SetCursor(gui.LoadCursor(0, c.IDC_HAND))
            return True
        if msg == c.WM_TIMER:
            if self.expired():
                gui.EndDialog(hwnd, CANCEL)
                return True
            seconds = math.ceil(self.deadline - time.monotonic())
            if self.timed and self.seconds != seconds:
                self.seconds = seconds
                gui.InvalidateRect(gui.GetDlgItem(hwnd, CLOCK), None, False)
            pointer = gui.WindowFromPoint(gui.GetCursorPos())
            if self.hover != pointer:
                for key in self.buttons:
                    child = gui.GetDlgItem(hwnd, key)
                    if child in (pointer, self.hover):
                        gui.InvalidateRect(child, None, False)
                self.hover = pointer
            return True
        if msg == c.WM_CLOSE:
            gui.EndDialog(hwnd, CANCEL)
            return True
        if msg == c.WM_COMMAND:
            key = wparam & 0xffff
            if key in self.buttons and wparam >> 16 == c.BN_CLICKED:
                gui.EndDialog(hwnd, CANCEL if key == CLOSE or self.expired() else key)
                return True
        return False
