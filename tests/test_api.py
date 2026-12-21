"""M3-V10 to M3-V12: the T08 HTTP contract, startup lifecycle and error envelopes."""

from concurrent.futures import ThreadPoolExecutor
import copy
import json
import socket

from fastapi.testclient import TestClient
import pytest

import app.api.main as api_main
from app.api.main import create_app
from app.api.state import assemble_state, load_app_state
from app.elevation import ElevationContext, load_structural_anchors, load_terrain_input
from app.models import SiteId

GRAPH_VERSIONS = {
    "high-line": "88b520b2ebd0c36962321d1361de55a19a6a1bc25788d95c351063996fe48aee",
    "brooklyn-bridge": "4628016fc082137d14d16ceddf6bac15c583f9097f241923db17c5a5c31b5f8d",
}
COUNTS = {"high-line": (6737, 15885), "brooklyn-bridge": (15920, 35447)}
TOP_KEYS = ["site", "graph_version", "mode", "preference", "step_free", "ignored_fields", "summary",
            "snapping_diagnostics", "geometry", "elevation_profile", "segments", "navigation_cues", "warnings"]
SUMMARY_KEYS = ["distance_m", "cost_equiv_m", "estimated_duration_s", "total_ascent_m", "total_descent_m",
                "min_elevation_m", "max_elevation_m", "profile_complete", "profile_covered_distance_m",
                "unknown_vertical_transitions_count", "elevation_datum", "elevation_model", "classification_model",
                "vertical_transitions_count", "uses_elevated_structure", "segment_class_breakdown_m"]
SNAP_KEYS = ["requested_level", "snapped_latlon", "snap_distance_m", "selected_edge_id", "surface_kind",
             "effective_layer", "nearest_ground_m", "nearest_elevated_m", "vertical_ambiguity_detected"]
DIFF_KEYS = ["distance_delta_m", "ascent_delta_m", "max_elevation_delta_m", "snapping_layer_changed",
             "valid_access_connectors_used", "key_differences"]
NO_PATH = {"site": "high-line", "origin": {"lat": 40.7437176, "lon": -74.0119247},
           "destination": {"lat": 40.7367263, "lon": -73.9974794}, "mode": "standard_2d"}
GROUND_ONLY = {"site": "high-line", "origin": {"lat": 40.74, "lon": -73.996},
               "destination": {"lat": 40.7408, "lon": -73.9955}, "origin_level": "elevated"}
LOADS = []


def _counting_loader(directory):
    LOADS.append(directory)
    return load_app_state(directory)


@pytest.fixture(scope="module")
def client():
    """One real startup: manifest verification, graph builds, assets and presets."""
    LOADS.clear()
    with TestClient(create_app(loader=_counting_loader)) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def presets(client):
    return {row["id"]: row for row in client.get("/api/scenarios").json()["scenarios"]}


def _app_with(state_factory, **kwargs):
    return TestClient(create_app(loader=state_factory), **kwargs)


def _post(client, preset):
    return client.post(preset["endpoint"], json=preset["request"])


def _sample_at(profile, distance):
    return min(profile, key=lambda s: abs(s["distance_m"] - distance))


# ------------------------------------------------------------------ startup and health

def test_health_reports_ready_verified_graphs(client):
    response = client.get("/api/health")
    body = response.json()
    assert response.status_code == 200 and list(body) == ["status", "manifest_status", "sites"]
    assert body["status"] == "ready" and body["manifest_status"] == "verified"
    for site, row in body["sites"].items():
        assert list(row) == ["graph_version", "node_count", "directed_edge_count", "elevation_status"]
        assert row["graph_version"] == GRAPH_VERSIONS[site]
        assert (row["node_count"], row["directed_edge_count"]) == COUNTS[site]
        assert row["elevation_status"] == "available"


def test_assets_load_once_and_are_reused(client, presets):
    state = client.app.state.jaunt
    graphs = dict(state.graphs)
    for _ in range(3):
        assert _post(client, presets["S5"]).status_code == 200
        client.get("/api/health")
    assert len(LOADS) == 1
    assert all(client.app.state.jaunt.graphs[site] is graph for site, graph in graphs.items())


