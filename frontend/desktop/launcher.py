"""Serve the compiled Studio and the repository API in one local process."""
import argparse
import json
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen

import uvicorn
from app.main import app
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware


def ready(url):
    try:
        with urlopen(url + "/health", timeout=1) as response:
            return json.load(response).get("service") == "agentforge-api"
    except (OSError, ValueError):
        return False


def open_browser(url):
    for _ in range(60):
        if ready(url):
            webbrowser.open(url)
            break
        time.sleep(0.2)


if __name__ == "__main__":
    os.environ.setdefault("AGENTFORGE_REQUIRE_AUTH", "1")
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", type=Path)
    args = parser.parse_args()
    if args.db or args.port == 8765:
        folder = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
        app.state.db_path = args.db or folder / "data" / "agentforge.sqlite3"
        print(f"Local storage: {app.state.db_path}")
    url = f"http://127.0.0.1:{args.port}"
    if ready(url):
        if not args.no_browser:
            webbrowser.open(url)
        sys.exit()
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.mount("/", StaticFiles(directory=root / "dist", html=True), name="studio")
    print(f"AgentForge Studio  |  {url}  |  Ctrl+C to stop")
    print("Local prototype. No real email is sent.")
    if not args.no_browser:
        threading.Thread(target=open_browser, args=(url,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, ws="none")
