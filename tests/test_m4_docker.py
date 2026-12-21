"""M4-V11 and M4-V12 packaging guards. Live container evidence is in docs/m4-deployment.md."""

from fnmatch import fnmatch
import json
from pathlib import Path
import re
import subprocess
import tomllib

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
HEALTH = "urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2).status == 200"


def _ignored(path, patterns):
    """Docker's rule: the last pattern matching the path or one of its parent directories decides."""
    parts = path.split("/")
    prefixes = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
    excluded = False
    for raw in patterns:
        negate = raw.startswith("!")
        pattern = raw[1:] if negate else raw
        pattern = pattern.rstrip("/")
        if any(fnmatch(prefix, pattern) for prefix in prefixes):
            excluded = not negate
    return excluded


@pytest.fixture(scope="module")
def patterns():
    lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


@pytest.fixture(scope="module")
def tracked():
    result = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
    return result.stdout.splitlines()


def test_deployment_files_exist():
    for name in ("Dockerfile", "docker-compose.yml", ".dockerignore", "constraints.txt", "README.md",
                 "docs/m4-deployment.md"):
        assert (ROOT / name).is_file() and (ROOT / name).stat().st_size > 0, name


def test_dockerfile_contract():
    assert re.search(r"^FROM python:3\.11\.\d+-slim-\w+$", DOCKERFILE, re.M)
    assert ":latest" not in DOCKERFILE
    for needle in ("JAUNT_DATA_DIR=/app/data", "PYTHONDONTWRITEBYTECODE=1", "PYTHONUNBUFFERED=1", "WORKDIR /app",
                   "-c constraints.txt", "COPY app ./app", "COPY data ./data", "USER jaunt", "EXPOSE 8000",
                   "--start-period=90s", HEALTH,
                   'CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]'):
        assert needle in DOCKERFILE, needle
    assert DOCKERFILE.index("COPY pyproject.toml constraints.txt") < DOCKERFILE.index("COPY app ./app")
    assert DOCKERFILE.index("USER jaunt") < DOCKERFILE.index("CMD [")
    for forbidden in ("curl", "wget", "apt-get", "acquire_data", "prepare_", "[dev]", "127.0.0.1\", \"--port"):
        assert forbidden not in DOCKERFILE, forbidden


def test_compose_contract():
    assert not re.search(r"^version:", COMPOSE, re.M)
    for needle in ('"8000:8000"', "JAUNT_DATA_DIR: /app/data", "build: .", "read_only: true", "start_period: 90s",
                   "interval: 5s", "timeout: 3s", "retries: 12", HEALTH):
        assert needle in COMPOSE, needle
    start = int(re.search(r"start_period: (\d+)s", COMPOSE).group(1))
    assert start >= 45
    for forbidden in ("env_file", ".env", "volumes:", "depends_on", "network_mode"):
        assert forbidden not in COMPOSE, forbidden
    assert len(re.findall(r"^  [a-z][\w-]*:$", COMPOSE, re.M)) == 1


def test_dockerignore_keeps_every_runtime_file(patterns, tracked):
    runtime = [p for p in tracked if p.startswith(("app/", "data/")) and "__pycache__" not in p]
    assert not [p for p in runtime if _ignored(p, patterns)]
    for required in ("pyproject.toml", "constraints.txt", "app/api/main.py", "app/static/index.html",
                     "app/static/vendor/leaflet/leaflet.js", "app/static/vendor/chartjs/chart.umd.js",
                     "app/static/vendor/VERSIONS.json", "app/static/map-context/high-line-context.geojson",
                     "data/manifest.json", "data/high-line.osm", "data/brooklyn-bridge.osm",
                     "data/terrain-cache-high-line.json", "data/terrain-cache-brooklyn-bridge.json",
                     "data/structural-anchors.json", "data/scenarios-fixtures.json", "data/elevation-samples.json"):
        assert required in tracked or required == "constraints.txt", required
        assert not _ignored(required, patterns), required


def test_dockerignore_drops_scratch_and_dev_files(patterns, tracked):
    for path in ("work/m3-elevation-sources/tile.tif", ".git/HEAD", ".venv/bin/python", "tests/conftest.py",
                 "docs/architecture.md", "scripts/acquire_data.py", "app/api/__pycache__/main.cpython-311.pyc",
                 ".pytest_cache/v/x", ".env", "Dockerfile", "README.md"):
        assert _ignored(path, patterns), path
    included = [p for p in tracked if not _ignored(p, patterns)]
    assert {p.split("/")[0] for p in included} - {"constraints.txt"} == {"app", "data", "pyproject.toml"}


def test_constraints_match_the_pinned_dependencies():
    pins = dict(line.split("==") for line in (ROOT / "constraints.txt").read_text(encoding="utf-8").splitlines()
                if line and not line.startswith("#"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    for requirement in project["dependencies"]:
        name, version = requirement.split("==")
        assert pins[name.split("[")[0]] == version, requirement
    assert project["requires-python"] == ">=3.11"


def test_build_files_are_lf_in_git():
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    for name in ("Dockerfile", "docker-compose.yml", ".dockerignore", "constraints.txt"):
        assert f"{name} text eol=lf" in attributes, name
    assert "data/*.osm -text" in attributes and "data/*.json text eol=lf" in attributes


def test_readme_examples_match_the_presets(client_presets):
    for needle in ("docker compose up --build", "docker compose down", "docker compose config", "http://localhost:8000",
                   "curl -s http://localhost:8000/api/health", "curl -s http://localhost:8000/api/scenarios",
                   "http://localhost:8000/api/route", "http://localhost:8000/api/compare", "375157261",
                   'pip install -e ".[dev]"', "JAUNT_DATA_DIR"):
        assert needle in README, needle
    bodies = {m.group(1): json.loads(m.group(2)) for m in
              re.finditer(r"curl -s -X POST http://localhost:8000(/api/\w+) .*? -d '(\{.*\})'", README)}
    assert bodies["/api/route"] == client_presets["S5"]["request"]
    assert bodies["/api/compare"] == client_presets["S2B"]["request"]
    assert client_presets["S5"]["endpoint"] == "/api/route" and client_presets["S2B"]["endpoint"] == "/api/compare"


@pytest.fixture(scope="module")
def client_presets(graphs, data_dir):
    from fastapi.testclient import TestClient
    from app.api.main import create_app
    from app.api.state import assemble_state

    with TestClient(create_app(data_dir, loader=lambda directory: assemble_state(directory, dict(graphs)))) as client:
        return {p["id"]: p for p in client.get("/api/scenarios").json()["scenarios"]}
