"""One numbered frame space across reliable relay and short-lived WebRTC packets."""
import time
from struct import Struct, unpack_from
from threading import Lock

HEADER = Struct(">cIIII")
PIECE = 16 * 1024 - HEADER.size
HIGH_WATER = 128 * 1024


def pieces(frame, stream, number):
    for offset in range(0, len(frame), PIECE):
        yield HEADER.pack(b"M", stream, number, offset, len(frame)) + frame[offset:offset + PIECE]


class VideoLane:
    def __init__(self, wire):
        self.wire = wire
        self.lock = Lock()
        self.enabled = False
        self.channel = None
        self.stream = self.number = self.scheduled = 0
        self.relay = False
        self.recent = {}
        self.retained = 0

    def configure(self, relay):
        with self.lock:
            self.relay = relay
            self.recent.clear()
            self.retained = 0

    def remember(self, number, frame):
        # Retain immutable encoded frames only, never a second uncompressed desktop.
        now = time.monotonic()
        self.recent[number] = (now, frame)
        self.retained += len(frame)
        while self.recent:
            first = next(iter(self.recent))
            at, oldest = self.recent[first]
            if len(self.recent) <= 24 and self.retained <= 4 * 1024 * 1024 and now - at <= .5:
                break
            self.retained -= len(oldest)
            del self.recent[first]

    def repair(self, loop, stream, number, missing):
        if (type(number) is not int or type(stream) is not int or not isinstance(missing, list)
                or len(missing) > 8 or any(type(i) is not int or i < 0 for i in missing)):
            return
        with self.lock:
            channel = self.channel
            if (not self.enabled or self.relay or not channel or channel.readyState != "open"
                    or stream != self.stream or number not in self.recent):
                return
            # One bounded repair per frame, even for a repeated request.
            at, frame = self.recent.pop(number)
            self.retained -= len(frame)
            count = (len(frame) + PIECE - 1) // PIECE
            indexes = sorted(set(missing)) if missing else range(count)
            if (time.monotonic() - at > .5 or len(indexes) > 8 or indexes[-1] >= count
                    or channel.bufferedAmount + self.scheduled >= HIGH_WATER):
                return

        def replay():
            if self.channel != channel or self.relay or stream != self.stream:
                return
            try:
                for i in indexes:
                    off = i * PIECE
                    channel.send(HEADER.pack(b"M", stream, number, off, len(frame)) + frame[off:off + PIECE])
            except Exception:
                # The decoder's gap deadline remains authoritative during a handover.
                return

        try:
            loop.call_soon_threadsafe(replay)
        except RuntimeError:
            return

    def full(self):
        with self.lock:
            return bool(self.enabled and not self.relay and self.channel and
                        self.channel.bufferedAmount + self.scheduled >= HIGH_WATER)

    def send(self, frame, loop, use_rtc, failed):
        stream = unpack_from(">I", frame, 10)[0]
        with self.lock:
            if stream != self.stream:
                self.stream, self.number = stream, 0
                self.recent.clear()
                self.retained = 0
            self.number += 1
            number = self.number
            channel = self.channel
            direct = use_rtc and channel and channel.readyState == "open"
            if direct:
                self.remember(number, frame)
                self.scheduled += len(frame)
        if direct:

            def enqueue():
                try:
                    for part in pieces(frame, stream, number):
                        channel.send(part)
                except Exception:
                    failed()
                finally:
                    with self.lock:
                        self.scheduled -= len(frame)
            try:
                loop.call_soon_threadsafe(enqueue)
                return
            except RuntimeError:
                with self.lock:
                    self.scheduled -= len(frame)
        # Never hold the session lock or control sequence across a whole picture.
        for part in pieces(frame, stream, number):
            self.wire.send(part)
