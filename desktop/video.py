"""Low-delay Annex B video with a bounded, per-stream display acknowledgement window."""

from collections import deque
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil
from struct import pack
import threading
import time

import av
import numpy as np
from devices import WIN


@dataclass(frozen=True)
class Profile:
    edge: int
    fps: int
    kbps: int
    quality: int
    jpeg: int
    minimum_rate: float


MODES = {
    "detail": Profile(2560, 60, 28000, 18, 88, 0.10),
    "motion": Profile(1280, 60, 6000, 23, 58, 0.32),
    "mono": Profile(1280, 30, 2000, 27, 43, 0.32),
}


class DisplayWindow:
    """Bound unfinished frames in both bytes and time. Only admit fresh raw pictures."""

    def __init__(self):
        self.lock = threading.Lock()
        self.pending = deque()
        self.reset(0, MODES["detail"])

    def reset(self, stream, profile, ceiling=None):
        with self.lock:
            self.pending.clear()
            self.stream = stream
            self.max_frames = ceil(profile.fps * 0.34) if stream else 5
            self.fps = profile.fps
            self.minimum_rate = profile.minimum_rate
            self.capacity = ceiling or profile.kbps
            self.limit = self.max_frames
            self.budget = max(96000, profile.kbps * 27)
            self.inflight = 0
            self.path = self.direct = None
            self._estimator(0.0)
            self.rate = 1.0

    def _estimator(self, now):
        self.changed = self.start = self.change_after = now
        self.floor = float("inf")
        self.rtt = .040 if self.direct else .120
        self.delivered = self.blocked = self.pressure = self.kbps = 0
        self.last_spike = now
        self.grow_after = now + 1.2
        self.cut_after = now
        self.knee = float("inf")
        self.recent = deque(maxlen=72)
        self.trend = deque(maxlen=5)

    def route(self, direct, path=None, ceiling=None):
        with self.lock:
            if direct == self.direct and path == self.path:
                return
            self.direct, self.path = direct, path
            if ceiling:
                self.capacity = ceiling
            self._estimator(time.perf_counter())
            self.rate = .68 if direct else max(self.minimum_rate, min(.36, 4400 / self.capacity))
            self._bounds(0)

    def _bounds(self, queued):
        base = self.floor if self.floor != float("inf") else self.rtt
        reserve = .085 if self.direct else .112
        target = ceil((base + reserve) * self.fps)
        if queued >= 4 and self.rtt <= base + .020:
            target -= min(queued, 6)
        self.limit = min(self.max_frames, max(5, target))
        # Allow one bandwidth-delay product, jitter and a short keyframe burst.
        self.budget = max(96000, int(self.capacity * self.rate * 125 * (base + reserve + .035)))

    def full(self):
        with self.lock:
            if len(self.pending) >= self.limit or self.inflight >= self.budget:
                return True
            if not self.pending or not self.stream:
                return False
            base = self.floor if self.floor != float("inf") else self.rtt
            return time.perf_counter() - self.pending[0][1] > max(.18, base + .125)

    def sent(self, stream, size):
        with self.lock:
            if self.stream != stream:
                return False
            self.pending.append((size, time.perf_counter()))
            self.inflight += size
            return True

    def written(self, stream, duration):
        with self.lock:
            if self.stream == stream:
                self.blocked = max(self.blocked, duration)

    def acknowledge(self, stream, queued=None, count=1):
        with self.lock:
            if self.stream != stream or not self.pending:
                return
            if type(count) is not int or not 1 <= count <= min(3, len(self.pending)):
                return
            for _ in range(count):
                size, then = self.pending.popleft()
                self.inflight -= size
                if then >= self.changed:
                    self.delivered += size
            now = time.perf_counter()
            if then >= self.changed:
                self.observe(now, now - then, queued)

    def observe(self, now, sample, queued):
        self.floor = min(self.floor + .00005, sample)
        self.rtt += .18 * (sample - self.rtt)
        # The moving minimum separates a standing queue from one late ACK train.
        # Keep the raw observations, including completions between control ticks.
        if self.recent:
            self.trend.append(sample - self.recent[-1][1])
        self.recent.append((now, sample))
        while len(self.recent) > 1 and self.recent[0][0] < now - .24:
            self.recent.popleft()
        if type(queued) is not int or not 0 <= queued <= self.max_frames or now < self.change_after:
            return
        self.change_after = now + .08
        duration = now - self.start
        if duration >= .24:
            measured = self.delivered * .008 / duration
            self.kbps = .55 * self.kbps + .45 * measured if self.kbps else measured
            self.start, self.delivered = now, 0

        delay = self.rtt - self.floor
        standing = min(value for _, value in self.recent) - self.floor
        stalled, self.blocked = self.blocked, 0
        # Multiple rising arrivals distinguish a bandwidth step from a single RTT jump.
        rising = (delay > .028 and sum(d > .005 for d in self.trend) >= 3
                  and sum(min(.024, d) for d in self.trend) > .035)
        pressured = rising or standing > .027 or queued >= 3 or stalled > .022
        self.pressure = self.pressure + 1 if pressured else 0
        if pressured or delay > .035:
            self.last_spike = now
        if (rising or self.pressure >= 2) and now >= self.cut_after:
            # At most one correction per feedback cycle. Older ACKs still describe
            # the previous bitrate. Underfilled streams do not estimate link capacity.
            hard = rising or standing > .075 or stalled > .045
            scale = .72 if hard else .91
            utilization = self.kbps / (self.capacity * self.rate)
            if hard and .55 <= utilization < .88:
                scale = max(.68, min(scale, utilization * .98))
            self.knee = self.rate
            self.rate = max(self.minimum_rate, self.rate * scale)
            self.pressure = 0
            self.cut_after = now + max(.17, min(.28, self.rtt + .015))
            self.grow_after = now + 1.0
        elif stalled > .045 and now >= self.cut_after:
            self.rate = max(self.minimum_rate, self.rate * .98)
            self.cut_after = now + .18
        elif now >= self.grow_after and now - self.last_spike > .6 and delay < .018:
            # Approach a known bottleneck in small increments. Do not ramp against
            # a stationary desktop whose encoder is already below the current target.
            if self.kbps >= self.capacity * self.rate * .62:
                near = self.rate >= self.knee * .83 and now - self.last_spike < 4.0
                self.rate = min(1.0, self.rate * (1.018 if near else 1.10))
                self.grow_after = now + (.68 if near else .62)
        self._bounds(queued)


