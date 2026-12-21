"""M4-V04 to M4-V07: chart series, segment inspection and summaries, run on the real JS core under Node."""

import json
from pathlib import Path
import re
import shutil
import subprocess

from fastapi.testclient import TestClient
import pytest

from app.api.main import STATIC_DIR, create_app
from app.api.state import assemble_state

HARNESS = Path(__file__).resolve().parent / "js" / "core_harness.js"
NEW_SCRIPTS = ("jaunt-core.js", "elevation.js", "segments.js", "summaries.js")
MINUS = "\u2212"
GROUND_ONLY = {"site": "high-line", "origin": {"lat": 40.74, "lon": -73.996}, "destination": {"lat": 40.7408, "lon": -73.9955},
               "origin_level": "elevated", "comparison_type": "baseline_vs_elevation_aware"}

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")


@pytest.fixture(scope="module")
def client(graphs, data_dir):
    with TestClient(create_app(data_dir, loader=lambda directory: assemble_state(directory, dict(graphs)))) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def live(client):
    out = {}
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


def _arms(body):
    return {"route": body} if "routes" not in body else {k: v["route"] for k, v in body["routes"].items() if v["route"]}


def _sample(distance, height, ground=None, confidence="structural_anchor", segment=0, range_m=None):
    return {"distance_m": distance, "segment_index": segment, "elevation_m": height, "ground_dtm_m": ground, "grade_pct": None,
            "confidence": confidence, "source_ref": None, "range_m": range_m}


# ------------------------------------------------------------------ chart series

def test_series_match_the_api_profile_exactly(live, run):
    tasks, expected = {}, {}
    for case_id, body in live.items():
        for arm, route in _arms(body).items():
            for key in ("elevation_m", "ground_dtm_m"):
                tasks[f"{case_id}:{arm}:{key}"] = ("profileSeries", [route["elevation_profile"], key])
                expected[f"{case_id}:{arm}:{key}"] = [(s["distance_m"], s[key]) for s in route["elevation_profile"]]
    results = run(tasks)
    assert len(results) >= 28
    for task, series in results.items():
        assert [(p["x"], p["y"]) for p in series] == expected[task], task


@pytest.mark.parametrize("case_id", ["S3", "S6"])
def test_tier4_span_stays_a_null_gap(live, run, case_id):
    body = live[case_id]
    route = body["routes"]["elevation_aware"]["route"] if "routes" in body else body
    result = run({"gaps": ("unknownIntervals", [route["elevation_profile"]]),
                  "walk": ("profileSeries", [route["elevation_profile"], "elevation_m"])})
    midspan = [g for g in result["gaps"] if g["start"] <= 971.18 <= g["end"]]
    assert len(midspan) == 1 and midspan[0]["end"] - midspan[0]["start"] > 400
    nulls = [p for p in result["walk"] if p["y"] is None]
    assert nulls and all(p["sample"]["elevation_m"] is None for p in nulls)
    assert not any(p["y"] == 0 and p["sample"]["elevation_m"] is None for p in result["walk"])


def test_point_lift_keeps_repeated_distance_and_unknown_landing(live, run):
    route = live["S5"]
    result = run({"runs": ("zeroRuns", [route["elevation_profile"], route["segments"]]),
                  "walk": ("profileSeries", [route["elevation_profile"], "elevation_m"])})
    (lift,) = result["runs"]
    assert lift["label"] == "Elevator" and lift["known"] is False
    xs = [p["x"] for p in result["walk"]]
    assert xs == [s["distance_m"] for s in route["elevation_profile"]] and xs.count(lift["x"]) >= 2
    known = run({"runs": ("zeroRuns", [[_sample(0, 2.0), _sample(5, 2.0), _sample(5, 11.0, segment=1), _sample(9, 11.0, segment=1)],
                                       [{"segment_class": "street"}, {"segment_class": "elevator"}]])})
    assert known["runs"] == [{"x": 5, "index": 1, "label": "Elevator", "known": True}]


def test_negative_zero_and_isolated_points_survive(live, run):
    baseline = live["S3"]["routes"]["baseline"]["route"]
    zero_profile = [_sample(0, 0.0, 0.0), _sample(5, None, 0.0), _sample(10, 0.0, 0.0), _sample(15, None), _sample(20, 3.5)]
    result = run({
        "base": ("profileSeries", [baseline["elevation_profile"], "elevation_m"]),
        "zero": ("profileSeries", [zero_profile, "elevation_m"]),
        "range": ("valueRange", [[baseline["elevation_profile"]]]),
        "isolated": ("isolatedPoints", [[{"x": 0, "y": None}, {"x": 5, "y": 4.0}, {"x": 10, "y": None}, {"x": 15, "y": 1.0}, {"x": 20, "y": 2.0}]]),
    })
    mid = min(result["base"], key=lambda p: abs(p["x"] - 971.18))
    assert abs(mid["x"] - 971.18) <= 0.05 and mid["y"] == pytest.approx(-1.62, abs=0.01)
    assert [p["y"] for p in result["zero"]] == [0.0, None, 0.0, None, 3.5]
    assert result["range"]["min"] < -1.62 and result["range"]["crossesZero"] is True
    assert result["isolated"] == [False, True, False, False, False]


