"""M4-V01 and M4-V11 (foundation): the offline interface, its local assets and the readiness contract."""

from hashlib import sha256
from html.parser import HTMLParser
import json
import re
import threading
import time

from fastapi.testclient import TestClient
import pytest

from app.api.main import STATIC_DIR, create_app
from app.api.state import assemble_state, load_app_state

SECTIONS = ("app-header", "scenario-selector", "comparison-context", "map-area", "segment-legend", "route-summaries",
            "comparison-findings", "elevation-profiles", "navigation-instructions", "diagnostics", "error-panel")
EXTERNAL = re.compile(r"(?:https?:)?//(?!www\.w3\.org/2000/svg)[a-z0-9.-]+\.[a-z]{2,}", re.IGNORECASE)
CDN_HINTS = ("unpkg", "jsdelivr", "cdnjs", "fonts.googleapis", "tile.openstreetmap", "{z}/{x}/{y}")


class _Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "script" and attrs.get("src"):
            self.urls.append(attrs["src"])
        if tag == "link" and attrs.get("href"):
            self.urls.append(attrs["href"])


@pytest.fixture(scope="module")
def ready_client(graphs, data_dir):
    with TestClient(create_app(data_dir, loader=lambda directory: assemble_state(directory, dict(graphs)))) as client:
        yield client


def _page(client):
    parser = _Assets()
    response = client.get("/")
    parser.feed(response.text)
    return response, parser


def test_root_serves_the_interface_shell(ready_client):
    response, page = _page(ready_client)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert set(SECTIONS) <= page.ids
    text = response.text
    for credit in ("OpenStreetMap contributors", "USGS 3DEP", "NY_CMPG_2013", "NOAA 2017", "Leaflet 1.9.4", "Chart.js 4.4.9"):
        assert credit in text
    assert 'role="alert"' in text and 'aria-live="polite"' in text and '<html lang="en">' in text


def test_page_assets_are_local_and_served(ready_client):
    _, page = _page(ready_client)
    local = [u for u in page.urls if not u.startswith("data:")]
    assert local and all(u.startswith("/static/") for u in local)
    assert not any(EXTERNAL.match(u) for u in local)
    for url in local:
        response = ready_client.get(url)
        assert response.status_code == 200 and response.content, url


def test_vendor_files_match_their_pinned_hashes(ready_client):
    versions = ready_client.get("/static/vendor/VERSIONS.json").json()
    assert {lib["name"]: lib["version"] for lib in versions["libraries"]} == {"leaflet": "1.9.4", "chart.js": "4.4.9"}
    for library in versions["libraries"]:
        assert library["license_file"] in library["files_sha256"]
        for path, digest in library["files_sha256"].items():
            response = ready_client.get(f"/static/vendor/{path}")
            assert response.status_code == 200 and sha256(response.content).hexdigest() == digest, path
    for icon in ("marker-icon.png", "marker-icon-2x.png", "marker-shadow.png", "layers.png", "layers-2x.png"):
        assert ready_client.get(f"/static/vendor/leaflet/images/{icon}").status_code == 200


def test_own_assets_reference_nothing_remote():
    for name in ("index.html", "styles.css", "app.js"):
        text = (STATIC_DIR / name).read_text(encoding="utf-8")
        assert not EXTERNAL.search(text.replace("http://www.w3.org/2000/svg", "")), name
        assert not any(hint in text for hint in CDN_HINTS), name
        assert "@import" not in text
    assert 'imagePath = "/static/vendor/leaflet/images/"' in (STATIC_DIR / "app.js").read_text(encoding="utf-8")


def test_unknown_paths_keep_the_json_envelope(ready_client):
    for path in ("/api/nonexistent", "/does-not-exist", "/static/missing.js", "/docs", "/redoc", "/openapi.json"):
        response = ready_client.get(path)
        assert response.status_code == 404, path
        assert response.json()["error"]["code"] == "not_found", path
    assert ready_client.post("/").status_code == 405 and ready_client.post("/").json()["error"]["code"] == "method_not_allowed"


def test_interface_is_served_independently_of_the_working_directory(ready_client, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert ready_client.get("/").status_code == 200
    assert ready_client.get("/static/app.js").status_code == 200


def test_readiness_contract_states(data_dir, graphs, tmp_path):
    before = TestClient(create_app(data_dir))
    health = before.get("/api/health")
    assert (health.status_code, health.json()["status"], health.json()["manifest_status"]) == (503, "not_ready", "unchecked")
    assert before.get("/api/scenarios").json() == {"scenarios": []}
    assert before.get("/").status_code == 200
    with TestClient(create_app(loader=lambda _: load_app_state(tmp_path))) as failed:
        body = failed.get("/api/health").json()
        assert (body["status"], body["manifest_status"]) == ("not_ready", "failed")
        assert failed.get("/").status_code == 200


def test_background_startup_serves_the_loading_state_first(graphs, data_dir):
    release = threading.Event()

    def slow_loader(directory):
        release.wait(30)
        return assemble_state(directory, dict(graphs))

    with TestClient(create_app(data_dir, loader=slow_loader, load_in_background=True)) as client:
        loading = client.get("/api/health")
        assert loading.status_code == 503 and loading.json()["manifest_status"] == "unchecked"
        assert client.get("/").status_code == 200 and client.get("/api/scenarios").json() == {"scenarios": []}
        release.set()
        for _ in range(100):
            if client.get("/api/health").status_code == 200:
                break
            time.sleep(0.1)
        ready = client.get("/api/health").json()
        assert ready["status"] == "ready" and len(client.get("/api/scenarios").json()["scenarios"]) == 8


def test_background_startup_reports_unexpected_loader_errors(data_dir):
    def broken(_):
        raise RuntimeError("boom")

    with TestClient(create_app(data_dir, loader=broken, load_in_background=True)) as client:
        for _ in range(100):
            body = client.get("/api/health").json()
            if body["manifest_status"] != "unchecked":
                break
            time.sleep(0.05)
        assert (body["status"], body["manifest_status"]) == ("not_ready", "failed")


def test_ready_contract_matches_what_the_interface_reads(ready_client):
    health = ready_client.get("/api/health")
    body = health.json()
    assert health.status_code == 200 and body["status"] == "ready" and body["manifest_status"] == "verified"
    script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    for site in body["sites"].values():
        assert site["elevation_status"] in ("available", "partial", "unavailable")
        assert f"{site['elevation_status']}:" in script
    scenarios = ready_client.get("/api/scenarios").json()["scenarios"]
    assert len(scenarios) == 8 and all({"id", "title", "endpoint", "request"} <= set(s) for s in scenarios)


def test_site_asset_status_is_never_called_a_complete_profile():
    for name in ("index.html", "app.js"):
        text = (STATIC_DIR / name).read_text(encoding="utf-8").lower()
        assert "complete elevation" not in text and "complete profile" not in text
    script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "completeness evaluated per route" in script and "missing layer will return null heights" in script
    assert "routes return null heights with warnings" in script


def test_vendor_manifest_is_valid_json_on_disk():
    payload = json.loads((STATIC_DIR / "vendor" / "VERSIONS.json").read_text(encoding="utf-8"))
    assert all(lib["source"].startswith("https://registry.npmjs.org/") for lib in payload["libraries"])
