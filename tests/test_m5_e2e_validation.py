"""M5-V04 to M5-V08 and M5-V11 (automated part): live HTTP replay of every preset, non-preset and negative
request, the High Line showcase, and the 12-check UI audit over CDP with a backend stop and restart.
Human sign-off is recorded separately in docs/m5-e2e-and-ui-audit.md and is never set by a test."""

import ast
import json
from pathlib import Path
import re

import pytest

from app.models import CompareRequest, RouteRequest, SiteId

ROOT = Path(__file__).resolve().parents[1]
MINUS = "\u2212"
DECK = {"elevated-path", "bridge"}
NYC = (40.69, 40.76, -74.02, -73.98)
TARGETS = {  # M5-R04: distance window and transfers per arm; deck share floor where the matrix sets one
    "S1": {"baseline": (900, 1200, 0, None), "elevation_aware": (900, 1200, 0, 0.95)},
    "S2A": {"elevation_aware": (700, 900, 1, None)},
    "S2B": {"elevated": (900, 1200, 2, 0.40), "street": (600, 900, 0, None)},
    "S3": {"baseline": (1600, 2200, None, None), "elevation_aware": (1600, 2200, None, None)},
    "S4A": {"baseline": (45, 200, 0, None), "elevation_aware": (45, 200, 0, None)},
    "S4B": {"baseline": (180, 450, 0, None), "elevation_aware": (180, 450, 0, None)},
    "S5": {"route": (100, 400, 1, None)},
    "S6": {"route": (2100, 2700, None, None)},
}


@pytest.fixture(scope="module")
def audit():
    from m4_browser import BrowserUnavailable
    from m5_ui_audit import run_m5_audit

    try:
        return run_m5_audit()
    except BrowserUnavailable as exc:
        pytest.skip(f"live audit unavailable: {exc}")


def _arms(body):
    return {"route": body} if "routes" not in body else {k: v["route"] for k, v in body["routes"].items()}


def _request(endpoint, body):
    return (RouteRequest if endpoint == "/api/route" else CompareRequest).model_validate(body)


def _internal(router, endpoint, body):
    request = _request(endpoint, body)
    return {"route": router.route(request)} if endpoint == "/api/route" else dict(router.compare(request).routes)


def _invariants(route_body, internal, graph):
    """The eight common invariants for one arm: 1-3 from the internal trace, 4-8 from the HTTP response."""
    edges = internal.edges
    unsupported = [(a.edge_id, b.edge_id) for a, b in zip(edges, edges[1:])
                   if {a.surface_kind.value, b.surface_kind.value} == {"ground", "elevated"}
                   and not (a.connector_id or b.connector_id)]
    forbidden = set(graph.forbidden_bridge_way_ids).union(*graph.excluded_way_ids_by_reason.values())
    segments = route_body["segments"]
    connectors = [s["connector_id"] for s in segments if s["connector_id"]]
    coords = []
    for feature in route_body["geometry"]["features"]:
        g = feature["geometry"]
        coords.append(([g["coordinates"]] if g["type"] == "Point" else g["coordinates"]))
    joins = all(abs(a[-1][0] - b[0][0]) < 1e-7 and abs(a[-1][1] - b[0][1]) < 1e-7 for a, b in zip(coords, coords[1:]))
    cues = route_body["navigation_cues"]
    summary = route_body["summary"]
    return {
        "1_no_illegal_transfer": internal.diagnostics.illegal_transfer_count == 0,
        "2_no_unsupported_crossing": not unsupported,
        "3_no_forbidden_way": not forbidden & {e.osm_way_id for e in edges},
        "4_connectors_traceable": all(c in graph.connectors and graph.connectors[c].status.value == "resolved"
                                      and graph.connectors[c].source_osm_ids for c in connectors),
        "5_continuous_geometry": joins,
        "6_profile_ends_at_distance": abs(route_body["elevation_profile"][-1]["distance_m"] - summary["distance_m"]) <= 0.01,
        "7_cues_in_traversal_order": [c["cue_index"] for c in cues] == list(range(len(cues)))
        and all(a["distance_from_start_m"] <= b["distance_from_start_m"] for a, b in zip(cues, cues[1:])),
        "8_limitations_visible": all(k in summary for k in ("profile_complete", "elevation_model", "classification_model"))
        and (summary["profile_complete"] or "partial_elevation_profile" in route_body["warnings"]),
    }


def _deck_share(summary):
    breakdown = summary["segment_class_breakdown_m"]
    return sum(v for k, v in breakdown.items() if k in DECK) / summary["distance_m"]


