"""Write the final M5 report from one complete pytest session (`--write-m5-validation` only).

Live values come from this session: test outcomes, the M2, M3, M4 and M5 evidence stashes, the Docker tree digest
of the current files and git state. Fixed facts (the verified runtime commit, the cold Docker run and the human
sign-off date) are cited from their records and checked against the repository, never re-measured here.
The M2, M3 and M4 reports are read, never written.
"""

from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
import json
import platform
import subprocess

import pytest

from m2_reporting import EVIDENCE, _observed_checks
from m3_reporting import M3_EVIDENCE
from m4_reporting import M4_EVIDENCE, docker_tree_digest

M5_EVIDENCE = pytest.StashKey[dict]()
RUNTIME_COMMIT = "6dd9144fc0805ceb5ed93cee9942918570778709"
EVIDENCE_COMMIT = "0352abc"
FINAL_DIGEST = "7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c"
COMMIT_TRAIL = (("f893b8a", "M4 exit, M5 starting baseline"), ("f2c5531", "M5-T01 baseline and risk investigation"),
                ("8d2be24", "M5-T02 failure analysis and data quality"), ("5eaebca", "M5-T03 end-to-end and UI audit"),
                ("ae866ee", "M5-T03 five interface fixes"), ("ad347ef", "M5-T03 human sign-off"),
                ("6dd9144", "M5-T04 release candidate"), ("0352abc", "M5-T04 clean-checkout evidence"))
PROTECTED = ("data/m2-validation-results.json", "docs/m2-validation-results.md", "data/m3-validation-results.json",
             "docs/m3-validation-results.md", "data/m4-validation-results.json", "docs/m4-validation-results.md")
OUTPUTS = {"data/m5-validation-results.json", "docs/m5-validation-results.md"}

E2E, FA, HD, RP = ("test_m5_e2e_validation.py::", "test_m5_failure_analysis.py::", "test_m5_hardening.py::",
                   "test_m5_reporting.py::")
UI = tuple(E2E + n for n in (
    "test_ui_1_s1_hover_at_the_west_19th_witness", "test_ui_2_s2b_maps_stay_in_sync", "test_ui_3_s2b_overlay_toggle",
    "test_ui_4_s2b_cues", "test_ui_5_s3_profile_gap", "test_ui_6_s5_lift_details", "test_ui_7_s5_linked_views",
    "test_ui_8_rapid_switching", "test_ui_9_backend_stop_and_restart", "test_ui_10_narrow_viewport",
    "test_ui_11_keyboard_only", "test_ui_12_network_and_console"))
