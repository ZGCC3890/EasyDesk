"""Race TLS-authenticated WebSockets without registering duplicate device hosts."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import re
import socket
from statistics import median
import time
from urllib.parse import urlsplit

from websockets.sync.client import connect


def relay_config(prefix="", port=443):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("中继端口必须是 1 到 65535 的整数")
    if not isinstance(prefix, str):
        raise ValueError("服务器前缀无效")
    if not prefix:
        return dict(prefix="", port=port)
    host = prefix.strip().lower().removeprefix("wss://").removesuffix("/")
    if len(host) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in host.split(".")
    ):
        raise ValueError("请填写中继域名或 IPv4 地址，端口单独填写")
    return dict(prefix="wss://" + host, port=port)


def relay_origin(relay):
    if not relay["prefix"]:
        return ""
    return relay["prefix"] + ("" if relay["port"] == 443 else ":" + str(relay["port"]))


def _dial(url, ctx, address, compare):
    sock = socket.create_connection((address, urlsplit(url).port or 443), timeout=4)
    try:
        ws = connect(url, sock=sock, ssl=ctx, compression=None, open_timeout=5,
                     close_timeout=1, ping_interval=12, ping_timeout=10, max_size=300000,
                     additional_headers={"X-EasyDesk-ICE": "1"}, proxy=None)
    except Exception:
        sock.close()
        raise
    try:
        samples = []
        if compare:
            for _ in range(3):
                start = time.perf_counter()
                if not ws.ping().wait(1):
                    raise TimeoutError("中继响应超时")
                samples.append(time.perf_counter() - start)
        return median(samples) if samples else 0, ws
    except Exception:
        ws.close()
        raise


def _discard(job):
    if not job.cancelled() and not job.exception():
        job.result()[1].close()


def fastest(url, ctx):
    addresses = {}
    target = urlsplit(url)
    for family, _, _, _, address in socket.getaddrinfo(target.hostname, target.port or 443, type=socket.SOCK_STREAM):
        addresses.setdefault(family, address[0])
    if not addresses:
        raise OSError("中继域名无法解析")
    if len(addresses) == 1:
        return _dial(url, ctx, next(iter(addresses.values())), False)[1]
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="route")
    jobs = {pool.submit(_dial, url, ctx, ip, True) for ip in addresses.values()}
    winner = None
    try:
        pending = jobs
        while pending and not winner:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            valid = [job for job in done if not job.exception()]
            if valid:
                # Let a slightly slower handshake compete on steady latency.
                wait(pending, timeout=.14)
                winner = min((j for j in jobs if j.done() and not j.exception()), key=lambda j: j.result()[0])
        if winner is None:
            raise OSError("中继连接失败")
        return winner.result()[1]
    finally:
        for job in jobs:
            if job is not winner:
                job.add_done_callback(_discard)
        pool.shutdown(wait=False)
