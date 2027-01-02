"""Windows shell integration and local consent prompts."""
import ctypes
import subprocess

import pythoncom
from win32com.client import Dispatch, VARIANT
from win32com.shell import shell, shellcon
import win32con

from windows_dialog import ACCEPT, CANCEL, ONCE, Prompt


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


def confirm(*, active, update=False):
    if update:
        dialog = Prompt(
            "安装应用更新？",
            "EasyDesk 将以管理员权限安装已下载的更新。\n安装完成后，应用会自动重新启动。",
            [(CANCEL, "取消"), (ACCEPT, "安装并重启应用")], active=active,
        )
    else:
        dialog = Prompt(
            "允许本次连接？",
            "已配对的设备请求控制这台电脑，包括管理员窗口。\n断开连接后，本次授权失效。",
            [(CANCEL, "拒绝"), (ACCEPT, "仅允许本次")], active=active, request=True,
        )
    return dialog.show() == ACCEPT


def show_busy():
    Prompt("正在使用普通权限",
           "当前连接或更新尚未结束，EasyDesk 会继续运行。\n请在结束后重新以管理员身份启动。",
           [(CANCEL, "知道了")], timed=False).show()


def choose_access(label, active):
    """The trust decision is made on the host, outside the web dashboard."""
    answer = Prompt(
        "允许这台设备连接？",
        "信任后，这台设备可在电脑解锁时直接控制管理员窗口。\n"
        "关闭「无人值守」即可撤销授权。校验码不符时请拒绝。",
        [(CANCEL, "拒绝"), (ONCE, "仅允许本次"), (ACCEPT, "信任此设备并连接")],
        code=label, active=active, request=True,
    ).show()
    return {ACCEPT: "trust", ONCE: "once"}.get(answer, "deny")
