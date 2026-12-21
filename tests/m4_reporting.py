"""Write the M4 acceptance report from one complete pytest session (`--write-m4-validation` only).

Every observed value comes from this session: the live server and headless Chrome audit, the live HTTP replay,
the M2 and M3 evidence and the test outcomes. The committed M2 and M3 reports are read, never written.
The Docker rows cite the live run recorded in docs/m4-deployment.md, and count only while the Docker tree
digest recorded there still matches the files that go into the image.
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
from m3_reporting import M3_EVIDENCE

M4_EVIDENCE = pytest.StashKey[dict]()
PROTECTED_REPORTS = ("data/m2-validation-results.json", "docs/m2-validation-results.md",
                     "data/m3-validation-results.json", "docs/m3-validation-results.md")
OUTPUTS = {"data/m4-validation-results.json", "docs/m4-validation-results.md"}
DOCKER_PATHS = ("app", "data", "Dockerfile", "docker-compose.yml", ".dockerignore", "constraints.txt", "pyproject.toml")

INT = "test_m4_integration.py::"
GATES = (
    ("M4-V01", "Startup readiness", ("test_m4_foundation.py::test_readiness_contract_states",
                                    "test_m4_foundation.py::test_background_startup_serves_the_loading_state_first",
                                    "test_m4_foundation.py::test_background_startup_reports_unexpected_loader_errors",
                                    INT + "test_startup_renders_initializing_then_ready")),
    ("M4-V02", "Dynamic presets", ("test_m4_map_and_scenarios.py::test_frontend_hardcodes_no_presets_or_tiles",
                                  "test_m4_map_and_scenarios.py::test_execution_wiring_is_verbatim_guarded_and_ordered",
                                  INT + "test_eight_scenarios_api_and_ui", INT + "test_rapid_switching_settles_on_the_last_choice")),
    ("M4-V03", "Geographic visualization", ("test_m4_map_and_scenarios.py", INT + "test_s5_point_lift_repeated_distance_and_linked_row")),
    ("M4-V04", "Route comparisons", ("test_m4_map_and_scenarios.py::test_s2b_arms_differ_and_held_geometry_arms_match",
                                    "test_m4_elevation_and_summaries.py::test_held_geometry_detection_uses_the_full_edge_sequence",
                                    "test_m4_elevation_and_summaries.py::test_comparison_findings_use_second_minus_first",
                                    INT + "test_held_geometry_presets_show_both_arms_and_a_zero_delta",
                                    INT + "test_s2b_renders_two_distinct_routes")),
    ("M4-V05", "Elevation visualization", ("test_m4_elevation_and_summaries.py::test_series_match_the_api_profile_exactly",
                                          "test_m4_elevation_and_summaries.py::test_tier4_span_stays_a_null_gap",
                                          "test_m4_elevation_and_summaries.py::test_point_lift_keeps_repeated_distance_and_unknown_landing",
                                          "test_m4_elevation_and_summaries.py::test_negative_zero_and_isolated_points_survive",
                                          "test_m4_elevation_and_summaries.py::test_bounded_estimates_draw_a_band_and_no_midpoint",
                                          "test_m4_elevation_and_summaries.py::test_chart_engine_configuration_guards",
                                          INT + "test_s1_chart_holds_west_19th_deck_against_terrain",
                                          INT + "test_s3_and_s6_keep_the_tier4_gap_and_negative_terrain")),
    ("M4-V06", "Segment visualization", ("test_m4_elevation_and_summaries.py::test_segment_rows_and_legend_follow_backend_classes",
                                        "test_m4_cues_and_errors.py::test_cue_click_lookup_prefers_the_cue_segment_class",
                                        INT + "test_s5_point_lift_repeated_distance_and_linked_row")),
    ("M4-V07", "Summary accuracy", ("test_m4_elevation_and_summaries.py::test_summary_cards_follow_the_api",
                                   INT + "test_eight_scenarios_api_and_ui", INT + "test_s2b_renders_two_distinct_routes")),
    ("M4-V08", "Navigation cue rendering", ("test_m4_cues_and_errors.py::test_cue_rows_keep_backend_order_and_verbatim_text",
                                           "test_m4_cues_and_errors.py::test_pinned_cue_disclosures",
                                           "test_m4_cues.py::test_rendered_cue_details_carry_each_disclosure",
                                           "test_m4_cues.py::test_baseline_columns_render_only_start_turn_and_arrival")),
    ("M4-V09", "Provenance transparency", ("test_m4_cues_and_errors.py::test_warning_badges_are_explicit_and_safe",
                                          "test_m4_cues_and_errors.py::test_live_warning_codes_are_all_mapped",
                                          "test_m4_cues_and_errors.py::test_provenance_summary_matches_the_route",
                                          "test_m4_cues_and_errors.py::test_graph_parity_reports_a_mismatch")),
    ("M4-V10", "Failure handling", ("test_m4_cues_and_errors.py::test_every_error_envelope_formats_cleanly",
                                   "test_m4_cues_and_errors.py::test_payload_validator_accepts_live_responses_and_rejects_truncated_ones",
                                   "test_m4_cues_and_errors.py::test_mixed_arm_comparison_keeps_the_working_arm",
                                   INT + "test_mixed_arm_and_failure_recovery_in_the_browser")),
    ("M4-V11", "Offline runtime", ("test_m4_foundation.py::test_page_assets_are_local_and_served",
                                  "test_m4_foundation.py::test_vendor_files_match_their_pinned_hashes",
                                  "test_m4_foundation.py::test_own_assets_reference_nothing_remote",
                                  INT + "test_offline_requests_and_clean_console", INT + "test_docker_evidence_matches_the_current_tree")),
    ("M4-V12", "Docker deployment", ("test_m4_docker.py", INT + "test_docker_evidence_matches_the_current_tree")),
    ("M4-V13", "Deferred cue checks", ("test_m4_cues.py",)),
    ("M4-V14", "Regression parity", ("test_scenarios.py::test_pinned_scenario_acceptance",
                                    "test_scenarios.py::test_independent_graph_regressions", "test_m3_acceptance.py",
                                    "test_profiles.py::test_all_five_pinned_m3_assertions_pass",
                                    INT + "test_m2_and_m3_reports_are_untouched")),
    ("M4-V15", "M5 readiness", (INT + "test_handoff_and_report_contract", INT + "test_browser_checks_9_2")),
)

BROWSER_CHECK_TESTS = {
    1: ("test_m4_foundation.py::test_background_startup_serves_the_loading_state_first", INT + "test_startup_renders_initializing_then_ready"),
    2: (INT + "test_startup_renders_initializing_then_ready",),
    3: (INT + "test_eight_scenarios_api_and_ui", "test_m4_map_and_scenarios.py::test_execution_wiring_is_verbatim_guarded_and_ordered"),
    4: (INT + "test_held_geometry_presets_show_both_arms_and_a_zero_delta",),
    5: (INT + "test_s2b_renders_two_distinct_routes",),
    6: (INT + "test_s5_point_lift_repeated_distance_and_linked_row", "test_m4_map_and_scenarios.py::test_s5_lift_is_a_point_at_west_14th_street"),
    7: (INT + "test_s3_and_s6_keep_the_tier4_gap_and_negative_terrain", "test_m4_elevation_and_summaries.py::test_tier4_span_stays_a_null_gap"),
    8: (INT + "test_s5_point_lift_repeated_distance_and_linked_row",),
    9: ("test_m4_elevation_and_summaries.py::test_bounded_estimates_draw_a_band_and_no_midpoint",),
    10: (INT + "test_s3_and_s6_keep_the_tier4_gap_and_negative_terrain",),
    11: (INT + "test_eight_scenarios_api_and_ui",),
    12: (INT + "test_eight_scenarios_api_and_ui",),
    13: (INT + "test_s2b_renders_two_distinct_routes",),
    14: (INT + "test_mixed_arm_and_failure_recovery_in_the_browser",),
    15: ("test_m4_cues.py", INT + "test_eight_scenarios_api_and_ui"),
    16: (INT + "test_rapid_switching_settles_on_the_last_choice",),
    17: (INT + "test_offline_requests_and_clean_console",),
    18: (INT + "test_offline_requests_and_clean_console",),
}

DOCKER_CHECKS = (
    ("Clean-checkout build and startup", "Built from `git archive` plus the build files: 48.67 MB context, 433 MB image"),
    ("Container reaches ready state", "503 `not_ready`/`unchecked`, then 200 `ready`/`verified`, then Docker `healthy`"),
    ("Both pinned graphs available", "high-line `88b520b2…` 6,737 / 15,885 and brooklyn-bridge `4628016f…` 15,920 / 35,447"),
    ("Local terrain and structural assets loaded", "Both sites `elevation_status: available`; read-only root filesystem"),
    ("UI opens from the exposed port", "`GET /` on `localhost:8000` returned 200"),
    ("Route and compare requests succeed", "All four README `curl` lines returned 200; presets JSON-identical to in-process"),
    ("All eight presets execute", "8 of 8 returned 200 over HTTP; headless Chrome saw only `localhost:8000` requests, all 200"),
    ("Stop and restart work", "`stop`/`start` and `down`/`up --no-build` came back healthy, 8 of 8 presets 200"),
    ("Runtime network independence", "`--network none` container: `lo` only, DNS fails, health 200, 8 of 8 presets and `GET /` 200"),
)

ISSUES = (
    ("M4-T01", "Uvicorn finishes the lifespan hook before accepting connections, so the 503 loading state was never visible. "
               "The served app now loads on a background thread; tests keep synchronous loading."),
    ("M4-T02", "The extracts are `.osm` XML and contain no water features, so the map context has no water layer."),
    ("M4-T02", "S3 showed 'different paths of equal length' because per-segment edge groupings differ between models. "
               "Held geometry is now detected on the flat edge list."),
    ("M4-T03", "The held-geometry tooltip could read an undefined arm; routes are keyed by the comparison's first and second arm."),
    ("M4-T04", "Retry used to restart the health check for every failure. It now re-sends the same request, and re-checks "
               "health only for `graph_unavailable`."),
    ("M4-T04", "Cue distances and summed segment extents are each rounded to 0.01 m, so the cue-to-segment lookup allows 0.05 m "
               "(S2B pass-under at 830.93 m against an extent starting at 830.94 m)."),
    ("M4-T04", "Provenance tier counting used `|| 0`, which the chart guard forbids; it now initialises tiers explicitly."),
    ("M4-T05", "The architecture names `docker-compose.yml`; the root filesystem is read-only with a tmpfs `/tmp`, which "
               "proves the service writes nothing. `uvloop` 0.24.0 is Linux-only and outside `constraints.txt`."),
    ("M4-T06", "The first screenshots showed the 'Computing route…' box and empty dual-map panes still on screen: "
               "`.map-waiting` and `.map-dual` display rules beat the `hidden` attribute. A global `[hidden]` rule fixes it, "
               "and the browser audit now fails if any hidden element still renders. Docker was re-verified afterwards."),
)

DEVIATIONS = (
    "The repository docs do not define M4-V01 to M4-V15, the §9.2 and §9.3 check lists or the M4 risk register. They follow "
    "the M4 brief. The register below lists the risks actually carried and observed, not a 13-item list.",
    "S2A shows no endpoint-ambiguity warning: the API returns only `partial_elevation_profile` for it.",
    "S4B has no underpass cue: the API returns start, turn and arrival only, so none is rendered.",
    "No live preset returns a bounded estimate (`range_m`). Check 9 rests on the Node test of the real chart helpers.",
    "Chrome logs a 'Failed to load resource' line for each expected 503 health poll during startup and for the deliberate "
    "422; these are browser status logs, not page errors. Exceptions and console errors stay at zero.",
)

RISKS = (
    ("Brooklyn Bridge main span 375157261 has no qualified walking-surface height (Tier 4); M3-V03 stays CONDITIONAL.", "High",
     "Open, to M5", "Acquire a NAVD88 promenade survey or a classified, datum-declared lidar profile."),
    ("West 14th Street lift lower approach is a layer=-1 passage, so its height change is unknown.", "Medium", "Open, to M5",
     "Add a surveyed landing height or an indoor floor model."),
    ("West 26th Street stairs carry an audited temporary reconstruction closure.", "Medium", "Open, to M5",
     "Recheck operator access before any demo and refresh the audit."),
    ("Step-free results are static mapped connectivity, not live elevator or wheelchair status.", "Medium", "Open, disclosed",
     "Shown in every step-free cue and warning; a live feed would be needed to close it."),
    ("West 19th Street terrain witness sits 0.0145 m above its 1.7 m floor.", "Low", "Open, monitored",
     "Keep the witness-independent kernel."),
    ("A CDN, tile server or remote font could break offline use.", "High", "Closed in M4",
     "Vendored libraries and local map context; the audit and the no-network container see only local requests."),
    ("Stale route views could sit beside a new error.", "Medium", "Closed in M4",
     "One clear hook runs before every request and on every failure; verified in the browser."),
    ("A mixed-arm 200 could crash the page or invent a delta.", "Medium", "Closed in M4",
     "Validated payloads, per-arm failure states and a null-diff headline; verified live."),
    ("Container startup could be reported healthy before the graphs load.", "Medium", "Closed in M4",
     "Healthcheck requires 200 from /api/health; observed 503 then 200 then healthy."),
    ("Hidden UI elements could stay on screen through CSS display rules.", "Low", "Closed in M4-T06",
     "Global [hidden] rule plus an audit check over every preset."),
)

SHOT_CAPTIONS = {
    "s1-high-line-held-geometry.png": "S1: identical geometry, 0.00 m delta, deck against terrain on one chart",
    "s2b-high-line-vs-street.png": "S2B: High Line against the street, 282.77 m shorter street route, two charts",
    "s3-brooklyn-bridge-tier4-gap.png": "S3: amber Tier 4 gap over the main span, −1.62 m terrain, DUMBO stair exit",
    "s5-elevator-and-disclosures.png": "S5: West 14th Street lift marker and popup, three warnings, elevator cue",
    "mixed-arm-failure-handling.png": "Mixed-arm 200: baseline intact, no_snap arm shown inline, no delta",
}


def docker_tree_digest(root):
    """One digest of the git blob ids of every runtime file the image is built from, independent of line endings.

    The milestone validation reports under data/ are evidence the app never reads, and the M4 writer rewrites its
    own on every run, so they are left out.
    """
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", *DOCKER_PATHS],
                            cwd=root, capture_output=True, text=True, check=True).stdout.split("\n")
    files = sorted(p for p in listed if p and (root / p).is_file() and "__pycache__" not in p
                   and not (p.startswith("data/") and p.endswith("-validation-results.json")))
    blobs = subprocess.run(["git", "hash-object", "--stdin-paths"], cwd=root, input="\n".join(files) + "\n",
                           capture_output=True, text=True, check=True).stdout.split()
    return sha256("".join(f"{p} {b}\n" for p, b in zip(files, blobs)).encode("utf-8")).hexdigest()


def _sha(path):
    return sha256(path.read_bytes()).hexdigest() if path.exists() else None


def _git(root, *args):
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True, timeout=20).stdout.rstrip()
    except (OSError, subprocess.SubprocessError):
        return None


def _tool(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, check=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


class M4ValidationReporter:
    def __init__(self, config):
        self.config = config
        self.outcomes = {}
        self.deselected = False
        self.protected = {name: _sha(config.rootpath / name) for name in PROTECTED_REPORTS}

    def pytest_deselected(self, items):
        self.deselected |= bool(items)

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.failed or report.skipped:
            self.outcomes[report.nodeid.replace("\\", "/")] = report.outcome

    def pytest_sessionfinish(self, session, exitstatus):
        root = self.config.rootpath
        m4, m3, m2 = self.config.stash[M4_EVIDENCE], self.config.stash[M3_EVIDENCE], self.config.stash[EVIDENCE]
        cases = m2.get("fixture_results", ())
        arms = [arm for case in cases for arm in case["arms"].values()]
        m2_checks = Counter(c["status"] for case in cases for c in case["assertions"] if c["milestone"] == "M2")
        invariants = Counter(state for arm in arms for state in arm["invariants"].values())
        staged = m3.get("staged_assertions", ())
        m3_pass = sum(r["status"] == "pass" for r in staged if r["milestone"] == "M3")
        untouched = {name: _sha(root / name) == digest for name, digest in self.protected.items()}
        closures = m4.get("cue_closures", [])
        closures_ok = len(closures) == 5 and all(r["status"] == "pass" for r in closures)

        browser = []
        selector_rows = _observed_checks([(str(i), s) for i, s in BROWSER_CHECK_TESTS.items()], self.outcomes)
        for row, tests in zip(m4.get("browser_checks", []), selector_rows):
            status = "pass" if row["observed"] and tests["status"] == "pass" else "fail"
            browser.append({**row, "status": status, "test_outcomes": tests["test_outcomes"],
                            "missing_test_selectors": tests["missing_test_selectors"]})
        browser_ok = len(browser) == 18 and all(r["status"] == "pass" for r in browser)

        docker_tests = _observed_checks([("docker", ("test_m4_docker.py", INT + "test_docker_evidence_matches_the_current_tree"))],
                                        self.outcomes)[0]
        docker_ok = docker_tests["status"] == "pass" and m4.get("docker_tree_digest") == docker_tree_digest(root)
        docker = [{"id": i, "check": name, "evidence": evidence, "status": "pass" if docker_ok else "fail"}
                  for i, (name, evidence) in enumerate(DOCKER_CHECKS, 1)]

        regression = {"m2_assertions": {"pass": m2_checks["pass"], "fail": m2_checks["fail"]}, "arms_evaluated": len(arms),
                      "invariants_passed": invariants[True], "invariants_failed": invariants[False],
                      "m3_pinned_assertions_passed": m3_pass, "protected_reports_untouched": untouched}
        regression_ok = (m2_checks["pass"] == 35 and not m2_checks["fail"] and len(arms) == 14 and invariants[True] == 140
                         and not invariants[False] and m3_pass == 5 and all(untouched.values()))
        extra = {"M4-V12": docker_ok, "M4-V11": docker_ok and browser_ok, "M4-V13": closures_ok,
                 "M4-V14": regression_ok, "M4-V15": browser_ok and closures_ok}
        gates = []
        for (gate_id, name, selectors), row in zip(GATES, _observed_checks([(g[0], g[2]) for g in GATES], self.outcomes)):
            ok = row["status"] == "pass" and extra.get(gate_id, True)
            gates.append({"id": gate_id, "requirement": name, "rating": "PASS" if ok else "FAIL",
                          "test_selectors": list(selectors), "test_outcomes": row["test_outcomes"],
                          "missing_test_selectors": row["missing_test_selectors"]})
        green = exitstatus == pytest.ExitCode.OK and not self.deselected and all(g["rating"] == "PASS" for g in gates)
        verdict = "PASS" if green else "FAIL"
        if not green and exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
        if not green and (terminal := self.config.pluginmanager.get_plugin("terminalreporter")) is not None:
            failed = ", ".join(g["id"] for g in gates if g["rating"] == "FAIL")
            reason = m4.get("browser_unavailable")
            terminal.write_line(f"M4 validation did not pass. Failing gates: {failed or 'see evidence'}"
                                + (f". Browser audit unavailable: {reason}" if reason else ""))
        vendor = json.loads((root / "app" / "static" / "vendor" / "VERSIONS.json").read_text(encoding="utf-8"))
        report = {
            "schema_version": "1.0",
            "run_metadata": {
                "run_timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                "command": "python -m pytest -q --write-m4-validation",
                "git_commit": _git(root, "rev-parse", "HEAD"), "git_branch": _git(root, "rev-parse", "--abbrev-ref", "HEAD"),
                "uncommitted_paths": sorted(
                    line[3:] for line in (_git(root, "status", "--porcelain") or "").splitlines()
                    if line[3:] not in OUTPUTS and not line[3:].startswith("docs/screenshots")),
                "python": platform.python_version(), "platform": platform.platform(),
                **{p.lower(): version(p) for p in ("pytest", "FastAPI", "Starlette", "Pydantic", "uvicorn")},
                "node": _tool("node", "--version"), "chrome": (m4.get("browser") or {}).get("chrome"),
                "frontend_libraries": {lib["name"]: lib["version"] for lib in vendor.get("libraries", [])},
                "docker_tree_digest": m4.get("docker_tree_digest"),
            },
            "verdict": verdict,
            "project_carry_forward": {"M3-V03": "CONDITIONAL",
                                      "reason": "Brooklyn Bridge main span 375157261 has no qualified walking-surface "
                                                "height (Tier 4); the UI shows it as an uninterpolated gap."},
            "personal_viva": {"M1": "pending", "M2": "pending", "M3": "pending", "M4": "pending"},
            "pytest_outcomes": dict(Counter(self.outcomes.values())),
            "provenance_lock": m3.get("provenance_lock"),
            "browser_session": m4.get("browser"), "startup": m4.get("startup"),
            "cue_closures": closures,
            "scenarios": m4.get("scenarios", []),
            "failure_handling": m4.get("failure_handling"), "rapid_switching": m4.get("rapid_switching"),
            "network": m4.get("network"),
            "regression": regression,
            "browser_checks": browser, "docker_checks": docker,
            "screenshots": (m4.get("browser") or {}).get("screenshots", []),
            "integration_issues": [{"task": t, "issue": i} for t, i in ISSUES],
            "deviations": list(DEVIATIONS),
            "exit_gates": gates,
            "risks": [{"risk": r, "severity": s, "status": st, "follow_up": f} for r, s, st, f in RISKS],
        }
        (root / "data" / "m4-validation-results.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        (root / "docs" / "m4-validation-results.md").write_text(_markdown(report), encoding="utf-8", newline="\n")


def _fmt(value, digits=2):
    if value is None:
        return "null"
    if isinstance(value, float):
        return f"{value:,.{digits}f}"
    return str(value)


def _markdown(report):
    meta, reg = report["run_metadata"], report["regression"]
    lock = report["provenance_lock"] or {}
    carry = report["project_carry_forward"]
    lines = [
        "# Milestone 4 validation results", "",
        f"Milestone 4 verdict **{report['verdict']}**. Project carry-forward: **M3-V03 {carry['M3-V03']}**. "
        f"{carry['reason']}", "",
        f"Recorded `{meta['run_timestamp_utc']}` on commit `{(meta['git_commit'] or 'unknown')[:7]}`"
        + (f" with {len(meta['uncommitted_paths'])} uncommitted paths (the change set that ships with this report)"
           if meta["uncommitted_paths"] else "")
        + ". See the [machine-readable evidence](../data/m4-validation-results.json).", "",
        "## 1. Run metadata and provenance", "",
        "Reproduce from the repository root with `python -m pytest -q --write-m4-validation`. A plain `pytest -q` writes no "
        "report and no screenshot. This flag writes only `data/m4-validation-results.json`, this file and "
        "`docs/screenshots/*.png`. The M2 and M3 reports are read, never written.", "",
        f"- **Toolchain:** Python {meta['python']}, pytest {meta['pytest']}, FastAPI {meta['fastapi']}, Starlette "
        f"{meta['starlette']}, Pydantic {meta['pydantic']}, uvicorn {meta['uvicorn']}, Node {meta['node']}, "
        f"{meta['chrome']} (headless). Platform `{meta['platform']}`.",
        f"- **Frontend libraries:** {', '.join(f'{k} {v}' for k, v in meta['frontend_libraries'].items())}, vendored.",
        f"- **Tests:** {sum(report['pytest_outcomes'].values())} recorded "
        f"({', '.join(f'{v} {k}' for k, v in report['pytest_outcomes'].items())}).",
        f"- **Docker tree digest:** `{meta['docker_tree_digest']}`, equal to the digest of the last live Docker run in "
        "[the deployment record](m4-deployment.md).", "",
        "| Site | Graph version | Nodes | Directed edges |", "| --- | --- | ---: | ---: |",
    ]
    for site, row in lock.get("sites", {}).items():
        lines.append(f"| {site} | `{row['graph_version']}` | {row['nodes']:,} | {row['directed_edges']:,} |")
    lines += ["", "| Input | SHA-256 |", "| --- | --- |"]
    lines += [f"| `{name}` | `{digest}` |" for name, digest in lock.get("inputs_sha256", {}).items()]
    lines += ["", "| Protected report | Untouched |", "| --- | --- |"]
    lines += [f"| `{name}` | {ok} |" for name, ok in reg["protected_reports_untouched"].items()]
    lines += ["", "## 2. Deferred cue assertions closed (M4-C01 to M4-C05)", "",
              "Each check runs on two layers from one live server: the HTTP response, and the cue list rendered in headless "
              "Chrome. The rendered list must also equal the API list in order, type, class, distance and exact text.", "",
              "| Check | Fixture / arm | Metric | Expected | API result | UI result | UI equals API | Final status |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in report["cue_closures"]:
        lines.append(f"| {r['id']} | {r['fixture']} / `{r['arm']}` | `{r['metric']}` | {r['operator']} {_json_cell(r['expected'])} | "
                     f"{_json_cell(r['api_result'])} | {_json_cell(r['ui_result'])} | {r['ui_matches_api']} | "
                     f"**{r['status'].upper()}** |")
    lines += ["", "## 3. Eight scenarios, integrated", "",
              "| Scenario | Arm | Distance (m) | Coverage | Ascent / descent (m) | Transfers | Cues | Warnings |",
              "| --- | --- | ---: | ---: | --- | ---: | ---: | --- |"]
    for case in report["scenarios"]:
        for arm, row in case["arms"].items():
            lines.append(f"| {case['id']} | {arm} | {_fmt(row['distance_m'])} | {row['coverage_pct']}% | "
                         f"{_fmt(row['total_ascent_m'])} / {_fmt(row['total_descent_m'])} | {row['vertical_transitions']} | "
                         f"{row['cues']} | {', '.join(row['warnings']) or '—'} |")
    lines += ["", "| Scenario | distance_delta_m | ascent_delta_m | Rendered headline or map note | Charts |",
              "| --- | ---: | ---: | --- | ---: |"]
    for case in report["scenarios"]:
        shown = case["ui"]["findings_headline"] or case["ui"]["map_note"] or "Single route"
        lines.append(f"| {case['id']} | {_fmt(case['distance_delta_m'])} | {_fmt(case['ascent_delta_m'])} | {shown} | "
                     f"{case['ui']['charts']} |")
    fail, rapid, net = report["failure_handling"] or {}, report["rapid_switching"] or {}, report["network"] or {}
    startup = report["startup"] or {}
    states = list(dict.fromkeys(t.split("…")[0] + ("…" if "…" in t else "") for t in startup.get("pill_sequence", [])))
    lines += ["", f"- **Startup in the browser:** {' → '.join(states)}, ready after {startup.get('ready_after_ms')} ms, "
              "with Run disabled until then.",
              f"- **Mixed-arm 200:** \"{fail.get('mixed_headline')}\"",
              f"- **Whole-request failure:** a 422 after S2B cleared every route view and showed \"{fail.get('error_title')}\"; "
              "choosing S1 recovered.",
              f"- **Rapid switching:** {' → '.join(rapid.get('order', []))} sent {rapid.get('posts_sent')} requests and settled "
              f"on {rapid.get('settled_on')}.",
              f"- **Network:** {net.get('requests')} browser requests, all to the local server.", "",
              "## 4. M2 and M3 regression parity", "",
              f"{reg['m2_assertions']['pass']} of 35 M2 assertions passed ({reg['m2_assertions']['fail']} failed). "
              f"{reg['arms_evaluated']} arms, {reg['invariants_passed']} invariant checks passed and "
              f"{reg['invariants_failed']} failed. {reg['m3_pinned_assertions_passed']} of 5 pinned M3 profile assertions "
              "passed (11.309, 1.715, −1.620, null, null). The four M2 and M3 reports are byte-identical before and after the "
              "run, and equal to `HEAD`.", "",
              "## 5. Browser, Docker and screenshots", "", "### Browser and UI checks (§9.2)", "",
              "| # | Check | Status | Live evidence |", "| ---: | --- | --- | --- |"]
    for r in report["browser_checks"]:
        lines.append(f"| {r['id']} | {r['check']} | **{r['status'].upper()}** | {r['evidence']} |")
    lines += ["", "### Docker checks (§9.3)", "",
              "Recorded live in [the deployment record](m4-deployment.md), and still bound to the current build files by the "
              "Docker tree digest.", "", "| # | Check | Status | Evidence |", "| ---: | --- | --- | --- |"]
    for r in report["docker_checks"]:
        lines.append(f"| {r['id']} | {r['check']} | **{r['status'].upper()}** | {r['evidence']} |")
    lines += ["", "### Screenshots", "",
              "Real headless Chrome captures of the running application, 1440 px wide, full page.", ""]
    for shot in report["screenshots"]:
        caption = SHOT_CAPTIONS.get(shot["file"], shot["file"])
        lines += [f"**{caption}** ({shot['width']} × {shot['height']})", "", f"![{caption}](screenshots/{shot['file']})", ""]
    lines += ["## 6. Integration issues, decisions and fixes", ""]
    lines += [f"- **{row['task']}:** {row['issue']}" for row in report["integration_issues"]]
    lines += ["", "Where the brief and the repository differ:", ""]
    lines += [f"- {item}" for item in report["deviations"]]
    lines += ["", "## 7. Exit gates and open limitations", "", "| Gate | Requirement | Rating |", "| --- | --- | --- |"]
    lines += [f"| {g['id']} | {g['requirement']} | **{g['rating']}** |" for g in report["exit_gates"]]
    lines += ["", "| Risk | Severity | Status | Follow-up |", "| --- | --- | --- | --- |"]
    lines += [f"| {r['risk']} | {r['severity']} | {r['status']} | {r['follow_up']} |" for r in report["risks"]]
    lines += ["", f"Milestone 4 verdict: **{report['verdict']}**. Across the project, M3-V03 stays **CONDITIONAL**: way "
              "375157261 keeps null walking heights until qualified controls exist. The technical gates are separate from the "
              "personal vivas for M1 to M4, which are all still pending (see the [M5 handoff](m4-handoff.md)).", ""]
    return "\n".join(lines)
