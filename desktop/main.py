import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser

from host import CONFIG, HOME, WIN, Host, route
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
        if (
            self.path != "/local"
            or self.headers.get("Host") != address
            or self.headers.get("Origin") != "http://" + address
            or not secrets.compare_digest(self.headers.get("X-Session", ""), token)
        ):
            return self.send_error(403)
        try:
            n = int(self.headers["Content-Length"])
            if n < 1 or n > 4096:
                raise ValueError()
            result = host.local(json.loads(self.rfile.read(n)))
        except (OSError, KeyError, ValueError) as exc:
            result = {"error": str(exc)}
        self.reply(json.dumps(result).encode())


def launch(url):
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
    if path:
        subprocess.Popen(
            [
                path,
                "--app=" + url,
                "--user-data-dir=" + str(HOME / "view"),
                "--no-first-run",
                "--class=EasyDesk",
                "--window-size=1152,822",
                "--no-default-browser-check",
            ]
        )
    else:
        webbrowser.open(url)


if __name__ == "__main__":
    os.umask(0o077)
    background = "--background" in sys.argv
    attended = False
    if WIN:
        from devices import integrity

        level = integrity(os.getpid())
        if level is None or level >= 0x4000:
            sys.exit("无法确认交互式用户权限")
        attended = level >= 0x3000
        if sys.argv[1:2] == ["--set-startup"]:
            if not attended or not getattr(sys, "frozen", False):
                sys.exit(1)
            from startup_windows import configure

            sys.exit(configure(sys.argv[2:]))
        if attended and not CONFIG.is_file():
            from tkinter import messagebox
            messagebox.showwarning("EasyDesk", "请先使用普通权限完成本机设置。")
            sys.exit(1)
    host = Host(attended=attended)
    if "--route" in sys.argv:
        print(route(host.config["code"]))
        sys.exit()
    if RUNTIME.exists():
        try:
            prior = json.loads(RUNTIME.read_text())
            with socket.create_connection(("127.0.0.1", prior["port"]), 0.5):
                if attended:
                    from tkinter import messagebox
                    messagebox.showinfo("EasyDesk", "普通权限实例正在运行，请先从本机托盘退出 EasyDesk。")
                elif not background:
                    launch("http://127.0.0.1:" + str(prior["port"]) + "/#" + prior["token"])
                sys.exit()
        except (OSError, ValueError, KeyError):
            pass
    if attended:
        # No browser, local HTTP control interface or saved session token at high integrity.
        from attended import run
        run(host)
        sys.exit()
    token = secrets.token_urlsafe(32)
    # Keep the origin stable for devices saved between dashboard launches.
    port_file = HOME / "dashboard.port"
    port = int(port_file.read_text()) if port_file.exists() else 0
    server = ThreadingHTTPServer(("127.0.0.1", port), Dashboard)
    port_file.write_text(str(server.server_port))
    address = "127.0.0.1:" + str(server.server_port)
    RUNTIME.write_text(json.dumps(dict(port=server.server_port, token=token)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host.updates.control("check")

    def window():
        launch("http://" + address + "/#" + token)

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
        RUNTIME.unlink(missing_ok=True)
