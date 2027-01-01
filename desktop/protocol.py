import base64
import hashlib
import json
import os
import threading
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def secret(code):
    data = base64.urlsafe_b64decode(code + "==")
    if len(data) != 16 or base64.urlsafe_b64encode(data).decode()[:-2] != code:
        raise ValueError("配对码无效")
    return data


def publisher(code):
    return hashlib.sha256(b"EasyDesk-publish" + secret(code)).digest()


def route(code):
    return hashlib.sha256(publisher(code)).hexdigest()


class Channel:
    def __init__(self, ws, code, host=True):
        self.ws = ws
        self.writable = threading.Condition()
        self.writing = False
        self.waiting = [0, 0, 0]
        mine = os.urandom(32)
        ws.send(mine)
        peer = ws.recv(timeout=8)
        if not isinstance(peer, bytes) or len(peer) != 32:
            raise ValueError("handshake")
        salt = mine + peer if host else peer + mine
        self.binding = salt
        key = HKDF(algorithm=hashes.SHA256(), length=64, salt=salt, info=b"EasyDesk/1").derive(
            secret(code)
        )
        self.tx, self.rx = AESGCM(key[:32]), AESGCM(key[32:])
        if not host:
            self.tx, self.rx = self.rx, self.tx
        self.i = self.j = 0

    def send(self, data):
        if isinstance(data, dict):
            data = b"J" + json.dumps(data, ensure_ascii=False).encode()
        # Keep one encrypted writer. Between fragments prefer control, then
        # live audio, then video. Assign sequence numbers only after admission.
        lane = 2 if data[:1] == b"M" else 1 if data[:1] == b"S" else 0
        with self.writable:
            self.waiting[lane] += 1
            try:
                self.writable.wait_for(lambda: not self.writing and not any(self.waiting[:lane]))
                self.writing = True
            finally:
                self.waiting[lane] -= 1
        try:
            self.i += 1
            self.ws.send(self.tx.encrypt(self.i.to_bytes(12, "big"), data, None))
        finally:
            with self.writable:
                self.writing = False
                self.writable.notify_all()

    def read(self, timeout=15):
        data = self.ws.recv(timeout=timeout)
        self.j += 1
        return self.rx.decrypt(self.j.to_bytes(12, "big"), data, None)

    def message(self, timeout=15):
        value = self.read(timeout)
        if value[:1] != b"J" or len(value) > 32768:
            raise ValueError("message")
        return json.loads(value[1:])
