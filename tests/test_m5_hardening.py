"""M5-V13 release hygiene guards (M5-R09). Live container evidence is in docs/m5-hardening-and-deployment.md."""

from fnmatch import fnmatch
import json
from pathlib import Path
import re
import subprocess

from fastapi.testclient import TestClient
import pytest

from app.api import main as api_main
from app.api.main import create_app
from app.api.state import assemble_state, load_app_state

ROOT = Path(__file__).resolve().parents[1]
# `pip freeze` inside the Linux image, recorded in M5-T04. constraints.txt must pin exactly this closure.
IMAGE_FREEZE = {
    "annotated-types": "0.8.0", "anyio": "4.16.0", "click": "8.5.1", "fastapi": "0.115.6", "h11": "0.16.0",
    "httptools": "0.9.0", "idna": "3.22", "networkx": "3.4.2", "numpy": "2.4.6", "pydantic": "2.9.2",
    "pydantic-core": "2.23.4", "python-dotenv": "1.2.4", "pyyaml": "6.0.5", "shapely": "2.0.6", "starlette": "0.41.3",
    "typing-extensions": "4.16.0", "uvicorn": "0.32.1", "uvloop": "0.24.0", "watchfiles": "1.3.0", "websockets": "17.4",
}
LEAK = re.compile(r"Traceback|File \"|\.py\"?, line|[A-Za-z]:\\|/app/|/home/|/Users/|site-packages|RuntimeError|KeyError")
NO_PATH = {"site": "high-line", "origin": {"lat": 40.7437176, "lon": -74.0119247},
           "destination": {"lat": 40.7367263, "lon": -73.9974794}, "mode": "standard_2d"}


def _tracked():
    return subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()


def _normal(name):
    return re.sub(r"[-_.]+", "-", name).lower()


# 1. Pinned dependencies, including the Linux-only difference.
def test_constraints_pin_the_exact_image_closure_with_platform_markers():
    pins, markers = {}, {}
    for line in (ROOT / "constraints.txt").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        requirement, _, marker = line.partition(";")
        name, version = requirement.strip().split("==")
        pins[_normal(name)] = version
        markers[_normal(name)] = marker.strip()
    assert pins == IMAGE_FREEZE
    assert markers["uvloop"] == 'sys_platform != "win32"'
    assert all(not marker for name, marker in markers.items() if name != "uvloop")


# 2. No secrets or private configuration.
def test_no_secrets_private_paths_or_env_files_are_tracked():
    tracked = _tracked()
    assert not [p for p in tracked if re.search(r"(^|/)\.env|credential|\.pem$|\.key$|id_rsa|\.p12$", p, re.I)]
    secret = re.compile(r"AKIA[0-9A-Z]{16}|BEGIN (RSA |OPENSSH |EC )?PRIVATE KEY|ghp_[A-Za-z0-9]{20,}|"
                        r"(api[_-]?key|secret|password)\s*[:=]\s*['\"][^'\"]{6,}", re.I)
    personal = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]|/Users/[A-Za-z]|/home/[a-z]")
    hits = []
    for path in tracked:
        if path.endswith((".osm", ".png", ".geojson")) or "/vendor/" in path:
            continue
        text = (ROOT / path).read_text(encoding="utf-8", errors="ignore")
        if secret.search(text) or personal.search(text):
            hits.append(path)
    assert hits == []


# 3. Source attribution.
def test_source_attribution_is_present_in_readme_manifest_and_ui():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("© OpenStreetMap contributors", "ODbL", "USGS", "NY_CMPG_2013", "USACE NCMP", "NOAA Digital Coast",
                   "Leaflet 1.9.4", "Chart.js 4.4.9"):
        assert needle in readme, needle
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    assert "OpenStreetMap contributors" in manifest["attribution"] and manifest["license"] == "ODbL-1.0"
    page = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert page.count("© OpenStreetMap contributors") >= 2 and "USGS 3DEP" in page and "NOAA 2017" in page


# 4. Vendored licences tracked and shipped.
def test_vendored_licences_are_tracked_and_inside_the_build_context():
    tracked = set(_tracked())
    for path in ("app/static/vendor/leaflet/LICENSE", "app/static/vendor/chartjs/LICENSE.md", "app/static/vendor/VERSIONS.json"):
        assert path in tracked, path
    patterns = [l.strip() for l in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
                if l.strip() and not l.startswith("#")]
    assert patterns[0] == "*" and "!app/" in patterns
    assert not any(fnmatch("app/static/vendor/leaflet/LICENSE", p.lstrip("!")) for p in patterns[1:] if not p.startswith("!"))
    versions = json.loads((ROOT / "app" / "static" / "vendor" / "VERSIONS.json").read_text(encoding="utf-8"))
    assert {lib["name"]: lib["version"] for lib in versions["libraries"]} == {"leaflet": "1.9.4", "chart.js": "4.4.9"}


