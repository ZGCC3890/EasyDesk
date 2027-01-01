"""Update only from the stable release of this repository, over HTTPS."""
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.request
import zipfile

from storage import APP_DATA

VERSION = "0.9.2"
REPO = "ZGCC3890/EasyDesk"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
WIN = sys.platform == "win32"
SUFFIX = "-Windows-x64.zip" if WIN else "-Linux-x64.tar.gz"
LIMIT = 512 * 1024 * 1024


def request(url, *, asset=False):
    req = urllib.request.Request(url, headers={
        "User-Agent": "EasyDesk/" + VERSION, "Cache-Control": "no-cache",
        "Accept": "application/octet-stream" if asset else "application/vnd.github+json",
    })
    response = urllib.request.urlopen(req, timeout=30)
    if not response.url.startswith("https://"):
        response.close()
        raise ValueError("下载地址必须使用 HTTPS")
    return response


def latest():
    with request(LATEST) as response:
        data = json.loads(response.read(1024 * 1024))
    tag = data["tag_name"]
    if data["draft"] or data["prerelease"] or not re.fullmatch(r"v\d{1,6}\.\d{1,6}\.\d{1,6}", tag):
        raise ValueError("无法识别 GitHub 正式版本")
    version = tag[1:]
    if tuple(map(int, version.split("."))) <= tuple(map(int, VERSION.split("."))):
        return None
    name = "EasyDesk-" + version + SUFFIX
    asset = next((a for a in data["assets"] if a["name"] == name and a["state"] == "uploaded"), None)
    if not asset or not 0 < asset["size"] <= LIMIT or type(asset.get("id")) is not int:
        raise ValueError("此版本缺少适用的安装包")
    url = f"https://api.github.com/repos/{REPO}/releases/assets/{asset['id']}"
    if asset["url"] != url:
        raise ValueError("更新包来源与项目不符")
    digest = asset.get("digest") or ""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("GitHub 未提供安装包校验值")
    return dict(version=version, notes=(data.get("body") or "")[:12000], size=asset["size"],
                url=url, digest=digest[7:], name=name)


def fetch(release, progress):
    folder = APP_DATA / "updates"
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / release["name"]
    temp = target.with_suffix(".part")
    digest = hashlib.sha256()
    received = 0
    try:
        with request(release["url"], asset=True) as response, temp.open("wb") as out:
            while chunk := response.read(65536):
                received += len(chunk)
                if received > release["size"]:
                    raise ValueError("安装包大小不符")
                digest.update(chunk)
                out.write(chunk)
                progress(received)
        if received != release["size"] or digest.hexdigest() != release["digest"]:
            raise ValueError("安装包校验失败，请重新下载")
        temp.replace(target)
        return target
    finally:
        temp.unlink(missing_ok=True)


def unpack(package, release, directory):
    # Only ordinary files within the package's EasyDesk directory can be installed.
    total = 0
    with package.open("rb") as stream:
        if hashlib.sha256(stream.read()).hexdigest() != release["digest"]:
            raise ValueError("安装包已更改，请重新下载")
        stream.seek(0)
        archive = zipfile.ZipFile(stream) if WIN else tarfile.open(fileobj=stream, mode="r:gz")
        with archive:
            for entry in archive.infolist() if WIN else archive:
                if (entry.is_dir() if WIN else entry.isdir()):
                    continue
                if not WIN and not entry.isfile():
                    raise ValueError("安装包中包含非普通文件")
                name = entry.filename if WIN else entry.name
                parts = PurePosixPath(name).parts
                total += entry.file_size if WIN else entry.size
                if (len(parts) < 2 or parts[0] != "EasyDesk" or ".." in parts or ":" in name
                        or "\\" in name or total > 2 * 1024**3):
                    raise ValueError("安装包目录无效")
                target = directory.joinpath(*parts)
                if not target.resolve().is_relative_to(directory.resolve()) or target.is_reserved():
                    raise ValueError("安装包文件名无效")
                target.parent.mkdir(parents=True, exist_ok=True)
                source = archive.open(entry) if WIN else archive.extractfile(entry)
                with source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
    return directory / "EasyDesk"