def test_before_startup_nothing_is_served(data_dir):
    test_client = TestClient(create_app(data_dir))
    health = test_client.get("/api/health")
    assert health.status_code == 503 and health.json()["status"] == "not_ready"
    assert health.json()["manifest_status"] == "unchecked"
    assert all(row["graph_version"] is None for row in health.json()["sites"].values())
    assert test_client.get("/api/scenarios").json() == {"scenarios": []}
    error = test_client.post("/api/route", json=NO_PATH)
    assert error.status_code == 503 and error.json()["error"]["code"] == "graph_unavailable"


def test_failed_manifest_is_not_ready(tmp_path):
    with _app_with(lambda _: load_app_state(tmp_path)) as broken:
        health = broken.get("/api/health")
        assert health.status_code == 503
        assert (health.json()["status"], health.json()["manifest_status"]) == ("not_ready", "failed")
        for path, body in (("/api/route", NO_PATH), ("/api/compare", {**GROUND_ONLY,
                                                                      "comparison_type": "baseline_vs_elevation_aware"})):
            response = broken.post(path, json=body)
            assert response.status_code == 503 and response.json()["error"]["code"] == "graph_unavailable"
            assert response.json()["error"]["details"]["manifest_status"] == "failed"
        assert broken.get("/api/scenarios").json() == {"scenarios": []}


def test_missing_elevation_assets_degrade_without_503(graphs, data_dir, presets):
    def factory(directory):
        return assemble_state(directory, dict(graphs), {site: ElevationContext(g) for site, g in graphs.items()})

    with _app_with(factory) as degraded:
        health = degraded.get("/api/health")
        assert health.status_code == 200 and health.json()["status"] == "ready"
        assert {row["elevation_status"] for row in health.json()["sites"].values()} == {"unavailable"}
        response = _post(degraded, presets["S5"])
        body = response.json()
        assert response.status_code == 200
        assert all(s["elevation_m"] is None for s in body["elevation_profile"])
        assert body["summary"]["profile_complete"] is False and body["summary"]["elevation_datum"] is None
        assert "partial_elevation_profile" in body["warnings"]


def test_stale_anchors_make_a_site_partial(graphs, data_dir, tmp_path, presets):
    payload = json.loads((data_dir / "structural-anchors.json").read_text(encoding="utf-8"))
    stale = copy.deepcopy(payload)
    stale["site_bindings"]["high-line"]["graph_version"] = "0" * 64
    (tmp_path / "anchors.json").write_text(json.dumps(stale), encoding="utf-8")
    anchors = load_structural_anchors(tmp_path / "anchors.json")

    def factory(directory):
        contexts = {site: ElevationContext(g, load_terrain_input(directory / f"terrain-cache-{site.value}.json"), anchors)
                    for site, g in graphs.items()}
        return assemble_state(directory, dict(graphs), contexts)

    with _app_with(factory) as partial:
        sites = partial.get("/api/health").json()["sites"]
        assert (sites["high-line"]["elevation_status"], sites["brooklyn-bridge"]["elevation_status"]) == (
            "partial", "available")
        body = _post(partial, presets["S5"]).json()
        assert all(s["confidence"] in {"terrain", "unknown"} for s in body["elevation_profile"])


# ------------------------------------------------------------------ scenarios

def test_scenarios_list_every_pinned_preset(client, scenario_cases):
    rows = client.get("/api/scenarios").json()["scenarios"]
    assert [r["id"] for r in rows] == ["S1", "S2A", "S2B", "S3", "S4A", "S4B", "S5", "S6"]
    for row in rows:
        assert list(row) == ["id", "title", "description", "site", "graph_version", "endpoint", "request"]
        assert row["graph_version"] == GRAPH_VERSIONS[row["site"]]
        case = scenario_cases[row["id"]]
        assert row["request"] == case.request.model_dump(mode="json", exclude_unset=True)


def test_every_preset_replays_with_200(client, presets):
    for preset in presets.values():
        response = _post(client, preset)
        assert response.status_code == 200, preset["id"]
        body = response.json()
        arms = [body] if preset["endpoint"] == "/api/route" else [a["route"] for a in body["routes"].values()]
        for arm in arms:
            assert list(arm) == TOP_KEYS and list(arm["summary"]) == SUMMARY_KEYS