# 5 and 6. Size budget and no raw lidar or regional datasets.
def test_repository_stays_small_and_carries_no_raw_datasets():
    tracked = _tracked()
    sizes = {p: (ROOT / p).stat().st_size for p in tracked}
    assert sum(sizes.values()) < 60 * 1024 * 1024
    assert max(sizes.values()) < 30 * 1024 * 1024
    assert not [p for p in tracked if re.search(r"\.(las|laz|tif|tiff|npz|gpkg|pbf|zip)$", p, re.I) or p.startswith("work/")]


# 7. Error responses disclose nothing internal.
def _assert_clean(response, status, code):
    assert response.status_code == status, (status, code, response.text[:200])
    body = response.json()
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == code
    assert not LEAK.search(response.text), (code, response.text[:300])


def test_error_envelopes_hide_tracebacks_and_paths(graphs, data_dir, tmp_path, monkeypatch):
    loader = lambda d: assemble_state(d, dict(graphs))
    with TestClient(create_app(data_dir, loader=loader)) as client:
        _assert_clean(client.post("/api/route", json={**NO_PATH, "bogus": 1}), 422, "invalid_request")
        _assert_clean(client.post("/api/route", content=b"{oops", headers={"Content-Type": "application/json"}), 422,
                      "invalid_request")
        _assert_clean(client.post("/api/route", json={"origin": {"lat": 40.78, "lon": -73.96},
                                                      "destination": {"lat": 40.781, "lon": -73.961}, "mode": "standard_2d"}),
                      404, "outside_coverage")
        _assert_clean(client.post("/api/route", json={"site": "high-line", "origin": {"lat": 40.74, "lon": -73.996},
                                                      "destination": {"lat": 40.7408, "lon": -73.9955},
                                                      "origin_level": "elevated", "mode": "elevation_aware"}), 404, "no_snap")
        _assert_clean(client.post("/api/route", json=NO_PATH), 404, "no_path")
        _assert_clean(client.get("/api/does-not-exist"), 404, "not_found")
        _assert_clean(client.post("/"), 405, "method_not_allowed")
    with TestClient(create_app(tmp_path, loader=lambda _: load_app_state(tmp_path))) as broken:
        _assert_clean(broken.post("/api/route", json=NO_PATH), 503, "graph_unavailable")
        assert not LEAK.search(broken.get("/api/health").text)

    def explode(*args, **kwargs):
        raise RuntimeError(f"secret detail at {data_dir}")

    monkeypatch.setattr(api_main, "handle_route", explode)
    with TestClient(create_app(data_dir, loader=loader), raise_server_exceptions=False) as failing:
        response = failing.post("/api/route", json=NO_PATH)
        _assert_clean(response, 500, "internal_error")
        assert "secret" not in response.text and str(data_dir) not in response.text


# 8. Non-root, read-only runtime with no env files or mounts.
def test_runtime_is_non_root_read_only_and_needs_no_env_or_mounts():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "useradd --system --uid 10001" in dockerfile and "\nUSER jaunt\n" in dockerfile
    assert "read_only: true" in compose and "tmpfs:\n      - /tmp" in compose
    for forbidden in ("env_file", ".env", "volumes:", "privileged", "cap_add"):
        assert forbidden not in compose, forbidden


def test_release_record_screenshots_and_digest_are_consistent():
    record = (ROOT / "docs" / "m5-hardening-and-deployment.md").read_text(encoding="utf-8")
    deployment = (ROOT / "docs" / "m4-deployment.md").read_text(encoding="utf-8")
    digests = re.findall(r"Docker tree digest `([0-9a-f]{64})`", deployment)
    assert digests and digests[-1] in record
    assert "M5-V12, final Docker deployment | **PASS**" in record and "M5-V13, repository hardening | **PASS**" in record
    commit = re.search(r"Runtime commit `([0-9a-f]{40})`", record).group(1)
    assert subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=ROOT).returncode == 0
    for name in ("s1-high-line-held-geometry.png", "s2b-high-line-vs-street.png", "s3-brooklyn-bridge-tier4-gap.png",
                 "s5-elevator-and-disclosures.png", "s2b-narrow-390px.png"):
        data = (ROOT / "docs" / "screenshots" / "m5" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 50_000, name
        assert f"docs/screenshots/m5/{name}" in record, name
    # M4 historical captures stay untouched.
    assert subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "docs/screenshots/*.png"], cwd=ROOT).returncode == 0
