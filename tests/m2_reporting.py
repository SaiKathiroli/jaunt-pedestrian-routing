"""Write both acceptance reports from one complete pytest session."""

from collections import Counter
from datetime import UTC, datetime
from importlib.metadata import version
import json
import platform

import pytest

EVIDENCE = pytest.StashKey[dict]()

ROBUSTNESS = (
    ("Broken dataset checksum", ("test_import.py::test_tamper_check_runs_before_xml_parse",
                                 "test_scenarios.py::test_preflight_rejects_snapshot_graph_version_and_timestamp_drift")),
    ("Disconnected projected crossings", ("test_topology.py::test_all_audited_projected_crossings_remain_disjoint",)),
    ("Unresolved West 23rd Street elevator", ("test_connectors.py::test_isolated_west_23rd_lift_and_unresolved_spur",)),
    ("West 14th Street point elevator", ("test_connectors.py::test_west_14th_lift_has_two_states_and_no_bypass",
                                         "test_costs.py::test_zero_run_lift_is_positive_in_both_modes")),
    ("Missing structural tags", ("test_connectors.py::test_controlled_layer_tag_omission_preserves_topology",)),
    ("Same-edge partial and coincident endpoints", ("test_routing.py::test_same_edge_interiors_follow_the_actual_direction",)),
    ("Reverse direction and one-way detours", ("test_routing.py::test_reversed_one_way_uses_only_a_real_detour",)),
    ("Unknown level or out-of-coverage endpoint", ("test_snapping.py::test_coverage_and_incompatible_hints_use_existing_status_contract",)),
    ("Unreachable endpoint", ("test_routing.py::test_unknown_link_cannot_bridge_two_known_planes",)),
    ("Order independence and graph immutability", ("test_snapping.py::test_comparison_snap_diagnostics_are_order_independent",
                                                  "test_topology.py::test_source_segment_provenance_and_immutable_graph")),
    ("Non-preset coordinate pairs", ("test_routing.py::test_non_preset_routes_are_continuous_and_offline",)),
    ("Identical snaps with differing preferences", ("test_routing.py::test_s2b_preference_changes_route_with_identical_snaps",)),
    ("Offline graph, terrain and routing", ("test_scenarios.py::test_full_graph_terrain_and_routing_pipeline_offline",)),
)

GATES = (
    ("Project scaffolding", ("test_scaffolding.py",)),
    ("Pinned data integrity", ("test_import.py::test_pinned_extracts_and_deterministic_graphs", *ROBUSTNESS[0][1])),
    ("Legal walking graph", ("test_import.py::test_walking_access_and_directions",
                             "test_import.py::test_bridge_corridor_exclusions_keep_promenade_and_shared_crossings")),
    ("Vertical topology", ("test_topology.py",)),
    ("Connector correctness", ("test_connectors.py",)),
    ("Structural continuity", ("test_connectors.py::test_chelsea_market_covered_passages_are_elevated", *ROBUSTNESS[4][1])),
    ("Endpoint snapping", ("test_snapping.py",)),
    ("Fair standard 2D baseline", ("test_routing.py::test_bridge_baseline_and_aware_share_audited_dumbo_route",
                                    "test_routing.py::test_comparison_reports_when_horizontal_and_level_aware_snaps_differ")),
    ("Aware cost and hard constraints", ("test_costs.py", "test_routing.py::test_step_free_routing_uses_only_verified_mapped_connectors",
                                          *ROBUSTNESS[11][1])),
    ("Reusable route computation", ("test_routing.py",)),
    ("Terrain input readiness", ("test_terrain_input.py",)),
    ("Fixture acceptance", ("test_scenarios.py",)),
    ("M3 interface and risk handoff", ("test_scenarios.py::test_m3_handoff_has_routing_terrain_and_risk_contracts",
                                        "test_scaffolding.py::test_route_result_serialization_and_distance_cost_separation",
                                        "test_terrain_input.py::test_coverage_uses_pinned_graph_bounds_and_checks_graph_binding")),
)


def _observed_checks(specification, reports):
    rows = []
    for name, selectors in specification:
        matched = {
            selector: {node: outcome for node, outcome in reports.items()
                       if node.split("[", 1)[0] == f"tests/{selector}" or node.startswith(f"tests/{selector}::")}
            for selector in selectors
        }
        outcomes = {node: outcome for tests in matched.values() for node, outcome in tests.items()}
        rows.append({
            "check": name,
            "status": "pass" if all(tests for tests in matched.values()) and all(o == "passed" for o in outcomes.values())
            else "fail",
            "test_selectors": list(selectors),
            "test_outcomes": outcomes,
            "missing_test_selectors": [selector for selector, tests in matched.items() if not tests],
        })
    return rows


def _json_cell(value):
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": ")).replace("|", "\\|")


