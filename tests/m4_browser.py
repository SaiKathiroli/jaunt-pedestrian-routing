"""Launch a live Jaunt server and headless Chrome, run tests/js/browser_audit.mjs, and tear both down.

The server and Chrome's DevTools endpoint use free ephemeral ports, never 8000, and both processes are
stopped in a finally block whatever the audit does.
"""

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
AUDIT = Path(__file__).resolve().parent / "js" / "browser_audit.mjs"


class BrowserUnavailable(RuntimeError):
    pass


def find_chrome():
    candidates = [os.environ.get("JAUNT_CHROME")]
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            candidates.append(str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"))
    candidates += [shutil.which(name) for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")]
    candidates.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    return next((c for c in candidates if c and Path(c).is_file()), None)


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _port_open(port):
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def _stop(process):
    if process is None or process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        process.terminate()
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=15)


def _call(base, path, body=None):
    request = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def _replay_api(base):
    """The API layer: the same live server, over real HTTP, before it is stopped."""
    status, health = _call(base, "/api/health")
    _, listing = _call(base, "/api/scenarios")
    presets = {}
    for preset in listing["scenarios"]:
        code, body = _call(base, preset["endpoint"], preset["request"])
        presets[preset["id"]] = {"status": code, "endpoint": preset["endpoint"], "request": preset["request"], "body": body}
    return {"health_status": status, "health": health, "scenarios": listing["scenarios"], "presets": presets}


def run_browser_audit(screenshot_dir=None):
    chrome, node = find_chrome(), shutil.which("node")
    if not chrome or not node:
        raise BrowserUnavailable(f"Chrome found: {bool(chrome)}, Node found: {bool(node)}")
    profile = Path(tempfile.mkdtemp(prefix="jaunt-chrome-"))
    server_port = _free_port()
    browser = server = None
    try:
        browser = subprocess.Popen([chrome, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}",
                                    "--no-first-run", "--no-default-browser-check", "--disable-extensions", "about:blank"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        marker = profile / "DevToolsActivePort"
        deadline = time.monotonic() + 30
        while not (marker.exists() and marker.read_text().strip()) and time.monotonic() < deadline:
            time.sleep(0.1)
        if not marker.exists():
            raise BrowserUnavailable("Chrome did not open a DevTools port")
        devtools_port = int(marker.read_text().splitlines()[0])
        env = {k: v for k, v in os.environ.items() if k != "JAUNT_DATA_DIR"}
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.api.main:app", "--host", "127.0.0.1",
                                   "--port", str(server_port), "--log-level", "warning"],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        args = [node, str(AUDIT), f"http://127.0.0.1:{server_port}/", str(devtools_port)]
        if screenshot_dir is not None:
            Path(screenshot_dir).mkdir(parents=True, exist_ok=True)
            args.append(str(screenshot_dir))
        result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=900)
        if result.returncode != 0:
            raise RuntimeError(f"browser audit failed: {result.stderr[-2000:]}")
        audit = json.loads(result.stdout)
        audit["server_port"], audit["chrome"] = server_port, Path(chrome).name
        audit["api"] = _replay_api(f"http://127.0.0.1:{server_port}")
        return audit
    finally:
        _stop(server)
        _stop(browser)
        shutil.rmtree(profile, ignore_errors=True)
        if server is not None and _port_open(server_port):
            raise RuntimeError(f"port {server_port} is still open after teardown")