# ------------------------------------------------------------------ route contract

def test_route_response_shape_and_coordinate_order(client, presets):
    body = _post(client, presets["S5"]).json()
    assert body["mode"] == "elevation_aware" and body["preference"] == "auto" and body["ignored_fields"] == []
    for endpoint in ("origin", "destination"):
        snap = body["snapping_diagnostics"][endpoint]
        assert list(snap) == SNAP_KEYS
        lat, lon = snap["snapped_latlon"]
        assert 40.0 < lat < 41.0 and -75.0 < lon < -73.0
    features = body["geometry"]["features"]
    assert body["geometry"]["type"] == "FeatureCollection" and len(features) == len(body["segments"])
    for feature in features:
        coords = feature["geometry"]["coordinates"]
        positions = [coords] if feature["geometry"]["type"] == "Point" else coords
        assert all(len(p) == 2 and -75.0 < p[0] < -73.0 and 40.0 < p[1] < 41.0 for p in positions)
    lift = [f for f in features if f["properties"]["segment_class"] == "elevator"]
    assert len(lift) == 1 and lift[0]["geometry"]["type"] == "Point" and lift[0]["properties"]["grade_pct"] is None
    assert body["summary"]["estimated_duration_s"] is None
    assert body["warnings"] == ["partial_elevation_profile", "unknown_connector_cost", "step_free_data_limited"]
    entry = [c for c in body["navigation_cues"] if c["cue_type"] == "vertical_entry"][0]
    assert entry["segment_class"] == "elevator" and entry["elevation_change_m"] is None
    assert sum(s["distance_m"] for s in body["segments"]) == pytest.approx(body["summary"]["distance_m"], abs=0.02)


def test_baseline_nulls_preference_and_lists_explicit_ignored_fields(client):
    request = {**NO_PATH, "origin": {"lat": 40.7447695, "lon": -74.0064666},
               "destination": {"lat": 40.7452412, "lon": -74.0061216}}
    plain = client.post("/api/route", json=request).json()
    assert plain["preference"] is None and plain["ignored_fields"] == []
    hinted = client.post("/api/route", json={**request, "origin_level": "ground", "preference": "street"}).json()
    assert hinted["ignored_fields"] == ["origin_level", "preference"]
    assert hinted["summary"]["elevation_model"] == "terrain_dtm_v1"
    assert hinted["summary"]["classification_model"] == "osm_raw"
    assert hinted["snapping_diagnostics"]["origin"]["requested_level"] == "ground"


def test_responses_are_finite_json(client, presets):
    for preset in presets.values():
        text = _post(client, preset).text
        assert "NaN" not in text and "Infinity" not in text
        json.loads(text, parse_constant=lambda token: pytest.fail(f"non-finite token {token}"))


@pytest.mark.parametrize(("site", "origin", "destination"), [
    ("high-line", (40.7465, -74.0058), (40.7497, -74.0035)),
    ("brooklyn-bridge", (40.7105, -74.0010), (40.7030, -73.9930)),
])
@pytest.mark.parametrize("mode", ["standard_2d", "elevation_aware"])
def test_non_preset_routes_are_enriched(client, site, origin, destination, mode):
    response = client.post("/api/route", json={
        "site": site, "origin": {"lat": origin[0], "lon": origin[1]},
        "destination": {"lat": destination[0], "lon": destination[1]}, "mode": mode,
    })
    body = response.json()
    assert response.status_code == 200 and body["summary"]["distance_m"] > 0
    assert body["segments"] and body["navigation_cues"][0]["cue_type"] == "start"
    assert all(e.count(":") == 3 for s in body["segments"] for e in s["edge_ids"] if "elevator" not in e)


# ------------------------------------------------------------------ compare contract

