"""M4-V02 to M4-V04 (map): live preset execution, offline map context and coordinate-order safety."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from app.api.main import STATIC_DIR, create_app
from app.api.state import assemble_state
from app.models import SiteId

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from prepare_map_context import build_context, serialize  # noqa: E402

NYC = {"lon": (-74.05, -73.95), "lat": (40.68, 40.78)}
CONTEXT_KINDS = {"road_major", "road_minor", "rail", "structure_footprint", "landmark_label"}
OWN_SCRIPTS = ("app.js", "map.js")


@pytest.fixture(scope="module")
def client(graphs, data_dir):
    with TestClient(create_app(data_dir, loader=lambda directory: assemble_state(directory, dict(graphs)))) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def replays(client):
    out = {}
    for preset in client.get("/api/scenarios").json()["scenarios"]:
        response = client.post(preset["endpoint"], json=preset["request"])
        assert response.status_code == 200, preset["id"]
        out[preset["id"]] = (preset, response.json())
    return out


def _arms(body):
    return {"route": body} if "routes" not in body else {k: v["route"] for k, v in body["routes"].items()}


def _in_nyc(lon, lat):
    return NYC["lon"][0] <= lon <= NYC["lon"][1] and NYC["lat"][0] <= lat <= NYC["lat"][1]


def _positions(geometry):
    return [geometry["coordinates"]] if geometry["type"] == "Point" else geometry["coordinates"]


# ------------------------------------------------------------------ offline context

@pytest.mark.parametrize("site", list(SiteId))
def test_map_context_is_reproducible_from_the_pinned_extract(site, datasets, graphs, client):
    path = STATIC_DIR / "map-context" / f"{site.value}-context.geojson"
    text = path.read_text(encoding="utf-8")
    assert serialize(build_context(datasets[site], graphs[site])) == text
    assert len(text.encode("utf-8")) < 400 * 1024
    served = client.get(f"/static/map-context/{site.value}-context.geojson")
    assert served.status_code == 200 and served.content == path.read_bytes()
    collection = json.loads(text)
    assert collection["type"] == "FeatureCollection" and collection["features"]
    assert collection["properties"]["graph_version"] == graphs[site].graph_version
    assert collection["properties"]["osm_sha256"] == graphs[site].metadata.snapshot.sha256
    assert "OpenStreetMap contributors" in collection["properties"]["attribution"]
    kinds = {f["properties"]["context_kind"] for f in collection["features"]}
    assert {"road_major", "road_minor", "structure_footprint", "landmark_label"} <= kinds <= CONTEXT_KINDS
    for feature in collection["features"]:
        assert set(feature["properties"]) <= {"context_kind", "name"}
        for position in _positions(feature["geometry"]):
            assert len(position) == 2 and _in_nyc(*position)


def test_structure_footprints_follow_the_audited_decks():
    names = {}
    for site in SiteId:
        collection = json.loads((STATIC_DIR / "map-context" / f"{site.value}-context.geojson").read_text(encoding="utf-8"))
        names[site] = {f["properties"].get("name") for f in collection["features"]
                       if f["properties"]["context_kind"] == "structure_footprint"}
    assert "High Line" in names[SiteId.HIGH_LINE]
    assert "Brooklyn Bridge Promenade" in names[SiteId.BROOKLYN_BRIDGE]


# ------------------------------------------------------------------ frontend source audit

def test_frontend_hardcodes_no_presets_or_tiles(scenario_cases):
    numbers = ("1021.34", "738.57", "1857.95", "2372.93", "11.309", "282.77")
    coordinates = {f"{c.request.origin.lat}" for c in scenario_cases.values()} | {
        f"{c.request.destination.lon}" for c in scenario_cases.values()}
    for name in OWN_SCRIPTS:
        text = (STATIC_DIR / name).read_text(encoding="utf-8")
        assert not any(n in text for n in numbers), name
        assert not any(c in text for c in coordinates), name
        assert "tileLayer" not in text and not re.search(r"https?://", text), name
        for scenario_id in scenario_cases:
            assert f'"{scenario_id}"' not in text, (name, scenario_id)


def test_execution_wiring_is_verbatim_guarded_and_ordered():
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    map_js = (STATIC_DIR / "map.js").read_text(encoding="utf-8")
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    # M4-T04 routes presets through runRequest: the preset request is still sent verbatim to the preset endpoint.
    assert "runRequest(scenario.endpoint, scenario.request, scenario)" in app_js
    assert "fetchJson(endpoint" in app_js and "body: JSON.stringify(body)" in app_js
    assert "activeController.abort()" in app_js and "token !== appState.activeRequestToken" in app_js
    assert html.index("leaflet.js") < html.index("/static/app.js") < html.index("/static/map.js")
    assert "scenario=" in app_js and "s.id === wanted" in app_js
    for needle in ("L.geoJSON(route.geometry", "snap.snapped_latlon[0], snap.snapped_latlon[1]", "minZoom: 12",
                   "maxZoom: 19", "maxZoom: 18", "invalidateSize", "pointToLayer", "graticule", "Arm unavailable",
                   "Identical horizontal geometry", "highlightSegment", "highlightDistanceMarker"):
        assert needle in map_js, needle
    for element in ("map-single", "map-arm-1", "map-arm-2", "overlay-toggle", "map-note", "unavailable-arm-1",
                    "unavailable-arm-2", "map-waiting"):
        assert f'id="{element}"' in html, element


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_frontend_scripts_parse_in_node():
    for name in OWN_SCRIPTS:
        result = subprocess.run(["node", "--check", str(STATIC_DIR / name)], capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr


# ------------------------------------------------------------------ live preset geometry

def test_every_preset_returns_arms_with_ordered_nyc_coordinates(replays):
    assert sorted(replays) == ["S1", "S2A", "S2B", "S3", "S4A", "S4B", "S5", "S6"]
    for case_id, (preset, body) in replays.items():
        if preset["endpoint"] == "/api/compare":
            expected = ["elevated", "street"] if preset["request"]["comparison_type"] == "elevated_vs_street" \
                else ["baseline", "elevation_aware"]
            assert list(body["routes"]) == expected, case_id
        for route in _arms(body).values():
            for feature in route["geometry"]["features"]:
                assert all(len(p) == 2 and _in_nyc(*p) for p in _positions(feature["geometry"])), case_id
            for snap in route["snapping_diagnostics"].values():
                lat, lon = snap["snapped_latlon"]
                assert _in_nyc(lon, lat), case_id
            features = route["geometry"]["features"]
            assert [f["properties"]["segment_index"] for f in features] == list(range(len(route["segments"])))
            for feature, segment in zip(features, route["segments"]):
                assert feature["properties"]["segment_class"] == segment["segment_class"]
                assert feature["properties"]["length_m"] == segment["distance_m"]


def test_s5_lift_is_a_point_at_west_14th_street(replays):
    preset, body = replays["S5"]
    (lift,) = [f for f in body["geometry"]["features"] if f["geometry"]["type"] == "Point"]
    assert lift["properties"]["segment_class"] == "elevator" and lift["properties"]["length_m"] == 0.0
    lon, lat = lift["geometry"]["coordinates"]
    origin = preset["request"]["origin"]
    assert abs(lat - origin["lat"]) < 0.0005 and abs(lon - origin["lon"]) < 0.0005


def test_s2b_arms_differ_and_held_geometry_arms_match(replays):
    _, s2b = replays["S2B"]
    elevated, street = s2b["routes"]["elevated"]["route"], s2b["routes"]["street"]["route"]
    assert elevated["geometry"] != street["geometry"]
    assert elevated["summary"]["distance_m"] > street["summary"]["distance_m"]
    for case_id in ("S1", "S3", "S4A", "S4B"):
        _, body = replays[case_id]
        baseline, aware = body["routes"]["baseline"]["route"], body["routes"]["elevation_aware"]["route"]
        assert body["diff"]["distance_delta_m"] == 0.0
        edges = [[e for s in arm["segments"] for e in s["edge_ids"]] for arm in (baseline, aware)]
        assert edges[0] == edges[1], case_id
