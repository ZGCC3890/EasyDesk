"""Current user's opt-in background launch. Does not start a session or change lock policy."""
import subprocess
import sys


def startup(enabled=None):
    if enabled is not None and type(enabled) is not bool:
        raise ValueError("启动设置无效")
    if sys.platform == "win32":
        if not getattr(sys, "frozen", False):
            return None
        from startup_windows import login_task

        return login_task(enabled)
    args = ["systemctl", "--user"]
    op = "is-enabled" if enabled is None else ("enable" if enabled else "disable")
    try:
        result = subprocess.run([*args, op, "easydesk.service"], capture_output=True, text=True, timeout=6)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise OSError("无法访问用户启动服务") from exc
    if enabled is None:
        return {"enabled": True, "disabled": False}.get(result.stdout.strip())
    if result.returncode:
        raise OSError("更新登录自启失败")
    return enabled
