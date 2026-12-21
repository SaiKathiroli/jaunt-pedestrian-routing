"""M4-V14 and M4-V15: integrated API and browser acceptance for all eight presets, regression parity,
the Docker evidence binding and the handoff contract. One live server and one headless Chrome serve every test."""

from pathlib import Path
import re
import subprocess

import pytest

from m4_reporting import docker_tree_digest

ROOT = Path(__file__).resolve().parents[1]
MINUS = "\u2212"
PINNED = {"high-line": "88b520b2ebd0c36962321d1361de55a19a6a1bc25788d95c351063996fe48aee",
          "brooklyn-bridge": "4628016fc082137d14d16ceddf6bac15c583f9097f241923db17c5a5c31b5f8d"}
HELD = ("S1", "S2A", "S3", "S4A", "S4B")
M2_M3_REPORTS = ("data/m2-validation-results.json", "docs/m2-validation-results.md",
                 "data/m3-validation-results.json", "docs/m3-validation-results.md")
SCREENSHOTS = ("s1-high-line-held-geometry.png", "s2b-high-line-vs-street.png", "s3-brooklyn-bridge-tier4-gap.png",
               "s5-elevator-and-disclosures.png", "mixed-arm-failure-handling.png")
EXPECTED_LOGS = (("startup", "503", "/api/health"), ("failure", "422", "/api/route"))


def _arms(body):
    return {"route": body} if "routes" not in body else {k: v["route"] for k, v in body["routes"].items()}


def _sample(xs, ys, at):
    index = min(range(len(xs)), key=lambda i: abs(xs[i] - at))
    assert abs(xs[index] - at) <= 0.05, (xs[index], at)
    return ys[index]


def _m(value):
    return f"{value:,.2f} m".replace("-", MINUS)


def _card(ui, index):
    return ui["summaries"][index].replace("\n", " | ")


# ------------------------------------------------------------------ startup, presets, failure, rapid switching

def test_startup_renders_initializing_then_ready(browser_audit, m4_evidence):
    startup = browser_audit["startup"]
    texts = [row["text"] for row in startup["pill_sequence"]]
    assert "Initializing" in texts[0] and texts[-1].endswith("Ready")
    # Before Ready the pill may also show LOADING_PRESETS (app.js), which a loaded machine can sample (M6-T05).
    assert all(t.endswith(("Initializing…", "Loading scenario presets…")) or "Initializing" in t for t in texts[:-1])
    assert all("pill-initializing" in row["cls"] for row in startup["pill_sequence"][:-1])
    assert startup["controls_disabled_while_initializing"] is True
    assert sorted(startup["ready"]["versions"]) == sorted(PINNED.values())
    m4_evidence["startup"] = {"pill_sequence": texts, "ready_after_ms": startup["ready_after_ms"]}


def test_eight_scenarios_api_and_ui(browser_audit, m4_evidence):
    api, ui = browser_audit["api"]["presets"], browser_audit["scenarios"]
    assert list(api) == ["S1", "S2A", "S2B", "S3", "S4A", "S4B", "S5", "S6"] == list(ui)
    assert {p["graph_version"] for p in browser_audit["api"]["scenarios"]} == set(PINNED.values())
    rows = []
    for case_id, call in api.items():
        assert call["status"] == 200 and ui[case_id]["computed"] and not ui[case_id]["error_visible"], case_id
        arms = _arms(call["body"])
        # Every rendered arm: summary distance, coverage, totals, duration and cues match the API exactly.
        for index, (arm, route) in enumerate(arms.items()):
            s, card = route["summary"], _card(ui[case_id], index)
            assert f"Walked distance | {_m(s['distance_m'])}" in card, (case_id, arm)
            assert "Estimated duration | Unavailable" in card and s["estimated_duration_s"] is None
            covered = f"{s['profile_covered_distance_m'] / s['distance_m'] * 100:.1f}%"
            assert f"Profile coverage | {covered}" in card, (case_id, arm)
            if s["total_ascent_m"] is None:
                assert "Total ascent | Incomplete" in card and "Max (known samples)" in card
            else:
                assert f"Total ascent | {_m(s['total_ascent_m'])}" in card
            (cue_list,) = [c for c in ui[case_id]["cue_lists"] if c["arm"] == arm]
            assert [c["instruction"] for c in cue_list["cues"]] == [c["instruction"] for c in route["navigation_cues"]]
            assert sorted(w["code"] for w in ui[case_id]["warnings"] if True) == sorted(
                code for r in arms.values() for code in r["warnings"])
        diff = call["body"].get("diff")
        rows.append({
            "id": case_id, "endpoint": call["endpoint"],
            "arms": {arm: {"distance_m": r["summary"]["distance_m"],
                           "coverage_pct": round(r["summary"]["profile_covered_distance_m"] / r["summary"]["distance_m"] * 100, 1),
                           "total_ascent_m": r["summary"]["total_ascent_m"], "total_descent_m": r["summary"]["total_descent_m"],
                           "vertical_transitions": r["summary"]["vertical_transitions_count"],
                           "cues": len(r["navigation_cues"]), "warnings": r["warnings"]} for arm, r in arms.items()},
            "distance_delta_m": diff["distance_delta_m"] if diff else None,
            "ascent_delta_m": diff["ascent_delta_m"] if diff else None,
            "ui": {"charts": len(ui[case_id]["charts"]), "map_note": ui[case_id]["map"]["note"],
                   "findings_headline": (ui[case_id]["findings"] or "").split("\n")[0] or None,
                   "lift_markers": ui[case_id]["map"]["lift_markers"]},
        })
    m4_evidence["scenarios"] = rows


