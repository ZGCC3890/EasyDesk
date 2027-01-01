"""Issue standard coturn REST credentials only to a registered host at session start."""
from base64 import b64encode
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import time


class Turn:
    def __init__(self, url, secret):
        if not url.startswith("turn:") or not url.endswith("?transport=udp") or len(secret) < 32:
            raise ValueError("Invalid TURN settings")
        self.url = url
        self.secret = secret

    def joined(self):
        username = str(int(time.time()) + 3600) + ":" + secrets.token_hex(12)
        credential = b64encode(hmac.digest(self.secret, username.encode(), hashlib.sha1)).decode("ascii")
        return "joined " + json.dumps(dict(urls=self.url, username=username, credential=credential))

    @classmethod
    def load(cls):
        url = os.environ.get("EASYDESK_TURN_URL")
        if not url:
            return None
        rows = Path("/config/turnserver.conf").read_text().splitlines()
        key, = [line.split("=", 1)[1].strip() for line in rows if line.startswith("static-auth-secret=")]
        return cls(url, key.encode())
