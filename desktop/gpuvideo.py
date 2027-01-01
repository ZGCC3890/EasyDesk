"""Windows desktop video processor. All D3D calls stay on the capture thread."""
from ctypes import CDLL, c_void_p, c_uint, c_int
from pathlib import Path

import av


class VideoProcessor:
    def __init__(self, box, width, height):
        self.width, self.height = width, height
        self.buffers = [None, None]
        self.slot = 0
        self.lib = lib = CDLL(str(Path(__file__).with_name("capture.dll")))
        lib.open_capture.argtypes = [c_int, c_int] + [c_uint] * 4
        lib.open_capture.restype = c_void_p
        lib.read_capture.argtypes = [c_void_p, c_void_p, c_uint, c_void_p, c_uint]
        lib.read_capture.restype = c_int
        lib.close_capture.argtypes = [c_void_p]
        lib.close_capture.restype = None
        self.handle = lib.open_capture(box["left"], box["top"], box["width"], box["height"], width, height)
        if not self.handle:
            raise OSError("No matching D3D11 video processor")

    def grab(self):
        # The media worker allows one outstanding encode. Alternate its two
        # surfaces, detaching any references still owned by the codec on reuse.
        self.slot ^= 1
        frame = self.buffers[self.slot]
        if frame is None:
            frame = self.buffers[self.slot] = av.VideoFrame(self.width, self.height, "nv12")
        else:
            frame.make_writable()
        y, uv = frame.planes
        if not self.lib.read_capture(self.handle, y.buffer_ptr, y.line_size, uv.buffer_ptr, uv.line_size):
            raise OSError("DXGI duplication lost")
        return frame

    def release(self):
        if self.handle:
            self.lib.close_capture(self.handle)
            self.handle = None
