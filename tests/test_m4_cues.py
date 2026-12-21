"""M4-V13: close M4-C01 to M4-C05 on two layers, live HTTP and the rendered browser DOM, from one live server."""

import pytest

from m2_acceptance import evaluate

MINUS = "\u2212"
# docs/m3-contract-lock.md, deferred cue checks, in fixture order.
CLOSURES = (
    ("M4-C01", "S2A", "elevation_aware", "cue_types"),
    ("M4-C02", "S2B", "elevated", "cue_types"),
    ("M4-C03", "S3", "elevation_aware", "cue_types"),
    ("M4-C04", "S5", "route", "cue_types"),
    ("M4-C05", "S5", "route", "vertical_entry_action"),
)


def _api_arm(audit, case_id, arm):
    body = audit["api"]["presets"][case_id]["body"]
    return body if arm == "route" else body["routes"][arm]["route"]


def _ui_list(audit, case_id, arm):
    (cue_list,) = [c for c in audit["scenarios"][case_id]["cue_lists"] if c["arm"] == arm]
    return cue_list


def _api_value(metric, route):
    if metric == "cue_types":
        return [c["cue_type"] for c in route["navigation_cues"]]
    return next((c["segment_class"] for c in route["navigation_cues"] if c["cue_type"] == "vertical_entry"), None)


def _ui_value(metric, cue_list):
    if metric == "cue_types":
        return [c["cue_type"] for c in cue_list["cues"]]
    return cue_list["vertical_entry_action"]


def _first(cues, cue_type):
    return next(c for c in cues if c["cue_type"] == cue_type)


def test_deferred_checks_match_the_contract_lock(scenario_cases):
    staged = [(case_id, check.arm, check.metric) for case_id, case in scenario_cases.items()
              for check in case.checks if check.stage == "M4"]
    assert staged == [row[1:] for row in CLOSURES]


def test_m4_c01_to_c05_close_on_api_and_rendered_ui(browser_audit, scenario_cases, m4_evidence):
    assert browser_audit["api"]["health_status"] == 200
    checks = [check for case in scenario_cases.values() for check in case.checks if check.stage == "M4"]
    rows, failures = [], []
    for (check_id, case_id, arm, metric), check in zip(CLOSURES, checks):
        assert browser_audit["api"]["presets"][case_id]["status"] == 200, case_id
        assert browser_audit["scenarios"][case_id]["computed"], case_id
        route, cue_list = _api_arm(browser_audit, case_id, arm), _ui_list(browser_audit, case_id, arm)
        api_actual, ui_actual = _api_value(metric, route), _ui_value(metric, cue_list)
        api_pass, _ = evaluate(check, api_actual)
        ui_pass, _ = evaluate(check, ui_actual)
        # The rendered list must be the API list: same order, index, type, class, distance and verbatim text.
        api_cues = route["navigation_cues"]
        ui_cues = cue_list["cues"]
        faithful = (len(api_cues) == len(ui_cues) and all(
            (a["cue_index"], a["cue_type"], a["segment_class"] or None, a["distance_from_start_m"], a["instruction"])
            == (u["cue_index"], u["cue_type"], u["segment_class"], u["distance_m"], u["instruction"])
            for a, u in zip(api_cues, ui_cues)))
        status = "pass" if api_pass and ui_pass and faithful else "fail"
        row = {"id": check_id, "fixture": case_id, "arm": arm, "metric": metric, "operator": str(check.operator),
               "expected": check.value, "api_result": api_actual, "ui_result": ui_actual, "ui_matches_api": faithful,
               "status": status}
        rows.append(row)
        if status != "pass":
            failures.append(row)
    m4_evidence["cue_closures"] = rows
    assert not failures, failures
    assert [r["status"] for r in rows] == ["pass"] * 5


def test_rendered_cue_details_carry_each_disclosure(browser_audit):
    s2a = _ui_list(browser_audit, "S2A", "elevation_aware")["cues"]
    entry = _first(s2a, "vertical_entry")
    assert "West 23rd Street" in entry["instruction"] and "Height change: +8.2 m" in entry["header"]
    assert [c["cue_type"] for c in s2a].index("vertical_entry") < [c["cue_type"] for c in s2a].index("arrival")

    s2b = _ui_list(browser_audit, "S2B", "elevated")["cues"]
    types = [c["cue_type"] for c in s2b]
    assert types.index("vertical_entry") < types.index("vertical_exit")
    entry, exit_ = _first(s2b, "vertical_entry"), _first(s2b, "vertical_exit")
    assert "West 18th Street" in entry["instruction"] and "Height change: +8.7 m" in entry["header"]
    assert "West 26th Street" in exit_["instruction"] and "temporary reconstruction closure" in exit_["instruction"]
    assert "Height change: Unknown" in exit_["header"]
    rendered = [c["instruction"] for arm in browser_audit["scenarios"]["S2B"]["cue_lists"] for c in arm["cues"]]
    assert not any("28th" in text or "open now" in text.lower() for text in rendered)

    s3 = _ui_list(browser_audit, "S3", "elevation_aware")["cues"]
    exit_ = _first(s3, "vertical_exit")
    assert "DUMBO" in exit_["instruction"] and exit_["segment_class"] == "stairs"
    assert f"Height change: {MINUS}1.6 m" in exit_["header"]

    s5 = _ui_list(browser_audit, "S5", "route")
    lift = _first(s5["cues"], "vertical_entry")
    assert s5["vertical_entry_action"] == "elevator" and lift["segment_class"] == "elevator"
    assert "Elevator" in lift["header"] and "Height change: Unknown" in lift["header"]
    assert "does not establish current elevator availability" in lift["instruction"]
    assert "stairs" not in lift["instruction"].lower()


@pytest.mark.parametrize("case_id", ["S1", "S2A", "S3", "S4A", "S4B"])
def test_baseline_columns_render_only_start_turn_and_arrival(browser_audit, case_id):
    baseline = _ui_list(browser_audit, case_id, "baseline")
    assert {c["cue_type"] for c in baseline["cues"]} <= {"start", "turn", "arrival"}
    assert baseline["vertical_entry_action"] is None