def test_bounded_estimates_draw_a_band_and_no_midpoint(run):
    profile = [_sample(0, 9.0), _sample(10, None, confidence="bounded_estimate", range_m=[10.0, 14.0]),
               _sample(20, None, confidence="bounded_estimate", range_m=[10.0, 14.0]), _sample(30, 15.0)]
    result = run({"bands": ("boundedBands", [profile]), "walk": ("profileSeries", [profile, "elevation_m"]),
                  "gaps": ("unknownIntervals", [profile])})
    assert result["bands"]["present"] is True
    assert [p["y"] for p in result["bands"]["lower"]] == [None, 10.0, 10.0, None]
    assert [p["y"] for p in result["bands"]["upper"]] == [None, 14.0, 14.0, None]
    assert [p["y"] for p in result["walk"]] == [9.0, None, None, 15.0]
    heights = [p["y"] for series in (result["walk"], result["bands"]["lower"], result["bands"]["upper"]) for p in series]
    assert 12.0 not in heights and result["gaps"] == []


def test_held_geometry_detection_uses_the_full_edge_sequence(live, run):
    result = run({case: ("identicalGeometry", [live[case]["routes"][a]["route"], live[case]["routes"][b]["route"]])
                  for case, a, b in (("S1", "baseline", "elevation_aware"), ("S3", "baseline", "elevation_aware"),
                                     ("S4A", "baseline", "elevation_aware"), ("S2B", "elevated", "street"))})
    assert result == {"S1": True, "S3": True, "S4A": True, "S2B": False}


# ------------------------------------------------------------------ summaries and diff

def _rows(rows):
    return {row["key"]: row for row in rows}


def test_summary_cards_follow_the_api(live, run):
    s2b = live["S2B"]["routes"]
    result = run({"elevated": ("summaryRows", [s2b["elevated"]["route"]]), "street": ("summaryRows", [s2b["street"]["route"]]),
                  "s3": ("summaryRows", [live["S3"]["routes"]["elevation_aware"]["route"]]),
                  "s5": ("summaryRows", [live["S5"]]), "strip": ("modelStrip", [live["S1"]["routes"]["baseline"]["route"]])})
    elevated, street, s3 = _rows(result["elevated"]), _rows(result["street"]), _rows(result["s3"])
    assert elevated["distance_m"]["value"] == "1,021.34 m"
    assert elevated["profile_covered_distance_m"]["value"] == "85.6% (874.17 m of 1,021.34 m)"
    assert elevated["total_ascent_m"]["value"] == "Incomplete" and elevated["total_descent_m"]["value"] == "Incomplete"
    assert elevated["profile_complete"]["value"] == "Partial elevation"
    assert elevated["max_elevation_m"]["label"] == "Max (known samples)"
    assert elevated["vertical_transitions_count"]["value"] == "2"
    assert elevated["unknown_vertical_transitions_count"]["value"] == "1"
    assert street["profile_covered_distance_m"]["value"] == "100.0% (738.57 m of 738.57 m)"
    assert (street["total_ascent_m"]["value"], street["total_descent_m"]["value"]) == ("8.21 m", "5.63 m")
    assert street["max_elevation_m"]["label"] == "Max elevation" and street["vertical_transitions_count"]["value"] == "0"
    assert s3["max_elevation_m"]["label"] == "Max (known samples)" and "crest" not in json.dumps(result).lower()
    for rows in result.values():
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            assert _rows(rows)["estimated_duration_s"]["value"] == "Unavailable"
            assert _rows(rows)["cost_equiv_m"]["note"] == "Optimization objective, not walked distance"
    assert len(result["elevated"]) == 12
    assert any(item.startswith("Ignored by this mode: origin_level") for item in result["strip"])


def test_comparison_findings_use_second_minus_first(live, run):
    result = run({case: ("diffFindings", [live[case]]) for case in ("S1", "S2B", "S3", "mixed")})
    s2b = result["S2B"]
    assert s2b["headline"] == f"Street route is 282.77 m shorter than Elevated route ({MINUS}282.77 m)"
    chips = {c["key"]: c["value"] for c in s2b["chips"]}
    assert chips["distance_delta_m"] == f"{MINUS}282.77 m" and chips["max_elevation_delta_m"] == f"{MINUS}9.04 m"
    assert chips["ascent_delta_m"] == "Unavailable (incomplete elevation profile)"
    assert chips["origin_layer"] == chips["destination_layer"] == "Unchanged" and chips["graph_version"] == "Identical on both arms"
    assert {c["arm"]: c["ids"] for c in s2b["connectors"]} == {
        "elevated": ["high-line:stairs:261569305", "high-line:stairs:469001908"], "street": []}
    assert s2b["keyDifferences"] == live["S2B"]["diff"]["key_differences"]
    for case in ("S1", "S3"):
        assert result[case]["headline"] == "Equal physical distance (0.00 m delta)"
    assert {c["key"]: c["value"] for c in result["S3"]["chips"]}["ascent_delta_m"].startswith("Unavailable")
    assert result["mixed"]["available"] is False and result["mixed"]["failed"] == [{"arm": "elevation_aware", "code": "no_snap"}]
    assert "Elevated route is 282.77 m shorter" not in json.dumps(result)


