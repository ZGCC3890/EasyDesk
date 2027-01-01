"""Single lifecycle for authenticated desktop and file sessions."""

from contextlib import ExitStack
import json
import time

from clipboard_sync import ClipboardSync
from devices import Controls, InputRejected, Privacy, WIN, unlocked, power
from media import Media, MODES
from storage import Files


class Session:
    def __init__(self, channel, config, name, *, desktop_only=False):
        self.ch = channel
        self.desktop_only = desktop_only
        self.config = dict(config, privacy=False, power=False) if desktop_only else config
        self.name = name
        self.media = None
        self.clipboard = ClipboardSync(channel)
        self.cursor = None
        self.last_rejection = float("-inf")
        self.resources = ExitStack()

    def __enter__(self):
        with ExitStack() as stack:
            if not self.desktop_only:
                self.files = Files()
                stack.callback(self.files.close)
            self.controls = Controls()
            stack.callback(self.controls.close)
            self.privacy = Privacy()
            stack.callback(self.privacy.disable)
            stack.callback(self.clipboard.close)
            self.resources = stack.pop_all()
        return self

    def __exit__(self, *args):
        self.resources.close()

    @property
    def streaming(self):
        return self.media is not None and self.media.video

    def run(self, active):
        self.ch.send(
            {
                "t": "ready",
                "name": self.name,
                "privacy": self.config["privacy"],
                "files": not self.desktop_only,
                "clipboard": int(not self.desktop_only),
                "clipboardWrite": int(not self.desktop_only),
                "avc": 1,
                "hevc": int(WIN),
                "feedback": 1,
                "relativeMouse": int(WIN),
                "timing": 1,
                "direct": 1,
                "routeRetry": 1,
                "videoRepair": 1,
                "frames": 1,
                "audioLane": 1,
                "turn": getattr(self.ch, "turn", None),
                "stun": self.ch.stun,
                "power": self.config["power"],
            }
        )
        checked = last = time.perf_counter()
        while active() and time.perf_counter() - last < 12:
            try:
                raw = self.ch.read(0.08 if self.streaming else 0.4)
            except TimeoutError:
                raw = None
            if not active():
                return
            now = time.perf_counter()
            if WIN or now - checked > 0.5:
                if not unlocked():
                    self.ch.send({"t": "error", "message": "桌面锁定，会话结束"})
                    return
                checked = now
            if raw is not None:
                last = now
                try:
                    self.receive(raw)
                except InputRejected as exc:
                    if now - self.last_rejection >= 3:
                        self.last_rejection = now
                        self.ch.send({"t": "error", "message": str(exc)})
                except (OSError, ValueError, RuntimeError) as exc:
                    self.ch.send({"t": "error", "message": str(exc)[:160]})
            if self.streaming and self.media.box and raw is None:
                self.publish_pointer()

    def publish_pointer(self):
        pos = self.controls.pointer(self.media.box)
        if pos != self.cursor:
            self.cursor = pos
            self.ch.send({"t": "position", "p": pos})

    def file_request(self, command):
        if self.desktop_only:
            raise ValueError("本次连接仅允许远程桌面")
        try:
            result = (
                self.files.part(command) if isinstance(command, bytes) else self.files.command(command)
            )
            self.ch.send(result)
        except Exception:
            self.files.close()
            raise

    def receive(self, raw):
        if raw[:1] == b"U":
            if self.desktop_only:
                raise ValueError("本次连接未开放剪贴板")
            if self.streaming:
                self.clipboard.receive(raw)
            return
        if raw[:1] == b"F":
            self.file_request(raw[1:])
            return
        if raw[:1] != b"J" or len(raw) > 32768:
            raise ValueError("消息格式无效")
        m = json.loads(raw[1:])
        op = m["t"]
        if op == "ping":
            reply = {"t": "pong", "at": m["at"], "host": time.perf_counter() * 1000}
            if WIN and self.streaming:
                if self.controls.interrupted:
                    self.controls.release()
                reply["input"] = [*self.controls.accepted, self.controls.rejected]
            self.ch.send(reply)
        elif op == "video":
            if hasattr(self.ch, "video"):
                self.ch.video.configure(m.get("relayVideo") is True)
                self.ch.video.enabled = m.get("on") is True and m.get("frames") == 1 and m.get("timing") == 1
            self.set_video(m["mode"], m["on"], m.get("stream", 0), m.get("timing") == 1, m.get("hevc") is True)
        elif op == "repair":
            if self.streaming and self.ch.active:
                self.ch.video.repair(self.ch.loop, m.get("stream"), m.get("number"), m.get("missing"))
        elif op == "clipAck":
            self.clipboard.acknowledge(m["epoch"])
        elif op == "release":
            self.controls.release()
        elif op in Files.commands:
            self.file_request(m)
        elif op == "power":
            if not self.config["power"] or m.get("confirm") != self.name:
                raise ValueError("电源操作未授权")
            power(m["action"])
        elif op == "frame":
            if self.media:
                self.media.window.acknowledge(m.get("stream", 0), m.get("queued"), m.get("count", 1))
            if self.streaming and self.media.box:
                self.publish_pointer()
        elif self.streaming:
            self.desktop_request(op, m)
        else:
            raise ValueError("当前没有桌面会话")

    def set_video(self, mode, enabled, stream=0, timing=False, hevc=False):
        if type(stream) is not int or not 0 <= stream <= 0xffffffff:
            raise ValueError("无效视频流")
        if mode not in MODES or type(enabled) is not bool:
            raise ValueError("画面设置无效")
        if enabled and not self.media:
            self.media = Media(self.ch)
            self.resources.callback(self.media.stop)
        if self.media:
            self.media.configure(mode, enabled, stream, timing, hevc)
        if not enabled:
            self.clipboard.close()
            self.controls.release()
            self.privacy.disable()
            self.cursor = None

    def desktop_request(self, op, m):
        if op == "clipboard":
            if self.desktop_only:
                raise ValueError("本次连接未开放剪贴板")
            self.clipboard.configure(m["epoch"], m["on"])
        elif op == "text" and not WIN:
            self.clipboard.write_local_text(self.controls.text, m["text"])
        elif op == "audio":
            self.ch.audio_lane = m.get("lane") == 1
            self.media.set_sound(m["on"] is True)
        elif op == "privacy":
            if not self.config["privacy"]:
                raise ValueError("隐私屏未授权")
            enabled = m["on"] is True
            (self.privacy.enable if enabled else self.privacy.disable)()
            self.ch.send({"t": "privacy", "on": enabled})
        else:
            self.controls.handle(op, m, self.media.box)
