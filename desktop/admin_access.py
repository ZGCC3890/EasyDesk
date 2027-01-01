"""Local approval for one controller on an elevated Windows desktop."""
import base64
import hashlib
import time
import winreg

import win32api
import win32con
import win32security
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

from protocol import route

# Only administrators may change this grant. A user-writable settings flag is
# never authority for unattended control of a high-integrity process.
STORE = r"SOFTWARE\EasyDesk\DesktopAccess"
ROOT = winreg.HKEY_LOCAL_MACHINE
CONTEXT = b"EasyDesk/desktop-access/1"


def fingerprint(public):
    text = hashlib.sha256(public).hexdigest()[:12].upper()
    return " ".join(text[i:i + 4] for i in range(0, 12, 4))


def verified_device(reply, binding):
    """Verify the controller's fresh proof against both nonces of this channel."""
    if not isinstance(reply, dict) or reply.get("t") != "deviceProof":
        return None
    try:
        public = base64.b64decode(reply["key"], validate=True)
        signature = base64.b64decode(reply["proof"], validate=True)
        if len(public) != 65 or public[0] != 4 or len(signature) != 64 or len(binding) != 64:
            return None
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
        der = utils.encode_dss_signature(int.from_bytes(signature[:32], "big"),
                                         int.from_bytes(signature[32:], "big"))
        key.verify(der, CONTEXT + binding, ec.ECDSA(hashes.SHA256()))
        return public
    except (InvalidSignature, KeyError, ValueError, TypeError):
        return None


class DesktopAccess:
    def __init__(self, code):
        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
        try:
            sid, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
        finally:
            token.Close()
        self.account = win32security.ConvertSidToStringSid(sid)
        self.host = bytes.fromhex(route(code))
        self.until = 0
        self.public = None
        try:
            with winreg.OpenKey(ROOT, STORE) as key:
                value, kind = winreg.QueryValueEx(key, self.account)
            if kind == winreg.REG_BINARY and len(value) == 97 and value[:32] == self.host:
                self.public = value[32:]
        except FileNotFoundError:
            pass

    @property
    def enrolling(self):
        return time.monotonic() < self.until

    @property
    def label(self):
        return fingerprint(self.public) if self.public else ""

    def prepare(self):
        if not self.public:
            self.until = time.monotonic() + 120

    def revoke(self):
        if self.public:
            try:
                with winreg.OpenKey(ROOT, STORE, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, self.account)
            except FileNotFoundError:
                pass
        self.public = None
        self.until = 0

    def enroll(self, public):
        if self.public:
            raise ValueError("请先关闭无人值守，再信任其他设备")
        with winreg.CreateKeyEx(ROOT, STORE, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, self.account, 0, winreg.REG_BINARY, self.host + public)
        self.public = public
        self.until = 0
