"""M4-V08 to M4-V10: cues, provenance and failure handling, run on the real JS core under Node."""

import json
from pathlib import Path
import re
import shutil
import subprocess

from fastapi.testclient import TestClient
import pytest

from app.api import main as api_main
from app.api.main import STATIC_DIR, create_app
from app.api.state import assemble_state, load_app_state

HARNESS = Path(__file__).resolve().parent / "js" / "core_harness.js"
NEW_SCRIPTS = ("cues.js", "provenance.js", "errors.js")
MINUS = "\u2212"
BASELINE_TYPES = {"start", "turn", "arrival"}
VERTICAL = {"vertical_entry", "vertical_exit", "vertical_transfer"}
GROUND_ONLY = {"site": "high-line", "origin": {"lat": 40.74, "lon": -73.996}, "destination": {"lat": 40.7408, "lon": -73.9955},
               "origin_level": "elevated", "comparison_type": "baseline_vs_elevation_aware"}
NO_PATH = {"site": "high-line", "origin": {"lat": 40.7437176, "lon": -74.0119247},
           "destination": {"lat": 40.7367263, "lon": -73.9974794}, "mode": "standard_2d"}
OUTSIDE = {"origin": {"lat": 40.0, "lon": -75.0}, "destination": {"lat": 40.0, "lon": -75.0}, "mode": "standard_2d"}

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")