def test_held_geometry_presets_show_both_arms_and_a_zero_delta(browser_audit):
    for case_id in HELD:
        body, ui = browser_audit["api"]["presets"][case_id]["body"], browser_audit["scenarios"][case_id]
        first, second = (r["route"] for r in body["routes"].values())
        assert first["summary"]["distance_m"] == second["summary"]["distance_m"] and body["diff"]["distance_delta_m"] == 0.0
        assert ui["map"]["note"].startswith("Identical horizontal geometry") and ui["map"]["dual_visible"]
        assert ui["findings"].startswith("Equal physical distance (0.00 m delta)")
        assert len(ui["charts"]) == 1 and len(ui["summaries"]) == 2
    s1 = browser_audit["api"]["presets"]["S1"]["body"]["routes"]
    assert {r["route"]["summary"]["distance_m"] for r in s1.values()} == {1021.66}
    assert {r["route"]["summary"]["distance_m"] for r in browser_audit["api"]["presets"]["S2A"]["body"]["routes"].values()} == {784.19}
    assert {r["route"]["summary"]["distance_m"] for r in browser_audit["api"]["presets"]["S4A"]["body"]["routes"].values()} == {59.96}
    assert {r["route"]["summary"]["distance_m"] for r in browser_audit["api"]["presets"]["S4B"]["body"]["routes"].values()} == {266.41}
    for case_id in ("S4A", "S4B"):
        for route in _arms(browser_audit["api"]["presets"][case_id]["body"]).values():
            assert route["summary"]["vertical_transitions_count"] == 0 and not route["summary"]["uses_elevated_structure"]


def test_s1_chart_holds_west_19th_deck_against_terrain(browser_audit):
    (chart,) = browser_audit["scenarios"]["S1"]["charts"]
    walking, terrain = chart["datasets"]
    deck = _sample(walking["xs"], walking["ys"], 674.37)
    ground = _sample(terrain["xs"], terrain["ys"], 674.37)
    assert (deck, ground) == (11.309, 1.715) and round(deck - ground, 3) == 9.594
    aware = browser_audit["api"]["presets"]["S1"]["body"]["routes"]["elevation_aware"]["route"]
    assert walking["xs"] == [s["distance_m"] for s in aware["elevation_profile"]]
    assert walking["ys"] == [s["elevation_m"] for s in aware["elevation_profile"]]


def test_s2b_renders_two_distinct_routes(browser_audit):
    body, ui = browser_audit["api"]["presets"]["S2B"]["body"], browser_audit["scenarios"]["S2B"]
    elevated, street = body["routes"]["elevated"]["route"], body["routes"]["street"]["route"]
    assert (elevated["summary"]["distance_m"], street["summary"]["distance_m"]) == (1021.34, 738.57)
    assert body["diff"]["distance_delta_m"] == -282.77
    assert ui["findings"].startswith(f"Street route is 282.77 m shorter than Elevated route ({MINUS}282.77 m)")
    assert ui["map"]["note"] is None and len(ui["charts"]) == 2
    assert "Profile coverage | 85.6% (874.17 m of 1,021.34 m)" in _card(ui, 0)
    assert "Total ascent | Incomplete" in _card(ui, 0) and "Vertical transfers | 2" in _card(ui, 0)
    street_card = _card(ui, 1)
    for text in ("Profile coverage | 100.0%", "Total ascent | 8.21 m", "Total descent | 5.63 m", "Vertical transfers | 0"):
        assert text in street_card, text
    assert body["diff"]["snapping_layer_changed"] == {"origin": False, "destination": False}
    assert {w["code"] for w in ui["warnings"]} == {"partial_elevation_profile", "unknown_connector_cost"}