GATES = (
    ("M5-V01", "Release baseline", ("test_m3_acceptance.py::test_m3_provenance_lock",
                                   "test_m4_integration.py::test_m2_and_m3_reports_are_untouched",
                                   RP + "test_historical_reports_match_the_release_baseline"), None),
    ("M5-V02", "Brooklyn Bridge structural follow-up", (RP + "test_branch_b_and_manual_follow_ups_are_recorded",),
     "Branch B: way 375157261 keeps null heights (M3-V03 CONDITIONAL). LOC HAER NY-18 and the NYS lidar directory are "
     "NOT VERIFIED and open as M6 manual follow-ups."),
    ("M5-V03", "Access limitations", (FA + "test_unknown_height_keeps_paths_and_unknown_connectivity_blocks_them",
                                      RP + "test_branch_b_and_manual_follow_ups_are_recorded"), None),
    ("M5-V04", "Routing regression parity", ("test_scenarios.py::test_pinned_scenario_acceptance",
                                            "test_scenarios.py::test_independent_graph_regressions"), None),
    ("M5-V05", "Elevation verification", ("test_profiles.py::test_all_five_pinned_m3_assertions_pass",
                                         "test_m3_acceptance.py::test_m3_http_fixture_acceptance"), None),
    ("M5-V06", "Navigation verification", ("test_m4_cues.py",), None),
    ("M5-V07", "End-to-end scenarios", (E2E + "test_eight_presets_meet_targets_and_all_invariants",
                                       E2E + "test_non_preset_routes_on_both_sites", E2E + "test_four_negative_codes_over_http"), None),
    ("M5-V08", "Reviewer comparison", (E2E + "test_high_line_showcase_s1_and_s2b",), None),
    ("M5-V09", "Meaningful failure analysis", tuple(FA + n for n in (
        "test_before_fix_the_dumbo_and_tillary_routes_have_no_path", "test_after_fix_the_dumbo_route_is_continuous_and_legal",
        "test_fix_adds_no_junction_node_or_edge", "test_promotion_is_local_and_bracketed_by_one_deck_surface",
        "test_promenade_chain_needs_the_fixed_point_pass", "test_s4b_ground_route_never_touches_a_promoted_way",
        "test_dead_end_spur_and_ground_join_stay_ground")), None),
    ("M5-V10", "Data-quality handling", (FA + "test_every_data_quality_case_names_existing_tests",
                                        FA + "test_unknown_height_keeps_paths_and_unknown_connectivity_blocks_them",
                                        FA + "test_noaa_bench_marks_cross_check_the_brooklyn_approach"), None),
    ("M5-V11", "Manual UI checks", UI + (E2E + "test_legend_totals_match_the_api_class_breakdown",
                                         E2E + "test_audit_record_keeps_human_sign_off_separate"), None),
    ("M5-V12", "Final Docker deployment", ("test_m4_docker.py", "test_m4_integration.py::test_docker_evidence_matches_the_current_tree",
                                          HD + "test_release_record_screenshots_and_digest_are_consistent"), None),
    ("M5-V13", "Repository hardening", ("test_m5_hardening.py",), None),
    ("M5-V14", "Requirement traceability", (RP + "test_traceability_maps_all_18_requirements_honestly",), None),
    ("M5-V15", "M6 readiness", (RP + "test_handoff_package_is_complete", RP + "test_limitations_are_consolidated"), None),
)
MANUAL_FOLLOW_UPS = (
    "Open the Library of Congress HAER NY-18 record in a browser and look for stationed promenade elevations with a datum.",
    "Open gisdata.ny.gov/elevation/LIDAR/ in a browser and look for a New York City collection newer than 2017.",
    "Recheck the operator access chart at thehighline.org/visit/ right before recording the demo.",
)


def _sha(path):
    return sha256(path.read_bytes()).hexdigest() if path.exists() else None


def _git(root, *args):
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True, timeout=20).stdout.rstrip()
    except (OSError, subprocess.SubprocessError):
        return None


