"""Keep the desktop browser outside the elevated EasyDesk process."""
import ctypes
import os
import subprocess
import time

import pythoncom
from win32com.client import Dispatch, VARIANT
from win32com.shell import shell, shellcon
import win32con
import win32gui
import win32ts


def _open_browser(executable, arguments):
    windows = Dispatch("Shell.Application").Windows()
    hwnd = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    desktop = windows.FindWindowSW(0, pythoncom.Empty, shellcon.SWC_DESKTOP, hwnd,
                                   shellcon.SWFO_NEEDDISPATCH)
    provider = desktop._oleobj_.QueryInterface(pythoncom.IID_IServiceProvider)
    browser = provider.QueryService(shell.SID_STopLevelBrowser, shell.IID_IShellBrowser)
    view = browser.QueryActiveShellView()
    folder = Dispatch(view.GetItemObject(shellcon.SVGIO_BACKGROUND, pythoncom.IID_IDispatch))
    folder.Application.ShellExecute(executable, subprocess.list2cmdline(arguments),
                                    "", "open", win32con.SW_SHOWNORMAL)


def open_as_desktop_user(executable, arguments):
    # Ask the shell hosting the desktop. A new Shell.Application can inherit elevation.
    ole = ctypes.windll.ole32
    result = ole.CoInitialize(None)
    if result < 0 and result != -2147417850:  # RPC_E_CHANGED_MODE: already initialized as MTA.
        raise OSError("无法初始化 Windows 桌面")
    try:
        _open_browser(executable, arguments)
    finally:
        if result >= 0:
            ole.CoUninitialize()


def confirm(title, message):
    # Elevated actions require a local decision outside the browser. Default to No.
    answer = win32ts.WTSSendMessage(
        win32ts.WTS_CURRENT_SERVER_HANDLE, win32ts.ProcessIdToSessionId(os.getpid()),
        "EasyDesk · " + title, message,
        win32con.MB_YESNO | win32con.MB_DEFBUTTON2 | win32con.MB_ICONWARNING, 30, True,
    )
    return answer == win32con.IDYES


def choose_access(label, active):
    """The trust decision is made on the host, outside the web dashboard."""
    c = win32con
    style = c.WS_POPUP | c.WS_CAPTION | c.WS_SYSMENU | c.DS_MODALFRAME | c.DS_CENTER | c.DS_SETFONT
    text = c.WS_VISIBLE | c.WS_CHILD
    button = text | c.WS_TABSTOP
    dialog = [
        ["EasyDesk · 管理员桌面", (0, 0, 309, 132), style, c.WS_EX_TOPMOST, (10, "Microsoft YaHei UI")],
        ["Static", "请核对控制端的设备校验码     " + label, -1, (12, 10, 285, 18), text],
        ["Static", "信任后，这台设备可在电脑解锁时连接并控制管理员窗口，无需再次确认。关闭「无人值守」即可撤销授权。", -1,
         (12, 33, 285, 41), text],
        ["Static", "校验码不一致或并非本人操作时，请拒绝。", -1, (12, 77, 285, 16), text],
        ["Button", "拒绝", c.IDCANCEL, (12, 99, 60, 22), button | c.BS_DEFPUSHBUTTON],
        ["Button", "仅允许本次", c.IDOK, (80, 99, 84, 22), button],
        ["Button", "信任此设备并连接", c.IDYES, (172, 99, 125, 22), button],
    ]
    deadline = time.monotonic() + 30

    def handle(hwnd, msg, wparam, lparam):
        if msg == c.WM_INITDIALOG:
            if not ctypes.windll.user32.SetTimer(ctypes.c_void_p(hwnd), 1, 300, None):
                win32gui.EndDialog(hwnd, c.IDCANCEL)
            return True
        if msg == c.WM_COMMAND:
            result = wparam & 0xffff
        elif msg == c.WM_CLOSE or (msg == c.WM_TIMER and (time.monotonic() >= deadline or not active())):
            result = c.IDCANCEL
        else:
            return False
        win32gui.EndDialog(hwnd, result)
        return True

    answer = win32gui.DialogBoxIndirect(0, dialog, 0, handle)
    return {c.IDYES: "trust", c.IDOK: "once"}.get(answer, "deny")
