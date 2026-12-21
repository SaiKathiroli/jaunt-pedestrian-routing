"""M5-T03 live audit: one uvicorn on a free ephemeral port (never 8000) and one headless Chrome.

The HTTP layer replays every preset, the non-preset requests and the four negative cases against the live
server. The UI layer runs tests/js/ui_audit_m5.mjs in three phases; between them this launcher stops the
server and restarts it on the same port. Both processes are stopped in a finally block whatever happens.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from m4_browser import BrowserUnavailable, _call, _free_port, _port_open, _stop, find_chrome

ROOT = Path(__file__).resolve().parent.parent
DRIVER = Path(__file__).resolve().parent / "js" / "ui_audit_m5.mjs"

NON_PRESET = {
    "high-line route": ("/api/route", {"site": "high-line", "origin": {"lat": 40.7404, "lon": -74.0066},
                                       "destination": {"lat": 40.7487, "lon": -74.0042}, "mode": "elevation_aware",
                                       "origin_level": "ground", "destination_level": "elevated"}),
    "high-line compare": ("/api/compare", {"site": "high-line", "origin": {"lat": 40.7431, "lon": -74.0062},
                                           "destination": {"lat": 40.7476, "lon": -74.0048},
                                           "comparison_type": "baseline_vs_elevation_aware"}),
    "brooklyn-bridge route": ("/api/route", {"site": "brooklyn-bridge", "origin": {"lat": 40.7110, "lon": -74.0047},
                                             "destination": {"lat": 40.7097, "lon": -74.0008}, "mode": "elevation_aware"}),
    "brooklyn-bridge compare": ("/api/compare", {"site": "brooklyn-bridge", "origin": {"lat": 40.6995, "lon": -73.9905},
                                                 "destination": {"lat": 40.7010, "lon": -73.9870},
                                                 "comparison_type": "baseline_vs_elevation_aware"}),
}
NEGATIVE = {
    "invalid_request": ("/api/route", {"site": "high-line", "origin": {"lat": 40.74, "lon": -73.996},
                                       "destination": {"lat": 40.7408, "lon": -73.9955}, "mode": "walking"}),
    "outside_coverage": ("/api/route", {"origin": {"lat": 40.7829, "lon": -73.9654},
                                        "destination": {"lat": 40.7812, "lon": -73.9665}, "mode": "standard_2d"}),
    "no_snap": ("/api/route", {"site": "high-line", "origin": {"lat": 40.74, "lon": -73.996},
                               "destination": {"lat": 40.7408, "lon": -73.9955}, "origin_level": "elevated",
                               "mode": "elevation_aware"}),
    "no_path": ("/api/route", {"site": "high-line", "origin": {"lat": 40.7437176, "lon": -74.0119247},
                               "destination": {"lat": 40.7367263, "lon": -73.9974794}, "mode": "standard_2d"}),
}


def _serve(port):
    env = {k: v for k, v in os.environ.items() if k != "JAUNT_DATA_DIR"}
    return subprocess.Popen([sys.executable, "-m", "uvicorn", "app.api.main:app", "--host", "127.0.0.1", "--port", str(port),
                             "--log-level", "warning"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _wait_ready(base, seconds=120):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            status, body = _call(base, "/api/health")
            if status == 200 and body.get("status") == "ready":
                return time.monotonic()
        except OSError:
            pass
        time.sleep(0.25)
    raise RuntimeError("server did not become ready")


def _drive(node, base, devtools, phase):
    result = subprocess.run([node, str(DRIVER), base + "/", str(devtools), phase], capture_output=True, text=True,
                            encoding="utf-8", timeout=900)
    if result.returncode != 0:
        raise RuntimeError(f"UI audit phase {phase} failed: {result.stderr[-2000:]}")
    return json.loads(result.stdout)


def run_m5_audit():
    chrome, node = find_chrome(), shutil.which("node")
    if not chrome or not node:
        raise BrowserUnavailable(f"Chrome found: {bool(chrome)}, Node found: {bool(node)}")
    profile = Path(tempfile.mkdtemp(prefix="jaunt-m5-chrome-"))
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    browser = server = None
    audit = {"port": port, "chrome": Path(chrome).name}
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
        devtools = int(marker.read_text().splitlines()[0])

        started = time.monotonic()
        server = _serve(port)
        audit["startup_seconds"] = round(_wait_ready(base) - started, 1)

        status, health = _call(base, "/api/health")
        _, listing = _call(base, "/api/scenarios")
        audit["api"] = {"health_status": status, "health": health, "scenarios": listing["scenarios"], "presets": {},
                        "non_preset": {}, "negative": {}}
        for preset in listing["scenarios"]:
            code, body = _call(base, preset["endpoint"], preset["request"])
            audit["api"]["presets"][preset["id"]] = {"status": code, "endpoint": preset["endpoint"],
                                                     "request": preset["request"], "body": body}
        for name, (endpoint, body) in NON_PRESET.items():
            code, response = _call(base, endpoint, body)
            audit["api"]["non_preset"][name] = {"status": code, "endpoint": endpoint, "request": body, "body": response}
        for name, (endpoint, body) in NEGATIVE.items():
            code, response = _call(base, endpoint, body)
            audit["api"]["negative"][name] = {"status": code, "endpoint": endpoint, "request": body, "body": response}

        audit["main"] = _drive(node, base, devtools, "main")
        _stop(server)
        # On Windows the venv python.exe is a launcher; its child can hold the socket a moment after wait()
        # returns, so poll briefly instead of probing once (M6-T05). A port still open after 5 s still fails.
        closing = time.monotonic() + 5
        while _port_open(port) and time.monotonic() < closing:
            time.sleep(0.1)
        audit["port_closed_after_stop"] = not _port_open(port)
        audit["down"] = _drive(node, base, devtools, "down")
        restarted = time.monotonic()
        server = _serve(port)
        audit["restart_seconds"] = round(_wait_ready(base) - restarted, 1)
        audit["up"] = _drive(node, base, devtools, "up")
        return audit
    finally:
        _stop(server)
        _stop(browser)
        shutil.rmtree(profile, ignore_errors=True)
        if _port_open(port):
            raise RuntimeError(f"port {port} is still open after teardown")