def test_s2b_public_diff_is_second_minus_first(client, presets):
    body = _post(client, presets["S2B"]).json()
    assert list(body) == ["site", "graph_version", "comparison_type", "routes", "diff"]
    assert list(body["routes"]) == ["elevated", "street"] and list(body["diff"]) == DIFF_KEYS
    elevated, street = body["routes"]["elevated"]["route"], body["routes"]["street"]["route"]
    assert body["routes"]["elevated"]["error"] is None and body["routes"]["street"]["error"] is None
    assert elevated["graph_version"] == street["graph_version"] == body["graph_version"]
    assert (elevated["summary"]["distance_m"], street["summary"]["distance_m"]) == (1021.34, 738.57)
    diff = body["diff"]
    assert diff["distance_delta_m"] == -282.77
    assert diff["snapping_layer_changed"] == {"origin": False, "destination": False}
    assert diff["valid_access_connectors_used"] == {
        "elevated": ["high-line:stairs:261569305", "high-line:stairs:469001908"], "street": []}
    assert diff["ascent_delta_m"] is None
    assert any("282.77 m shorter" in text for text in diff["key_differences"])
    assert "28th" not in json.dumps(elevated["navigation_cues"])


@pytest.mark.parametrize("case_id", ["S1", "S3", "S4A", "S4B"])
def test_equal_distance_comparisons_stay_visible(client, presets, case_id):
    body = _post(client, presets[case_id]).json()
    diff = body["diff"]
    assert diff["distance_delta_m"] == 0.0
    baseline, aware = body["routes"]["baseline"]["route"], body["routes"]["elevation_aware"]["route"]
    assert (baseline["summary"]["elevation_model"], aware["summary"]["elevation_model"]) == (
        "terrain_dtm_v1", "structural_fusion_v1")
    assert any("same path" in text for text in diff["key_differences"])


def test_held_geometry_contrast_reaches_the_http_profile(client, presets):
    s1 = _post(client, presets["S1"]).json()
    base = _sample_at(s1["routes"]["baseline"]["route"]["elevation_profile"], 674.37)
    aware = _sample_at(s1["routes"]["elevation_aware"]["route"]["elevation_profile"], 674.37)
    assert abs(base["distance_m"] - 674.37) <= 0.05 and abs(aware["distance_m"] - 674.37) <= 0.05
    assert base["elevation_m"] == pytest.approx(1.715, abs=0.01) and base["confidence"] == "terrain"
    assert aware["elevation_m"] == pytest.approx(11.309, abs=0.01) and aware["source_ref"] == "hl_w19_lidar_c17"
    assert s1["diff"]["max_elevation_delta_m"] > 7.0
    s3 = _post(client, presets["S3"]).json()
    base = _sample_at(s3["routes"]["baseline"]["route"]["elevation_profile"], 971.18)
    aware = _sample_at(s3["routes"]["elevation_aware"]["route"]["elevation_profile"], 971.18)
    assert base["elevation_m"] == pytest.approx(-1.62, abs=0.01)
    assert aware["elevation_m"] is None and aware["confidence"] == "unknown"
    assert s3["diff"]["ascent_delta_m"] is None


def test_one_failing_arm_returns_200_with_null_diff(client):
    response = client.post("/api/compare", json={**GROUND_ONLY, "comparison_type": "baseline_vs_elevation_aware"})
    body = response.json()
    assert response.status_code == 200 and body["diff"] is None
    assert body["routes"]["baseline"]["error"] is None and body["routes"]["baseline"]["route"]["segments"]
    failed = body["routes"]["elevation_aware"]
    assert failed["route"] is None and failed["error"]["code"] == "no_snap"
    assert failed["error"]["details"]["unsnapped_endpoints"] == ["origin"]
    assert failed["error"]["details"]["unsnapped_level_hints"] == ["elevated"]


# ------------------------------------------------------------------ errors

@pytest.mark.parametrize(("path", "body", "field"), [
    ("/api/route", {**NO_PATH, "surprise": True}, "surprise"),
    ("/api/route", {**NO_PATH, "origin": {"lat": 91.0, "lon": -74.0}}, "origin.lat"),
    ("/api/route", {**NO_PATH, "mode": "flying"}, "mode"),
    ("/api/compare", {**GROUND_ONLY, "comparison_type": "fastest"}, "comparison_type"),
    ("/api/compare", {**GROUND_ONLY, "comparison_type": "elevated_vs_street", "mode": "standard_2d"}, "mode"),
])
def test_invalid_requests_use_the_t08_envelope(client, path, body, field):
    response = client.post(path, json=body)
    error = response.json()["error"]
    assert response.status_code == 422 and error["code"] == "invalid_request"
    assert field in error["details"]["fields"] and "detail" not in response.json()