def _markdown(report):
    summary = report["common_invariants_summary"]
    counts = report["assertion_summary"]
    environment = report["environment"]
    lines = [
        "# Milestone 2 validation results", "",
        f"Technical exit **{report['technical_exit'].upper()}**. Run recorded at `{report['run_timestamp_utc']}`.",
        "",
        f"Python {environment['python']}, pytest {environment['pytest']}, Shapely {environment['shapely']}, "
        f"NetworkX {environment['networkx']}, Pydantic {environment['pydantic']}. Platform `{environment['platform']}`.",
        "",
        f"**{sum(report['pytest_outcomes'].values())} tests recorded.** "
        f"{counts['pass']} M2 assertions passed, {counts['fail']} failed. "
        f"{report['deferred_assertion_counts'].get('M3', 0)} M3 and {report['deferred_assertion_counts'].get('M4', 0)} "
        "M4 assertions remain deferred. See the [machine-readable evidence](../data/m2-validation-results.json).", "",
        "## Run provenance", "",
        "Reproduce from the repository root with `python -m pytest -q --write-m2-validation`. "
        "The full suite regenerates both reports and returns a failing exit code if any required check fails.", "",
        "| Site | OSM SHA-256 | Graph version | Nodes | Directed edges | Disjoint projected crossings |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ]
    for name, site in report.get("sites", {}).items():
        lines.append(f"| {name} | `{site['sha256']}` | `{site['graph_version']}` | "
                     f"{site['nodes']:,} | {site['directed_edges']:,} | {site['disjoint_projected_crossings']} |")
    rules = ", ".join(f"`{rule}`" for rule in report["builder_rules_versions"])
    fixture_hash = report.get("inputs", {}).get("scenarios-fixtures.json")
    if fixture_hash:
        lines += ["", f"Builder rules {rules}. Fixture SHA-256 `{fixture_hash}`. The fixture pins each OSM hash and base "
                  "timestamp. The suite also derives the expected graph version using the builder rules and pinned audit hash. "
                  "Git preserves LF line endings for data JSON across checkouts."]
    lines += [
        "", "## Measured routes", "",
        "| Fixture | Arm | Status | Distance (m) | Cost (m equivalent) | Deck share | Transfers | Stair ways |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for case in report.get("fixture_results", ()):
        for name, arm in case["arms"].items():
            lines.append(f"| {case['id']} | {name} | {arm['status']} | {arm['distance_m']:.2f} | "
                         f"{arm['generalized_cost']:.2f} | {arm['deck_distance_fraction']:.1%} | "
                         f"{arm['verified_transfer_count']} | {arm['distinct_stair_way_count']} |")
    lines += [
        "", "## Fixture assertions", "",
        "| Fixture | Arm | Metric | Operator | Expected | Observed | Outcome |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for case in report.get("fixture_results", ()):
        for check in case["assertions"]:
            deferred = check["status"] == "deferred_future_milestone"
            actual = "—" if deferred else _json_cell(check["actual"])
            status = f"Deferred to {check['milestone']}" if deferred else check["status"].capitalize()
            lines.append(f"| {case['id']} | {check['arm']} | `{check['metric']}` | {check['operator']} | "
                         f"{_json_cell(check['expected'])} | {actual} | {status} |")
    lines += [
        "", "## Common invariants and independent graph regressions", "",
        f"{summary['arms_evaluated']} arms evaluated. {summary['passed']} invariant checks passed and "
        f"{summary['failed']} failed. The independent audit observed {summary['illegal_transfers']} illegal transfers, "
        f"{summary['forbidden_way_uses']} forbidden way uses, and {summary['unsupported_crossing_transitions']} "
        "unsupported projected-crossing transitions.", "",
        "| Graph regression | Status |", "| --- | --- |",
    ]
    lines.extend(f"| {r['id']} | {r['status'].capitalize()} |" for r in report.get("independent_graph_regressions", ()))
    lines += ["", "## Engineering robustness checks", "", "| Check | Outcome | Evidence |", "| --- | --- | --- |"]
    for row in report["robustness_checks"]:
        files = sorted({selector.split("::")[0] for selector in row["test_selectors"]})
        evidence = ", ".join(f"[{file}](../tests/{file})" for file in files)
        lines.append(f"| {row['check']} | {row['status'].capitalize()} | {evidence} |")
    lines += ["", "## Technical exit gates", "", "| Gate | Verification | Outcome |", "| --- | --- | --- |"]
    lines.extend(f"| {gate['id']} | {gate['check']} | {gate['status'].capitalize()} |" for gate in report["exit_gates"])
    lines += ["", "## Diagnoses and fixes", ""]
    west = report.get("west_28th_street")
    if west:
        centerlines = ", ".join(west["excluded_centerlines_at_lower_node"])
        access = " and ".join(c["name"] for c in west["s2b_elevated_connectors"])
        lines += [
            f"- West 28th Street's lower stair endpoint is OSM node `{west['raw_lower_node']}`. "
            f"It joins carriageways `{centerlines}`, which direct pedestrians to separately mapped sidewalks. "
            f"The audit found {len(west['shared_mapped_sidewalk_ways'])} sidewalks sharing that endpoint. "
            f"The connector remains `{west['status']}`. The S2B elevated route uses {access}.",
            "- An untagged Brooklyn Bridge promenade segment interrupted the DUMBO route under the level audit. "
            "Continuity now resolves the segment from its two adjoining elevated ways. The DUMBO route regression "
            "checks the three actual stair ways and original directed path provenance.",
            "- The proposed 45 m unmeasured-stair allowance made both S2B arms choose the street. The router retains the "
            "architecture's configured 12 m allowance, prorated over each physical connector. The suite also verifies "
            "that an explicitly configured 45 m allowance is charged once across the three DUMBO flights.",
            "- The connector regression covers a short, untagged upper lift approach with an unambiguous elevated "
            "neighbor. It also checks that a ground branch or an overlong approach cannot create a verified lift.",
            "- The first report run flagged V13 because its terrain check referenced the wrong test name. "
            "The selector was corrected and the complete suite was rerun to capture the test outcome.",
        ]
    lines += [
        "", "## Remaining limitations", "",
        "- Step-free results describe static mapped connectivity. West 14th Street elevator uptime and temporary "
        "closures are outside the captured graph. The West 23rd Street lift and West 34th Street spur remain unresolved.",
        "- The Brooklyn Bridge midspan terrain witness is −1.62 m. Walking-surface height remains unknown in the pinned "
        "evidence. Structural profiles, ascent and descent, API integration, cues, and UI work belong to the later milestones.",
        "- The developer's personal exit viva is pending. See the [M3 handoff and viva prompts](m2-handoff.md).", "",
    ]
    return "\n".join(lines)


class ValidationReporter:
    def __init__(self, config):
        self.config = config
        self.outcomes = {}
        self.deselected = False

    def pytest_deselected(self, items):
        self.deselected |= bool(items)

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.failed or report.skipped:
            self.outcomes[report.nodeid.replace("\\", "/")] = report.outcome

    def pytest_sessionfinish(self, session, exitstatus):
        evidence = self.config.stash[EVIDENCE]
        cases = evidence.get("fixture_results", ())
        arms = [arm for case in cases for arm in case["arms"].values()]
        assertions = [check for case in cases for check in case["assertions"]]
        invariant_states = Counter(state for arm in arms for state in arm["invariants"].values())
        counts = Counter(check["status"] for check in assertions)
        deferred = Counter(check["milestone"] for check in assertions if check["status"] == "deferred_future_milestone")
        robustness = _observed_checks(ROBUSTNESS, self.outcomes)
        gates = _observed_checks(GATES, self.outcomes)
        for index, gate in enumerate(gates, 1):
            gate["id"] = f"M2-V{index:02}"
        complete = len(cases) == 8 and len(evidence.get("independent_graph_regressions", ())) == 5
        green = (
            exitstatus == pytest.ExitCode.OK and not self.deselected and complete and not counts["fail"]
            and not invariant_states[False] and all(row["status"] == "pass" for row in (*robustness, *gates))
        )
        if not green and exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
        if not green and (terminal := self.config.pluginmanager.get_plugin("terminalreporter")) is not None:
            failed_gates = ", ".join(gate["id"] for gate in gates if gate["status"] == "fail")
            terminal.write_line(f"M2 validation did not pass. Failing gates: {failed_gates or 'see validation evidence'}")
        report = {
            "schema_version": "1.0",
            "run_timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "environment": {
                "python": platform.python_version(), "platform": platform.platform(),
                **{package.lower(): version(package) for package in ("pytest", "Shapely", "NetworkX", "Pydantic")},
            },
            "technical_exit": "pass" if green else "fail",
            "personal_viva": "pending",
            "pytest_outcomes": dict(Counter(self.outcomes.values())),
            "builder_rules_versions": sorted({site["builder_rules_version"] for site in evidence.get("sites", {}).values()}),
            "assertion_summary": {status: counts[status] for status in ("pass", "fail", "deferred_future_milestone")},
            "deferred_assertion_counts": dict(deferred),
            "common_invariants_summary": {
                "arms_evaluated": len(arms), "passed": invariant_states[True], "failed": invariant_states[False],
                "illegal_transfers": sum(arm["illegal_transfer_count"] for arm in arms),
                "forbidden_way_uses": sum(len(arm["forbidden_way_ids"]) for arm in arms),
                "unsupported_crossing_transitions": sum(len(arm["unsupported_crossing_transitions"]) for arm in arms),
            },
            "robustness_checks": robustness, "exit_gates": gates, **evidence,
        }
        root = self.config.rootpath
        serialized = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        markdown = _markdown(report)
        (root / "data" / "m2-validation-results.json").write_text(serialized, encoding="utf-8", newline="\n")
        (root / "docs" / "m2-validation-results.md").write_text(markdown, encoding="utf-8", newline="\n")
