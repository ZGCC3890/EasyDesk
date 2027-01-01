"""Authenticated WSS rendezvous with a measured, ordered WebRTC data path."""

import asyncio
import json
import os
from queue import Empty, Queue
from struct import pack, unpack_from
import threading
import time

from frames import VideoLane
from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription

FRAGMENT = 16384
LIMIT = 4194304
WINDOW = 512


def signal_packet(op, attempt, **params):
    return b"R" + json.dumps(dict(op=op, attempt=attempt, **params)).encode()


class Order:
    def __init__(self, deliver):
        self.deliver = deliver
        self.next = 1
        self.waiting = {}
        self.size = 0

    def accept(self, packet):
        if len(packet) < 6 or packet[:1] != b"X":
            raise ValueError("直连数据无效")
        seq = unpack_from(">I", packet, 1)[0]
        if seq < self.next or seq in self.waiting:
            return
        if seq - self.next >= WINDOW or len(packet) + self.size > LIMIT * 2:
            raise ValueError("直连数据超出窗口")
        self.waiting[seq] = packet
        self.size += len(packet)
        while self.next in self.waiting:
            current = self.waiting.pop(self.next)
            self.size -= len(current)
            self.deliver(current[5:])
            self.next += 1


class Path:
    """Only negotiate inside a paired and approved session. WSS stays available for recovery."""

    def __init__(self, wire, config, turn=None):
        host = config["relay"]["prefix"].removeprefix("wss://")
        self.stun = os.getenv("EASYDESK_STUN") or config.get("stun") or f"stun:{host}:3478"
        self.video = VideoLane(wire)
        self.audio_channel = None
        self.audio_lane = False
        self.audio_seq = 0
        self.turn = turn
        self.via_turn = False
        self.wire = wire
        self.ws = wire.ws
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.inbox = Queue(128)
        self.order = Order(self._put)
        self.pending = {}
        self.seq = self.size = self.attempt = 0
        self.progress = self.repaired = 0.0
        self.delivery_rtt = 0.035
        self.acked = 1
        self.tagged = self.active = self.retired = False
        self.loop = self.pc = self.dc = None
        self.fragment = bytearray()
        self.total = 0
        self.worker = threading.Thread(target=self._reader, daemon=True)
        self.worker.start()

    @property
    def video_path(self):
        if not self.active or self.video.relay:
            return "wss"
        return "turn" if self.via_turn else "direct"

    def video_full(self):
        return self.active and self.video.full()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stop.set()
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.finish.set)
        self.worker.join(0.35)
        if hasattr(self, "peer"):
            self.peer.join(1.5)

    def _put(self, raw):
        self.inbox.put_nowait(raw)

    def read(self, timeout):
        try:
            item = self.inbox.get(timeout=timeout)
        except Empty:
            raise TimeoutError()
        if isinstance(item, Exception):
            raise item
        return item

    def _reader(self):
        try:
            while not self.stop.is_set():
                try:
                    data = self.wire.read(0.020 if self.active else 0.25)
                except TimeoutError:
                    self._repair()
                    continue
                with self.lock:
                    if data[:1] == b"R":
                        self._signal(json.loads(data[1:]))
                    elif data[:1] == b"X":
                        self._accept(data)
                    else:
                        self._put(data)
                    self._check()
                self._repair()
        except Exception as exc:
            if not self.stop.is_set():
                try:
                    self.inbox.put(exc, timeout=0.5)
                finally:
                    self.ws.close()

    def _signal(self, msg):
        op = msg["op"]
        attempt = msg.get("attempt", 0)
        if type(attempt) is not int or not 0 <= attempt < 2**31:
            raise ValueError("无效路径编号")
        if op == "offer":
            if self.tagged and (not self.retired or attempt <= self.attempt):
                return
            if hasattr(self, "peer") and self.peer.is_alive():
                # Do not let an old ICE task close a newly negotiated connection.
                self.wire.send(signal_packet("fallback", attempt, reason="busy"))
                return
            sdp = msg["sdp"]
            if (
                not isinstance(sdp, str)
                or len(sdp) > 32768
                or sdp.count("m=") != 1
                or "m=application " not in sdp
            ):
                raise ValueError("无效直连协商")
            # The packet sequence and reorder queue survive a transport change.
            self.tagged, self.retired, self.via_turn = True, False, False
            self.attempt = attempt
            self.fragment.clear()
            self.total = 0
            self.acked = self.order.next
            self.progress = self.repaired = 0.0
            self.delivery_rtt = 0.035
            self.loop = self.pc = self.dc = self.video.channel = self.audio_channel = None
            peer = self._run(sdp, msg.get("frames") == 1, msg.get("directOnly") is True,
                             msg.get("audioLane") == 1)
            self.peer = threading.Thread(target=asyncio.run, args=(peer,), daemon=True)
            self.peer.start()
        elif self.retired or attempt != self.attempt:
            return
        elif op == "ping":
            self._reply("pong", at=msg["at"])
        elif op == "switch" and self.dc and self.dc.readyState == "open":
            self.via_turn = bool(msg.get("relay"))
            self.active = True
            self._reply("switched")
        elif op in ("fallback", "switch"):
            self._fallback()

    def _reply(self, op, **params):
        self.wire.send(signal_packet(op, self.attempt, **params))

    async def _run(self, offer, frames, direct_only=False, audio=False):
        self.finish = asyncio.Event()
        self.loop = asyncio.get_running_loop()
        servers = [RTCIceServer(urls=self.stun)]
        if self.turn and not direct_only:
            servers.append(RTCIceServer(**self.turn))
        pc = self.pc = RTCPeerConnection(RTCConfiguration(iceServers=servers))
        dc = self.dc = pc.createDataChannel("EasyDesk", negotiated=True, id=0, ordered=True)
        if frames:
            vc = self.video.channel = pc.createDataChannel(
                "EasyDesk Video", negotiated=True, id=2, ordered=False, maxRetransmits=1
            )
            vc.on("close", self.finish.set)
        if audio:
            self.audio_channel = pc.createDataChannel(
                "EasyDesk Audio", negotiated=True, id=4, ordered=True, maxRetransmits=0
            )
        dc.on("message", self._receive)
        dc.on("close", self.finish.set)

        @pc.on("connectionstatechange")
        def changed():
            if pc.connectionState in ("closed", "failed"):
                self.finish.set()

        try:
            await pc.setRemoteDescription(RTCSessionDescription(sdp=offer, type="offer"))
            answer = await pc.createAnswer()
            # The controller initiates the DTLS association after receiving our answer.
            if "a=setup:actpass" in offer:
                answer.sdp = answer.sdp.replace("a=setup:active", "a=setup:passive")
            await pc.setLocalDescription(answer)
            with self.lock:
                if self.stop.is_set() or self.retired:
                    return
                self._reply("answer", sdp=pc.localDescription.sdp)
            while not self.finish.is_set() and not self.stop.is_set():
                await asyncio.sleep(0.05)
                with self.lock:
                    if self.retired:
                        break
                    self._check()
        except Exception:
            self.finish.set()
        finally:
            with self.lock:
                self._fallback()
            await pc.close()

    def _receive(self, part):
        # The speed test must not wait behind a websocket write.
        if isinstance(part, str) and not self.retired and not self.stop.is_set():
            try:
                probe = json.loads(part)
                if probe.get("op") == "ping":
                    self.dc.send(json.dumps({"op": "pong", "at": probe["at"]}))
                    return
            except (ValueError, TypeError, KeyError, AttributeError):
                self.finish.set()
                return
        with self.lock:
            if self.stop.is_set() or self.retired:
                return
            try:
                if isinstance(part, str):
                    if probe["op"] == "ack":
                        self._ack(probe["seq"])
                    return
                if not self.total:
                    self.total = unpack_from(">I", part)[0]
                    part = part[4:]
                if not part or self.total > 300000 or len(self.fragment) + len(part) > self.total:
                    raise ValueError("无效直连分块")
                self.fragment.extend(part)
                if len(self.fragment) == self.total:
                    self._accept(bytes(self.fragment))
                    self.fragment.clear()
                    self.total = 0
            except Exception:
                self._fallback()

    def _accept(self, packet):
        # A delayed relay packet can close a sequence gap after the switch to WebRTC.
        self.order.accept(packet)
        if self.active and self.order.next != self.acked:
            self.acked = self.order.next
            self.loop.call_soon_threadsafe(self._confirm, self.acked - 1)

    def _confirm(self, seq):
        if self.active and self.dc.readyState == "open":
            self.dc.send(json.dumps(dict(op="ack", seq=seq)))

    def _ack(self, seq):
        if type(seq) is not int or not 0 <= seq <= self.seq:
            raise ValueError("无效直连回执")
        now = time.perf_counter()
        if seq in self.pending:
            sample = now - self.pending[seq][1]
            self.delivery_rtt += 0.125 * (sample - self.delivery_rtt)
        while self.pending and next(iter(self.pending)) <= seq:
            self.size -= len(self.pending.pop(next(iter(self.pending)))[0])
            self.progress = now

    def _repair(self):
        # A lost SCTP fragment blocks all newer frames. Bridge the oldest gap once
        # on the existing authenticated relay, without blocking the RTC thread.
        with self.lock:
            if not self.active or len(self.pending) < 3 or self.stop.is_set():
                return
            now = time.perf_counter()
            oldest = next(iter(self.pending.values()))[1]
            delay = min(.30, max(.065, self.delivery_rtt * 3))
            if now - max(self.progress, oldest) < delay or now - self.repaired < 1.2:
                return
            self.repaired = now
            burst = []
            budget = 4 * FRAGMENT
            for seq, (packet, _) in self.pending.items():
                if len(packet) > budget:
                    break
                burst.append((seq, packet))
                budget -= len(packet)
        for seq, packet in burst:
            with self.lock:
                if not self.active or self.stop.is_set() or seq not in self.pending:
                    break
            self.wire.send(packet)

    def _check(self):
        if self.pending and time.perf_counter() - max(self.progress, next(iter(self.pending.values()))[1]) > 1.2:
            self._fallback()

    def _fallback(self):
        if self.retired or self.stop.is_set():
            return
        self.active, self.retired = False, True
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.finish.set)
        self._reply("fallback")
        for packet, _ in self.pending.values():
            self.wire.send(packet)
        self.pending.clear()
        self.size = 0

    def _send_direct(self, packet):
        if not self.active or self.stop.is_set():
            return
        try:
            data = pack(">I", len(packet)) + packet
            for i in range(0, len(data), FRAGMENT):
                self.dc.send(data[i : i + FRAGMENT])
        except Exception:
            with self.lock:
                self._fallback()

    def _send_audio(self, samples):
        # Audio is generated on its own thread. Never retain it for control replay.
        self.audio_seq += 1
        packet = b"S" + pack(">I", self.audio_seq) + samples
        channel, loop = self.audio_channel, self.loop
        if self.active and loop and channel and channel.readyState == "open":
            expires = time.monotonic() + .080

            def enqueue():
                if (channel is not self.audio_channel or not self.active or time.monotonic() > expires
                        or channel.bufferedAmount > 3840 or channel.readyState != "open"):
                    return
                try:
                    channel.send(packet)
                except Exception:
                    # A closing transport must not interrupt the ordered session.
                    if self.audio_channel is channel:
                        self.audio_channel = None

            try:
                loop.call_soon_threadsafe(enqueue)
                return
            except RuntimeError:
                pass
        self.wire.send(packet)

    def send(self, data):
        if self.audio_lane and isinstance(data, bytes) and data[:1] == b"A":
            self._send_audio(data[1:])
            return
        if self.video.enabled and isinstance(data, bytes) and data[:1] == b"T" and data[9:10] in (b"H", b"K"):
            self.video.send(data, self.loop, self.active and not self.video.relay, self.finish_after_error)
            return
        with self.lock:
            if not self.tagged:
                self.wire.send(data)
                return
            if isinstance(data, dict):
                data = b"J" + json.dumps(data, ensure_ascii=False).encode()
            self.seq += 1
            packet = b"X" + pack(">I", self.seq) + data
            if self.active:
                self._check()
                if len(self.pending) >= WINDOW // 2 or self.size + len(packet) > LIMIT:
                    self._fallback()
            if self.active:
                self.pending[self.seq] = (packet, time.perf_counter())
                self.size += len(packet)
                self.loop.call_soon_threadsafe(self._send_direct, packet)
            else:
                self.wire.send(packet)

    def finish_after_error(self):
        with self.lock:
            self._fallback()
