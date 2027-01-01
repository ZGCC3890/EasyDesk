"""Bidirectional foreground-only clipboard stream attached to a desktop session."""

from queue import Empty, Queue
import struct
import sys
import threading
from pathlib import Path
import subprocess

from clipboard_sources import CHUNK, LIMITS, PNG, RECORD, TooLarge, WindowsClipboard, image_item, read_record

# Marker, subscription generation, content kind, payload length, chunk offset.
HEADER = struct.Struct(">cIBII")
UPLOAD = struct.Struct(">cIIBII")
WINDOW = 4


def parts(epoch, kind, value):
    if kind not in LIMITS or not value:
        return
    if len(value) > LIMITS[kind]:
        raise TooLarge()
    for offset in range(0, len(value), CHUNK):
        yield HEADER.pack(b"C", epoch, kind, len(value), offset) + value[offset : offset + CHUNK]


class Subscription:
    def __init__(self, channel, epoch):
        self.channel = channel
        self.epoch = epoch
        self.stop = threading.Event()
        self.credit = threading.BoundedSemaphore(WINDOW)
        self.process = self.source = self.writing = None
        self.writes = Queue(maxsize=1)
        self.access = threading.Lock()
        self.thread = threading.Thread(target=self.run, name="EasyDesk clipboard", daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.stop.set()
        proc = self.process
        if proc and proc.poll() is None:
            proc.terminate()
        self.thread.join(0.5)

    def acknowledge(self):
        try:
            self.credit.release()
        except ValueError:
            # An acknowledgement cannot expand the transfer window.
            pass

    def send(self, kind, payload):
        for block in parts(self.epoch, kind, payload):
            while not self.stop.is_set() and not self.credit.acquire(timeout=0.15):
                pass
            if self.stop.is_set():
                return
            self.channel.send(block)

    def notify(self, reason):
        if not self.stop.is_set():
            self.channel.send({"t": "clipboardError", "epoch": self.epoch, "reason": reason})

    def finish_upload(self, serial, reason=None):
        if not self.stop.is_set():
            self.channel.send(dict(t="clipProgress", epoch=self.epoch, serial=serial,
                                   done=True, reason=reason))

    def upload(self, serial, kind, data):
        # Replace a superseded copy without queuing a history of private content.
        try:
            self.writes.get_nowait()
        except Empty:
            pass
        self.writes.put_nowait((serial, kind, data))

    def write_loop(self):
        while not self.stop.is_set():
            try:
                serial, kind, data = self.writes.get(timeout=.2)
            except Empty:
                continue
            try:
                if kind == PNG:
                    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                        raise ValueError("Image must be PNG")
                    _, data = image_item(data)
                elif "\0" in data.decode("utf-8"):
                    raise ValueError("Invalid text")
                if self.stop.is_set():
                    return
                if self.process is not None:
                    self.writing = serial
                    self.process.stdin.write(RECORD.pack(kind, len(data)) + data)
                    self.process.stdin.flush()
                    while not self.stop.is_set() and self.writing is not None:
                        self.stop.wait(.01)
                else:
                    with self.access:
                        if self.stop.is_set():
                            return
                        self.source.write(kind, data)
                    self.finish_upload(serial)
            except TooLarge:
                self.finish_upload(serial, "size")
            except Exception:
                self.finish_upload(serial, "writeError")
            finally:
                data = None

    def ready(self):
        threading.Thread(target=self.write_loop, name="EasyDesk clipboard writer", daemon=True).start()
        self.channel.send({"t": "clipboardReady", "epoch": self.epoch})

    def run(self):
        try:
            if sys.platform == "win32":
                self.source = WindowsClipboard()
                self.ready()
                while not self.stop.wait(0.15):
                    try:
                        with self.access:
                            item = self.source.changed()
                        if item:
                            self.send(*item)
                    except TooLarge:
                        self.notify("size")
                    except (OSError, ValueError):
                        self.notify("format")
            else:
                self.read_x11()
        except Exception:
            self.notify("unavailable")

    def read_x11(self):
        # Keep GTK's event loop isolated from input injection and media threads.
        command = [sys.executable, "-u", str(Path(__file__).with_name("clipboard_sources.py"))]
        with subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        ) as proc:
            self.process = proc
            try:
                while not self.stop.is_set():
                    kind, data = read_record(proc.stdout)
                    if kind == 0:
                        self.ready()
                    elif kind in (5, 6):
                        self.finish_upload(self.writing, "writeError" if kind == 6 else None)
                        self.writing = None
                    elif kind == 3:
                        self.notify("size")
                    elif kind == 4:
                        self.notify("format")
                    else:
                        self.send(kind, data)
            finally:
                if proc.poll() is None:
                    proc.terminate()


class ClipboardSync:
    def __init__(self, channel):
        self.channel = channel
        self.current = None
        self.epoch = 0
        self.pending = None

    def receive(self, packet):
        if len(packet) <= UPLOAD.size or len(packet) > UPLOAD.size + CHUNK:
            raise ValueError("剪贴板分块大小无效")
        _, epoch, serial, kind, size, offset = UPLOAD.unpack_from(packet)
        if self.current is None or epoch != self.epoch:
            return
        block = packet[UPLOAD.size:]
        key = (serial, kind, size)
        if offset == 0:
            self.pending = (key, bytearray())
        if (not 0 < size <= LIMITS.get(kind, 0) or not self.pending or self.pending[0] != key
                or offset != len(self.pending[1]) or offset + len(block) > size):
            self.pending = None
            self.current.finish_upload(serial, "format")
            return
        data = self.pending[1]
        data.extend(block)
        if len(data) == size:
            self.pending = None
            self.current.upload(serial, kind, bytes(data))
        else:
            self.channel.send(dict(t="clipProgress", epoch=epoch, serial=serial, done=False))

    def close(self):
        self.pending = None
        current, self.current = self.current, None
        if current:
            current.close()

    def configure(self, epoch, enabled):
        if type(epoch) is not int or not 0 < epoch <= 0xFFFFFFFF or type(enabled) is not bool:
            raise ValueError("剪贴板状态无效")
        if epoch <= self.epoch:
            return
        self.close()
        self.epoch = epoch
        if enabled:
            self._start()

    def _start(self):
        self.current = Subscription(self.channel, self.epoch)
        self.current.start()

    def acknowledge(self, epoch):
        if self.current and epoch == self.epoch:
            self.current.acknowledge()

    def write_local_text(self, writer, text):
        # Linux's text injection borrows CLIPBOARD. Do not echo that write back to the sender.
        resume = self.current is not None
        self.close()
        try:
            writer(text)
        finally:
            if resume:
                self._start()
