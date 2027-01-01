"""Keep the desktop browser outside the elevated EasyDesk process."""
import ctypes
import os
import subprocess

import pythoncom
from win32com.client import Dispatch, VARIANT
from win32com.shell import shell, shellcon
import win32con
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
