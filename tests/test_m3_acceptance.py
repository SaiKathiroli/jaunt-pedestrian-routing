"""M3-V13 and M3-V14: live HTTP fixture acceptance, provenance lock and the M4 handoff contract."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.api.main import create_app
from app.api.state import assemble_state
from app.graph import compute_sha256
from m2_acceptance import evaluate
from m3_reporting import M3_EVIDENCE

LOCKED_INPUTS = {
    "scenarios-fixtures.json": ("14d41b4b", "3ae69"),
    "manifest.json": ("8d1ac1e2", "44b5c"),
    "elevation-samples.json": ("8e27d49d", "537dc"),
}
LOCKED_GRAPHS = {
    "high-line": ("88b520b2ebd0c36962321d1361de55a19a6a1bc25788d95c351063996fe48aee", 6737, 15885),
    "brooklyn-bridge": ("4628016fc082137d14d16ceddf6bac15c583f9097f241923db17c5a5c31b5f8d", 15920, 35447),
}
WITNESS_CHAINAGE = {"w19": 674.37, "brooklyn_midspan": 971.18}


@pytest.fixture(scope="module")
def m3_evidence(pytestconfig):
    return pytestconfig.stash[M3_EVIDENCE]


@pytest.fixture(scope="module")
def http(graphs, data_dir):
    with TestClient(create_app(data_dir, loader=lambda directory: assemble_state(directory, dict(graphs)))) as client:
        yield client


def _witness(profile, chainage):
    sample = min(profile, key=lambda s: abs(s["distance_m"] - chainage))
    assert abs(sample["distance_m"] - chainage) <= 0.05, (sample["distance_m"], chainage)
    return sample


def _metric(metric, arm_body):
    if metric.startswith("w19_"):
        return _witness(arm_body["elevation_profile"], WITNESS_CHAINAGE["w19"])["elevation_m"]
    if metric.startswith("brooklyn_midspan_"):
        return _witness(arm_body["elevation_profile"], WITNESS_CHAINAGE["brooklyn_midspan"])["elevation_m"]
    if metric == "elevator_grade_pct":
        (lift,) = [f for f in arm_body["geometry"]["features"] if f["properties"]["segment_class"] == "elevator"]
        return lift["properties"]["grade_pct"]
    if metric == "cue_types":
        return [c["cue_type"] for c in arm_body["navigation_cues"]]
    if metric == "vertical_entry_action":
        return next((c["segment_class"] for c in arm_body["navigation_cues"] if c["cue_type"] == "vertical_entry"), None)
    raise KeyError(metric)


def _snapshot(body):
    summary = body["summary"]
    return {
        **{key: summary[key] for key in ("distance_m", "cost_equiv_m", "profile_complete", "profile_covered_distance_m",
                                         "total_ascent_m", "total_descent_m", "min_elevation_m", "max_elevation_m",
                                         "elevation_model", "classification_model", "vertical_transitions_count",
                                         "uses_elevated_structure", "segment_class_breakdown_m")},
        "segment_count": len(body["segments"]), "cue_count": len(body["navigation_cues"]),
        "cue_types": [c["cue_type"] for c in body["navigation_cues"]],
        "vertical_cues": [
            {"cue_type": c["cue_type"], "segment_class": c["segment_class"], "distance_m": c["distance_from_start_m"],
             "elevation_change_m": c["elevation_change_m"], "instruction": c["instruction"]}
            for c in body["navigation_cues"] if c["cue_type"].startswith("vertical")
        ],
        "warnings": body["warnings"], "profile_samples": len(body["elevation_profile"]),
        "null_samples": sum(s["elevation_m"] is None for s in body["elevation_profile"]),
    }


def test_m3_provenance_lock(data_dir, graphs, m3_evidence):
    inputs = {name: compute_sha256(data_dir / name) for name in LOCKED_INPUTS}
    for name, (head, tail) in LOCKED_INPUTS.items():
        assert inputs[name].startswith(head) and inputs[name].endswith(tail), name
    m2_report = json.loads((data_dir / "m2-validation-results.json").read_text(encoding="utf-8"))
    sites = {}
    for site, graph in graphs.items():
        version, nodes, edges = LOCKED_GRAPHS[site.value]
        assert (graph.graph_version, len(graph.nodes), len(graph.edges)) == (version, nodes, edges)
        assert m2_report["sites"][site.value]["graph_version"] == version
        sites[site.value] = {"graph_version": version, "nodes": nodes, "directed_edges": edges,
                             "builder_rules_version": graph.metadata.builder_rules_version,
                             "osm_sha256": graph.metadata.snapshot.sha256}
    terrain = json.loads((data_dir / "terrain-cache-report.json").read_text(encoding="utf-8"))
    anchors = json.loads((data_dir / "structural-anchors.json").read_text(encoding="utf-8"))
    for row in terrain["sites"]:
        cache = data_dir / row["file"]
        assert compute_sha256(cache) == row["artifact_sha256"]
    m3_evidence["provenance_lock"] = {
        "inputs_sha256": inputs,
        "m2_reports_sha256": {name: compute_sha256(path) for name, path in (
            ("data/m2-validation-results.json", data_dir / "m2-validation-results.json"),
            ("docs/m2-validation-results.md", data_dir.parent / "docs" / "m2-validation-results.md"))},
        "sites": sites,
        "terrain_caches": [{key: row[key] for key in ("site", "file", "artifact_sha256", "grid_spacing_m",
                                                       "native_raster_resolution_m", "sampling_method", "rows", "cols",
                                                       "covered", "graph_nodes_without_terrain", "max_abs_residual_m",
                                                       "mean_abs_residual_m")} for row in terrain["sites"]],
        "terrain_source": terrain["dem_tiles"],
        "structural_anchors": {
            "sha256": compute_sha256(data_dir / "structural-anchors.json"), "model_version": anchors["model_version"],
            "controls": {site: sum(c["site"] == site for c in anchors["controls"]) for site in LOCKED_GRAPHS},
            "unsupported_intervals": len(anchors["unsupported_intervals"]),
            "bridge_triage_tier": anchors["bridge_triage"]["tier"], "m3_a04": anchors["bridge_triage"]["m3_a04"],
            "source": anchors["sources"][0]["title"],
        },
    }


def test_m3_http_fixture_acceptance(http, scenario_cases, m3_evidence):
    rows = http.get("/api/scenarios").json()["scenarios"]
    assert [r["id"] for r in rows] == list(scenario_cases)
    staged, snapshots, failures = [], [], []
    for row in rows:
        response = http.post(row["endpoint"], json=row["request"])
        assert response.status_code == 200, row["id"]
        body = response.json()
        arms = {"route": body} if row["endpoint"] == "/api/route" else {k: v["route"] for k, v in body["routes"].items()}
        for arm_body in arms.values():
            assert arm_body["elevation_profile"][-1]["distance_m"] == pytest.approx(arm_body["summary"]["distance_m"], abs=0.01)
            assert sum(s["distance_m"] for s in arm_body["segments"]) == pytest.approx(arm_body["summary"]["distance_m"], abs=0.02)
        snapshots.append({"id": row["id"], "endpoint": row["endpoint"],
                          "arms": {name: _snapshot(arm) for name, arm in arms.items()},
                          "diff": body.get("diff")})
        for check in scenario_cases[row["id"]].checks:
            if check.stage == "M2":
                continue
            actual = _metric(check.metric, arms[check.arm])
            passed, _ = evaluate(check, actual)
            record = {"fixture": row["id"], "arm": check.arm, "metric": check.metric, "operator": str(check.operator),
                      "expected": check.value, "actual": actual, "milestone": check.stage}
            if check.metric in {"w19_elevation_m", "w19_terrain_elevation_m"}:
                record["witness_chainage_m"] = WITNESS_CHAINAGE["w19"]
            if check.metric.startswith("brooklyn_midspan_"):
                record["witness_chainage_m"] = WITNESS_CHAINAGE["brooklyn_midspan"]
            if check.stage == "M3":
                record["status"] = "pass" if passed else "fail"
                if not passed:
                    failures.append(record)
            else:
                record.update(status="deferred_to_m4", m3_unit_verified=passed)
            staged.append(record)
    m3_evidence["staged_assertions"] = staged
    m3_evidence["fixture_enriched_snapshots"] = snapshots
    assert not failures, failures
    assert [r["status"] for r in staged].count("pass") == 5
    assert [r["status"] for r in staged].count("deferred_to_m4") == 5
    assert all(r["m3_unit_verified"] for r in staged if r["status"] == "deferred_to_m4")


def test_m4_handoff_document_freezes_the_contract():
    text = (Path(__file__).resolve().parents[1] / "docs" / "m3-handoff.md").read_text(encoding="utf-8")
    for required in (
        "uvicorn app.api.main:app", "GET /api/scenarios", "snapped_latlon", "[lon, lat]", "Point",
        "segment_index", "elevation_m === null", "profile_complete", "second minus first", "-282.77",
        "ascent_delta_m", "elevation_status", "deferred", "M4-C05", "invalid_request", "outside_coverage", "no_snap",
        "no_path", "graph_unavailable", "internal_error", "88b520b2", "4628016f", "375157261",
    ):
        assert required in text, required
