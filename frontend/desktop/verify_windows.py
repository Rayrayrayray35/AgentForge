"""Run against the packaged EXE only. Requires psutil and a free test port."""

import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener

import psutil

frontend = Path(__file__).resolve().parents[1]
binary = frontend / "node_modules/.pack/release/AgentForge.exe"
http = build_opener(ProxyHandler({}))
url = "http://127.0.0.1:8784/health"


def healthy():
    try:
        with http.open(url, timeout=1) as response:
            return json.load(response)["status"] == "ok"
    except OSError:
        return False


def verify():
    if healthy():
        raise RuntimeError("Port 8784 already in use")
    with TemporaryDirectory(prefix="AgentForge-test-") as temp:
        db = Path(temp) / "demo.sqlite3"
        log = Path(temp) / "desktop.log"
        proc = psutil.Popen([str(binary), "--no-browser", "--db", str(db), "--port", "8784"])
        try:

            def worker(previous=0):
                deadline = time.monotonic() + 18
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        raise RuntimeError("Tray exited")
                    if db.exists() and healthy():
                        pid = int(
                            log.read_text("utf8").split("Starting local worker ")[-1].split()[0]
                        )
                        if pid != previous:
                            return next(p for p in proc.children(recursive=True) if p.pid == pid)
                    time.sleep(0.25)
                raise TimeoutError("Service not ready")

            child = worker()
            print("Packaged service healthy", child.pid, flush=True)
            time.sleep(1.5)
            start = time.monotonic()
            child.terminate()
            replacement = worker(child.pid)
            elapsed = time.monotonic() - start
            print("Crash recovery", replacement.pid, round(elapsed, 2), "seconds", flush=True)
            assert elapsed < 10
            if "--browser" in sys.argv:
                subprocess.run(["node", "smoke.mjs"], check=True, cwd=frontend, timeout=190)
            with sqlite3.connect(db) as conn:
                assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
            conn.close()
        finally:
            if log.exists():
                print(log.read_text("utf8")[-550:])
            if proc.is_running():
                children = proc.children()
                for child in children:
                    child.terminate()
                try:
                    proc.wait(10)
                except psutil.TimeoutExpired:
                    proc.terminate()
                    proc.wait(5)
            for _ in range(20):
                if not healthy():
                    break
                time.sleep(0.25)
            time.sleep(1)
            assert not healthy()


if __name__ == "__main__":
    verify()