@pytest.fixture(scope="module")
def client(graphs, data_dir):
    with TestClient(create_app(data_dir, loader=lambda directory: assemble_state(directory, dict(graphs))),
                    raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def live(client):
    out = {"health": client.get("/api/health").json()}
    for preset in client.get("/api/scenarios").json()["scenarios"]:
        out[preset["id"]] = client.post(preset["endpoint"], json=preset["request"]).json()
    out["mixed"] = client.post("/api/compare", json=GROUND_ONLY).json()
    return out


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    folder = tmp_path_factory.mktemp("core")

    def call(tasks):
        path = folder / "tasks.json"
        path.write_text(json.dumps({"tasks": [{"id": i, "fn": fn, "args": args} for i, (fn, args) in tasks.items()]}),
                        encoding="utf-8")
        result = subprocess.run(["node", str(HARNESS), str(path)], capture_output=True, text=True, encoding="utf-8",
                                timeout=120)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    return call


# Cue distances and summed segment extents are each rounded to 0.01 m, so the cue lookup allows 0.05 m.


def _arms(body):
    return {"route": body} if "routes" not in body else {k: v["route"] for k, v in body["routes"].items() if v["route"]}


def _presets(live):
    return {k: v for k, v in live.items() if k.startswith("S")}


# ------------------------------------------------------------------ M4-V08 cues

def test_cue_rows_keep_backend_order_and_verbatim_text(live, run):
    tasks, routes = {}, {}
    for case_id, body in _presets(live).items():
        for arm, route in _arms(body).items():
            tasks[f"{case_id}:{arm}"] = ("buildCueRows", [route])
            routes[f"{case_id}:{arm}"] = route
    results = run(tasks)
    assert len(results) == 14
    for key, rows in results.items():
        route = routes[key]
        cues = route["navigation_cues"]
        assert [r["cue_index"] for r in rows] == list(range(len(cues))) == [c["cue_index"] for c in cues], key
        assert [r["instruction"] for r in rows] == [c["instruction"] for c in cues], key
        assert [r["cue_type"] for r in rows] == [c["cue_type"] for c in cues], key
        assert [r["distance_m"] for r in rows] == [c["distance_from_start_m"] for c in cues], key
        if route["mode"] == "standard_2d":
            assert {r["cue_type"] for r in rows} <= BASELINE_TYPES, key
            assert all(r["tone"] == "neutral" and r["elevation_text"] is None for r in rows), key
            assert all(r["segment_label"].startswith("Raw OSM: ") for r in rows), key
        for row, cue in zip(rows, cues):
            if cue["elevation_change_m"] is None:
                expected = "Height change: Unknown" if cue["cue_type"] in VERTICAL else None
            else:
                expected = "Height change: " + ("+" if cue["elevation_change_m"] > 0 else MINUS) + \
                    f"{abs(cue['elevation_change_m']):.1f} m"
            assert row["elevation_text"] == expected, (key, cue)
        assert rows[0]["distance_text"] == "At route start"


def test_pinned_cue_disclosures(live, run):
    s2b = live["S2B"]["routes"]["elevated"]["route"]
    s5, s6 = live["S5"], live["S6"]
    s3 = live["S3"]["routes"]["elevation_aware"]["route"]
    results = run({"s2b": ("buildCueRows", [s2b]), "s5": ("buildCueRows", [s5]), "s6": ("buildCueRows", [s6]),
                   "s3": ("buildCueRows", [s3]), "s2a": ("buildCueRows", [live["S2A"]["routes"]["elevation_aware"]["route"]])})
    exit26 = next(r for r in results["s2b"] if r["cue_type"] == "vertical_exit")
    assert "West 26th Street" in exit26["instruction"] and "temporary reconstruction closure" in exit26["instruction"]
    assert exit26["elevation_text"] == "Height change: Unknown" and exit26["hasDisclosure"]
    lift = next(r for r in results["s5"] if r["cue_type"] == "vertical_entry")
    assert (lift["segment_class"], lift["segment_label"], lift["elevation_text"]) == ("elevator", "Elevator (zero-run point transfer)", "Height change: Unknown")
    assert "does not establish current elevator availability" in lift["instruction"] and lift["hasDisclosure"]
    assert "stairs" not in lift["instruction"].lower()
    midspan = next(r for r in results["s3"] if "not available" in r["instruction"])
    assert midspan["cue_type"] == "sustained_grade" and midspan["hasDisclosure"]
    stairs = next(r for r in results["s3"] if r["cue_type"] == "vertical_exit")
    assert "DUMBO" in stairs["instruction"] and stairs["elevation_text"] == f"Height change: {MINUS}1.6 m"
    tillary = next(r for r in results["s6"] if r["cue_type"] == "vertical_exit")
    assert "Tillary" in tillary["instruction"] and tillary["elevation_text"] == f"Height change: {MINUS}5.4 m"
    assert "not a check of live operation" in tillary["instruction"]
    entry23 = next(r for r in results["s2a"] if r["cue_type"] == "vertical_entry")
    assert "West 23rd Street" in entry23["instruction"] and entry23["elevation_text"] == "Height change: +8.2 m"
    every = [r["instruction"] for rows in results.values() for r in rows]
    assert not any("28th" in text or "open now" in text.lower() for text in every)


def test_deferred_cue_assertions_m4_c01_to_c05(live, run):
    aware = lambda case, arm: live[case]["routes"][arm]["route"]["navigation_cues"]
    s2a, s2b, s3, s5 = aware("S2A", "elevation_aware"), aware("S2B", "elevated"), aware("S3", "elevation_aware"), \
        live["S5"]["navigation_cues"]
    types = lambda cues: [c["cue_type"] for c in cues]
    # M4-C01: S2A elevation-aware enters the structure before arrival on it.
    entry = types(s2a).index("vertical_entry")
    assert s2a[entry]["elevation_change_m"] == 8.2 and entry < types(s2a).index("arrival")
    # M4-C02: S2B enters at West 18th before leaving at West 26th.
    assert types(s2b).index("vertical_entry") < types(s2b).index("vertical_exit")
    assert "West 18th" in s2b[types(s2b).index("vertical_entry")]["instruction"]
    assert "West 26th" in s2b[types(s2b).index("vertical_exit")]["instruction"]
    # M4-C03: S3 leaves the bridge by the DUMBO stairs.
    assert any(c["cue_type"] == "vertical_exit" and c["segment_class"] == "stairs" for c in s3)
    # M4-C04 and M4-C05: S5 enters by elevator, derived only from the first vertical_entry.
    assert "vertical_entry" in types(s5)
    results = run({"s5": ("deriveVerticalEntryAction", [s5]), "s2b": ("deriveVerticalEntryAction", [s2b]),
                   "s1": ("deriveVerticalEntryAction", [aware("S1", "elevation_aware")]),
                   "none": ("deriveVerticalEntryAction", [[]])})
    assert results == {"s5": "elevator", "s2b": "stairs", "s1": None, "none": None}


def test_cue_click_lookup_prefers_the_cue_segment_class(live, run):
    s5 = live["S5"]
    s2b = live["S2B"]["routes"]["elevated"]["route"]
    tasks = {}
    for name, route in (("s5", s5), ("s2b", s2b)):
        for cue in route["navigation_cues"]:
            tasks[f"{name}:{cue['cue_index']}"] = ("cueSegmentIndex", [route, cue])
    results = run(tasks)
    for key, index in results.items():
        name, cue_index = key.split(":")
        route = s5 if name == "s5" else s2b
        cue = route["navigation_cues"][int(cue_index)]
        assert index is not None and route["segments"][index]["segment_class"] == cue["segment_class"], key
    lift = next(c for c in s5["navigation_cues"] if c["segment_class"] == "elevator")
    lift_index = results[f"s5:{lift['cue_index']}"]
    feature = next(f for f in s5["geometry"]["features"] if f["properties"]["segment_index"] == lift_index)
    assert feature["geometry"]["type"] == "Point"


# ------------------------------------------------------------------ M4-V09 warnings and provenance

def test_warning_badges_are_explicit_and_safe(run):
    codes = ["partial_elevation_profile", "unknown_connector_cost", "auto_level_ambiguity", "step_free_data_limited", "brand_new"]
    badges = run({"b": ("warningBadges", [codes])})["b"]
    assert [b["title"] for b in badges] == ["Partial elevation profile", "Unknown connector elevation/cost",
                                            "Endpoint level ambiguity", "Step-free data limited", "Route notice (brand_new)"]
    assert [b["known"] for b in badges] == [True, True, True, True, False]
    assert all(b["symbol"] and b["text"] for b in badges)
    connector = badges[1]["text"].lower()
    assert not any(word in connector for word in ("closed", "illegal", "out of service"))
    assert "live" in badges[3]["text"]


def test_live_warning_codes_are_all_mapped(live, run):
    seen = {code for body in _presets(live).values() for route in _arms(body).values() for code in route["warnings"]}
    assert seen == {"partial_elevation_profile", "unknown_connector_cost", "step_free_data_limited"}
    s5 = run({"b": ("warningBadges", [live["S5"]["warnings"]])})["b"]
    assert [b["title"] for b in s5] == ["Partial elevation profile", "Unknown connector elevation/cost", "Step-free data limited"]


@pytest.mark.parametrize("case_id", ["S1", "S2B", "S3", "S5", "S6"])
def test_provenance_summary_matches_the_route(live, run, case_id):
    arms = _arms(live[case_id])
    tasks = {arm: ("provenanceSummary", [route, live["health"]]) for arm, route in arms.items()}
    tasks.update({f"{arm}:snap": ("snapRows", [route]) for arm, route in arms.items()})
    results = run(tasks)
    for arm, route in arms.items():
        summary = results[arm]
        assert summary["graph_version"] == route["graph_version"]
        assert summary["graph_parity"] == "Matches loaded site graph"
        assert summary["elevation_model"].endswith("(" + route["summary"]["elevation_model"] + ")")
        assert summary["classification_model"].endswith("(" + route["summary"]["classification_model"] + ")")
        assert summary["elevation_datum"] == (route["summary"]["elevation_datum"] or "Unknown")
        assert summary["ignored_fields"] == route["ignored_fields"]
        profile = route["elevation_profile"]
        counts = {row["confidence"]: row["count"] for row in summary["confidence"]}
        for tier in set(s["confidence"] for s in profile):
            assert counts[tier] == sum(1 for s in profile if s["confidence"] == tier)
        assert sum(counts.values()) == len(profile) == summary["sample_count"]
        assert round(sum(row["pct"] for row in summary["confidence"]), 6) == 100.0
        expected_sources = list(dict.fromkeys(s["source_ref"] for s in profile if s["source_ref"]))
        assert summary["sources"] == expected_sources
        if route["warnings"] and "partial_elevation_profile" in route["warnings"] and route["mode"] == "elevation_aware":
            assert counts.get("unknown", 0) > 0, (case_id, arm)
        for row, endpoint in zip(results[f"{arm}:snap"], ("origin", "destination")):
            snap = route["snapping_diagnostics"][endpoint]
            assert row["snapped_latlon"] == f"[{snap['snapped_latlon'][0]}, {snap['snapped_latlon'][1]}] (lat, lon)"
            assert row["selected_edge_id"] == snap["selected_edge_id"] and row["surface_kind"] == snap["surface_kind"]
    if case_id == "S1":
        assert results["elevation_aware"]["elevation_model"] == "Structural walking-surface model (structural_fusion_v1)"
        assert results["baseline"]["elevation_model"] == "Bare-earth terrain model (terrain_dtm_v1)"
        assert results["baseline"]["classification_model"] == "Raw OSM highway tags (osm_raw)"
        assert any(row["confidence"] == "structural_anchor" for row in results["elevation_aware"]["confidence"])


def test_graph_parity_reports_a_mismatch(live, run):
    route = live["S5"]
    health = json.loads(json.dumps(live["health"]))
    health["sites"]["high-line"]["graph_version"] = "0" * 64
    results = run({"bad": ("provenanceSummary", [route, health]), "none": ("provenanceSummary", [route, None])})
    assert results["bad"]["graph_parity"] == "Differs from loaded site graph"
    assert results["none"]["graph_parity"] == "Loaded site graph not reported"


# ------------------------------------------------------------------ M4-V10 errors and mixed arms

def _live_errors(client, tmp_path, graphs, monkeypatch):
    out = {
        "extra": client.post("/api/route", json={**NO_PATH, "unexpected": 1}),
        "malformed": client.post("/api/route", content=b"{not json", headers={"Content-Type": "application/json"}),
        "outside": client.post("/api/route", json=OUTSIDE),
        "no_snap": client.post("/api/route", json={**{k: v for k, v in GROUND_ONLY.items() if k != "comparison_type"},
                                                    "mode": "elevation_aware"}),
        "no_path": client.post("/api/route", json=NO_PATH),
        "not_found": client.get("/api/nonexistent"),
        "method": client.post("/"),
    }
    with TestClient(create_app(tmp_path, loader=lambda _: load_app_state(tmp_path))) as broken:
        out["unavailable"] = broken.post("/api/route", json=NO_PATH)

    def explode(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(api_main, "handle_route", explode)
    with TestClient(create_app(tmp_path, loader=lambda directory: assemble_state(directory, dict(graphs))),
                    raise_server_exceptions=False) as failing:
        out["internal"] = failing.post("/api/route", json=NO_PATH)
    return out


def test_every_error_envelope_formats_cleanly(client, tmp_path, graphs, monkeypatch, run):
    responses = _live_errors(client, tmp_path, graphs, monkeypatch)
    expected_status = {"extra": 422, "malformed": 422, "outside": 404, "no_snap": 404, "no_path": 404, "not_found": 404,
                       "method": 405, "unavailable": 503, "internal": 500}
    assert {k: r.status_code for k, r in responses.items()} == expected_status
    tasks = {k: ("formatErrorEnvelope", [r.status_code, r.json(), None]) for k, r in responses.items()}
    tasks.update({"network": ("formatErrorEnvelope", [None, None, "network"]),
                  "timeout": ("formatErrorEnvelope", [None, None, "timeout"]),
                  "garbage": ("formatErrorEnvelope", [200, "<html>", None]),
                  "empty": ("formatErrorEnvelope", [502, None, None])})
    models = run(tasks)
    codes = {k: m["code"] for k, m in models.items()}
    assert codes == {"extra": "invalid_request", "malformed": "invalid_request", "outside": "outside_coverage",
                     "no_snap": "no_snap", "no_path": "no_path", "not_found": "not_found", "method": "method_not_allowed",
                     "unavailable": "graph_unavailable", "internal": "internal_error", "network": "network_error",
                     "timeout": "timeout", "garbage": "invalid_response", "empty": "invalid_response"}
    for key, model in models.items():
        assert model["title"] and model["message"] and model["recovery"], key
        assert all(isinstance(line, list) and len(line) == 2 for line in model["details"]), key
    for key in ("extra", "malformed"):
        assert models[key]["title"] == "Invalid route request" and models[key]["details"], key
    assert "unexpected" in json.dumps(models["extra"]["details"])
    detail = dict((k, v) for k, v in models["no_snap"]["details"])
    assert detail["Final search radius"] == "150.00 m" and "origin" in detail["Unsnapped endpoints"]
    assert "Snapped destination" in detail
    detail = dict((k, v) for k, v in models["no_path"]["details"])
    assert "Origin" in detail and "Destination" in detail and "layer" in detail["Origin"]
    assert models["unavailable"]["retry"] == "health" and models["unavailable"]["title"] == "Routing service unavailable"
    detail = dict((k, v) for k, v in models["unavailable"]["details"])
    assert detail["Manifest status"] == "failed" and "\\" not in json.dumps(models["unavailable"]) and "/" not in detail["Reason"]
    assert models["internal"]["details"] == [] and "secret" not in json.dumps(models["internal"])
    assert models["network"]["retry"] == "request" and models["timeout"]["title"] == "Request timed out"


def test_payload_validator_accepts_live_responses_and_rejects_truncated_ones(live, run):
    tasks = {}
    for case_id, body in _presets(live).items():
        tasks[case_id] = ("validateScenarioPayload", ["/api/compare" if "routes" in body else "/api/route", body])
    tasks["mixed"] = ("validateScenarioPayload", ["/api/compare", live["mixed"]])
    both = json.loads(json.dumps(live["mixed"]))
    both["routes"]["baseline"] = {"route": None, "error": both["routes"]["elevation_aware"]["error"]}
    tasks["both"] = ("validateScenarioPayload", ["/api/compare", both])
    no_cues = json.loads(json.dumps(live["S5"]))
    del no_cues["navigation_cues"]
    bad_arm = json.loads(json.dumps(live["S1"]))
    bad_arm["routes"]["baseline"] = {"route": None, "error": None}
    one_arm = json.loads(json.dumps(live["S1"]))
    del one_arm["routes"]["baseline"]
    tasks.update({"no_cues": ("validateScenarioPayload", ["/api/route", no_cues]),
                  "bad_arm": ("validateScenarioPayload", ["/api/compare", bad_arm]),
                  "one_arm": ("validateScenarioPayload", ["/api/compare", one_arm]),
                  "route_as_compare": ("validateScenarioPayload", ["/api/compare", live["S5"]]),
                  "null": ("validateScenarioPayload", ["/api/route", None])})
    results = run(tasks)
    for key in list(_presets(live)) + ["mixed", "both"]:
        assert results[key] is None, (key, results[key])
    for key in ("no_cues", "bad_arm", "one_arm", "route_as_compare", "null"):
        assert isinstance(results[key], str) and results[key], key


def test_mixed_arm_comparison_keeps_the_working_arm(live, run):
    mixed = live["mixed"]
    assert mixed["diff"] is None
    baseline, aware = mixed["routes"]["baseline"], mixed["routes"]["elevation_aware"]
    assert baseline["route"] is not None and aware["route"] is None and aware["error"]["code"] == "no_snap"
    both = json.loads(json.dumps(mixed))
    both["routes"]["baseline"] = {"route": None, "error": {"code": "no_path", "message": "No path.", "details": {}}}
    results = run({"cues": ("buildCueRows", [baseline["route"]]),
                   "prov": ("provenanceSummary", [baseline["route"], live["health"]]),
                   "error": ("formatErrorEnvelope", [200, aware["error"], None]),
                   "findings": ("diffFindings", [mixed]), "both": ("diffFindings", [both])})
    assert len(results["cues"]) == len(baseline["route"]["navigation_cues"]) > 0
    assert results["prov"]["sample_count"] == len(baseline["route"]["elevation_profile"])
    assert results["error"]["code"] == "no_snap" and results["error"]["details"]
    findings = results["findings"]
    assert findings["available"] is False
    assert findings["headline"] == ("Comparison metrics unavailable because Elevation-aware route failed (no_snap). "
                                    "The successful arm remains fully inspectable below.")
    assert "0.0" not in json.dumps(findings)
    assert results["both"]["headline"].startswith("Comparison metrics unavailable because both arms failed")


# ------------------------------------------------------------------ static wiring and safety

def test_new_scripts_are_served_and_wired(client):
    html = client.get("/").text
    order = [html.index(f'src="/static/{name}"') for name in ("summaries.js",) + NEW_SCRIPTS]
    assert order == sorted(order)
    for name in NEW_SCRIPTS:
        response = client.get(f"/static/{name}")
        assert response.status_code == 200 and "javascript" in response.headers["content-type"]
    for needle in ('id="cue-columns"', 'id="route-warnings"', 'id="route-provenance"', 'id="error-recovery"',
                   'id="error-details"', 'role="alert"', 'id="diag-sites"'):
        assert needle in html, needle
    assert html.index('id="diag-sites"') < html.index('id="route-provenance"')


def test_scripts_parse_and_never_use_inner_html():
    for path in sorted(STATIC_DIR.glob("*.js")):
        result = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
        assert result.returncode == 0, (path.name, result.stderr)
        text = path.read_text(encoding="utf-8")
        assert "innerHTML" not in text and "insertAdjacentHTML" not in text, path.name
        assert not re.search(r"https?://", text), path.name
        for phrase in ("West 26th", "reconstruction closure", "Tillary", "DUMBO", "8.2 m"):
            assert phrase not in text, (path.name, phrase)


def test_app_exposes_request_runner_and_unified_clear():
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    for needle in ("runRequest: runRequest", "clearScenarioViews: clearScenarioViews", "validateScenarioPayload(",
                   "formatErrorEnvelope(", "onClear: []", "bothArmsFailed("):
        assert needle in app_js, needle
    assert "Core.warningBadges(route.warnings)" in (STATIC_DIR / "provenance.js").read_text(encoding="utf-8")
    for name in ("map.js", "elevation.js", "segments.js", "summaries.js", "cues.js", "provenance.js"):
        assert "hooks.onClear.push(" in (STATIC_DIR / name).read_text(encoding="utf-8"), name
    css = (STATIC_DIR / "styles.css").read_text(encoding="utf-8")
    assert "line-clamp" not in css and "text-overflow" not in css
