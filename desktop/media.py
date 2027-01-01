import ctypes
from concurrent.futures import ThreadPoolExecutor
import io
import subprocess
import threading
import time
from video import MODES, Capture, DisplayWindow, Encoder, capacity
import mss
from PIL import Image, ImageChops
from struct import pack
from devices import WIN


def resize(frame, mode):
    size = MODES[mode].edge
    im = Image.frombytes("RGB", frame.size, frame.bgra, "raw", "BGRX")
    if mode == "mono":
        im = im.convert("L")
    if max(im.size) > size:
        im.thumbnail((size, size), Image.Resampling.BILINEAR, reducing_gap=1.5)
    return im


def jpeg(im, mode):
    quality = MODES[mode].jpeg
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality)
    return out.getvalue()


def packet(im, previous, mode):
    # D frames carry just one changed rectangle, aligned to JPEG MCU boundaries.
    if previous is not None and im.mode == previous.mode and im.size == previous.size:
        bounds = ImageChops.difference(im, previous).getbbox()
        if not bounds:
            return None
        x, y, end_x, end_y = bounds
        x -= x % 16
        y -= y % 16
        end_x = min(im.width, (end_x + 15) // 16 * 16)
        end_y = min(im.height, (end_y + 15) // 16 * 16)
        if (end_x - x) * (end_y - y) < im.width * im.height * 0.7:
            return b"D" + pack(">HH", x, y) + jpeg(im.crop((x, y, end_x, end_y)), mode)
    return b"V" + jpeg(im, mode)


class Media:
    def __init__(self, channel):
        self.channel = channel
        self.request = None
        self.stopped = threading.Event()
        self.video = self.sound = False
        self.window = DisplayWindow()
        self.box = None
        self.precise_clock = False
        self.audio = self.process = None
        self.epoch = 0
        self.worker = threading.Thread(target=self.frames, daemon=True)
        self.worker.start()

    def configure(self, mode, enabled, stream=0, timing=False, hevc=False):
        if WIN and enabled != self.precise_clock:
            self.set_clock(enabled)
        self.epoch += 1
        self.video = enabled
        self.window.reset(stream, MODES[mode])
        self.request = (self.epoch, mode, stream, timing, hevc) if enabled else None
        if not enabled:
            self.set_sound(False)

    def set_clock(self, enabled):
        if enabled:
            self.precise_clock = ctypes.windll.winmm.timeBeginPeriod(1) == 0
        elif self.precise_clock:
            ctypes.windll.winmm.timeEndPeriod(1)
            self.precise_clock = False

    def frames(self):
        try:
            with mss.mss() as capture:
                self.box = capture.monitors[1]
                source = Capture(capture, self.box)
                try:
                    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="video") as worker:
                        self.stream_frames(source, worker)
                finally:
                    source.close()
        except Exception:
            if not self.stopped.is_set():
                self.channel.send({"t": "error", "message": "画面采集失败，请检查本机显示器"})
                self.channel.ws.close()

    def transmit(self, request, at, encoder, frame):
        _, _, stream, timing, _ = request
        started = time.perf_counter()
        if (request != self.request or self.stopped.is_set() or self.window.full()
                or started - at > max(.05, 2 / MODES[request[1]].fps)):
            return 0
        encoder.adapt(self.window.rate)
        data = encoder.compress(frame)
        duration = time.perf_counter() - started
        if len(data) > 4194200:
            raise ValueError("frame too large")
        if not self.stopped.is_set() and request == self.request and self.window.sent(stream, len(data)):
            if timing:
                data = b"T" + pack(">d", at * 1000) + data
            write = time.perf_counter()
            self.channel.send(data)
            self.window.written(stream, time.perf_counter() - write)
        return duration

    def stream_frames(self, source, worker):
        pending = None
        deadline = 0
        measure = 0
        epoch = last_full = idle = 0
        encoder = prior = None
        while not self.stopped.is_set():
            request = self.request
            if not request:
                encoder = prior = None
                source.close()
                self.stopped.wait(0.05)
                continue
            path = self.channel.video_path
            if self.window.path != path:
                ceiling = capacity(self.box["width"], self.box["height"], MODES[request[1]])
                self.window.route(path == "direct", path, ceiling)
            if self.window.full() or self.channel.video_full():
                self.stopped.wait(0.002)
                continue
            at = time.perf_counter()
            number, mode, stream, _, hevc = request
            if epoch != number:
                epoch, idle = number, 0
                pending = None
                deadline = at
                measure, grabbed, encoded, samples = at, 0, 0, 0
                encoder = prior = None
                if stream:
                    source.start(mode)
                else:
                    source.close()
            if stream:
                try:
                    array = source.grab()
                    ready = time.perf_counter()
                    if encoder is None:
                        encoder = Encoder(self.box["width"], self.box["height"], mode, stream, self.window.rate, hevc)
                    # Overlap the next capture and colour conversion with the previous encode.
                    # At most one encode is running. Never queue a backlog of desktop frames.
                    frame = encoder.prepare(array)
                    prepared = time.perf_counter()
                    if pending is not None:
                        encoded += pending.result()
                        samples += 1
                    grabbed += ready - at
                    encoded += prepared - ready
                    now = time.perf_counter()
                    fresh = pending is None or now - at < max(0.05, 2 / MODES[mode].fps)
                    if fresh and request == self.request and not self.window.full():
                        pending = worker.submit(self.transmit, request, at, encoder, frame)
                    else:
                        # Only raw frames can be discarded without breaking the reference chain.
                        pending = None
                    if samples and now - measure >= 2:
                        self.channel.send({
                            "t": "videoStats", "stream": stream,
                            "source": source.name,
                            "encoder": encoder.codec.name,
                            "kbps": encoder.kbps, "window": self.window.limit,
                            "fps": round(samples / (now - measure), 1),
                            "captureMs": round(grabbed * 1000 / samples, 1),
                            "encodeMs": round(encoded * 1000 / samples, 1),
                            "ackMs": round(self.window.rtt * 1000),
                            "deliveredKbps": round(self.window.kbps),
                            "inflightBytes": self.window.inflight,
                            "queueMs": round(max(0, self.window.rtt - self.window.floor) * 1000),
                        })
                        measure, grabbed, encoded, samples = now, 0, 0, 0
                except Exception:
                    # Only the controller can start a new stream and select a different codec.
                    self.channel.send({"t": "videoError", "stream": stream})
                    while self.request == request and not self.stopped.wait(0.04):
                        pass
                    continue
            else:
                if at - last_full >= 3:
                    prior = None
                frame = resize(source.mss.grab(self.box), mode)
                data = packet(frame, prior, mode)
                if data is None:
                    idle += 1
                else:
                    if len(data) > 4194200:
                        data = b"V" + jpeg(frame, "motion")
                    if data[:1] == b"V":
                        last_full = at
                    prior, idle = frame, 0
                if data and request == self.request and self.window.sent(stream, len(data)):
                    self.channel.send(data)
            fps = MODES[mode].fps if stream else (8 if idle > 6 else 30)
            deadline = max(at, deadline + 1 / fps)
            self.stopped.wait(max(0, deadline - time.perf_counter()))

    def playback(self):
        initialized = False
        try:
            if WIN:
                import ctypes
                import soundcard as sc

                initialized = ctypes.windll.ole32.CoInitializeEx(None, 0) in (0, 1)
                import numpy as np

                output = sc.default_speaker()
                source = next(
                    m
                    for m in sc.all_microphones(include_loopback=True)
                    if m.isloopback and m.id == output.id
                )
                with source.recorder(samplerate=48000, blocksize=1920) as recorder:
                    while self.sound and not self.stopped.is_set():
                        frames = recorder.record(numframes=1920)
                        mono = np.mean(frames[:, :2], axis=1).reshape(-1, 2).mean(axis=1)
                        self.channel.send(b"A" + (np.clip(mono, -1, 1) * 32767).astype("<i2").tobytes())
            else:
                sink = subprocess.check_output(
                    ["pactl", "get-default-sink"], text=True, timeout=3
                ).strip()
                with subprocess.Popen(
                    [
                        "parec",
                        "-d",
                        sink + ".monitor",
                        "--format=s16le",
                        "--rate=24000",
                        "--channels=1",
                        "--latency-msec=40",
                    ],
                    stdout=subprocess.PIPE,
                ) as proc:
                    self.process = proc
                    try:
                        while self.sound and not self.stopped.is_set():
                            data = proc.stdout.read(1920)
                            if not data:
                                raise OSError()
                            self.channel.send(b"A" + data)
                    finally:
                        if proc.poll() is None:
                            proc.terminate()
        except Exception:
            if self.sound and not self.stopped.is_set():
                self.channel.send({"t": "audioError", "message": "此设备的系统声音不可用"})
        finally:
            if initialized:
                ctypes.windll.ole32.CoUninitialize()
            self.sound = False

    def set_sound(self, on):
        if on == self.sound:
            return
        if not on:
            self.sound = False
            if self.process and self.process.poll() is None:
                self.process.terminate()
            if self.audio:
                self.audio.join(2)
        elif self.video:
            if self.audio and self.audio.is_alive():
                raise ValueError("音频设备忙")
            self.sound = True
            self.audio = threading.Thread(target=self.playback, daemon=True)
            self.audio.start()

    def stop(self):
        self.stopped.set()
        self.set_sound(False)
        self.worker.join(2)
        self.set_clock(False)