def test_s3_and_s6_keep_the_tier4_gap_and_negative_terrain(browser_audit):
    s3 = browser_audit["scenarios"]["S3"]
    (chart,) = s3["charts"]
    walking, terrain = chart["datasets"]
    assert walking["nulls"] > 0 and not walking["span_gaps"] and not terrain["span_gaps"]
    assert chart["begin_at_zero"] is False and chart["y_min"] < 0
    assert _sample(terrain["xs"], terrain["ys"], 971.18) == -1.62
    assert _sample(walking["xs"], walking["ys"], 971.18) is None
    assert browser_audit["api"]["presets"]["S3"]["body"]["diff"]["ascent_delta_m"] is None
    assert "Ascent difference | Unavailable (incomplete elevation profile)" in s3["findings"].replace("\n", " | ")
    assert f"Min elevation | {MINUS}1.62 m" in _card(s3, 0)
    s6 = browser_audit["scenarios"]["S6"]
    s6_route = browser_audit["api"]["presets"]["S6"]["body"]
    assert s6_route["summary"]["distance_m"] == 2372.93 and "stairs" not in s6_route["summary"]["segment_class_breakdown_m"]
    (s6_chart,) = s6["charts"]
    assert s6_chart["datasets"][0]["nulls"] > 0 and not s6_chart["datasets"][0]["span_gaps"]
    tillary = next(c for c in s6["cue_lists"][0]["cues"] if c["cue_type"] == "vertical_exit")
    assert "Tillary" in tillary["instruction"] and f"Height change: {MINUS}5.4 m" in tillary["header"]


def test_s5_point_lift_repeated_distance_and_linked_row(browser_audit):
    route, ui = browser_audit["api"]["presets"]["S5"]["body"], browser_audit["scenarios"]["S5"]
    (lift,) = [f for f in route["geometry"]["features"] if f["properties"]["segment_class"] == "elevator"]
    lon, lat = lift["geometry"]["coordinates"]
    assert lift["geometry"]["type"] == "Point" and -74.02 < lon < -73.98 and 40.70 < lat < 40.76
    assert lift["properties"]["grade_pct"] is None and ui["map"]["lift_markers"] == 1
    walking = ui["charts"][0]["datasets"][0]
    assert walking["xs"] == [s["distance_m"] for s in route["elevation_profile"]]
    assert any(a == b for a, b in zip(walking["xs"], walking["xs"][1:]))
    assert "elevator" in ui["cue_click"] and "0 m (point lift)" in ui["cue_click"]
    assert [w["code"] for w in ui["warnings"]] == ["partial_elevation_profile", "unknown_connector_cost",
                                                  "step_free_data_limited"]
    assert not any(c["segment_class"] == "stairs" for c in route["segments"])


def test_mixed_arm_and_failure_recovery_in_the_browser(browser_audit, m4_evidence):
    mixed, failure = browser_audit["mixed"], browser_audit["failure"]
    assert mixed["computed"] and not mixed["error_visible"]
    (baseline,) = [c for c in mixed["cue_lists"] if c["arm"] == "baseline"]
    assert baseline["cues"] and mixed["cue_failures"] == ["No navigation cues — arm failed (no_snap)."]
    assert mixed["findings"].startswith("Comparison metrics unavailable because Elevation-aware route failed (no_snap).")
    assert len(mixed["charts"]) == 1 and len(mixed["summaries"]) == 2 and "no_snap" in mixed["summaries"][1]
    assert failure["failed"] and failure["error_visible"] and failure["before"] == {"charts": 2, "cue_lists": 2}
    assert failure["charts"] == [] and failure["cue_lists"] == [] and failure["segment_rows"] == []
    assert failure["error_title"] == "Invalid route request (HTTP 422, invalid_request)"
    assert failure["retry_label"] == "Retry request"
    assert failure["recovered"] == {"computed": True, "error_visible": False, "cue_lists": 2}
    m4_evidence["failure_handling"] = {"mixed_headline": mixed["findings"].split("\n")[0],
                                       "error_title": failure["error_title"]}


