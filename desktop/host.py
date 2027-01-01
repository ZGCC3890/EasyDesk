import json
import secrets
import socket
import ssl
import threading

from routes import fastest, relay_config, relay_origin
from websockets.exceptions import ConnectionClosed
from protocol import Channel, publisher, route
from devices import WIN, unlocked
from peers import Peers
from session import Session
from storage import APP_DATA as HOME
from startup import startup
from updates import Updates, VERSION
from direct import Path as SessionPath

CONFIG = HOME / "settings.json"
FLAGS = ("enabled", "unattended", "privacy", "power")


def save(config):
    temp = CONFIG.with_suffix(".tmp")
    temp.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    temp.replace(CONFIG)


def settings():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not CONFIG.exists():
        save(
            dict(
                code=secrets.token_urlsafe(16),
                enabled=True,
                unattended=False,
                privacy=False,
                power=False,
            )
        )
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    if "folder" in config:
        del config["folder"]
        save(config)
    config["relay"] = relay_config(**config.get("relay", {}))
    return config


def connection(relay):
    ctx = ssl.create_default_context()
    if WIN:
        import certifi

        ctx.load_verify_locations(certifi.where())
    return fastest(relay_origin(relay) + "/easydesk/ws", ctx)


class Host:
    def __init__(self, *, elevated=False):
        self.elevated = elevated
        self.updates = Updates()
        self.config = settings()
        self.access = None
        if elevated:
            from admin_access import DesktopAccess

            self.access = DesktopAccess(self.config["code"])
        self.peers = Peers(HOME)
        self.status = "准备连接"
        self.name = socket.gethostname()
        self.stop = threading.Event()
        self.active = None
        self.approve = threading.Event()
        self.generation = 0
        self.changed = threading.Event()
        self.lock = threading.RLock()
        self.pending = False

    def local(self, data):
        with self.lock:
            op = data.get("op")
            if op == "quit" and data.get("onlyIfIdle"):
                if (self.pending or self.status == "控制端已连接"
                        or self.updates.control("status")["phase"] in ("downloading", "installing")):
                    return {"busy": True}
            if op == "devices":
                return {"devices": self.peers.read()}
            if op in ("remember", "forget"):
                code = data.get("code")
                if code == self.config["code"]:
                    raise ValueError("不能添加本机")
                return {"devices": self.peers.update(code, data.get("name", "") if op == "remember" else None)}
            if op == "startup":
                return {"startup": startup(data.get("enabled"))}
            if op == "update":
                action = data["action"]
                if action == "install" and (self.pending or self.status == "控制端已连接"):
                    raise ValueError("请先结束当前连接再安装更新")
                if self.elevated and action == "install":
                    from windows_ui import confirm

                    update = self.updates.control("status")
                    if update["phase"] != "ready":
                        return update
                    if not unlocked() or not confirm("安装更新", "允许 EasyDesk 以管理员权限安装已下载的更新并重启吗？"):
                        raise ValueError("已取消安装更新")
                result = self.updates.control(action)
                if action == "install" and result["phase"] == "installing" and WIN:
                    self.local({"op": "quit"})
                return result
            if op == "code":
                return {"code": self.config["code"]}
            if op == "route":
                return {"route": route(self.config["code"])}
            if op == "allow" and self.pending and not self.elevated:
                self.approve.set()
            if op == "set":
                k, v = data["key"], data["value"]
                if k not in FLAGS or type(v) is not bool:
                    raise ValueError("无效设置")
                if self.elevated and k == "unattended":
                    if v:
                        if self.pending or self.status == "控制端已连接" or not unlocked():
                            raise ValueError("请在本机解锁并结束来访连接后绑定设备")
                        if not self.config["enabled"] or not self.config["relay"]["prefix"]:
                            raise ValueError("请先设置中继服务器并允许远程连接")
                        self.access.prepare()
                    else:
                        self.access.revoke()
                else:
                    if self.elevated and k != "enabled":
                        raise ValueError("管理员模式仅开放远程桌面")
                    updated = dict(self.config, **{k: v})
                    save(updated)
                    self.config = updated
            if op == "setRelay":
                relay = relay_config(data["prefix"], data["port"])
                if not relay["prefix"]:
                    raise ValueError("请填写中继服务器前缀")
                if self.pending or self.status == "控制端已连接":
                    raise ValueError("请先结束当前连接再更换中继")
                updated = dict(self.config, relay=relay)
                if relay["prefix"] != self.config["relay"]["prefix"]:
                    updated.pop("stun", None)
                save(updated)
                self.config = updated
            if op in ("disconnect", "set", "setRelay", "quit"):
                self.generation += 1
                self.changed.set()
                if op == "quit":
                    self.stop.set()
                if self.active:
                    threading.Thread(target=self.active.close, daemon=True).start()
            flags = {k: self.config[k] for k in FLAGS}
            if self.elevated:
                flags.update(privacy=False, power=False, adminDevice=self.access.label,
                             enrolling=self.access.enrolling)
                flags["unattended"] = bool(flags["adminDevice"] or flags["enrolling"])
            return dict(
                name=self.name,
                platform="Windows" if WIN else "Linux",
                version=VERSION,
                elevated=self.elevated,
                relay=self.config["relay"],
                connected=self.status == "控制端已连接",
                status=self.status,
                pending=self.pending,
                **flags,
            )

    def run(self):
        delay = 1
        while not self.stop.is_set():
            self.changed.clear()
            generation = self.generation
            config = self.config
            if not config["enabled"] or not config["relay"]["prefix"]:
                self.status = "已暂停" if not config["enabled"] else "请在设置中填写中继服务器"
                self.changed.wait(0.5)
                continue
            code = config["code"]
            self.status = "正在连接"
            try:
                with connection(config["relay"]) as ws:
                    self.active = ws
                    if generation != self.generation:
                        continue
                    ws.send("host " + publisher(code).hex())
                    if ws.recv(timeout=6) != "online":
                        raise ValueError()
                    self.status = "在线待机"
                    delay = 1
                    event = ws.recv()
                    if not isinstance(event, str) or event.split(" ", 1)[0] != "joined":
                        continue
                    turn = json.loads(event[7:]) if event.startswith("joined ") else None
                    self.serve(Channel(ws, code), generation, turn)
            except ConnectionClosed as e:
                self.status = "尚未注册或重复登录" if e.rcvd and e.rcvd.code == 4003 else "正在重连"
            except Exception as e:
                self.status = "连接异常 · " + type(e).__name__
                delay = min(15, delay * 2)
            finally:
                self.pending = False
                self.active = None
                if self.status in ("控制端已连接", "等待本机确认"):
                    self.status = "正在重连"
            if self.changed.wait(delay):
                delay = 1

    def approve_desktop(self, ch, generation):
        from admin_access import fingerprint, verified_device
        from windows_ui import choose_access, confirm

        if not unlocked():
            return False
        ch.send({"t": "pending", "verifyDevice": True})
        try:
            device = verified_device(ch.message(5), ch.binding)
        except TimeoutError:
            # Older controllers only know the per-connection confirmation.
            device = None
        if generation != self.generation or ch.ws.state.name != "OPEN" or not unlocked():
            return False
        if device and device == self.access.public:
            return True
        if device and not self.access.public:
            def active():
                return (generation == self.generation and ch.ws.state.name == "OPEN"
                        and not self.stop.is_set() and unlocked())

            decision = choose_access(fingerprint(device), active)
            if decision != "trust":
                return decision == "once" and active()
            with self.lock:
                if not active():
                    return False
                try:
                    self.access.enroll(device)
                except OSError:
                    ch.send({"t": "error", "message": "Windows 未能保存设备授权，请在本机检查权限"})
                    return False
            return True
        message = "已配对设备请求控制此电脑，包括管理员窗口。是否仅允许本次远程桌面连接？"
        return confirm("连接请求", message)

    def serve(self, ch, generation, turn=None):
        if ch.message(7) != {"t": "hello"}:
            return
        with self.lock:
            if self.stop.is_set() or generation != self.generation:
                return
            cfg = self.config
            self.pending = self.elevated or not cfg["unattended"]
            self.status = "等待本机确认" if self.pending else "控制端已连接"
            self.approve.clear()
        if self.pending:
            if self.elevated:
                if not self.approve_desktop(ch, generation):
                    return
                if ch.ws.state.name != "OPEN":
                    return
            else:
                ch.send({"t": "pending"})
                for _ in range(120):
                    if self.approve.wait(0.25):
                        break
                    if generation != self.generation or ch.ws.state.name != "OPEN":
                        return
                else:
                    return
        if self.stop.is_set() or generation != self.generation:
            return
        if not unlocked():
            ch.send({"t": "error", "message": "设备已锁定或桌面不可用"})
            return
        with self.lock:
            if self.stop.is_set() or generation != self.generation:
                return
            self.status = "控制端已连接"
            self.pending = False
        with SessionPath(ch, cfg, turn) as path, Session(path, cfg, self.name, desktop_only=self.elevated) as session:
            session.run(lambda: generation == self.generation)
