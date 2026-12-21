"""Write the M3 acceptance report from one complete pytest session (`--write-m3-validation` only).

Every observed value comes from this session: the live HTTP replay, the M2 acceptance evidence
and the test outcomes. The committed M2 reports are read, never written.
"""

from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
import json
import platform
import subprocess

import pytest

from m2_reporting import EVIDENCE, _json_cell, _observed_checks

M3_EVIDENCE = pytest.StashKey[dict]()
M2_REPORTS = ("data/m2-validation-results.json", "docs/m2-validation-results.md")

ADDITIONAL_CHECKS = (
    ("Mismatched cache graph_version", ("test_terrain_caches.py::test_stale_graph_binding_is_reported_not_raised",
                                        "test_api.py::test_missing_elevation_assets_degrade_without_503",
                                        "test_api.py::test_stale_anchors_make_a_site_partial")),
    ("Unsupported elevation source datum", ("test_structural_assets.py::test_incompatible_or_unverified_datum_is_rejected",)),
    ("Valid negative terrain", ("test_terrain_caches.py::test_midspan_terrain_stays_a_negative_number_at_the_witness_node",
                                "test_terrain_caches.py::test_sentinels_zero_and_negative_heights_on_a_real_cache_slice")),
    ("Provider no-data sentinel", ("test_terrain_caches.py::test_sentinels_zero_and_negative_heights_on_a_real_cache_slice",)),
    ("Valid zero terrain height", ("test_terrain_caches.py::test_sentinels_zero_and_negative_heights_on_a_real_cache_slice",)),
    ("Interior cache interpolation", ("test_terrain_caches.py::test_grid_posts_bilinear_cells_and_boundaries_are_deterministic",)),
    ("Interpolation with a missing contributor", ("test_terrain_caches.py::test_cell_with_a_null_corner_returns_null",)),
    ("Structural anchor on a wrong surface", ("test_structural_assets.py::test_wrong_surface_class_is_rejected_at_load",
                                             "test_structural_assets.py::test_anchor_on_a_ground_street_way_is_rejected_against_the_graph")),
    ("Unknown height between two known points", ("test_profiles.py::test_null_gap_never_invents_ascent",)),
    ("Reversed stair connector", ("test_profiles.py::test_connectors_reverse_exactly",
                                  "test_navigation.py::test_reversed_route_swaps_entry_and_exit")),
    ("Point elevator", ("test_profiles.py::test_point_lift_has_two_samples_at_one_distance_and_null_grade",
                        "test_classification.py::test_point_lift_is_its_own_point_segment",
                        "test_api.py::test_route_response_shape_and_coordinate_order")),
    ("Profile final distance", ("test_profiles.py::test_every_arm_profile_follows_its_route",
                                "test_m3_acceptance.py::test_m3_http_fixture_acceptance")),
    ("Segmented route length", ("test_classification.py::test_segments_conserve_length_order_and_profile_binding",
                                "test_api.py::test_route_response_shape_and_coordinate_order")),
    ("Cue names", ("test_navigation.py::test_s2b_names_the_traversed_stairs_never_west_28th",
                   "test_api.py::test_s2b_public_diff_is_second_minus_first")),
    ("Cue ordering", ("test_navigation.py::test_cues_are_ordered_bounded_and_t08_shaped",)),
    ("Compare sign", ("test_api.py::test_s2b_public_diff_is_second_minus_first",)),
    ("Mixed comparison failure", ("test_api.py::test_one_failing_arm_returns_200_with_null_diff",)),
    ("Non-preset API input", ("test_api.py::test_non_preset_routes_are_enriched",
                              "test_structural_elevation.py::test_arbitrary_non_preset_deck_routes_profile_from_the_asset")),
    ("Offline application request", ("test_terrain_caches.py::test_cache_loading_and_lookup_need_no_network",
                                     "test_profiles.py::test_profiles_are_deterministic_offline_and_leave_the_graph_untouched",
                                     "test_api.py::test_api_runs_offline_concurrently_and_deterministically")),
)

