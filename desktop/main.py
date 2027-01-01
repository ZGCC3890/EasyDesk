from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser

from host import HOME, WIN, Host, route, settings
from routes import relay_origin
import tray
from keyboard_layout import ASSETS

RUNTIME = HOME / "session.json"
TYPES = {
    "js": "text/javascript",
    "css": "text/css",
    "html": "text/html",
    "svg": "image/svg+xml",
    "json": "application/json",
}
FILES = {"/" + p.name: p.name for p in ASSETS.iterdir() if p.is_file() and p.suffix[1:] in TYPES}
FILES["/"] = "index.html"


class Dashboard(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'self'; connect-src 'self' {relay_origin(host.config['relay'])}; "
            "img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path not in FILES or self.headers.get("Host") != address:
            return self.send_error(404)
        src = ASSETS / FILES[self.path]
        self.reply(src.read_bytes(), TYPES[src.suffix[1:]])

    def do_POST(self):
        showing = self.path == "/show" and host.elevated
        if (
            (self.path != "/local" and not showing)
            or self.headers.get("Host") != address
            or self.headers.get("Origin") != "http://" + address
            or not secrets.compare_digest(self.headers.get("X-Session", ""), activation if showing else token)
        ):
            return self.send_error(403)
        try:
            n = int(self.headers["Content-Length"])
            if n < 1 or n > 4096:
                raise ValueError()
            data = json.loads(self.rfile.read(n))
            if not isinstance(data, dict):
                raise ValueError("无效请求")
            if showing:
                if not data.get("background"):
                    window()
                result = {}
            else:
                result = host.local(data)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            result = {"error": str(exc)}
        self.reply(json.dumps(result).encode())


def launch(url, *, elevated=False):
    candidates = [shutil.which("google-chrome"), shutil.which("chromium")]
    if WIN:
        candidates = [
            str(Path(os.environ.get(x, "")) / p)
            for x, p in [
                ("PROGRAMFILES", "Google/Chrome/Application/chrome.exe"),
                ("PROGRAMFILES(X86)", "Microsoft/Edge/Application/msedge.exe"),
            ]
        ]
    path = next((x for x in candidates if x and Path(x).is_file()), None)
    args = [
        "--app=" + url,
        "--user-data-dir=" + str(HOME / "view"),
        "--no-first-run",
        "--class=EasyDesk",
        "--window-size=1152,822",
        "--no-default-browser-check",
    ]
    if elevated:
        from windows_ui import open_as_desktop_user

        open_as_desktop_user(path or url, args if path else [])
    elif path:
        subprocess.Popen([path, *args])
    else:
        webbrowser.open(url)


def existing_instance(elevated, background):
    try:
        prior = json.loads(RUNTIME.read_text())
        port = prior["port"]
        if type(port) is not int or not 0 < port < 65536:
            return False
        origin = f"http://127.0.0.1:{port}"
        activation = prior.get("activation")
        key = activation or prior["token"]

        def request(op, **params):
            conn = HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                conn.request("POST", "/show" if op == "show" else "/local",
                             json.dumps(dict(op=op, **params)),
                             {"Origin": origin, "X-Session": key, "Content-Type": "application/json"})
                response = conn.getresponse()
                if response.status != 200:
                    raise ValueError()
                return json.loads(response.read(256 * 1024))
            finally:
                conn.close()

        if activation:
            request("show", background=background)
            return True
        state = request("status")
        if elevated:
            # Older instances don't recognize onlyIfIdle, so check before asking them to quit.
            idle = not state["connected"] and not state["pending"]
            if idle and "elevated" not in state:
                idle = request("update", action="status")["phase"] not in ("downloading", "installing")
            if idle:
                result = request("quit", onlyIfIdle=True)
                if not result.get("busy") and not result.get("error"):
                    for _ in range(80):
                        if not RUNTIME.exists():
                            return False
                        time.sleep(0.1)
                    raise SystemExit("等待原实例退出超时，请稍后重试")
            if not background:
                from tkinter import messagebox

                messagebox.showinfo("EasyDesk", "正在连接或更新，已保留普通权限。请结束后再以管理员身份启动。")
        if not background:
            launch(origin + "/#" + key, elevated=elevated)
        return True
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return False


if __name__ == "__main__":
    os.umask(0o077)
    background = "--background" in sys.argv
    elevated = False
    if WIN:
        from devices import integrity

        level = integrity(os.getpid())
        if level is None or level >= 0x4000:
            sys.exit("无法确认交互式用户权限")
        elevated = level >= 0x3000
        if sys.argv[1:2] == ["--set-startup"]:
            if not elevated or not getattr(sys, "frozen", False):
                sys.exit(1)
            from startup_windows import configure

            sys.exit(configure(sys.argv[2:]))
    if "--route" in sys.argv:
        print(route(settings()["code"]))
        sys.exit()
    if existing_instance(elevated, background):
        sys.exit()
    host = Host(elevated=elevated)
    token = secrets.token_urlsafe(32)
    # Keep the origin stable for devices saved between dashboard launches.
    port_file = HOME / "dashboard.port"
    port = int(port_file.read_text()) if port_file.exists() else 0
    server = ThreadingHTTPServer(("127.0.0.1", port), Dashboard)
    port_file.write_text(str(server.server_port))
    address = "127.0.0.1:" + str(server.server_port)

    def window():
        launch("http://" + address + "/#" + token, elevated=elevated)

    # An elevated instance keeps its control token in memory. Reopening only requests a window.
    activation = secrets.token_urlsafe(32) if elevated else None
    runtime = dict(activation=activation) if elevated else dict(token=token)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    RUNTIME.write_text(json.dumps(dict(port=server.server_port, **runtime)))
    host.updates.control("check")
    if not background:
        window()
    agent = threading.Thread(target=host.run, name="EasyDesk host", daemon=True)
    agent.start()
    try:
        tray.run(host, window)
    finally:
        host.local({"op": "quit"})
        agent.join(3)
        server.shutdown()
        server.server_close()
        RUNTIME.unlink(missing_ok=True)