def dimensions(width, height, mode):
    scale = min(1, MODES[mode].edge / max(width, height))
    return tuple(max(2, round(n * scale / 2) * 2) for n in (width, height))


class Capture:
    def __init__(self, mss, box):
        self.mss, self.box = mss, box
        self.camera = None
        self.gpu = False
        self.target = None

    @property
    def name(self):
        if self.gpu:
            return "DXGI + GPU"
        return "DXGI" if self.camera else "GDI" if WIN else "X11"

    def start(self, mode="detail"):
        size = dimensions(self.box["width"], self.box["height"], mode)
        if self.camera and self.target == size:
            return
        self.close()
        self.target = size
        if WIN:
            # Bind the display adapter before opening an encoder on a different GPU.
            try:
                from gpuvideo import VideoProcessor
                self.camera = VideoProcessor(self.box, *size)
                self.gpu = True
                return
            except OSError:
                pass
            self.start_bgra()

    def start_bgra(self):
        if WIN:
            try:
                import dxcam

                self.camera = dxcam.create(output_color="BGRA", processor_backend="numpy")
                if (self.camera.width, self.camera.height) != (self.box["width"], self.box["height"]):
                    self.close()
            except Exception:
                self.close()

    def grab(self):
        if self.gpu:
            try:
                return self.camera.grab()
            except OSError:
                self.close()
                self.start_bgra()
        if self.camera:
            try:
                array = self.camera.grab(copy=False, new_frame_only=False)
                if array is not None:
                    return array
            except Exception:
                self.close()
        shot = self.mss.grab(self.box)
        return np.frombuffer(shot.raw, np.uint8).reshape(shot.height, shot.width, 4)

    def close(self):
        if self.camera:
            self.camera.release()
            self.camera = None
        self.gpu = False