class M5ValidationReporter:
    def __init__(self, config):
        self.config = config
        self.outcomes = {}
        self.deselected = False
        self.protected = {name: _sha(config.rootpath / name) for name in PROTECTED}

    def pytest_deselected(self, items):
        self.deselected |= bool(items)

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.failed or report.skipped:
            self.outcomes[report.nodeid.replace("\\", "/")] = report.outcome

    def pytest_sessionfinish(self, session, exitstatus):
        root = self.config.rootpath
        m2, m3 = self.config.stash[EVIDENCE], self.config.stash[M3_EVIDENCE]
        m4, m5 = self.config.stash[M4_EVIDENCE], self.config.stash[M5_EVIDENCE]
        cases = m2.get("fixture_results", ())
        arms = [arm for case in cases for arm in case["arms"].values()]
        m2_checks = Counter(c["status"] for case in cases for c in case["assertions"] if c["milestone"] == "M2")
        invariants = Counter(state for arm in arms for state in arm["invariants"].values())
        m3_pass = sum(r["status"] == "pass" for r in m3.get("staged_assertions", ()) if r["milestone"] == "M3")
        closures = m4.get("cue_closures", [])
        m4_pass = sum(r["status"] == "pass" for r in closures)
        untouched = {name: _sha(root / name) == digest for name, digest in self.protected.items()}
        digest = docker_tree_digest(root)
        commit_known = _git(root, "cat-file", "-t", RUNTIME_COMMIT) == "commit"
        regression = {"m2_assertions": m2_checks["pass"], "m2_failed": m2_checks["fail"], "arms": len(arms),
                      "invariants_passed": invariants[True], "invariants_failed": invariants[False],
                      "m3_assertions": m3_pass, "m4_cue_closures": m4_pass,
                      "staged_total": m2_checks["pass"] + m3_pass + m4_pass, "protected_reports_untouched": untouched}
        regression_ok = (m2_checks["pass"] == 35 and not m2_checks["fail"] and len(arms) == 14 and invariants[True] == 140
                         and not invariants[False] and m3_pass == 5 and m4_pass == 5 and all(untouched.values()))
        extra = {"M5-V01": all(untouched.values()) and commit_known, "M5-V04": regression_ok, "M5-V05": m3_pass == 5,
                 "M5-V06": m4_pass == 5, "M5-V12": digest == FINAL_DIGEST and commit_known}
        gates = []
        for (gate_id, name, selectors, condition), row in zip(GATES, _observed_checks([(g[0], g[2]) for g in GATES], self.outcomes)):
            ok = row["status"] == "pass" and extra.get(gate_id, True)
            rating = ("CONDITIONAL" if condition else "PASS") if ok else "FAIL"
            gates.append({"id": gate_id, "requirement": name, "rating": rating, "condition": condition,
                          "test_selectors": list(selectors), "test_outcomes": row["test_outcomes"],
                          "missing_test_selectors": row["missing_test_selectors"]})
        failed = [g["id"] for g in gates if g["rating"] == "FAIL"]
        conditional = [g["id"] for g in gates if g["rating"] == "CONDITIONAL"]
        green = exitstatus == pytest.ExitCode.OK and not self.deselected and not failed
        verdict = ("CONDITIONAL PASS" if conditional else "PASS") if green else "FAIL"
        if not green and exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
        if not green and (terminal := self.config.pluginmanager.get_plugin("terminalreporter")) is not None:
            terminal.write_line(f"M5 validation did not pass. Failing gates: {', '.join(failed) or 'see evidence'}")
        report = {
            "schema_version": "1.0",
            "run_metadata": {
                "run_timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                "command": "python -m pytest -q --write-m5-validation",
                "head_commit": _git(root, "rev-parse", "HEAD"),
                "uncommitted_paths": sorted(line[3:] for line in (_git(root, "status", "--porcelain") or "").splitlines()
                                            if line[3:] not in OUTPUTS),
                "python": platform.python_version(), "platform": platform.platform(),
                **{p.lower(): version(p) for p in ("pytest", "FastAPI", "uvicorn")},
            },
            "release_candidate": {"runtime_commit": RUNTIME_COMMIT, "runtime_commit_in_repository": commit_known,
                                  "evidence_commit": EVIDENCE_COMMIT, "docker_tree_digest_recorded": FINAL_DIGEST,
                                  "docker_tree_digest_now": digest, "digest_matches": digest == FINAL_DIGEST},
            "commit_trail": [{"commit": c, "content": t} for c, t in COMMIT_TRAIL],
            "verdict": verdict, "conditional_gates": conditional, "failed_gates": failed,
            "project_carry_forward": {"M3-V03": "CONDITIONAL", "M5-V02": "CONDITIONAL"},
            "pytest_outcomes": dict(Counter(self.outcomes.values())),
            "regression": regression,
            "scenario_arms": m5.get("scenario_arms", []), "non_preset": m5.get("non_preset", []),
            "negative": m5.get("negative", []), "bench_marks": m5.get("bench_marks", {}),
            "cue_closures": closures,
            "ui_checks": [{"test": s.split("::")[1], "outcome": self.outcomes.get("tests/" + s)} for s in UI],
            "human_sign_off": {"by": "SaiKathiroli", "date": "2026-12-21", "record": "docs/m5-e2e-and-ui-audit.md"},
            "open_manual_follow_ups": list(MANUAL_FOLLOW_UPS),
            "personal_viva": {m: "pending personal practice" for m in ("M1", "M2", "M3", "M4", "M5")},
            "exit_gates": gates,
        }
        (root / "data" / "m5-validation-results.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        (root / "docs" / "m5-validation-results.md").write_text(_markdown(report), encoding="utf-8", newline="\n")


def _fmt(value, digits=2):
    if value is None:
        return "null"
    return f"{value:,.{digits}f}" if isinstance(value, float) else str(value)


def _markdown(report):
    meta, rc, reg = report["run_metadata"], report["release_candidate"], report["regression"]
    outcomes = report["pytest_outcomes"]
    lines = [
        "# Milestone 5 validation results", "",
        f"Milestone 5 verdict **{report['verdict']}**. Conditional gates: {', '.join(report['conditional_gates']) or 'none'}. "
        f"Failed gates: {', '.join(report['failed_gates']) or 'none'}. Brooklyn Bridge way 375157261 keeps null walking "
        "heights, so M3-V03 and M5-V02 stay **CONDITIONAL**. The M6 demo recording and write-up are still to come.", "",
        "## 1. Release candidate, provenance and verdict", "",
        "Reproduce with `python -m pytest -q --write-m5-validation`. A plain run writes no file. This flag writes only "
        "`data/m5-validation-results.json` and this file; the M2, M3 and M4 reports are read, never written.", "",
        "| Item | Value |", "| --- | --- |",
        f"| Verified runtime commit | `{rc['runtime_commit']}` (in repository: {rc['runtime_commit_in_repository']}) |",
        f"| Cold Docker evidence commit | `{rc['evidence_commit']}` |",
        f"| Docker tree digest, recorded | `{rc['docker_tree_digest_recorded']}` |",
        f"| Docker tree digest, current files | `{rc['docker_tree_digest_now']}` (match: {rc['digest_matches']}) |",
        f"| Report generated | `{meta['run_timestamp_utc']}`; Python {meta['python']}, pytest {meta['pytest']}, FastAPI {meta['fastapi']}, uvicorn {meta['uvicorn']} |",
        "", "Commit trail: " + " → ".join(f"`{c['commit']}` {c['content']}" for c in report["commit_trail"]) + ".", "",
        "| Historical report | Untouched |", "| --- | --- |",
    ]
    lines += [f"| `{name}` | {ok} |" for name, ok in reg["protected_reports_untouched"].items()]
    lines += ["", "## 2. Regression and skip parity", "",
              f"{sum(outcomes.values())} tests recorded ({', '.join(f'{v} {k}' for k, v in outcomes.items())}).",
              "",
              f"- **Staged assertions:** {reg['staged_total']} of 45: {reg['m2_assertions']} M2, {reg['m3_assertions']} M3 and "
              f"{reg['m4_cue_closures']} M4 cue closures.",
              f"- **Route invariants:** {reg['invariants_passed']} passed and {reg['invariants_failed']} failed, over {reg['arms']} arms.",
              "- **Skip parity:** a plain run skips nothing. In writer mode, the committed-report contract test is the only skip, "
              "because this writer regenerates the report it checks (see [the M5 audit](m5-e2e-and-ui-audit.md#1-regression-and-skip-audit-m5-r03-m5-d06)).",
              "", "## 3. Eight scenarios, non-preset requests and negative codes", "",
              "| Scenario | Arm | Distance (m) | Coverage | Transfers | Model | Graph | Invariants | Delta (m) |",
              "| --- | --- | ---: | ---: | ---: | --- | --- | ---: | ---: |"]
    for row in report["scenario_arms"]:
        lines.append(f"| {row['id']} | {row['arm']} | {_fmt(row['distance_m'])} | {row['coverage_pct']}% | {row['transfers']} | "
                     f"`{row['elevation_model']}` | `{row['graph_version']}` | {row['invariants_passed']} of 8 | "
                     f"{_fmt(row['distance_delta_m'])} |")
    lines += ["", "| Non-preset request | Status | Distances (m) |", "| --- | --- | --- |"]
    lines += [f"| {r['name']} | {r['status']} | {', '.join(_fmt(d) for d in r['distances_m'])} |" for r in report["non_preset"]]
    lines += ["", "| Negative case | HTTP status |", "| --- | --- |"]
    lines += [f"| `{r['code']}` | {r['status']} |" for r in report["negative"]]
    lines += ["", "## 4. High Line showcase", "",
              "- **S1, same geometry:** both arms walk 1,021.66 m. At West 19th Street (674.37 m) the walking surface is "
              "11.309 m NAVD88 (`hl_w19_lidar_c17`) and the bare-earth terrain is 1.715 m, a difference of 9.594 m.",
              "- **S2B, different preferences from identical snaps:**",
              "  - the elevated route is 1,021.34 m with 2 transfers (West 18th and West 26th) and 85.6% coverage;",
              "  - the street route is 738.57 m with 0 transfers and 100.0% coverage;",
              "  - the page reads \"Street route is 282.77 m shorter\" (−282.77 m).",
              "- **Availability:** S2B is valid on the pinned snapshot. The West 26th Street note is a dated December 7 "
              "observation, and the operator's chart uploaded 2026-12-18 lists the stairs without a closure. "
              "See [remaining limitations](remaining-limitations.md).",
              "", "## 5. Failure analysis, data quality and the geodetic cross-check", "",
              "**Primary defect** ([failure analysis](failure-analysis.md)). Seven untagged Brooklyn Bridge ways default to ground. "
              "With continuity recovery off, S3 and S6 return `no_path`. With the production rule, S3 is 1,857.95 m and S6 is "
              "2,372.93 m, and node and edge topology is identical.", "",
              "**Also in that record:** the controlled fault injection on `1077054295`, five M3 and M4 defects, and ten data-quality cases.", "",
              "| Bench mark | NOAA NAVD88 (m) | Model (m) | Residual (m) | Confidence |", "| --- | ---: | ---: | ---: | --- |"]
    for name, row in report["bench_marks"].items():
        lines.append(f"| {name} | {row['noaa_navd88_m']} | {row['model_m']} | {row['residual_m']} | `{row['confidence']}` |")
    lines += ["", "## 6. UI audit, human sign-off and screenshots", "",
              "| UI check | Outcome |", "| --- | --- |"]
    lines += [f"| `{r['test']}` | {r['outcome']} |" for r in report["ui_checks"]]
    hs = report["human_sign_off"]
    lines += ["", f"Human sign-off: {hs['by']}, {hs['date']}, recorded in [the audit](m5-e2e-and-ui-audit.md#human-sign-off).",
              "", "Five interface fixes (D1, D2, H1, H2, H3) were made in `ae866ee`. Post-fix screenshots are in `docs/screenshots/m5/`; "
              "the M4 originals in `docs/screenshots/` are unchanged.",
              "", "## 7. Final Docker and hardening", "",
              f"The cold clean-checkout run of `{rc['runtime_commit'][:7]}` used `docker compose up` on port 8000 "
              "([the hardening and deployment record](m5-hardening-and-deployment.md)):",
              "- **Build and readiness:** 29 s cold build; `healthy` at 12 s.",
              "- **Parity:** 16 of 16 JSON-identical with the in-process service.",
              "- **README and browser:** all four `curl` lines returned 200; 162 of 162 browser requests stayed local.",
              "- **Restarts and offline:** restarts recovered, and the image ran with `--network none`.",
              "- **Hardening:** all eight hygiene checks pass, and `uvloop==0.24.0` is pinned with a platform marker.",
              "", "## 8. Gates, open follow-ups and vivas", "",
              "| Gate | Requirement | Rating | Note |", "| --- | --- | --- | --- |"]
    lines += [f"| {g['id']} | {g['requirement']} | **{g['rating']}** | {g['condition'] or '—'} |" for g in report["exit_gates"]]
    lines += ["", "Open manual follow-ups for M6. These are **NOT VERIFIED**; they were not checked:", ""]
    lines += [f"- {item}" for item in report["open_manual_follow_ups"]]
    lines += ["", "If either archival source yields stationed promenade elevations convertible to NAVD88, that is a separate "
              "Branch A change-control task after M5:",
              "1. a new versioned anchor asset;",
              "2. S3 and S6 re-pinned against the 45-assertion baseline;",
              "3. the full suite;",
              "4. a fresh live Docker run.", "",
              "Personal vivas for M1 to M5 are tracked apart from these technical gates and are all pending personal practice "
              "(see [the M5 handoff](m5-handoff.md)).", ""]
    return "\n".join(lines)
