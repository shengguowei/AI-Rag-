"""Windows 打包入口：启动本地服务、打开浏览器，并提供一个小控制窗。"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

# 无控制台打包时，把 stdout/stderr 写到用户日志，避免 print 崩溃
def _crash_log(text: str) -> None:
    try:
        path = Path(os.getenv("TEMP") or ".") / "AI知识库-crash.log"
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\n" + text + "\n")
    except Exception:
        pass


def _redirect_logs() -> None:
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        base = Path(os.getenv("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "AI-KB" / "logs"
        base.mkdir(parents=True, exist_ok=True)
        log = open(base / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = log
        sys.stderr = log
    except OSError:
        # 某些企业策略会禁止未签名 exe 写 AppData；不要因此阻止应用启动
        devnull = open(os.devnull, "w", encoding="utf-8")
        sys.stdout = devnull
        sys.stderr = devnull


_redirect_logs()

import httpx
import tkinter as tk
import uvicorn
from tkinter import ttk

from kbrag.config import load_config
from kbrag.server import create_app


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def is_ours(port: int) -> bool:
    try:
        response = httpx.get(f"http://127.0.0.1:{port}/api/meta", timeout=1.5)
        data = response.json()
        return response.status_code == 200 and "kb" in data and "stats" in data
    except Exception:
        return False


def choose_port() -> tuple[int, bool]:
    for port in (8765, 8000, 8080, 8010, 8020):
        if is_ours(port):
            return port, True
        if port_free(port):
            return port, False
    raise RuntimeError("端口 8765/8000/8080/8010/8020 都被占用，请关闭占用程序后重试。")


def main() -> None:
    try:
        port, already = choose_port()
    except RuntimeError as exc:
        _messagebox(str(exc))
        return

    if already:
        webbrowser.open(f"http://127.0.0.1:{port}/")
        return

    try:
        cfg = load_config()
        app = create_app(cfg, build_if_missing=True)
    except Exception as exc:
        _messagebox(f"启动失败：{exc}\n\n日志：%LOCALAPPDATA%\\AI-KB\\logs\\app.log")
        return

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="info",
        loop="asyncio",
        http="h11",
        ws="none",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="kbrag-server", daemon=True)
    thread.start()

    root = tk.Tk()
    root.title("AI 知识库")
    root.geometry("440x236")
    root.resizable(False, False)
    root.configure(bg="#f4f7fb")

    style = ttk.Style(root)
    style.configure("Title.TLabel", font=("Microsoft YaHei UI", 16, "bold"))
    style.configure("Sub.TLabel", font=("Microsoft YaHei UI", 9), foreground="#64748b")
    style.configure("Status.TLabel", font=("Microsoft YaHei UI", 9), foreground="#0f766e")
    style.configure("Go.TButton", font=("Microsoft YaHei UI", 10, "bold"))

    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="AI 知识库", style="Title.TLabel").pack(anchor="w")
    ttk.Label(
        frame,
        text="本地 RAG · 引用回链 · 语音问答",
        style="Sub.TLabel",
    ).pack(anchor="w", pady=(2, 10))

    status_var = tk.StringVar(value="正在启动本地服务…")
    ttk.Label(frame, textvariable=status_var, style="Status.TLabel").pack(anchor="w")

    url_var = tk.StringVar(value=f"http://127.0.0.1:{port}/")
    ttk.Label(frame, textvariable=url_var, style="Sub.TLabel").pack(anchor="w", pady=(4, 12))

    buttons = ttk.Frame(frame)
    buttons.pack(fill="x")

    open_button = ttk.Button(
        buttons, text="打开界面", style="Go.TButton",
        command=lambda: webbrowser.open(f"http://127.0.0.1:{port}/"),
    )
    open_button.pack(side="left")
    open_button.state(["disabled"])

    def quit_app() -> None:
        status_var.set("正在退出…")
        server.should_exit = True
        root.update_idletasks()
        root.after(700, lambda: os._exit(0))

    ttk.Button(buttons, text="退出", command=quit_app).pack(side="left", padx=8)
    root.protocol("WM_DELETE_WINDOW", quit_app)

    def poll() -> None:
        try:
            response = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1.5)
            if response.status_code == 200:
                status_var.set("服务已启动 · 浏览器会自动打开")
                open_button.state(["!disabled"])
                webbrowser.open(f"http://127.0.0.1:{port}/")
                return
        except Exception:
            pass
        root.after(500, poll)

    root.after(500, poll)
    root.mainloop()


def _messagebox(message: str) -> None:
    _crash_log("MESSAGEBOX: " + message)
    import tkinter.messagebox as box
    from tkinter import Tk

    root = Tk()
    root.withdraw()
    box.showerror("AI 知识库", message)
    root.destroy()


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback
        _crash_log(traceback.format_exc())
        raise
