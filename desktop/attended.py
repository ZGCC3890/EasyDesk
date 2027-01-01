"""Local consent window for an interactive Windows administrator launch."""

import threading
import time
import tkinter as tk
from tkinter import messagebox

from devices import unlocked


def run(host):
    root = tk.Tk()
    root.withdraw()
    if not host.attended or not host.config["enabled"] or not unlocked():
        messagebox.showwarning("EasyDesk", "请在已解锁的桌面用普通权限打开并允许远程连接。", parent=root)
        root.destroy()
        return
    root.title("EasyDesk  ·  管理员会话")
    root.configure(bg="#ffffff")
    root.resizable(False, False)
    body = tk.Frame(root, bg="white", padx=26, pady=22)
    body.pack()

    def label(text, size, color, weight="normal"):
        item = tk.Label(body, text=text, font=("Microsoft YaHei UI", size, weight), fg=color,
                        bg="white", justify="left", anchor="w")
        item.pack(anchor="w", fill="x", pady=4)
        return item

    label("EasyDesk   /   管理员会话", 10, "#285ff1", "bold")
    status = label("准备连接", 16, "#141f36", "bold")
    label("允许后，配对设备可操作此电脑上的管理员窗口。\n仅限一次远程桌面连接，断开后自动退出。", 10, "#465875")
    actions = tk.Frame(body, bg="white")
    actions.pack(fill="x", pady=(18, 0))

    def button(text, callback, fg, bg):
        return tk.Button(actions, text=text, command=callback, fg=fg, bg=bg, activebackground=bg,
                         activeforeground=fg, font=("Microsoft YaHei UI", 10, "bold"),
                         relief="flat", borderwidth=0, padx=20, pady=8, cursor="hand2")

    def approve():
        if host.pending and unlocked():
            allow.configure(state="disabled")
            host.local({"op": "allow"})

    cancel = button("结束并退出", root.quit, "#344461", "#edf2fa")
    cancel.pack(side="left")
    allow = button("允许本次连接", approve, "white", "#285ff1")
    root.protocol("WM_DELETE_WINDOW", root.quit)
    root.bind("<Escape>", lambda _: root.quit())
    root.update_idletasks()
    x = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
    y = (root.winfo_screenheight() - root.winfo_reqheight()) // 2
    root.geometry(f"+{max(x, 0)}+{max(y, 0)}")
    root.deiconify()
    deadline = time.monotonic() + 300
    agent = threading.Thread(target=host.run, name="EasyDesk attended", daemon=True)

    def update():
        state = host.local({"op": "status"})
        if host.stop.is_set() or not agent.is_alive():
            root.quit()
            return
        if not state["connected"] and time.monotonic() >= deadline:
            root.quit()
            return
        status.configure(text=state["status"])
        if state["pending"] and not allow.winfo_manager():
            allow.pack(side="right", padx=(18, 0))
            root.deiconify()
            root.lift()
            root.bell()
        elif not state["pending"] and allow.winfo_manager():
            allow.pack_forget()
            if state["connected"]:
                root.iconify()
        root.after(180, update)

    agent.start()
    try:
        update()
        root.mainloop()
    finally:
        host.local({"op": "quit"})
        agent.join(3)
        root.destroy()
