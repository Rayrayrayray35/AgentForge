"""Windows tray supervisor and a separate, restartable loopback service."""

import argparse
import ctypes
import json
import logging
import multiprocessing as mp
import os
import sys
import threading
import time
import webbrowser
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

log = logging.getLogger("agentforge")
local = build_opener(ProxyHandler({}))


def ready(url):
    try:
        with local.open(url + "/health", timeout=1) as response:
            return json.load(response).get("service") == "agentforge-api"
    except (OSError, ValueError):
        return False


def configure_log(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            RotatingFileHandler(folder / name, maxBytes=500_000, backupCount=2, encoding="utf-8")
        ],
    )


def serve(port, db, stop):
    os.environ["AGENTFORGE_REQUIRE_AUTH"] = "1"
    configure_log(db.parent, "service.log")
    import uvicorn
    from app.main import app
    from fastapi.staticfiles import StaticFiles
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    app.state.db_path = db
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.mount("/", StaticFiles(directory=root / "dist", html=True), name="studio")
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_config=None,
            access_log=False,
            ws="none",
        )
    )

    def shutdown():
        try:
            stop.recv_bytes()
        except (EOFError, OSError):
            pass
        server.should_exit = True

    threading.Thread(target=shutdown, daemon=True).start()
    try:
        server.run()
    except Exception:
        log.exception("Service stopped")
        raise


class Supervisor:
    def __init__(self, args):
        self.args = args
        self.url = f"http://127.0.0.1:{args.port}"
        self.running = threading.Event()
        self.exit = threading.Event()
        self.restart = threading.Event()
        self.show = threading.Event()
        self.status = "服务启动中"
        if not args.no_browser:
            self.show.set()

    def open(self):
        self.show.set()
        if self.status.startswith("启动失败"):
            self.restart.set()

    def change(self, status):
        if self.status == status:
            return
        self.status = status
        log.info(status)
        if not self.exit.is_set():
            self.icon.title = "AgentForge · " + status
            self.icon.update_menu()

    def monitor(self):
        failures = deque()
        while not self.exit.is_set():
            self.restart.clear()
            if len(failures) >= 4 and time.monotonic() - failures[0] < 120:
                self.change("启动失败，请检查日志后重试")
                while not self.exit.wait(0.5) and not self.restart.is_set():
                    pass
                failures.clear()
                continue
            if ready(self.url):
                self.change("启动失败，端口已在使用")
                failures.append(time.monotonic())
                self.exit.wait(2)
                continue
            stop, controller = mp.Pipe(duplex=False)
            child = mp.Process(target=serve, args=(self.args.port, self.args.db, stop))
            child.start()
            stop.close()
            log.info("Starting local worker %s", child.pid)
            started = time.monotonic()
            misses = 0
            try:
                while child.is_alive() and not self.exit.is_set() and not self.restart.is_set():
                    if ready(self.url):
                        self.running.set()
                        misses = 0
                        self.change("本地服务正常")
                        if self.show.is_set():
                            self.show.clear()
                            webbrowser.open(self.url)
                    elif self.running.is_set() or time.monotonic() - started > 20:
                        misses += 1
                        self.change("正在检查连接")
                        if misses >= 3:
                            break
                    self.exit.wait(1 if self.running.is_set() else 0.25)
            finally:
                self.running.clear()
                controller.close()
                child.join(8)
                if child.is_alive():
                    child.terminate()
                    child.join(3)
                child.close()
            if not self.restart.is_set():
                failures.append(time.monotonic())
                while failures and time.monotonic() - failures[0] >= 120:
                    failures.popleft()
            if not self.exit.is_set():
                self.change("正在重新启动")
                self.exit.wait(1)

    def run(self):
        import pystray
        from PIL import Image, ImageDraw

        image = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((0, 0, 63, 63), 16, fill="#4659E8")
        for y in (42, 32, 22):
            draw.polygon(
                [(10, y), (32, y - 12), (54, y), (32, y + 12)],
                fill="white",
                outline="#4659E8",
                width=3,
            )
        item = pystray.MenuItem
        menu = pystray.Menu(
            item("打开工作台", self.open, default=True),
            item(lambda _: self.status, None, enabled=False),
            item("重新启动本地服务", lambda: self.restart.set()),
            item("打开日志目录", lambda: os.startfile(self.args.db.parent)),
            pystray.Menu.SEPARATOR,
            item("退出 AgentForge", lambda icon: icon.stop()),
        )
        self.icon = pystray.Icon("AgentForge", image, "AgentForge · 服务启动中", menu)
        thread = threading.Thread(target=self.monitor)

        def setup(icon):
            icon.visible = True
            thread.start()

        try:
            self.icon.run(setup=setup)
        finally:
            self.exit.set()
            if thread.is_alive():
                thread.join()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", type=Path)
    args = parser.parse_args()
    folder = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
    args.db = (args.db or folder / "data" / "agentforge.sqlite3").resolve()
    supervisor = Supervisor(args)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, f"Local\\AgentForge-Tray-{args.port}")
    if not handle:
        raise ctypes.WinError()
    if ctypes.get_last_error() == 183 or ready(supervisor.url):
        if not args.no_browser:
            for _ in range(35):
                if ready(supervisor.url):
                    webbrowser.open(supervisor.url)
                    return
                time.sleep(0.25)
            ctypes.windll.user32.MessageBoxW(
                None, "请在托盘菜单中选择重新启动本地服务。", "AgentForge", 48
            )
        return
    configure_log(args.db.parent, "desktop.log")
    try:
        supervisor.run()
    except Exception:
        log.exception("Desktop startup failed")
        if not args.no_browser:
            ctypes.windll.user32.MessageBoxW(
                None, "启动失败，请检查 data 目录中的日志。", "AgentForge", 16
            )


if __name__ == "__main__":
    mp.freeze_support()
    main()