def install(package, release):
    if WIN:
        app = Path(sys.executable).resolve().parent
        if not getattr(sys, "frozen", False) or not (app / "_internal").is_dir() or app == app.parent:
            raise ValueError("请使用 Windows 安装包更新")
        stage = Path(tempfile.mkdtemp(prefix=".EasyDesk-", dir=app.parent))
        fresh = unpack(package, release, stage)
        if not (fresh / "EasyDesk.exe").is_file() or not (fresh / "_internal").is_dir():
            raise ValueError("Windows 安装包不完整")
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        env = dict(os.environ, ED_PID=str(os.getpid()), ED_APP=str(app), ED_STAGE=str(stage))
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        subprocess.Popen([str(shell), "-NoProfile", "-NonInteractive", "-Command", WINDOWS_SWAP],
                         cwd=stage, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        app = Path.home() / ".local/opt/EasyDesk"
        if Path(__file__).resolve().parent != app / "desktop":
            raise ValueError("请先通过 install-linux.sh 安装桌面端")
        stage = Path(tempfile.mkdtemp(prefix="install-", dir=package.parent))
        fresh = unpack(package, release, stage)
        script = fresh / "desktop/install-linux.sh"
        if not script.is_file() or not (fresh / "ui/index.html").is_file():
            raise ValueError("Linux 安装包不完整")
        cmd = ["systemd-run", "--user", "--collect", "--quiet", "bash", str(script)]
        if (app / "desktop/requirements.txt").read_bytes() == (fresh / "desktop/requirements.txt").read_bytes():
            cmd.append("--reuse-deps")
        subprocess.run(cmd, check=True, timeout=15)


# Both moves stay on the installation volume. Keep the previous installation for recovery.
WINDOWS_SWAP = r"""
$ErrorActionPreference = 'Stop'
$app = (Resolve-Path -LiteralPath $env:ED_APP).Path
$stage = (Resolve-Path -LiteralPath $env:ED_STAGE).Path
$next = Join-Path $stage 'EasyDesk'
$old = Join-Path $stage 'previous'
if ((Split-Path $app) -ne (Split-Path $stage) -or !(Test-Path -LiteralPath "$next\EasyDesk.exe")) {exit 1}
try {
    $process = Get-Process -Id $env:ED_PID -ErrorAction SilentlyContinue
    if ($process -and !$process.WaitForExit(30000)) {throw 'EasyDesk is still running'}
    Move-Item -LiteralPath $app -Destination $old
    try {
        Move-Item -LiteralPath $next -Destination $app
        Start-Process -FilePath "$app\EasyDesk.exe" -WorkingDirectory $app -WindowStyle Hidden
    } catch {
        if (Test-Path -LiteralPath $app) {Move-Item -LiteralPath $app -Destination $next}
        Move-Item -LiteralPath $old -Destination $app
        throw
    }
} catch {
    $_.Exception.Message | Set-Content -LiteralPath (Join-Path $stage 'update-error.txt')
    if (Test-Path -LiteralPath "$app\EasyDesk.exe") {
        Start-Process -FilePath "$app\EasyDesk.exe" -WorkingDirectory $app -WindowStyle Hidden
    }
}
"""


class Updates:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"phase": "idle", "current": VERSION}
        self.release = self.package = None

    def change(self, **fields):
        with self.lock:
            self.state.update(fields)

    def control(self, action):
        with self.lock:
            phase = self.state["phase"]
            if action == "status":
                return dict(self.state)
            if phase in ("checking", "downloading", "installing"):
                return dict(self.state)
            if action == "check":
                self.state = dict(phase="checking", current=VERSION)
            elif action == "download" and phase == "available":
                self.state.update(phase="downloading", received=0, message="")
            elif action == "install" and phase == "ready":
                self.state.update(phase="installing", message="")
                try:
                    install(self.package, self.release)
                except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError, zipfile.BadZipFile) as exc:
                    self.state.update(phase="failed", message="安装失败，请检查安装目录权限或重新下载。")
                    raise OSError("安装失败，请检查安装目录权限或重新下载。") from exc
                return dict(self.state)
            else:
                raise ValueError("当前无法执行此更新操作")
            threading.Thread(target=self._work, args=(action,), daemon=True).start()
            return dict(self.state)

    def _work(self, action):
        try:
            if action == "check":
                self.release = latest()
                if self.release:
                    info = self.release
                    self.change(phase="available", version=info["version"], notes=info["notes"], size=info["size"])
                else:
                    self.change(phase="current")
            else:
                self.package = fetch(self.release, lambda n: self.change(received=n))
                self.change(phase="ready")
        except (OSError, ValueError, KeyError, TypeError, HTTPException, EOFError) as exc:
            text = str(exc) if type(exc) is ValueError else "无法获取 GitHub 更新，请检查网络后重试。"
            self.change(phase="failed", message=text)
