"""Session key lifecycle and platform descriptors shared by every keyboard source."""

import json
from pathlib import Path
import sys

ASSETS = (
    Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
) / "ui"
KEYS = {k["id"]: k for k in json.loads((ASSETS / "keys.json").read_text(encoding="utf-8"))}
BY_CODE = {k["web"]: k["id"] for k in KEYS.values()}


class Keyboard:
    def __init__(self, inject):
        self.inject = inject
        self.held = {}

    def event(self, code, phase):
        if type(code) is not int or code not in KEYS or phase not in ("down", "repeat", "up"):
            raise ValueError("无效键盘事件")
        if (phase == "down") == (code in self.held):
            return
        self.inject(KEYS[code], phase)
        if phase == "up":
            self.held.pop(code)
        else:
            self.held[code] = True

    def chord(self, *codes):
        acquired = []
        try:
            for name in codes:
                n = BY_CODE[name]
                if n not in self.held:
                    self.event(n, "down")
                    acquired.append(n)
            for n in reversed(acquired):
                self.event(n, "up")
        except Exception:
            self.release()
            raise

    def release(self):
        for code in reversed(list(self.held)):
            try:
                self.event(code, "up")
            except OSError:
                # Continue with every other still-held key if the desktop has changed.
                continue


class KeyLayers:
    """User-defined prefix layers above the OS keyboard, shared by all input sources."""

    def __init__(self, target, layers):
        self.target = target
        self.layers = {}
        self.prefix = None
        self.used = False
        self.actions = {}
        for leader, bindings in layers.items():
            table = {}
            for trigger, sequence in bindings.items():
                if not isinstance(sequence, list) or len(sequence) > 16:
                    raise ValueError("组合键动作无效")
                steps = []
                for chord in sequence:
                    if not isinstance(chord, list) or not 1 <= len(chord) <= 12:
                        raise ValueError("组合键按键无效")
                    steps.append(tuple(KEYS[BY_CODE[name]]["web"] for name in chord))
                table[BY_CODE[trigger]] = steps
            self.layers[BY_CODE[leader]] = table

    @classmethod
    def load(cls, target, path):
        layers = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        return cls(target, layers)

    def event(self, code, phase):
        if type(code) is not int or code not in KEYS or phase not in ("down", "repeat", "up"):
            raise ValueError("无效键盘事件")
        if code == self.prefix:
            if phase == "up":
                self.prefix = None
                if not self.used:
                    self.target.chord(KEYS[code]["web"])
                self.used = False
                # Do not repeat an action after the layer has been released.
                for key in self.actions:
                    self.actions[key] = ()
            return
        if code in self.actions:
            if phase == "up":
                self.actions.pop(code)
            elif phase == "repeat":
                self.perform(self.actions[code])
            return
        if phase == "down":
            if self.prefix is None and code in self.layers and code not in self.target.held:
                self.prefix, self.used = code, False
                return
            if self.prefix is not None and code not in self.target.held:
                sequence = self.layers[self.prefix].get(code)
                if sequence is not None:
                    self.used = True
                    self.actions[code] = sequence
                    self.perform(sequence)
                    return
                if not self.used:
                    self.target.event(self.prefix, "down")
                    self.prefix = None
        self.target.event(code, phase)

    def perform(self, steps):
        for chord in steps:
            self.target.chord(*chord)

    def chord(self, *codes):
        self.target.chord(*codes)

    def release(self):
        self.prefix, self.used = None, False
        self.actions.clear()
        self.target.release()
