from pathlib import Path, PureWindowsPath
import os
import stat
import tempfile

BLOCK = 192 * 1024


APP_DATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".config")) / "EasyDesk"
SYSTEM_PATHS = () if os.name == "nt" else (Path("/proc"), Path("/dev"), Path("/sys"))


def volumes():
    if os.name != "nt":
        return ["/"]
    import ctypes

    api = ctypes.windll.kernel32
    mask = api.GetLogicalDrives()
    roots = []
    for i in range(26):
        drive = chr(65 + i) + ":/"
        if mask & (1 << i) and api.GetDriveTypeW(drive.replace("/", "\\")) in (2, 3, 5, 6):
            roots.append(drive)
    return roots


def available(path, info):
    # Reject links, including NTFS junctions on Python versions before Path.is_junction.
    return (
        not stat.S_ISLNK(info.st_mode)
        and (os.name != "nt" or getattr(info, "st_reparse_tag", 0) != stat.IO_REPARSE_TAG_MOUNT_POINT)
        and path != APP_DATA
        and path not in SYSTEM_PATHS
        and not path.name.startswith(".ed-part-")
    )


class Files:
    commands = frozenset({"put", "get", "list", "next", "cancel", "mkdir"})

    def __init__(self):
        self.home = Path.home().resolve()
        self.stream = self.tmp = None

    def path(self, name):
        if not isinstance(name, str) or len(name) > 2048 or "\\" in name or "\0" in name:
            raise ValueError("路径无效")
        # Relative paths (including an empty initial request) start at the user's home.
        prefix = Path(name).anchor.replace("\\", "/")
        if prefix:
            if prefix not in volumes() or not name.startswith(prefix):
                raise ValueError("无效的本地卷")
            cur = Path(prefix)
            name = name[len(prefix):]
        else:
            cur = self.home
        if not name:
            return cur
        for part in name.split("/"):
            if (
                not part or part in (".", "..") or ":" in part
                or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
                or part.startswith(".ed-part-")
            ):
                raise ValueError("路径无效")
            cur /= part
            try:
                info = cur.lstat()
            except FileNotFoundError:
                continue
            if not available(cur, info):
                raise ValueError("此路径不可访问")
        return cur

    def close(self):
        if self.stream:
            self.stream.close()
            self.stream = None
        if self.tmp:
            self.tmp.unlink(missing_ok=True)
            self.tmp = None

    def part(self, data):
        if not self.tmp or len(data) > BLOCK or len(data) > self.left:
            raise ValueError("文件分块无效")
        self.stream.write(data)
        self.left -= len(data)
        if not self.left:
            self.stream.close()
            # link creates the final entry atomically without clobbering an existing file.
            os.link(self.tmp, self.path(self.target))
            self.close()
        return {"t": "wrote", "left": self.left}

    def command(self, m):
        op = m["t"]
        if op == "next":
            if self.tmp or not self.stream:
                raise ValueError("没有下载任务")
            data = self.stream.read(BLOCK)
            if not data:
                self.close()
            return b"F" + data
        name = m.get("path", "")
        p = self.path(name)
        if op == "cancel":
            self.close()
            return {"t": "cancelled"}
        if op == "mkdir":
            p.mkdir()
            return {"t": "created"}
        if op == "list":
            items = []
            for f in p.iterdir():
                try:
                    st = f.lstat()
                    if not available(f, st):
                        continue
                    if stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode):
                        items.append([f.name, stat.S_ISDIR(st.st_mode), st.st_size])
                except OSError:
                    continue
                if len(items) > 10000:
                    raise ValueError("目录条目超过一万")
            return {
                "t": "list",
                "path": name,
                "home": self.home.as_posix(),
                "roots": volumes(),
                "items": sorted(items, key=lambda x: (not x[1], x[0].lower())),
            }
        self.close()
        if op == "get" and p.is_file():
            self.stream = p.open("rb")
            return {"t": "get", "size": p.stat().st_size, "name": p.name}
        if op == "put":
            if p.exists():
                raise FileExistsError("同名文件已存在")
            self.left = int(m["size"])
            if self.left < 0:
                raise ValueError("文件大小无效")
            self.target = name
            self.stream = tempfile.NamedTemporaryFile(dir=p.parent, prefix=".ed-part-", delete=False)
            self.tmp = Path(self.stream.name)
            return self.part(b"")
        raise ValueError("无效文件操作")