def capacity(width, height, profile):
    scale = min(1, profile.edge / max(width, height))
    return min(profile.kbps, max(1600, round(width * height * scale ** 2 * profile.fps * .000135)))


class Encoder:
    def __init__(self, width, height, mode, stream, rate=1.0, hevc=False):
        p = MODES[mode]
        self.width, self.height = dimensions(width, height, mode)
        self.stream, self.mode = stream, mode
        # Limit keyframe bursts and scale the ceiling to actual pixel throughput.
        self.capacity = capacity(self.width, self.height, p)
        self.kbps = max(640, round(self.capacity * rate))
        p = replace(p, kbps=self.kbps)
        self.count = 0
        self.scaler = av.video.reformatter.VideoReformatter()
        self.codec = None
        if WIN and mode != "mono":
            candidates = ("hevc_nvenc", "h264_nvenc") if hevc else ("h264_nvenc",)
            for name in candidates:
                try:
                    self.codec = self.open(name, p)
                    break
                except (ValueError, av.FFmpegError):
                    continue
        if self.codec is None:
            self.codec = self.open("libx264", p)
        self.pixel_format = self.codec.pix_fmt
        self.marker = b"K" if self.codec.name == "hevc_nvenc" else b"H"

    def open(self, name, p):
        c = av.CodecContext.create(name, "w")
        c.width, c.height = self.width, self.height
        c.time_base, c.framerate = Fraction(1, p.fps), p.fps
        c.max_b_frames, c.gop_size = 0, 30 * p.fps
        c.bit_rate = p.kbps * 1000
        options = {"refs": "1", "maxrate": str(p.kbps * 1000), "bufsize": str(p.kbps * 1000 * 3 // p.fps)}
        if name.endswith("_nvenc"):
            c.pix_fmt = "nv12"
            options.update(
                preset="p1",
                multipass="disabled",
                **{"rc-lookahead": "0"},
                tune="ull",
                zerolatency="1",
                delay="0",
                profile="main",
                # Constant-quality VBR can exceed the entire in-flight budget on one IDR.
                rc="cbr",
                strict_gop="1",
            )
        else:
            c.pix_fmt = "yuv420p"
            c.thread_count = 4
            options.update(
                preset="ultrafast",
                tune="zerolatency",
                qmin=str(p.quality - 5),
                maxrate=str(self.capacity * 1000),
                **{"x264-params": "repeat-headers=1:annexb=1:scenecut=0:rc-lookahead=0:sync-lookahead=0"}
            )
        c.options = options
        c.open()
        return c

    def adapt(self, rate):
        """Update the live codec on the encoding thread without tearing down the device."""
        kbps = max(640, round(self.capacity * rate))
        if abs(kbps - self.kbps) < self.kbps * 0.08:
            return
        self.codec.bit_rate = kbps * 1000
        self.kbps = kbps

    def prepare(self, array):
        if isinstance(array, av.VideoFrame):
            frame = array
            if frame.format.name == self.pixel_format and (frame.width, frame.height) == (self.width, self.height):
                return frame
        else:
            frame = av.VideoFrame.from_numpy_buffer(array, format="bgra")
        frame = self.scaler.reformat(
            frame,
            width=self.width,
            height=self.height,
            format=self.pixel_format,
            interpolation="FAST_BILINEAR",
            threads=4,
        )
        if self.mode == "mono":
            for plane in frame.planes[1:]:
                plane.update(b"\x80" * plane.buffer_size)
        return frame

    def encode(self, array):
        return self.compress(self.prepare(array))

    def compress(self, frame):
        frame.pts = self.count
        self.count += 1
        packets = self.codec.encode(frame)
        if len(packets) != 1:
            raise RuntimeError("encoder must provide one low-delay access unit")
        packet = packets[0]
        return pack(">cIHHB", self.marker, self.stream, self.width, self.height, packet.is_keyframe) + bytes(
            packet
        )