# ------------------------------------------------------------------ M5-R03 regression and skip audit

def test_skip_sites_are_known_and_none_hides_a_capability():
    sites = []
    for path in sorted((ROOT / "tests").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), 1):
            if "pytest.skip(" in line or "pytest.mark.skipif" in line:
                sites.append(f"{path.name}:{line.strip()[:60]}")
    expected_prefixes = {"conftest.py", "test_m4_cues_and_errors.py", "test_m4_elevation_and_summaries.py", "test_m4_map_and_scenarios.py",
                         "test_m4_integration.py", "test_m5_e2e_validation.py", "test_m5_reporting.py"}
    assert {s.split(":")[0] for s in sites} <= expected_prefixes, sites
    integration = (ROOT / "tests" / "test_m4_integration.py").read_text(encoding="utf-8")
    assert 'if pytestconfig.getoption("--write-m4-validation"):\n        pytest.skip(' in integration
    reporting = (ROOT / "tests" / "test_m5_reporting.py").read_text(encoding="utf-8")
    assert 'if pytestconfig.getoption("--write-m5-validation"):\n        pytest.skip(' in reporting
    m4 = json.loads((ROOT / "data" / "m4-validation-results.json").read_text(encoding="utf-8"))
    assert m4["pytest_outcomes"] == {"passed": 357, "skipped": 1}
    assert m4["run_metadata"]["command"] == "python -m pytest -q --write-m4-validation"


# ------------------------------------------------------------------ M5-R04 scenarios, non-preset, negatives

def test_eight_presets_meet_targets_and_all_invariants(audit, router, graphs, m5_evidence):
    api = audit["api"]
    assert api["health_status"] == 200 and list(api["presets"]) == list(TARGETS)
    checked, rows = 0, []
    for case_id, call in api["presets"].items():
        assert call["status"] == 200, case_id
        internal = _internal(router, call["endpoint"], call["request"])
        for arm, body in _arms(call["body"]).items():
            graph = graphs[SiteId(body["site"])]
            invariants = _invariants(body, internal[arm], graph)
            assert all(invariants.values()), (case_id, arm, invariants)
            checked += 1
            s = body["summary"]
            rows.append({"id": case_id, "arm": arm, "distance_m": s["distance_m"],
                         "coverage_pct": round(s["profile_covered_distance_m"] / s["distance_m"] * 100, 1),
                         "transfers": s["vertical_transitions_count"], "elevation_model": s["elevation_model"],
                         "graph_version": body["graph_version"][:8], "warnings": body["warnings"],
                         "invariants_passed": sum(invariants.values()),
                         "distance_delta_m": (call["body"].get("diff") or {}).get("distance_delta_m")})
            if arm in TARGETS[case_id]:
                low, high, transfers, deck = TARGETS[case_id][arm]
                s = body["summary"]
                assert low <= s["distance_m"] <= high, (case_id, arm, s["distance_m"])
                if transfers is not None:
                    assert s["vertical_transitions_count"] == transfers, (case_id, arm)
                if deck is not None:
                    assert _deck_share(s) >= deck, (case_id, arm, _deck_share(s))
    assert checked == 14
    m5_evidence["scenario_arms"] = rows
    p = api["presets"]
    s2a = p["S2A"]["body"]["routes"]["elevation_aware"]["route"]
    assert any(s["connector_id"] == "high-line:stairs:277945798" for s in s2a["segments"])
    s3 = p["S3"]["body"]
    assert s3["diff"]["ascent_delta_m"] is None
    assert all(any(s["connector_id"] == "brooklyn-bridge:stairs:39513382" for s in r["route"]["segments"])
               for r in s3["routes"].values())
    for case_id in ("S4A", "S4B"):
        for body in _arms(p[case_id]["body"]).values():
            assert not body["summary"]["uses_elevated_structure"]
            assert not any(c["cue_type"].startswith("vertical") for c in body["navigation_cues"])
    for case_id in ("S5", "S6"):
        assert "stairs" not in p[case_id]["body"]["summary"]["segment_class_breakdown_m"], case_id


