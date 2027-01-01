"""Platform clipboard adapters. Observe only changes after subscribing, never files."""

import ctypes as ct
import io
import struct
import sys
import threading
import time
from PIL import Image

TEXT, PNG = 1, 2
CHUNK = 48 * 1024
LIMITS = {TEXT: 192 * 1024, PNG: 16 * 1024 * 1024}
MAX_PIXELS = 24_000_000
RECORD = struct.Struct(">BI")


class TooLarge(ValueError):
    pass


def text_item(value):
    if not value:
        return None
    data = value.encode("utf-8")
    if len(data) > LIMITS[TEXT]:
        raise TooLarge()
    return TEXT, data


def image_item(content):
    with Image.open(io.BytesIO(content), formats=("PNG", "DIB")) as im:
        if im.width * im.height > MAX_PIXELS:
            raise TooLarge()
        out = io.BytesIO()
        alpha = "A" in im.getbands() or "transparency" in im.info
        clean = im.convert("RGBA" if alpha else "RGB")
        clean.info.clear()
        clean.save(out, "PNG", compress_level=3)
        if out.tell() > LIMITS[PNG]:
            raise TooLarge()
        return PNG, out.getvalue()


class WindowsClipboard:
    def __init__(self):
        from ctypes import wintypes as w

        self.user = ct.WinDLL("user32")
        self.kernel = ct.WinDLL("kernel32")
        self.user.GetClipboardSequenceNumber.restype = w.DWORD
        self.user.GetClipboardData.argtypes = [w.UINT]
        self.user.GetClipboardData.restype = w.HANDLE
        self.user.RegisterClipboardFormatW.argtypes = [w.LPCWSTR]
        self.user.RegisterClipboardFormatW.restype = w.UINT
        self.kernel.GlobalLock.argtypes = [w.HANDLE]
        self.kernel.GlobalLock.restype = ct.c_void_p
        self.kernel.GlobalUnlock.argtypes = [w.HANDLE]
        self.kernel.GlobalSize.argtypes = [w.HANDLE]
        self.kernel.GlobalSize.restype = ct.c_size_t
        fmt = self.user.RegisterClipboardFormatW
        self.file_formats = [
            15,
            fmt("FileGroupDescriptor"),
            fmt("FileGroupDescriptorW"),
            fmt("FileName"),
            fmt("FileNameW"),
            fmt("Shell IDList Array"),
        ]
        self.image_formats = [fmt("PNG"), fmt("image/png"), 17, 8]
        self.previous = self.user.GetClipboardSequenceNumber()

    def raw(self, fmt, limit):
        handle = self.user.GetClipboardData(fmt)
        if not handle:
            raise OSError("clipboard unavailable")
        size = self.kernel.GlobalSize(handle)
        if size > limit:
            raise TooLarge()
        pointer = self.kernel.GlobalLock(handle)
        if not pointer:
            raise OSError("clipboard unavailable")
        try:
            return ct.string_at(pointer, size)
        finally:
            self.kernel.GlobalUnlock(handle)

    def write(self, kind, payload):
        from ctypes import wintypes as w

        if kind == TEXT:
            value = payload.decode("utf-8", "strict")
            if "\0" in value:
                raise ValueError("Invalid clipboard text")
            formats = [(13, (value + "\0").encode("utf-16-le"))]
        else:
            with Image.open(io.BytesIO(payload), formats=("PNG",)) as im:
                if im.width * im.height > MAX_PIXELS:
                    raise TooLarge()
                bmp = io.BytesIO()
                im.convert("RGB").save(bmp, "BMP")
            formats = [(self.image_formats[0], payload), (8, bmp.getvalue()[14:])]

        u, k = self.user, self.kernel
        k.GlobalAlloc.argtypes = [w.UINT, ct.c_size_t]
        k.GlobalAlloc.restype = k.GlobalFree.restype = w.HANDLE
        k.GlobalFree.argtypes = [w.HANDLE]
        u.SetClipboardData.argtypes, u.SetClipboardData.restype = [w.UINT, w.HANDLE], w.HANDLE
        u.CreateWindowExW.restype = w.HWND
        u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ct.c_int, ct.c_int,
                                      ct.c_int, ct.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
        u.OpenClipboard.argtypes = u.DestroyWindow.argtypes = [w.HWND]
        # A message-only owner is required for EmptyClipboard and SetClipboardData.
        owner = u.CreateWindowExW(0, "STATIC", "", 0, 0, 0, 0, 0, w.HWND(-3), None, None, None)
        if not owner:
            raise OSError("clipboard owner unavailable")
        pending = {}
        try:
            for fmt, data in formats:
                handle = k.GlobalAlloc(2, len(data))
                if not handle:
                    raise OSError("clipboard allocation failed")
                pending[fmt] = handle
                pointer = k.GlobalLock(handle)
                if not pointer:
                    raise OSError("clipboard memory unavailable")
                try:
                    ct.memmove(pointer, data, len(data))
                finally:
                    k.GlobalUnlock(handle)
            for _ in range(8):
                if u.OpenClipboard(owner):
                    break
                time.sleep(.012)
            else:
                raise OSError("clipboard busy")
            try:
                if not u.EmptyClipboard():
                    raise OSError("clipboard unavailable")
                for fmt, _ in formats:
                    if not u.SetClipboardData(fmt, pending[fmt]):
                        raise OSError("clipboard write failed")
                    del pending[fmt]  # Ownership has passed to Windows.
                self.previous = u.GetClipboardSequenceNumber()
            finally:
                u.CloseClipboard()
        finally:
            for handle in pending.values():
                k.GlobalFree(handle)
            u.DestroyWindow(owner)

    def changed(self):
        sequence = self.user.GetClipboardSequenceNumber()
        if not sequence or sequence == self.previous:
            return None
        if not self.user.OpenClipboard(None):
            return None
        try:
            self.previous = self.user.GetClipboardSequenceNumber()
            has = self.user.IsClipboardFormatAvailable
            if any(has(fmt) for fmt in self.file_formats):
                return None
            image = next((fmt for fmt in self.image_formats if has(fmt)), None)
            if image:
                data = self.raw(image, MAX_PIXELS * 4 + 65536)
            elif has(13):  # CF_UNICODETEXT
                data = self.raw(13, LIMITS[TEXT] * 2 + 1024)
            else:
                return None
        finally:
            self.previous = self.user.GetClipboardSequenceNumber()
            self.user.CloseClipboard()
        if image:
            return image_item(data)
        return text_item(data[: len(data) // 2 * 2].decode("utf-16-le", "replace").split("\0", 1)[0])


def x11_kind(targets):
    formats = {s.lower() for s in targets}
    files = {
        "text/uri-list",
        "x-special/gnome-copied-files",
        "x-special/mate-copied-files",
        "application/x-kde-cutselection",
        "application/x-kde4-urilist",
    }
    if formats & files:
        return None
    if any(s.startswith("image/") for s in formats):
        return PNG
    if formats & {"utf8_string", "string", "text", "compound_text"} or any(
        s.startswith("text/plain") for s in formats
    ):
        return TEXT
    return None


def read_record(pipe):
    header = pipe.read(RECORD.size)
    if len(header) != RECORD.size:
        raise EOFError()
    kind, length = RECORD.unpack(header)
    if kind not in (0, TEXT, PNG, 3, 4, 5, 6) or length > LIMITS.get(kind, 0):
        raise ValueError("invalid clipboard record")
    data = pipe.read(length)
    if len(data) != length:
        raise EOFError()
    return kind, data


def watch_x11():
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, Gdk, GLib, GdkPixbuf

    board = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    serial = 0
    echo = None

    def publish(kind, data=b""):
        sys.stdout.buffer.write(RECORD.pack(kind, len(data)) + data)
        sys.stdout.buffer.flush()

    def collect(expected):
        nonlocal echo
        if expected != serial:
            return False
        try:
            ok, atoms = board.wait_for_targets()
            if not ok or expected != serial:
                return False
            kind = x11_kind(a.name() for a in atoms)
            item = None
            if kind == TEXT:
                item = text_item(board.wait_for_text())
            elif kind == PNG:
                pix = board.wait_for_image()
                if pix:
                    if pix.get_width() * pix.get_height() > MAX_PIXELS:
                        raise TooLarge()
                    success, data = pix.save_to_bufferv("png", ["compression"], ["3"])
                    if success:
                        if len(data) > LIMITS[PNG]:
                            raise TooLarge()
                        item = PNG, data
            if expected == serial:
                if item and item != echo:
                    publish(*item)
                echo = None
        except TooLarge:
            publish(3)
        except Exception:
            publish(4)
        return False

    def changed(*_):
        nonlocal serial
        serial += 1
        GLib.timeout_add(65, collect, serial)

    def write(kind, data):
        nonlocal echo
        try:
            if kind == TEXT:
                text = data.decode("utf-8", "strict")
                if "\0" in text:
                    raise ValueError()
                echo = (kind, data)
                board.set_text(text, -1)
            else:
                loader = GdkPixbuf.PixbufLoader.new_with_type("png")
                loader.write(data)
                loader.close()
                pix = loader.get_pixbuf()
                echo = (kind, pix.save_to_bufferv("png", ["compression"], ["3"])[1])
                board.set_image(pix)
            publish(5)
        except Exception:
            echo = None
            publish(6)
        return False

    def incoming():
        try:
            while True:
                kind, data = read_record(sys.stdin.buffer)
                if kind not in LIMITS or not data:
                    break
                GLib.idle_add(write, kind, data)
        except (EOFError, OSError, ValueError):
            pass
        GLib.idle_add(Gtk.main_quit)

    threading.Thread(target=incoming, daemon=True).start()
    board.connect("owner-change", changed)
    publish(0)
    Gtk.main()


if __name__ == "__main__" and sys.platform == "linux":
    watch_x11()