# ------------------------------------------------------------------ segments and legend

def test_segment_rows_and_legend_follow_backend_classes(live, run):
    result = run({"s5": ("segmentRows", [live["S5"]]), "s2b": ("legendEntries", [[live["S2B"]["routes"]["elevated"]["route"],
                                                                                 live["S2B"]["routes"]["street"]["route"]]]),
                  "s1": ("legendEntries", [[live["S1"]["routes"]["baseline"]["route"], live["S1"]["routes"]["elevation_aware"]["route"]]]),
                  "extents": ("segmentExtents", [live["S5"]])})
    rows = result["s5"]
    assert [r["segment_index"] for r in rows] == [s["segment_index"] for s in live["S5"]["segments"]]
    (lift,) = [r for r in rows if r["segment_class"] == "elevator"]
    assert lift["length"] == "0 m (point lift)" and lift["grade"] == "N/A" and lift["elevation"] == "Unknown → Unknown"
    assert "high-line:elevator:2823300832" in lift["sources"]
    assert result["s1"]["models"] == ["osm_raw", "semantic"]
    raw = [e for e in result["s1"]["entries"] if e["model"] == "osm_raw"]
    assert [e["label"] for e in raw] == ["Raw OSM: footway"]
    semantic = {e["segment_class"] for e in result["s2b"]["entries"]}
    assert semantic == {s["segment_class"] for arm in ("elevated", "street")
                        for s in live["S2B"]["routes"][arm]["route"]["segments"]}
    extents = result["extents"]
    assert extents[str(lift["segment_index"])]["start"] == extents[str(lift["segment_index"])]["end"]


def test_mixed_arm_payload_formats_without_errors(live, run):
    baseline = live["mixed"]["routes"]["baseline"]["route"]
    result = run({"rows": ("segmentRows", [baseline]), "summary": ("summaryRows", [baseline]),
                  "legend": ("legendEntries", [[baseline, None]])})
    assert result["rows"] and result["summary"] and result["legend"]["models"] == ["osm_raw"]


# ------------------------------------------------------------------ static guards

def test_new_scripts_are_served_parse_and_hardcode_nothing(client, scenario_cases):
    html = client.get("/").text
    order = ["chart.umd.js", "/static/jaunt-core.js", "/static/app.js", "/static/map.js", "/static/elevation.js",
             "/static/segments.js", "/static/summaries.js"]
    positions = [html.index(item) for item in order]
    assert positions == sorted(positions)
    numbers = ("1021.34", "738.57", "1857.95", "2372.93", "11.309", "282.77", "874.17")
    for name in NEW_SCRIPTS:
        response = client.get(f"/static/{name}")
        assert response.status_code == 200 and response.content, name
        text = (STATIC_DIR / name).read_text(encoding="utf-8")
        assert not re.search(r"https?://", text) and "tileLayer" not in text, name
        assert not any(n in text for n in numbers), name
        assert not any(f'"{case}"' in text for case in scenario_cases), name
        result = subprocess.run(["node", "--check", str(STATIC_DIR / name)], capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, (name, result.stderr)
    for section in ('id="segment-inspection"', 'id="segment-lists"', 'id="profile-charts"', 'id="profile-note"'):
        assert section in html


def test_chart_engine_configuration_guards():
    text = (STATIC_DIR / "elevation.js").read_text(encoding="utf-8")
    for needle in ('type: "linear"', "spanGaps: false", "beginAtZero: false", 'mode: "nearest", axis: "x", intersect: false',
                   "entry.chart.destroy()", "No supported elevation samples available for this route.",
                   "Unknown interval (not interpolated)", "Held-geometry comparison", "Different route geometries",
                   "Profile unavailable", 'fill: "-1"'):
        assert needle in text, needle
    assert "sort(" not in text and "|| 0" not in text
    core = (STATIC_DIR / "jaunt-core.js").read_text(encoding="utf-8")
    assert "|| 0" not in core and ".sort(" in core and "profileSeries" in core
    sync = (STATIC_DIR / "segments.js").read_text(encoding="utf-8") + (STATIC_DIR / "map.js").read_text(encoding="utf-8")
    assert "Jaunt.selectSegment = selectSegment" in sync and "Jaunt.selectSegment(armKey, feature.properties.segment_index" in sync