def test_non_preset_routes_on_both_sites(audit, router, graphs, m5_evidence):
    calls = audit["api"]["non_preset"]
    fixtures = json.dumps(json.loads((ROOT / "data" / "scenarios-fixtures.json").read_text(encoding="utf-8")))
    sites = set()
    for name, call in calls.items():
        assert call["status"] == 200, name
        for value in (call["request"]["origin"]["lat"], call["request"]["destination"]["lat"]):
            assert str(value) not in fixtures, (name, value)
        internal = _internal(router, call["endpoint"], call["request"])
        for arm, body in _arms(call["body"]).items():
            sites.add(body["site"])
            invariants = _invariants(body, internal[arm], graphs[SiteId(body["site"])])
            assert all(invariants.values()), (name, arm, invariants)
            lon, lat = body["geometry"]["features"][0]["geometry"]["coordinates"][0]
            assert NYC[0] < lat < NYC[1] and NYC[2] < lon < NYC[3]
            assert body["elevation_profile"] and body["segments"] and body["navigation_cues"]
    assert sites == {"high-line", "brooklyn-bridge"}
    m5_evidence["non_preset"] = [{"name": name, "status": call["status"],
                                  "distances_m": [r["summary"]["distance_m"] for r in _arms(call["body"]).values()]}
                                 for name, call in calls.items()]


def test_four_negative_codes_over_http(audit, m5_evidence):
    neg = audit["api"]["negative"]
    expected = {"invalid_request": 422, "outside_coverage": 404, "no_snap": 404, "no_path": 404}
    for code, status in expected.items():
        call = neg[code]
        assert (call["status"], call["body"]["error"]["code"]) == (status, code), code
        assert "Traceback" not in json.dumps(call["body"])
    assert neg["invalid_request"]["body"]["error"]["details"]["fields"]
    assert neg["outside_coverage"]["body"]["error"]["details"]["reason"]
    assert neg["no_snap"]["body"]["error"]["details"]["unsnapped_endpoints"] == ["origin"]
    m5_evidence["negative"] = [{"code": c, "status": neg[c]["status"]} for c in expected]
    details = neg["no_path"]["body"]["error"]["details"]
    assert details["snapping_diagnostics"]["origin"] and details["snapping_diagnostics"]["destination"]


# ------------------------------------------------------------------ M5-R05 High Line showcase

