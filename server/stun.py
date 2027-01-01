"""Binding discovery only. The loopback-published UDP port expects FRP PROXY v2 datagrams."""

import asyncio
import os
import socket
import struct
import time
import zlib

PORT = 3478
MAGIC = 0x2112A442
PROXY = b"\r\n\r\n\0\r\nQUIT\n"
HEADER = struct.Struct("!HHI12s")


def binding(packet):
    if not 48 <= len(packet) <= 1024 or packet[:13] != PROXY + b"\x21":
        return None
    size = {0x12: 4, 0x22: 16}.get(packet[13])
    offset = 16 + int.from_bytes(packet[14:16], "big")
    if not size or offset < 20 + 2 * size or len(packet) < offset + HEADER.size:
        return None
    addr = packet[16 : 16 + size]
    port = int.from_bytes(packet[16 + 2 * size : 18 + 2 * size], "big")
    body = packet[offset:]
    method, length, magic, tx = HEADER.unpack_from(body)
    if not port or method != 1 or length != len(body) - 20 or magic != MAGIC or length % 4:
        return None
    i = HEADER.size
    while i < len(body):
        kind, n = struct.unpack_from("!HH", body, i)
        if kind == 0x8028:
            if (
                n != 4
                or i + 8 != len(body)
                or int.from_bytes(body[i + 4 :], "big") != zlib.crc32(body[:i]) ^ 0x5354554E
            ):
                return None
        elif kind < 0x8000:
            return None
        i += 4 + ((n + 3) & ~3)
    if i != len(body):
        return None
    mapped = struct.pack("!HHHH", 0x20, 4 + size, 1 if size == 4 else 2, port ^ (MAGIC >> 16))
    mapped += bytes(x ^ y for x, y in zip(addr, body[4:20]))
    msg = HEADER.pack(0x101, len(mapped) + 8, MAGIC, tx) + mapped
    return addr, msg + struct.pack("!HHI", 0x8028, 4, zlib.crc32(msg) ^ 0x5354554E)


class Discovery(asyncio.DatagramProtocol):
    def connection_made(self, transport):
        self.transport = transport
        self.flows = {}
        self.epoch = 0
        self.rate = {}

    def datagram_received(self, data, sender):
        now = int(time.monotonic())
        # frpc supplies the origin on the first datagram of a flow, not on every retry.
        if data.startswith(PROXY):
            self.flows.pop(sender, None)
            packet = data
        else:
            header, expiry = self.flows.get(sender, (None, 0))
            if not header or expiry < now:
                return
            packet = header + data
        result = binding(packet)
        if not result:
            return
        addr, response = result
        if now != self.epoch:
            self.epoch, self.rate = now, {}
            self.flows = {k: v for k, v in self.flows.items() if v[1] >= now}
        if self.rate.get(addr, 0) >= 32 or len(self.rate) >= 256:
            return
        self.rate[addr] = self.rate.get(addr, 0) + 1
        if len(self.flows) < 4096 and sender not in self.flows:
            self.flows[sender] = (packet[: 16 + int.from_bytes(packet[14:16], "big")], now + 45)
        # Never send to the address supplied by a header. Reply only to the incoming FRP flow.
        self.transport.sendto(response, sender)


def check():
    with socket.create_connection(("127.0.0.1", int(os.getenv("EASYDESK_PORT", "8765"))), 2):
        pass
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(2)
        probe = PROXY + b"\x21\x12\x00\x0c" + socket.inet_aton("127.0.0.1") * 2
        probe += struct.pack("!HH", 49152, PORT) + HEADER.pack(1, 0, MAGIC, os.urandom(12))
        s.sendto(probe, ("127.0.0.1", PORT))
        if s.recv(1024) != binding(probe)[1]:
            raise RuntimeError("STUN health check failed")


if __name__ == "__main__":
    check()
