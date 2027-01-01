"""Per-user saved controller destinations, independent of browser profiles."""
import json
from pathlib import Path
from protocol import secret


class Peers:
    def __init__(self, home):
        self.file = Path(home) / "devices.json"

    def read(self):
        if not self.file.exists():
            return []
        rows = json.loads(self.file.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise ValueError("设备列表格式错误")
        return rows

    def update(self, code, name=None):
        if not isinstance(code, str) or len(code) != 22:
            raise ValueError("配对码无效")
        secret(code)
        peers = [item for item in self.read() if item["code"] != code]
        if name is not None:
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40:
                raise ValueError("设备名称无效")
            peers.insert(0, {"name": name.strip(), "code": code, "remember": True})
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps(peers, ensure_ascii=False), encoding="utf-8")
        temp.chmod(0o600)
        temp.replace(self.file)
        return peers