def test_malformed_json_and_unknown_paths_use_envelopes(client):
    response = client.post("/api/route", content="{bad", headers={"content-type": "application/json"})
    assert response.status_code == 422 and response.json()["error"]["details"]["fields"] == ["body"]
    missing = client.get("/api/nowhere")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"


def test_ambiguous_site_selection_is_invalid(client):
    point = {"lat": 40.7200, "lon": -74.0050}
    response = client.post("/api/route", json={"origin": point, "destination": point, "mode": "standard_2d"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request" and response.json()["error"]["details"]["fields"] == ["site"]


@pytest.mark.parametrize("body", [
    {"origin": {"lat": 40.0, "lon": -75.0}, "destination": {"lat": 40.0, "lon": -75.0}, "mode": "standard_2d"},
    {"origin": {"lat": 40.7700, "lon": -73.9900}, "destination": {"lat": 40.6900, "lon": -73.9800}, "mode": "standard_2d"},
])
def test_outside_coverage_is_404(client, body):
    response = client.post("/api/route", json=body)
    assert response.status_code == 404 and response.json()["error"]["code"] == "outside_coverage"
    compare = client.post("/api/compare", json={**{k: v for k, v in body.items() if k != "mode"},
                                                "comparison_type": "baseline_vs_elevation_aware"})
    assert compare.status_code == 404 and compare.json()["error"]["code"] == "outside_coverage"


def test_no_snap_and_no_path_details(client):
    no_snap = client.post("/api/route", json={**GROUND_ONLY, "mode": "elevation_aware"})
    error = no_snap.json()["error"]
    assert no_snap.status_code == 404 and error["code"] == "no_snap"
    assert {"unsnapped_endpoints", "unsnapped_level_hints", "snap_final_radius_m"} <= set(error["details"])
    assert error["details"]["snap_final_radius_m"] == 150.0
    assert error["details"]["snapping_diagnostics"]["destination"] is not None
    no_path = client.post("/api/route", json=NO_PATH)
    error = no_path.json()["error"]
    assert no_path.status_code == 404 and error["code"] == "no_path"
    assert list(error["details"]["snapping_diagnostics"]["origin"]) == SNAP_KEYS


def test_unhandled_errors_return_a_generic_500_envelope(graphs, monkeypatch):
    def explode(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(api_main, "handle_route", explode)
    with _app_with(lambda directory: assemble_state(directory, dict(graphs)), raise_server_exceptions=False) as broken:
        response = broken.post("/api/route", json=NO_PATH)
    assert response.status_code == 500
    assert response.json() == {"error": {"code": "internal_error",
                                         "message": "The server could not complete the request.", "details": {}}}
    assert "secret" not in response.text and "Traceback" not in response.text


# ------------------------------------------------------------------ offline and concurrency

def test_api_runs_offline_concurrently_and_deterministically(client, presets, graphs, monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("the API attempted to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    before = {site: [(e.edge_id, e.vertical_delta_m, e.grade_pct) for e in g.edges.values()] for site, g in graphs.items()}
    jobs = [presets[i] for i in ("S2B", "S3", "S5", "S2B", "S3", "S5")]
    expected = {p["id"]: _post(client, p).content for p in jobs}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda p: (p["id"], _post(client, p)), jobs))
    for case_id, response in results:
        assert response.status_code == 200 and response.content == expected[case_id]
    assert client.get("/api/health").status_code == 200 and client.get("/api/scenarios").status_code == 200
    state_graphs = client.app.state.jaunt.graphs
    after = {site: [(e.edge_id, e.vertical_delta_m, e.grade_pct) for e in g.edges.values()]
             for site, g in state_graphs.items()}
    assert after == before and set(after) == set(SiteId)