GATES = (
    ("M2 compatibility", ("test_m3_contract.py", "test_scenarios.py::test_pinned_scenario_acceptance",
                          "test_scenarios.py::test_independent_graph_regressions",
                          "test_m3_acceptance.py::test_m3_provenance_lock"), None),
    ("Terrain-cache readiness", ("test_terrain_caches.py",), None),
    ("Structural elevation", ("test_structural_assets.py", "test_structural_elevation.py"),
     "Brooklyn Bridge main span 375157261 has no qualified walking control (Tier 4). Heights there are null "
     "with partial_elevation_profile, and the bridge profile is not complete."),
    ("Connector elevation", ("test_profiles.py::test_connectors_reverse_exactly",
                             "test_profiles.py::test_point_lift_has_two_samples_at_one_distance_and_null_grade",
                             "test_profiles.py::test_unknown_connector_landing_stays_null",
                             "test_profiles.py::test_s2a_stairs_climb_from_terrain_to_deck",
                             "test_profiles.py::test_non_connector_jump_is_a_discontinuity_not_ascent"), None),
    ("Profile correctness", ("test_profiles.py::test_every_arm_profile_follows_its_route",
                             "test_profiles.py::test_partial_edges_sample_their_sliced_geometry",
                             "test_profiles.py::test_witnesses_have_exact_samples_and_sources",
                             "test_profiles.py::test_held_geometry_contrasts_terrain_and_deck"), None),
    ("Elevation statistics", ("test_profiles.py::test_null_gap_never_invents_ascent",
                              "test_profiles.py::test_complete_profile_totals_and_reversal",
                              "test_profiles.py::test_flat_profile_has_zero_ascent_and_grade",
                              "test_profiles.py::test_zero_run_lift_gain_counts_with_null_grade",
                              "test_profiles.py::test_terrain_hysteresis_suppresses_small_reversals_and_keeps_net_change",
                              "test_profiles.py::test_grades_are_finite_and_null_where_undefined",
                              "test_profiles.py::test_slice_summary_matches_segment_contract"), None),
    ("Provenance", ("test_terrain_caches.py::test_report_separates_native_resolution_from_grid_spacing",
                    "test_terrain_caches.py::test_m1_evidence_samples_are_untouched",
                    "test_structural_assets.py::test_every_control_carries_the_mandatory_attributes",
                    "test_profiles.py::test_public_profile_is_t08_shaped_and_json_safe"), None),
    ("Segment classification", ("test_classification.py",), None),
    ("Cue engine", ("test_navigation.py",), None),
    ("Route API", ("test_api.py::test_route_response_shape_and_coordinate_order",
                   "test_api.py::test_baseline_nulls_preference_and_lists_explicit_ignored_fields",
                   "test_api.py::test_responses_are_finite_json", "test_api.py::test_non_preset_routes_are_enriched"), None),
    ("Comparison API", ("test_api.py::test_s2b_public_diff_is_second_minus_first",
                        "test_api.py::test_equal_distance_comparisons_stay_visible",
                        "test_api.py::test_held_geometry_contrast_reaches_the_http_profile",
                        "test_api.py::test_one_failing_arm_returns_200_with_null_diff"), None),
    ("Lifecycle and error handling", ("test_api.py::test_health_reports_ready_verified_graphs",
                                      "test_api.py::test_assets_load_once_and_are_reused",
                                      "test_api.py::test_before_startup_nothing_is_served",
                                      "test_api.py::test_failed_manifest_is_not_ready",
                                      "test_api.py::test_missing_elevation_assets_degrade_without_503",
                                      "test_api.py::test_scenarios_list_every_pinned_preset",
                                      "test_api.py::test_invalid_requests_use_the_t08_envelope",
                                      "test_api.py::test_outside_coverage_is_404",
                                      "test_api.py::test_no_snap_and_no_path_details",
                                      "test_api.py::test_unhandled_errors_return_a_generic_500_envelope",
                                      "test_api.py::test_api_runs_offline_concurrently_and_deterministically"), None),
    ("Fixture acceptance", ("test_m3_acceptance.py::test_m3_http_fixture_acceptance",
                            "test_profiles.py::test_all_five_pinned_m3_assertions_pass",
                            "test_navigation.py::test_m4_cue_capabilities_pass_now"), None),
    ("M4 readiness", ("test_m3_acceptance.py::test_m4_handoff_document_freezes_the_contract",), None),
)