def test_high_line_showcase_s1_and_s2b(audit):
    p = audit["api"]["presets"]
    s1 = p["S1"]["body"]
    arms = {k: v["route"] for k, v in s1["routes"].items()}
    assert {r["summary"]["distance_m"] for r in arms.values()} == {1021.66} and s1["diff"]["distance_delta_m"] == 0.0
    near = lambda profile: min(profile, key=lambda s: abs(s["distance_m"] - 674.37))
    deck, ground = near(arms["elevation_aware"]["elevation_profile"]), near(arms["baseline"]["elevation_profile"])
    assert (deck["elevation_m"], ground["elevation_m"], deck["source_ref"]) == (11.309, 1.715, "hl_w19_lidar_c17")
    s2b = p["S2B"]["body"]
    elevated, street = s2b["routes"]["elevated"]["route"], s2b["routes"]["street"]["route"]
    assert elevated["snapping_diagnostics"] == street["snapping_diagnostics"]
    assert (elevated["summary"]["distance_m"], street["summary"]["distance_m"]) == (1021.34, 738.57)
    assert s2b["diff"]["distance_delta_m"] == -282.77
    assert round(_deck_share(elevated["summary"]), 3) == 0.641 and _deck_share(street["summary"]) == 0
    assert (elevated["summary"]["vertical_transitions_count"], street["summary"]["vertical_transitions_count"]) == (2, 0)
    assert (street["summary"]["total_ascent_m"], street["summary"]["total_descent_m"]) == (8.21, 5.63)
    for name in ("s1-high-line-held-geometry.png", "s2b-high-line-vs-street.png"):
        assert (ROOT / "docs" / "screenshots" / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


# ------------------------------------------------------------------ M5-R07 the 12 UI checks (automated part)

def test_ui_1_s1_hover_at_the_west_19th_witness(audit):
    t = audit["main"]["c1"]["tooltip"]
    lines = [line for body in t["body"] for line in body]
    assert t["opacity"] > 0 and "Distance: 674.37 m" in lines
    assert "Walking surface: 11.309 m" in lines and "Bare-earth terrain: 1.715 m" in lines
    assert "Surface minus terrain: +9.594 m" in lines and "Source: hl_w19_lidar_c17" in lines
    assert t["footer"] == ["Other arm at 674.37 m: 1.715 m (difference +9.594 m)"]
    # H1 fixed: the terrain-model arm is labelled as terrain, never as a walking surface.
    baseline = t["body"][1]
    assert "Route elevation (terrain model): 1.715 m" in baseline and not any(l.startswith("Walking surface") for l in baseline)


def test_ui_2_s2b_maps_stay_in_sync(audit):
    c2 = audit["main"]["c2"]
    for state in ("before", "afterZoom", "afterDrag"):
        left, right = c2[state]
        for letter in ("A", "B"):
            assert left[letter] and right[letter], (state, letter)
            assert abs(left[letter][0] - right[letter][0]) <= 1 and abs(left[letter][1] - right[letter][1]) <= 1
    assert c2["afterZoom"][0]["A"] != c2["before"][0]["A"] and c2["afterDrag"][0]["A"] != c2["afterZoom"][0]["A"]


def test_ui_3_s2b_overlay_toggle(audit):
    c3 = audit["main"]["c3"]
    assert c3["on"]["checked"] and c3["on"]["single"] and not c3["on"]["dual"] and c3["on"]["hidden"] == []
    assert not c3["off"]["checked"] and c3["off"]["dual"] and not c3["off"]["single"] and c3["off"]["hidden"] == []
    assert c3["off"]["summaries"] == c3["summariesBefore"]


def test_ui_4_s2b_cues(audit):
    lists = {c["arm"]: c["cues"] for c in audit["main"]["c4"]["cues"]}
    elevated = lists["elevated"]
    types = [c["type"] for c in elevated]
    entry, exit_ = elevated[types.index("vertical_entry")], elevated[types.index("vertical_exit")]
    assert types.index("vertical_entry") < types.index("vertical_exit")
    assert "West 18th Street" in entry["text"] and "+8.7 m" in entry["header"]
    assert "West 26th Street" in exit_["text"] and "temporary reconstruction closure" in exit_["text"]
    assert "Height change: Unknown" in exit_["header"]
    assert not any("28th" in c["text"] for arm in lists.values() for c in arm)


def test_ui_5_s3_profile_gap(audit):
    chart = audit["main"]["c5"]["chart"]
    walking, terrain = chart["datasets"]
    assert chart["beginAtZero"] is False and not walking["spanGaps"] and walking["nulls"] > 0
    assert terrain["min"] == -1.62 and chart["yMin"] < 0
    # H2 fixed: the page opts out of forced dark themes and the chart paints an opaque white background.
    assert chart["colorScheme"] in {"only light", "light only"} and chart["corner"] == [255, 255, 255, 255]
    assert any(i["start"] < 971.18 < i["end"] for i in chart["intervals"])


def test_ui_6_s5_lift_details(audit):
    c6 = audit["main"]["c6"]
    assert c6["marker"] and c6["action"] == "elevator" and "Height change: Unknown" in c6["liftCue"]
    for popup in (c6["popup"], c6["cuePopup"]):
        assert "elevator" in popup and "0 m" in popup and "N/A" in popup
    # D2 fixed: the badge sits beside the lift point, so its centre is no longer covered by the start marker.
    assert c6["hit"] == "lift-marker" and "elevator" in c6["centrePopup"] and c6["edgeHit"] == "lift-marker"


def test_ui_7_s5_linked_views(audit):
    c7 = audit["main"]["c7"]
    assert "elevator" in c7["elevator"]["row"] and c7["elevator"]["band"] == {"start": 2.24, "end": 2.24}
    assert "elevator" in c7["elevator"]["popup"]
    assert "elevated-path" in c7["deck"]["row"] and c7["deck"]["heavy"] == 1 and c7["deck"]["band"]["end"] == 198.22
    assert c7["escape"] == {"row": None, "band": None, "popup": None, "heavy": 0}


def test_ui_8_rapid_switching(audit):
    c8 = audit["main"]["c8"]
    assert c8["settled"] and c8["status"] == "S4A computed." and c8["hash"] == "#scenario=S4A" and c8["posts"] == 4
    assert all("59.96 m" in s for s in c8["summaries"])


def test_ui_9_backend_stop_and_restart(audit):
    assert audit["main"]["c9setup"] == {"loaded": True, "cueLists": 2, "charts": 2}
    assert audit["port_closed_after_stop"]
    down = audit["down"]["c9down"]
    assert down["failed"] and down["errorVisible"] and down["title"] == "Backend connection error (network_error)"
    assert down["retry"] == "Retry request"
    assert (down["charts"], down["cueLists"], down["summaries"], down["segmentRows"], down["endpointMarkers"]) == (0, 0, 0, 0, 0)
    up = audit["up"]["c9up"]
    assert up["recovered"] and not up["errorVisible"] and up["cueLists"] == 2
    assert all("1,021.66 m" in s for s in up["summary"])


def test_ui_10_narrow_viewport(audit):
    for case_id, c in audit["main"]["c10"].items():
        assert c["loaded"] and c["hidden"] == [], case_id
        for control in ("select", "run", "card", "chart", "cue"):
            assert c[control]["w"] > 0 and c[control]["h"] > 0, (case_id, control)
        assert c["select"]["right"] <= c["innerWidth"] and c["chart"]["right"] <= c["innerWidth"]
        # D1 fixed: nothing overflows a 390 px viewport.
        assert c["scrollWidth"] <= c["innerWidth"] + 2 and c["overflowing"] == [], case_id
        assert c["cue"]["right"] <= c["innerWidth"]


def test_ui_11_keyboard_only(audit):
    c11 = audit["main"]["c11"]
    assert c11["reachedSelect"] and c11["select"]["after"] != c11["select"]["before"] and c11["select"]["computed"]
    assert c11["reachedRun"] and c11["rerun"] == {"computed": True, "posts": 1}
    assert c11["overlay"] == {"enabled": True, "reached": True, "checked": True, "uncheckedAgain": True}
    assert c11["reachedRow"] and c11["rowSelected"] and c11["clearedByEscape"]
    assert c11["trail"][:3] == ["a.skip-link", "diagnostics-toggle", "scenario-select"]


def test_ui_12_network_and_console(audit):
    host = f"127.0.0.1:{audit['port']}"
    for phase in ("main", "down", "up"):
        requests = audit[phase]["requests"]
        assert all(re.match(rf"https?://{re.escape(host)}/", r["url"]) or r["url"].startswith("about:")
                   or r["url"].startswith("data:") for r in requests), phase
        assert not [r for r in audit[phase]["responses"] if r["status"] == 404]
    assert audit["main"]["problems"] == []
    for phase in ("down", "up"):
        for p in audit[phase]["problems"]:
            assert p["kind"] == "log" and "ERR_CONNECTION_REFUSED" in p["text"], p


# ------------------------------------------------------------------ the record and its human sign-off block

def test_audit_record_keeps_human_sign_off_separate():
    text = (ROOT / "docs" / "m5-e2e-and-ui-audit.md").read_text(encoding="utf-8")
    block = text[text.index("## Human sign-off"):]
    rows = [r for r in block.splitlines() if r.startswith("| ") and not r.startswith("| Item") and not r.startswith("| ---")]
    assert len(rows) >= 5
    for row in rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert re.fullmatch(r"\*\*PASS\*\* \(SaiKathiroli, \d{4}-\d{2}-\d{2}\)", cells[-1]), row
    for marker in ("D1", "D2", "H1", "H2", "H3", "M5-V11", "368", "0 skipped"):
        assert marker in text, marker
    tests = {n.name for n in ast.parse(Path(__file__).read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef)}
    for name in re.findall(r"`(test_[a-z0-9_]+)`", text):
        assert name in tests or any(name in p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py")), name


def test_legend_totals_match_the_api_class_breakdown(audit, tmp_path):
    """H3 fixed: legend class totals equal the summary breakdown (S1 reads 1,021.66 m, not 1,021.65 m)."""
    import subprocess

    tasks, expected = [], {}
    for case_id, call in audit["api"]["presets"].items():
        arms = [r for r in _arms(call["body"]).values()]
        tasks.append({"id": case_id, "fn": "legendEntries", "args": [arms]})
        totals = {}
        for r in arms:
            for cls, metres in r["summary"]["segment_class_breakdown_m"].items():
                key = (r["summary"]["classification_model"], cls)
                totals[key] = totals.get(key, 0) + metres
        expected[case_id] = totals
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
    result = subprocess.run(["node", str(ROOT / "tests" / "js" / "core_harness.js"), str(path)], capture_output=True,
                            text=True, encoding="utf-8", timeout=120)
    assert result.returncode == 0, result.stderr
    for case_id, legend in json.loads(result.stdout).items():
        got = {(e["model"], e["segment_class"]): e["distance_m"] for e in legend["entries"]}
        assert got.keys() == expected[case_id].keys(), case_id
        for key, metres in expected[case_id].items():
            assert abs(got[key] - metres) < 1e-9, (case_id, key, got[key], metres)
    s1 = json.loads(result.stdout)["S1"]["entries"]
    assert {round(e["distance_m"], 2) for e in s1} == {1021.66}