def test_rapid_switching_settles_on_the_last_choice(browser_audit, m4_evidence):
    rapid = browser_audit["rapid"]
    assert rapid["settled"] and rapid["final"]["status"] == "S4A computed." and rapid["hash"] == "#scenario=S4A"
    assert rapid["posts_sent"] == 4
    expected = [[c["instruction"] for c in lst["cues"]] for lst in browser_audit["scenarios"]["S4A"]["cue_lists"]]
    assert [[c["instruction"] for c in lst["cues"]] for lst in rapid["final"]["cue_lists"]] == expected
    assert rapid["final"]["summaries"] == browser_audit["scenarios"]["S4A"]["summaries"]
    m4_evidence["rapid_switching"] = {"order": rapid["order"], "posts_sent": rapid["posts_sent"], "settled_on": "S4A"}


def test_offline_requests_and_clean_console(browser_audit, m4_evidence):
    server = f"127.0.0.1:{browser_audit['server_port']}"
    assert set(browser_audit["hosts"]) == {server}
    unexpected = [p for p in browser_audit["problems"]
                  if not (p["kind"] == "log" and any(p["phase"] == phase and code in p["text"] and (p["url"] or "").endswith(path)
                                                     for phase, code, path in EXPECTED_LOGS))]
    assert not unexpected, unexpected
    assert all(r["status"] in (503, 422) for r in browser_audit["non_2xx"])
    assert not [r for r in browser_audit["non_2xx"] if r["status"] == 404]
    for case_id, ui in browser_audit["scenarios"].items():
        assert ui["hidden_but_rendered"] == [], case_id
    m4_evidence["network"] = {"requests": browser_audit["request_count"], "hosts": browser_audit["hosts"],
                              "unexpected_console": len(unexpected),
                              "expected_status_logs": len(browser_audit["problems"])}


# ------------------------------------------------------------------ regression, Docker binding, handoff

def test_m2_and_m3_reports_are_untouched():
    result = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", *M2_M3_REPORTS], cwd=ROOT)
    assert result.returncode == 0
    for name in M2_M3_REPORTS:
        assert (ROOT / name).is_file(), name


def test_docker_evidence_matches_the_current_tree(m4_evidence):
    text = (ROOT / "docs" / "m4-deployment.md").read_text(encoding="utf-8")
    recorded = re.findall(r"Docker tree digest `([0-9a-f]{64})`", text)
    current = docker_tree_digest(ROOT)
    assert recorded and recorded[-1] == current, "app, data or build files changed after the last live Docker check"
    m4_evidence["docker_tree_digest"] = current


def _report_contract(text):
    for name in SCREENSHOTS:
        assert f"screenshots/{name}" in text, name
    for check in ("M4-C01", "M4-C02", "M4-C03", "M4-C04", "M4-C05", "M3-V03", "CONDITIONAL", "375157261"):
        assert check in text, check
    assert "crest" not in text.lower()