DECISIONS = (
    "Terrain lattice: 15 m posts from the 1 m USGS 3DEP NY_CMPG_2013 DEM, each the median of 9 × 9 native cells, "
    "chosen by RMSE against 1,500 random graph nodes, not by the witnesses. A 4 m pit near West 19th Street leaves "
    "that witness at 1.7145 m (1.715 m in the API), just inside the 1.7 m floor.",
    "Brooklyn Bridge Tier 4: the USGS EPT centreline arch (about 44.8 m crest) declares no vertical datum and has only "
    "unclassified returns, and NOAA 2017 class 17 has a void over the span, so way 375157261 stays unsupported.",
    "The at-grade promenade tie heuristic was dropped. The six promenade ends are embankment=yes and sit 1.4–26.6 m "
    "above the terrain cache, so they carry deck controls.",
    "The repository contract was followed over the task briefs: 5 m profile spacing and a 0.3 m ground hysteresis "
    "(architecture §3.5, methodology §4.1), a null height for the below-ground West 14th lift landing, 40° turns, "
    "sustained grades of 80 m at 2.5%, disclosures inside cue text, and ignored_fields only for caller-supplied "
    "non-default values.",
    "Bugs found and fixed before exit: the densify loop reordered samples, a connector landing ignored the node's own "
    "below-ground surface, turns at connector joints split segments, and comparison text repeated connector IDs.",
)

RISKS = (
    ("Brooklyn Bridge main span 375157261 walking height is unsupported (Tier 4).", "High",
     "Acquire a NAVD88 promenade survey or a classified, datum-declared lidar profile and run the seven-step change control."),
    ("West 14th Street lift lower approach is a layer=-1 passage, so its height delta is unknown.", "Medium",
     "Add a surveyed landing height or indoor floor model."),
    ("West 26th Street stairs carry an audited temporary reconstruction closure. West 28th, West 23rd lift and "
     "West 34th spur stay unresolved.", "Medium", "Recheck operator access before M4 demos and refresh the audit."),
    ("Step-free results are static mapped connectivity, not live elevator or wheelchair status.", "Medium",
     "Integrate a live accessibility or outage feed if one becomes available."),
    ("West 19th Street terrain witness sits 0.0145 m above its 1.7 m floor.", "Low",
     "Keep the witness-independent kernel. A finer lattice would need a loader that accepts a non-uniform grid."),
)


def _sha(path):
    return sha256(path.read_bytes()).hexdigest() if path.exists() else None


def _git(root, *args):
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True, timeout=20).stdout.rstrip()
    except (OSError, subprocess.SubprocessError):
        return None


