"""Current user's interactive, elevated Windows logon task."""
import os
import subprocess
import sys
import winreg

import pythoncom
import pywintypes
import win32api
import win32con
import win32event
import win32process
import win32security
import winerror
from win32com.client import Dispatch
from win32com.shell import shell, shellcon


TASK_TRIGGER_LOGON = 9
TASK_ACTION_EXEC = 0
TASK_LOGON_INTERACTIVE_TOKEN = 3
TASK_RUNLEVEL_HIGHEST = 1
TASK_CREATE = 2
TASK_UPDATE = 4
ARGUMENT = "--background"


def _user_sid():
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    sid, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
    return win32security.ConvertSidToStringSid(sid)


def _legacy_run(remove=False):
    path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    access = winreg.KEY_QUERY_VALUE | (winreg.KEY_SET_VALUE if remove else 0)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, access) as key:
            current = winreg.QueryValueEx(key, "EasyDesk")[0]
            if current != subprocess.list2cmdline([sys.executable, ARGUMENT]):
                return False
            if remove:
                winreg.DeleteValue(key, "EasyDesk")
            return True
    except FileNotFoundError:
        return False


def _definition(service, sid):
    task = service.NewTask(0)
    task.Principal.UserId = sid
    task.Principal.LogonType = TASK_LOGON_INTERACTIVE_TOKEN
    task.Principal.RunLevel = TASK_RUNLEVEL_HIGHEST
    task.Triggers.Create(TASK_TRIGGER_LOGON).UserId = sid
    task.Settings.DisallowStartIfOnBatteries = False
    task.Settings.StopIfGoingOnBatteries = False
    task.Settings.ExecutionTimeLimit = "PT0S"
    action = task.Actions.Create(TASK_ACTION_EXEC)
    action.Path = sys.executable
    action.Arguments = ARGUMENT
    action.WorkingDirectory = os.path.dirname(sys.executable)
    return task


def _request_change(enabled, sid):
    try:
        process = shell.ShellExecuteEx(
            fMask=shellcon.SEE_MASK_NOCLOSEPROCESS, lpVerb="runas", lpFile=sys.executable,
            lpParameters=f"--set-startup {int(enabled)} {sid}", nShow=win32con.SW_SHOWNORMAL,
        )["hProcess"]
    except pywintypes.error as exc:
        if exc.winerror == winerror.ERROR_CANCELLED:
            raise OSError("已取消登录自启动设置") from exc
        raise
    try:
        win32event.WaitForSingleObject(process, win32event.INFINITE)
        result = win32process.GetExitCodeProcess(process)
    finally:
        process.Close()
    if result == 2:
        raise OSError("请使用当前登录账户的管理员权限设置自启动")
    if result:
        raise OSError("更新登录自启动任务失败")


def _task(sid, enabled, *, elevated=False):
    service = Dispatch("Schedule.Service")
    service.Connect()
    folder = service.GetFolder("\\")
    name = "EasyDesk-" + sid
    try:
        task = folder.GetTask(name)
    except pythoncom.com_error as exc:
        code = exc.excepinfo[5] if exc.excepinfo else exc.hresult
        if code != winerror.HRESULT_FROM_WIN32(winerror.ERROR_FILE_NOT_FOUND):
            raise
        task = None
    active = False
    if task is not None:
        definition = task.Definition
        actions = definition.Actions
        triggers = definition.Triggers
        if actions.Count != 1 or triggers.Count != 1:
            return None
        action = actions.Item(1)
        trigger = triggers.Item(1)
        if action.Type != TASK_ACTION_EXEC or trigger.Type != TASK_TRIGGER_LOGON:
            return None
        if os.path.normcase(action.Path) != os.path.normcase(sys.executable) or action.Arguments != ARGUMENT:
            return None
        principal = definition.Principal
        active = (task.Enabled and trigger.Enabled and principal.LogonType == TASK_LOGON_INTERACTIVE_TOKEN
                  and principal.RunLevel == TASK_RUNLEVEL_HIGHEST)
    if enabled is None or (enabled and active) or (not enabled and task is None):
        return active
    if not elevated:
        _request_change(enabled, sid)
    elif enabled:
        flags = TASK_CREATE if task is None else TASK_UPDATE
        # The task already names the interactive user. Empty BSTRs are treated as credentials.
        folder.RegisterTaskDefinition(name, _definition(service, sid), flags, pythoncom.Empty,
                                      pythoncom.Empty, TASK_LOGON_INTERACTIVE_TOKEN)
    else:
        folder.DeleteTask(name, 0)
    return enabled


def configure(args):
    """The elevated helper only manages this executable and the requesting account."""
    if len(args) != 2 or args[0] not in ("0", "1") or args[1] != _user_sid():
        return 2
    try:
        return 0 if _task(args[1], args[0] == "1", elevated=True) is not None else 1
    except (pythoncom.com_error, pywintypes.error):
        return 1


def login_task(enabled):
    # Settings requests run on worker threads, where COM isn't initialized.
    pythoncom.CoInitialize()
    try:
        state = _task(_user_sid(), enabled)
        if state is None:
            return None
        if enabled is None:
            return state or _legacy_run()
        _legacy_run(remove=True)
        return state
    except (pythoncom.com_error, pywintypes.error) as exc:
        raise OSError("无法访问 Windows 登录自启动任务") from exc
    finally:
        pythoncom.CoUninitialize()