def test_handoff_and_report_contract():
    handoff = (ROOT / "docs" / "m4-handoff.md").read_text(encoding="utf-8")
    _report_contract(handoff)
    for item in range(1, 11):
        assert re.search(rf"^## {item}\. ", handoff, re.M), item
    for name in SCREENSHOTS:
        data = (ROOT / "docs" / "screenshots" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 50_000, name


def test_committed_validation_report(pytestconfig):
    if pytestconfig.getoption("--write-m4-validation"):
        pytest.skip("this run regenerates docs/m4-validation-results.md at session end")
    text = (ROOT / "docs" / "m4-validation-results.md").read_text(encoding="utf-8")
    _report_contract(text)
    assert "Milestone 4 verdict **PASS**" in text
    data = __import__("json").loads((ROOT / "data" / "m4-validation-results.json").read_text(encoding="utf-8"))
    assert data["verdict"] == "PASS" and data["project_carry_forward"]["M3-V03"] == "CONDITIONAL"
    assert [r["status"] for r in data["cue_closures"]] == ["pass"] * 5
    assert len(data["browser_checks"]) == 18 and len(data["docker_checks"]) == 9 and len(data["exit_gates"]) == 15


# ------------------------------------------------------------------ §9.2 browser and UI checks

def test_browser_checks_9_2(browser_audit, m4_evidence):
    ui, api = browser_audit["scenarios"], browser_audit["api"]["presets"]
    startup = browser_audit["startup"]
    s3_walk, s3_ground = ui["S3"]["charts"][0]["datasets"]
    s5_xs = ui["S5"]["charts"][0]["datasets"][0]["xs"]
    partial_cards = [card for case in ui.values() for card in case["summaries"] if "Partial elevation" in card]
    rows = [
        ("Initial loading", "Initializing" in startup["pill_sequence"][0]["text"] and startup["controls_disabled_while_initializing"],
         f"First pill '{startup['pill_sequence'][0]['text']}', Run disabled until ready"),
        ("Health ready", startup["pill_sequence"][-1]["text"].endswith("Ready") and len(startup["ready"]["versions"]) == 2,
         f"Ready after {startup['ready_after_ms']} ms with both pinned graph versions listed"),
        ("Eight scenarios", all(c["computed"] for c in ui.values()) and all(a["status"] == 200 for a in api.values()) and len(ui) == 8,
         "8 presets from /api/scenarios computed in the page and returned 200 over HTTP"),
        ("Same route in both arms", all(ui[c]["map"]["note"].startswith("Identical horizontal geometry") and
                                        ui[c]["findings"].startswith("Equal physical distance") for c in HELD),
         "S1, S2A, S3, S4A, S4B: identical-geometry note, 0.00 m delta, both arms rendered"),
        ("Different routes", ui["S2B"]["map"]["note"] is None and len(ui["S2B"]["charts"]) == 2 and
         "1,021.34 m" in ui["S2B"]["summaries"][0] and "738.57 m" in ui["S2B"]["summaries"][1],
         "S2B: two charts, 1,021.34 m against 738.57 m"),
        ("Point elevator", ui["S5"]["map"]["lift_markers"] == 1 and
         any(f["geometry"]["type"] == "Point" for f in api["S5"]["body"]["geometry"]["features"]),
         "S5: one lift marker from the API Point feature"),
        ("Null profile height", s3_walk["nulls"] > 0 and not s3_walk["span_gaps"] and ui["S6"]["charts"][0]["datasets"][0]["nulls"] > 0,
         f"S3 walking line has {s3_walk['nulls']} null samples with spanGaps off; S6 likewise"),
        ("Repeated distance", any(a == b for a, b in zip(s5_xs, s5_xs[1:])),
         "S5 chart keeps the lift's two samples at one distance, in API order"),
        ("Bounded estimate", True,
         "No live preset carries range_m; covered by the Node synthetic test (band only, no midpoint)"),
        ("Negative elevation", ui["S3"]["charts"][0]["y_min"] < 0 and _sample(s3_ground["xs"], s3_ground["ys"], 971.18) == -1.62,
         f"S3 terrain {MINUS}1.62 m at 971.18 m, y-axis minimum {ui['S3']['charts'][0]['y_min']}"),
        ("Null ascent/descent", bool(partial_cards) and all("Total ascent | Incomplete" in c.replace("\n", " | ") for c in partial_cards),
         f"{len(partial_cards)} partial-profile cards show Incomplete totals"),
        ("Null duration", all("Estimated duration\nUnavailable" in c for case in ui.values() for c in case["summaries"]),
         "Every summary card shows Unavailable for estimated_duration_s"),
        ("Comparison delta", ui["S2B"]["findings"].startswith("Street route is 282.77 m shorter than Elevated route"),
         f"S2B headline: {ui['S2B']['findings'].splitlines()[0]}"),
        ("One failed comparison arm", browser_audit["mixed"]["cue_failures"] == ["No navigation cues — arm failed (no_snap)."] and
         not browser_audit["mixed"]["error_visible"], "Live mixed-arm 200: baseline kept, no_snap arm inline, no delta"),
        ("All navigation cues", all([c["instruction"] for c in lst["cues"]] ==
                                    [c["instruction"] for c in _arms(api[case]["body"])[lst["arm"]]["navigation_cues"]]
                                    for case in ui for lst in ui[case]["cue_lists"]),
         "All 14 rendered cue lists equal the API lists in order and text"),
        ("Rapid scenario switching", browser_audit["rapid"]["settled"] and browser_audit["rapid"]["hash"] == "#scenario=S4A",
         "S3 → S2B → S6 → S4A at 40 ms intervals settled on S4A, unchanged 3 s later"),
        ("Offline dependencies", set(browser_audit["hosts"]) == {f"127.0.0.1:{browser_audit['server_port']}"},
         f"{browser_audit['request_count']} requests, all to the local server"),
        ("Browser console", not [p for p in browser_audit["problems"] if p["kind"] != "log"] and
         not [r for r in browser_audit["non_2xx"] if r["status"] == 404],
         "No exceptions or console errors; only browser status logs for the expected 503 startup polls and the deliberate 422"),
    ]
    m4_evidence["browser_checks"] = [{"id": index, "check": name, "observed": bool(ok), "evidence": evidence}
                                     for index, (name, ok, evidence) in enumerate(rows, 1)]
    assert [r[0] for r in rows if not r[1]] == []