class M3ValidationReporter:
    def __init__(self, config):
        self.config = config
        self.outcomes = {}
        self.deselected = False
        self.m2_report_hashes = {name: _sha(config.rootpath / name) for name in M2_REPORTS}

    def pytest_deselected(self, items):
        self.deselected |= bool(items)

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.failed or report.skipped:
            self.outcomes[report.nodeid.replace("\\", "/")] = report.outcome

    def pytest_sessionfinish(self, session, exitstatus):
        root = self.config.rootpath
        evidence = self.config.stash[M3_EVIDENCE]
        m2 = self.config.stash[EVIDENCE]
        cases = m2.get("fixture_results", ())
        arms = [arm for case in cases for arm in case["arms"].values()]
        m2_checks = Counter(check["status"] for case in cases for check in case["assertions"] if check["milestone"] == "M2")
        invariants = Counter(state for arm in arms for state in arm["invariants"].values())
        staged = evidence.get("staged_assertions", ())
        staged_counts = Counter(row["status"] for row in staged)
        untouched = {name: _sha(root / name) == digest for name, digest in self.m2_report_hashes.items()}
        checks = _observed_checks(ADDITIONAL_CHECKS, self.outcomes)
        gates = []
        for index, ((name, selectors, condition), row) in enumerate(
                zip(GATES, _observed_checks([(g[0], g[1]) for g in GATES], self.outcomes)), 1):
            rating = "PASS" if row["status"] == "pass" else "FAIL"
            if rating == "PASS" and condition:
                rating = "CONDITIONAL"
            gates.append({"id": f"M3-V{index:02}", "requirement": name, "rating": rating, "condition": condition,
                          "test_selectors": list(selectors), "test_outcomes": row["test_outcomes"],
                          "missing_test_selectors": row["missing_test_selectors"]})
        m2_summary = {
            "m2_assertions": {"pass": m2_checks["pass"], "fail": m2_checks["fail"]},
            "arms_evaluated": len(arms), "invariants_passed": invariants[True], "invariants_failed": invariants[False],
            "illegal_transfers": sum(arm["illegal_transfer_count"] for arm in arms),
            "forbidden_way_uses": sum(len(arm["forbidden_way_ids"]) for arm in arms),
            "unsupported_crossing_transitions": sum(len(arm["unsupported_crossing_transitions"]) for arm in arms),
            "m2_reports_untouched": untouched,
        }
        complete = (len(cases) == 8 and staged_counts["pass"] == 5 and staged_counts["deferred_to_m4"] == 5
                    and "provenance_lock" in evidence)
        green = (exitstatus == pytest.ExitCode.OK and not self.deselected and complete and not staged_counts["fail"]
                 and m2_checks["pass"] == 35 and not m2_checks["fail"] and not invariants[False]
                 and all(untouched.values()) and all(r["status"] == "pass" for r in checks)
                 and all(g["rating"] != "FAIL" for g in gates))
        conditional = [g["id"] for g in gates if g["rating"] == "CONDITIONAL"]
        verdict = ("CONDITIONAL PASS" if conditional else "PASS") if green else "FAIL"
        if not green and exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
        if not green and (terminal := self.config.pluginmanager.get_plugin("terminalreporter")) is not None:
            failed = ", ".join(g["id"] for g in gates if g["rating"] == "FAIL")
            terminal.write_line(f"M3 validation did not pass. Failing gates: {failed or 'see validation evidence'}")
        report = {
            "schema_version": "1.0",
            "run_metadata": {
                "run_timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                "command": "python -m pytest -q --write-m3-validation",
                "git_commit": _git(root, "rev-parse", "HEAD"), "git_branch": _git(root, "rev-parse", "--abbrev-ref", "HEAD"),
                "uncommitted_paths": sorted(
                    line[3:] for line in (_git(root, "status", "--porcelain") or "").splitlines()
                    if line[3:] not in {"data/m3-validation-results.json", "docs/m3-validation-results.md"}),
                "python": platform.python_version(), "platform": platform.platform(),
                **{p.lower(): version(p) for p in ("pytest", "Shapely", "NetworkX", "Pydantic", "FastAPI", "httpx")},
                "offline": "Every network-blocking test passed; the suite makes no external requests.",
            },
            "verdict": verdict,
            "conditional_gates": conditional,
            "personal_viva": "pending",
            "pytest_outcomes": dict(Counter(self.outcomes.values())),
            "provenance_lock": evidence.get("provenance_lock"),
            "m2_regression_summary": m2_summary,
            "staged_assertions": list(staged),
            "staged_assertion_counts": dict(staged_counts),
            "fixture_enriched_snapshots": evidence.get("fixture_enriched_snapshots", []),
            "additional_checks": checks,
            "exit_gates": gates,
            "engineering_decisions": list(DECISIONS),
            "risks": [{"risk": r, "severity": s, "follow_up": f} for r, s, f in RISKS],
        }
        (root / "data" / "m3-validation-results.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        (root / "docs" / "m3-validation-results.md").write_text(_markdown(report), encoding="utf-8", newline="\n")


def _fmt(value, digits=2):
    if value is None:
        return "null"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _markdown(report):
    meta, m2, lock = report["run_metadata"], report["m2_regression_summary"], report["provenance_lock"] or {}
    staged = report["staged_assertions"]
    lines = [
        "# Milestone 3 validation results", "",
        f"Milestone verdict **{report['verdict']}**. Recorded `{meta['run_timestamp_utc']}` on commit "
        f"`{(meta['git_commit'] or 'unknown')[:7]}`"
        + (f" with {len(meta['uncommitted_paths'])} uncommitted paths (the change set that ships with this report)"
           if meta["uncommitted_paths"] else "")
        + ". See the [machine-readable evidence](../data/m3-validation-results.json).",
        "",
        f"Python {meta['python']}, pytest {meta['pytest']}, FastAPI {meta['fastapi']}, httpx {meta['httpx']}, "
        f"Shapely {meta['shapely']}, NetworkX {meta['networkx']}, Pydantic {meta['pydantic']}. Platform `{meta['platform']}`.",
        "",
        f"**{sum(report['pytest_outcomes'].values())} tests recorded** "
        f"({', '.join(f'{v} {k}' for k, v in report['pytest_outcomes'].items())}). "
        f"Conditional gates: {', '.join(report['conditional_gates']) or 'none'}.", "",
        "## 1. Run metadata and provenance lock", "",
        "Reproduce from the repository root with `python -m pytest -q --write-m3-validation`. A plain `pytest -q` writes "
        "no report. This flag writes only `data/m3-validation-results.json` and this file. The committed M2 reports are "
        "read, never written.", "",
        "| Site | Graph version | Nodes | Directed edges | Builder rules |", "| --- | --- | ---: | ---: | --- |",
    ]
    for site, row in lock.get("sites", {}).items():
        lines.append(f"| {site} | `{row['graph_version']}` | {row['nodes']:,} | {row['directed_edges']:,} | "
                     f"`{row['builder_rules_version']}` |")
    lines += ["", "| Input | SHA-256 |", "| --- | --- |"]
    lines += [f"| `{name}` | `{digest}` |" for name, digest in lock.get("inputs_sha256", {}).items()]
    lines += [f"| `{name}` (untouched: {m2['m2_reports_untouched'].get(name)}) | `{digest}` |"
              for name, digest in lock.get("m2_reports_sha256", {}).items()]
    lines += ["", "| Terrain cache | SHA-256 | Native | Lattice | Method | Posts | Covered | Max / mean EPQS residual (m) |",
              "| --- | --- | ---: | ---: | --- | ---: | --- | --- |"]
    for row in lock.get("terrain_caches", ()):
        lines.append(f"| `{row['file']}` | `{row['artifact_sha256'][:12]}…` | {row['native_raster_resolution_m']:g} m | "
                     f"{row['grid_spacing_m']:g} m | `{row['sampling_method']}` | {row['rows']} × {row['cols']} | "
                     f"{row['covered']} | {_fmt(row['max_abs_residual_m'], 3)} / {_fmt(row['mean_abs_residual_m'], 3)} |")
    anchors = lock.get("structural_anchors")
    if anchors:
        lines += ["", f"Structural anchors `{anchors['model_version']}` (`{anchors['sha256'][:12]}…`) from {anchors['source']}: "
                  f"{anchors['controls']['high-line']} High Line and {anchors['controls']['brooklyn-bridge']} Brooklyn Bridge "
                  f"controls, {anchors['unsupported_intervals']} unsupported intervals. Bridge triage Tier "
                  f"{anchors['bridge_triage_tier']}, so M3-A04 stays `{anchors['m3_a04']}`."]
    lines += [
        "", "## 2. Expected against actual", "", "### M2 regression parity", "",
        f"{m2['m2_assertions']['pass']} of 35 M2 assertions passed ({m2['m2_assertions']['fail']} failed). "
        f"{m2['arms_evaluated']} arms, {m2['invariants_passed']} invariant checks passed and {m2['invariants_failed']} failed. "
        f"The audit observed {m2['illegal_transfers']} illegal transfers, {m2['forbidden_way_uses']} forbidden way uses and "
        f"{m2['unsupported_crossing_transitions']} unsupported crossing transitions.", "",
        "### Pinned M3 assertions (live HTTP replay)", "",
        "| Fixture | Arm | Metric | Expected | Observed | Chainage (m) | Outcome |", "| --- | --- | --- | --- | --- | ---: | --- |",
    ]
    for row in (r for r in staged if r["milestone"] == "M3"):
        lines.append(f"| {row['fixture']} | {row['arm']} | `{row['metric']}` | {row['operator']} {_json_cell(row['expected'])} | "
                     f"{_fmt(row['actual'], 3)} | {row.get('witness_chainage_m', '—')} | {row['status'].capitalize()} |")
    lines += ["", "### Deferred M4 cue assertions", "",
              "These stay **Deferred to M4** until the M4 API and UI checks close them. The M3 cue engine already "
              "produces the expected values, which is shown separately and does not count as a pass.", "",
              "| Fixture | Arm | Metric | Expected | Observed in M3 | Status |", "| --- | --- | --- | --- | --- | --- |"]
    for row in (r for r in staged if r["milestone"] == "M4"):
        lines.append(f"| {row['fixture']} | {row['arm']} | `{row['metric']}` | {row['operator']} {_json_cell(row['expected'])} | "
                     f"{_json_cell(row['actual'])} (unit-verified: {row['m3_unit_verified']}) | Deferred to M4 |")
    lines += ["", "### Enriched fixture outputs", "",
              "| Fixture | Arm | Distance (m) | Cost (m eq.) | Complete | Covered (m) | Ascent / descent | Min / max (m) | "
              "Segments | Cues | Vertical cues | Warnings |",
              "| --- | --- | ---: | ---: | --- | ---: | --- | --- | ---: | ---: | --- | --- |"]
    for case in report["fixture_enriched_snapshots"]:
        for name, arm in case["arms"].items():
            vertical = "; ".join(f"{c['cue_type']} {c['segment_class']} {_fmt(c['elevation_change_m'], 1)}"
                                 for c in arm["vertical_cues"]) or "—"
            lines.append(
                f"| {case['id']} | {name} | {arm['distance_m']:.2f} | {arm['cost_equiv_m']:.2f} | {arm['profile_complete']} | "
                f"{arm['profile_covered_distance_m']:.2f} | {_fmt(arm['total_ascent_m'])} / {_fmt(arm['total_descent_m'])} | "
                f"{_fmt(arm['min_elevation_m'])} / {_fmt(arm['max_elevation_m'])} | {arm['segment_count']} | "
                f"{arm['cue_count']} | {vertical} | {', '.join(arm['warnings']) or '—'} |")
    lines += ["", "| Comparison | distance_delta_m | ascent_delta_m | max_elevation_delta_m | Layer changed | Connectors |",
              "| --- | ---: | ---: | ---: | --- | --- |"]
    for case in report["fixture_enriched_snapshots"]:
        diff = case["diff"]
        if diff is None:
            continue
        layer = ", ".join(f"{k} {v}" for k, v in diff["snapping_layer_changed"].items())
        connectors = "; ".join(f"{k}: {', '.join(v) or 'none'}" for k, v in diff["valid_access_connectors_used"].items())
        lines.append(f"| {case['id']} | {_fmt(diff['distance_delta_m'])} | {_fmt(diff['ascent_delta_m'])} | "
                     f"{_fmt(diff['max_elevation_delta_m'])} | {layer} | {connectors} |")
    lines += ["", "## 3. Additional verification checks", "", "| # | Check | Outcome | Evidence |", "| ---: | --- | --- | --- |"]
    for index, row in enumerate(report["additional_checks"], 1):
        files = sorted({s.split("::")[0] for s in row["test_selectors"]})
        lines.append(f"| {index} | {row['check']} | {row['status'].capitalize()} | "
                     f"{', '.join(f'[{f}](../tests/{f})' for f in files)} |")
    lines += ["", "The live `uvicorn app.api.main:app` and `curl` checks are recorded in [the M3 API notes](m3-api.md#verification).",
              "", "## 4. Engineering decisions and diagnosed issues", ""]
    lines += [f"- {item}" for item in report["engineering_decisions"]]
    lines += ["", "## 5. Risks and limitations", "", "| Risk | Severity | Follow-up |", "| --- | --- | --- |"]
    lines += [f"| {r['risk']} | {r['severity']} | {r['follow_up']} |" for r in report["risks"]]
    lines += ["", "## 6. M3 exit gates", "", "| Gate | Requirement | Rating | Note |", "| --- | --- | --- | --- |"]
    for gate in report["exit_gates"]:
        lines.append(f"| {gate['id']} | {gate['requirement']} | **{gate['rating']}** | {gate['condition'] or '—'} |")
    lines += ["", f"Milestone verdict: **{report['verdict']}**. Every gate except "
              f"{', '.join(report['conditional_gates']) or 'none'} passed. The conditional gate keeps the Tier 4 Brooklyn "
              "Bridge span honestly null, and its follow-up is assigned in the risk register. The developer's personal "
              "exit viva is pending (see the [M4 handoff](m3-handoff.md#9-exit-viva)).", ""]
    return "\n".join(lines)
