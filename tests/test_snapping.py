"""M2-V07 coverage, level-aware snapping and deterministic diagnostics."""

import pytest

from app.graph import build_graph_from_dataset
from app.models import Coordinate, LevelHint, RouteRequest, RouteStatus, RoutingMode, SiteId, SurfaceKind
from app.routing import Router
from app.snapping.resolver import resolve_snap


def test_west_19th_ground_snap_reports_stacked_candidates(graphs, scenario_cases):
    graph = graphs[SiteId.HIGH_LINE]
    request = scenario_cases["S2A"].request
    aware = resolve_snap(graph, request.origin, LevelHint.GROUND, RoutingMode.ELEVATION_AWARE)
    baseline = resolve_snap(graph, request.origin, LevelHint.ELEVATED, RoutingMode.STANDARD_2D)
    assert aware.selected_effective_layer == 0
    assert aware.ambiguity_detected and baseline.ambiguity_detected
    assert set(aware.competing_surfaces) >= {SurfaceKind.GROUND, SurfaceKind.ELEVATED}
    assert aware.nearest_ground_m < 1 and aware.nearest_elevated_m < 1
    assert baseline.top_candidates[0].score == baseline.horizontal_snap_distance_m
    assert baseline == resolve_snap(graph, request.origin, LevelHint.ELEVATED, RoutingMode.STANDARD_2D)
    assert len({c.edge_id.rsplit(":", 1)[0] for c in baseline.top_candidates}) == len(baseline.top_candidates)


def test_elevated_deck_hints_stay_on_the_deck(graphs, scenario_cases):
    graph = graphs[SiteId.HIGH_LINE]
    request = scenario_cases["S1"].request
    for coord in (request.origin, request.destination):
        snap = resolve_snap(graph, coord, LevelHint.ELEVATED, RoutingMode.ELEVATION_AWARE)
        assert snap.selected_surface_kind == SurfaceKind.ELEVATED
        assert snap.selected_effective_layer == 1
        assert snap.selection_reason == "explicit_elevated_level_hint"
        assert all(c.surface_kind == SurfaceKind.ELEVATED for c in snap.top_candidates)


def test_interior_snap_has_exact_projected_fraction(import_fixture):
    graph = build_graph_from_dataset(import_fixture("""
        <node id="1" lat="40.7400" lon="-74.0040"/>
        <node id="2" lat="40.7402" lon="-74.0038"/>
        <way id="12"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
    """))
    midpoint = Coordinate(lat=40.7401, lon=-74.0039)
    hit = resolve_snap(graph, midpoint, LevelHint.AUTO, RoutingMode.ELEVATION_AWARE)
    assert hit.edge_fraction == pytest.approx(0.5)
    assert hit.snapped_coord.as_lon_lat() == pytest.approx(midpoint.as_lon_lat(), abs=1e-10)
    assert hit.horizontal_snap_distance_m == pytest.approx(0, abs=1e-6)
    assert hit.selected_edge_id.endswith(":f")
    assert len(hit.top_candidates) == 1


def test_fallback_expands_after_required_level_filter(import_fixture):
    graph = build_graph_from_dataset(import_fixture("""
        <node id="1" lat="40.7400" lon="-74.0040"/>
        <node id="2" lat="40.7400" lon="-74.0030"/>
        <node id="3" lat="40.7409" lon="-74.0040"/>
        <node id="4" lat="40.7409" lon="-74.0030"/>
        <way id="12"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
        <way id="13"><nd ref="3"/><nd ref="4"/><tag k="highway" v="footway"/><tag k="layer" v="1"/></way>
    """))
    coord = Coordinate(lat=40.74, lon=-74.0035)
    elevated = resolve_snap(graph, coord, LevelHint.ELEVATED, RoutingMode.ELEVATION_AWARE)
    assert 60 < elevated.horizontal_snap_distance_m < 150
    assert elevated.selected_osm_way_id == "13"
    assert elevated.nearest_ground_m == pytest.approx(0)
    assert not elevated.ambiguity_detected
    baseline = resolve_snap(graph, coord, LevelHint.ELEVATED, RoutingMode.STANDARD_2D)
    assert baseline.selected_osm_way_id == "12"


def test_coverage_and_incompatible_hints_use_existing_status_contract(import_fixture):
    graph = build_graph_from_dataset(import_fixture("""
        <node id="1" lat="40.7400" lon="-74.0040"/>
        <node id="2" lat="40.7402" lon="-74.0038"/>
        <way id="12"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
    """))
    router = Router({SiteId.HIGH_LINE: graph})
    request = RouteRequest(
        origin=graph.nodes["1"], destination=graph.nodes["2"],
        mode=RoutingMode.ELEVATION_AWARE, destination_level=LevelHint.ELEVATED,
    )
    result = router.route(request)
    assert result.status == RouteStatus.NO_SNAP
    assert result.site == SiteId.HIGH_LINE
    assert result.diagnostics.origin_snap is not None
    assert result.diagnostics.unsnapped_endpoints == ("destination",)
    assert result.diagnostics.unsnapped_level_hints == (LevelHint.ELEVATED,)
    assert result.diagnostics.snap_final_radius_m == 150
    assert result.diagnostics.failure_reason == "no_compatible_elevated_edge_within_radius"
    distant = request.model_copy(update={"destination": Coordinate(lat=42.0, lon=-75.0), "site": SiteId.HIGH_LINE})
    failure = router.route(distant)
    assert failure.status == RouteStatus.OUTSIDE_COVERAGE
    assert not failure.edges and not failure.coordinates
    assert failure.diagnostics.origin_snap is None


def test_comparison_snap_diagnostics_are_order_independent(router, graphs, scenario_cases):
    graph = graphs[SiteId.HIGH_LINE]
    before = (tuple(graph.nodes), tuple(graph.edges), dict(graph.outgoing), graph.graph_version)
    requests = [scenario_cases[identifier].request for identifier in ("S1", "S2A", "S2B")]
    initial = [router.compare(request).model_dump_json() for request in requests]
    repeated = [router.compare(request).model_dump_json() for request in reversed(requests)]
    assert initial == repeated[::-1]
    assert (tuple(graph.nodes), tuple(graph.edges), dict(graph.outgoing), graph.graph_version) == before
    arm_a, arm_b = router.compare(requests[-1]).routes.values()
    assert arm_a.diagnostics.origin_snap.model_dump_json() == arm_b.diagnostics.origin_snap.model_dump_json()
    assert arm_a.diagnostics.destination_snap.model_dump_json() == arm_b.diagnostics.destination_snap.model_dump_json()
