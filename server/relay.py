"""One host and one controller per provisioned route. No content logging."""

import asyncio
from collections import defaultdict, deque
import hashlib
import json
import logging
import os
import time
from pathlib import Path
from stun import Discovery, PORT
from ice import Turn
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

turn = None
slots = {}
attempts = defaultdict(deque)
registry = set()
PATH = "/easydesk/ws"


def allowed(ip):
    now = time.monotonic()
    if len(attempts) > 4096:
        for k in list(attempts):
            if not attempts[k] or attempts[k][-1] < now - 60:
                del attempts[k]
        if len(attempts) > 4096:
            return False
    q = attempts[ip]
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= 60:
        return False
    q.append(now)
    return True


async def pump(source, dest):
    async for packet in source:
        # A fixed, local timing probe, separate from the ordered encrypted data channel.
        if packet == "probe":
            await source.send("probe " + str(round(dest.latency * 1000)))
            continue
        if not isinstance(packet, bytes):
            return
        await dest.send(packet)


async def session(ws):
    if ws.request.path != PATH or not allowed(
        ws.request.headers.get("X-Real-IP", ws.remote_address[0])
    ):
        return await ws.close(4003, "denied")
    try:
        msg = await asyncio.wait_for(ws.recv(), 6)
        if not isinstance(msg, str) or len(msg) > 200:
            return
        role, value = msg.split(" ", 1)
        if len(value) != 64 or len(bytes.fromhex(value)) != 32:
            return
        if role == "host":
            route = hashlib.sha256(bytes.fromhex(value)).hexdigest()
            if route not in registry or route in slots:
                return await ws.close(4003, "denied")
            link = [ws, None]
            slots[route] = link
            try:
                await ws.send("online")
                await ws.wait_closed()
            finally:
                slots.pop(route, None)
                if link[1]:
                    await link[1].close(4000, "disconnected")
            return
        if role != "join" or value not in slots:
            return await ws.close(4004, "offline")
        link = slots[value]
        if link[1]:
            return await ws.close(4009, "busy")
        link[1] = ws
        host = link[0]
        try:
            ice = turn and host.request.headers.get("X-EasyDesk-ICE") == "1"
            await host.send(turn.joined() if ice else "joined")
            jobs = [asyncio.create_task(pump(ws, host)), asyncio.create_task(pump(host, ws))]
            try:
                await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for t in jobs:
                    t.cancel()
                await asyncio.gather(*jobs, return_exceptions=True)
        finally:
            await host.close(4000, "disconnected")
    except (ValueError, ConnectionClosed, asyncio.TimeoutError, KeyError):
        return


async def main():
    global turn
    turn = Turn.load()
    routes = json.loads(Path("/config/registry.json").read_text())
    if not isinstance(routes, list) or not routes or not all(
        isinstance(route, str) and len(route) == 64 and all(c in "0123456789abcdef" for c in route)
        for route in routes
    ):
        raise RuntimeError("registry.json must be a nonempty array of 64-character lowercase hex route IDs")
    registry.update(routes)
    logging.getLogger("websockets.server").setLevel(logging.CRITICAL)
    async with serve(
        session,
        "0.0.0.0",
        int(os.getenv("EASYDESK_PORT", "8765")),
        compression=None,
        max_size=4194304,
        max_queue=2,
        write_limit=16384,
        ping_interval=3,
        ping_timeout=10,
        close_timeout=2,
    ):
        transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            Discovery, local_addr=("0.0.0.0", PORT)
        )
        try:
            print("EasyDesk relay and address discovery ready")
            await asyncio.Future()
        finally:
            transport.close()


if __name__ == "__main__":
    asyncio.run(main())
