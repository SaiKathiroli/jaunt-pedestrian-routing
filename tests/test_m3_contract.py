"""M3-V01 locks for the M2 baseline, the T08 contract and the staged M3/M4 fixture checks."""

import json

import pytest
from shapely.geometry import LineString, Point

from app.elevation import load_terrain_input
from app.models import ElevationConfidence, SegmentClass, SiteId, load_scenario_fixtures
from app.snapping.spatial_index import project

STAGED = {
    ("S1", "M3", "elevation_aware", "w19_elevation_m", "between_inclusive", (10.8, 11.8)),
    ("S1", "M3", "baseline", "w19_terrain_elevation_m", "between_inclusive", (1.7, 2.7)),
    ("S3", "M3", "baseline", "brooklyn_midspan_terrain_elevation_m", "between_inclusive", (-2.12, -1.12)),
    ("S3", "M3", "elevation_aware", "brooklyn_midspan_walking_elevation_m", "equals", None),
    ("S5", "M3", "route", "elevator_grade_pct", "equals", None),
    ("S2A", "M4", "elevation_aware", "cue_types", "contains_all", ("vertical_entry",)),
    ("S2B", "M4", "elevated", "cue_types", "contains_all", ("vertical_entry", "vertical_exit")),
    ("S3", "M4", "elevation_aware", "cue_types", "contains_all", ("vertical_exit",)),
    ("S5", "M4", "route", "cue_types", "contains_all", ("vertical_entry",)),
    ("S5", "M4", "route", "vertical_entry_action", "equals", "elevator"),
}
WITNESSES = (("S1", "hl_w19_crossing", 674.37, "350563861"), ("S3", "bb_midspan", 971.18, "375157261"))


def _frozen(value):
    return tuple(value) if isinstance(value, list) else value


def test_fixture_staging_is_35_m2_and_ten_exact_deferred_checks(data_dir):
    bundle = load_scenario_fixtures(data_dir / "scenarios-fixtures.json")
    checks = [(case.id, check) for case in bundle.scenarios for check in case.checks]
    assert sum(check.stage == "M2" for _, check in checks) == 35
    deferred = {
        (identifier, c.stage, c.arm, c.metric, str(c.operator), _frozen(c.value))
        for identifier, c in checks if c.stage != "M2"
    }
    assert deferred == STAGED


def test_committed_m2_evidence_still_matches_the_live_build(data_dir, graphs):
    report = json.loads((data_dir / "m2-validation-results.json").read_bytes())
    assert report["technical_exit"] == "pass"
    assert report["assertion_summary"] == {"pass": 35, "fail": 0, "deferred_future_milestone": 10}
    assert report["deferred_assertion_counts"] == {"M3": 5, "M4": 5}
    assert report["common_invariants_summary"]["failed"] == 0
    for site, graph in graphs.items():
        recorded = report["sites"][site.value]
        assert recorded["graph_version"] == graph.graph_version
        assert recorded["sha256"] == graph.metadata.snapshot.sha256
        assert (recorded["nodes"], recorded["directed_edges"]) == (len(graph.nodes), len(graph.edges))


def test_t08_contract_terms_are_present_in_the_architecture(data_dir):
    architecture = (data_dir.parent / "docs" / "architecture.md").read_text(encoding="utf-8")
    for term in (
        "`POST /api/route`", "`POST /api/compare`", "`GET /api/scenarios`", "`GET /api/health`",
        "second-minus-first `distance_delta_m`", '{"route": RouteResponse, "error": null}',
        "| 422 | `invalid_request` |", "| 404 | `outside_coverage` |", "| 404 | `no_snap` |",
        "| 404 | `no_path` |", "| 503 | `graph_unavailable` |", "`terrain_dtm_v1` or `structural_fusion_v1`",
        "`partial_elevation_profile`", "`vertical_entry`, `vertical_exit`", "`vertical_transfer`",
        "`sustained_grade`", "`pass_under`", "`elevation_status` (`available`, `partial` or `unavailable`)",
    ):
        assert term in architecture, term
    for confidence in ElevationConfidence:
        assert f"`{confidence.value}`" in architecture
    for segment_class in SegmentClass:
        assert f"`{segment_class.value}`" in architecture


def test_internal_comparison_delta_is_first_minus_second(router, scenario_cases):
    result = router.compare(scenario_cases["S2B"].request)
    elevated, street = result.routes["elevated"], result.routes["street"]
    assert list(result.routes) == ["elevated", "street"]
    assert result.diff.physical_distance_delta_m == pytest.approx(elevated.physical_distance_m - street.physical_distance_m)
    assert result.diff.physical_distance_delta_m == pytest.approx(282.77, abs=0.01)
    # T08 publishes the opposite sign: second minus first.
    assert street.physical_distance_m - elevated.physical_distance_m == pytest.approx(-282.77, abs=0.01)


@pytest.mark.parametrize(("identifier", "record_id", "chainage", "way_id"), WITNESSES)
def test_height_witnesses_lie_on_both_routed_arms(router, scenario_cases, data_dir, identifier, record_id, chainage, way_id):
    store = load_terrain_input(data_dir / "elevation-samples.json")
    record = next(r for r in store.get_sample_evidence() if r.record_id == record_id)
    witness = Point(project(record.as_lon_lat()))
    for route in router.compare(scenario_cases[identifier].request).routes.values():
        line = LineString([project(c.as_lon_lat()) for c in route.coordinates])
        assert line.distance(witness) < 0.01
        assert line.project(witness) == pytest.approx(chainage, abs=0.05)
        travelled = 0.0
        for edge in route.edges:
            if travelled + edge.physical_length_m >= line.project(witness):
                break
            travelled += edge.physical_length_m
        assert edge.osm_way_id == way_id
        assert edge.segment_class in {SegmentClass.ELEVATED_PATH, SegmentClass.BRIDGE}


def test_bridge_walking_height_stays_unknown_in_pinned_evidence(data_dir, graphs):
    store = load_terrain_input(data_dir / "elevation-samples.json")
    midspan = next(r for r in store.get_sample_evidence(SiteId.BROOKLYN_BRIDGE) if r.record_id == "bb_midspan")
    assert midspan.terrain_elevation_m == -1.620000005 and midspan.walking_surface_elevation_m is None
    assert all(r.walking_surface_elevation_m is None for r in store.get_sample_evidence())
    assert not store.get_provenance_metadata()["vertical_datum_verified"]
    assert all(n.walking_z is None for n in graphs[SiteId.BROOKLYN_BRIDGE].nodes.values())


def test_m3_lock_document_records_the_resolved_decisions(data_dir, graphs):
    lock = (data_dir.parent / "docs" / "m3-contract-lock.md").read_text(encoding="utf-8")
    for graph in graphs.values():
        assert graph.graph_version in lock
    for required in (
        "M3-V01", "--write-m3-validation", "data/terrain-cache-high-line.json",
        "data/structural-anchors.json", "1390643953", "−282.77", "vertical_entry_action", "Change control",
        *(f"M3-A0{i}" for i in range(1, 6)), *(f"M4-C0{i}" for i in range(1, 6)),
    ):
        assert required in lock, required
