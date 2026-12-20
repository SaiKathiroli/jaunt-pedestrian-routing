"""M2-V08 to M2-V10 directed routing, comparisons and route assembly."""

from concurrent.futures import ThreadPoolExecutor
import socket

import pytest

from app.graph import build_graph_from_dataset
from app.models import (
    CompareRequest, ComparisonType, Coordinate, LevelHint, RouteRequest, RouteStatus, RoutingMode, SegmentClass,
    SiteId, StepFreeStatus,
)
from app.routing import Router


def _assert_route(route, graph):
    assert route.status == RouteStatus.OK
    assert route.graph_version == graph.graph_version
    assert route.diagnostics.illegal_transfer_count == 0
    assert route.coordinates[0] == route.diagnostics.origin_snap.snapped_coord
    assert route.coordinates[-1] == route.diagnostics.destination_snap.snapped_coord
    assert route.physical_distance_m == pytest.approx(sum(e.physical_length_m for e in route.edges))
    assert route.generalized_cost == pytest.approx(sum(e.generalized_cost for e in route.edges))
    assert set(route.diagnostics.traversed_osm_way_ids).isdisjoint(graph.forbidden_bridge_way_ids)
    assert set(e.edge_id for e in route.edges) <= graph.edges.keys()
    for first, second in zip(route.edges, route.edges[1:]):
        assert first.to_node == second.from_node
        assert first.geometry_lonlat[-1] == second.geometry_lonlat[0]
    for first, second in zip(route.coordinates, route.coordinates[1:]):
        assert first != second
    if route.step_free:
        assert all(e.step_free_status == StepFreeStatus.ELIGIBLE for e in route.edges)
        assert not route.diagnostics.stair_osm_way_ids


def test_bridge_baseline_and_aware_share_audited_dumbo_route(router, graphs, scenario_cases):
    graph = graphs[SiteId.BROOKLYN_BRIDGE]
    pair = router.compare(scenario_cases["S3"].request)
    baseline, aware = pair.routes["baseline"], pair.routes["elevation_aware"]
    for route in (baseline, aware):
        _assert_route(route, graph)
        assert "375157261" in route.diagnostics.traversed_osm_way_ids
        assert set(route.diagnostics.stair_osm_way_ids) == {"39513382", "1256165018", "1256165016"}
        assert route.diagnostics.verified_connector_ids_used.count("brooklyn-bridge:stairs:39513382") == 1
        assert route.diagnostics.transfer_event_count == 2  # Centre Street climb and DUMBO descent.
        assert 1600 <= route.physical_distance_m <= 2200
    assert graph.way_annotations["40534362"].layer_inferred
    assert baseline.graph_version == aware.graph_version == pair.graph_version
    assert baseline.diagnostics.ignored_fields == ("origin_level", "destination_level", "preference")
    assert baseline.generalized_cost == pytest.approx(baseline.physical_distance_m)
    assert aware.generalized_cost != pytest.approx(aware.physical_distance_m)
    assert pair.diff.physical_distance_delta_m == pytest.approx(baseline.physical_distance_m - aware.physical_distance_m)


def test_s2b_preference_changes_route_with_identical_snaps(router, graphs, scenario_cases):
    comparison = router.compare(scenario_cases["S2B"].request)
    elevated, street = comparison.routes["elevated"], comparison.routes["street"]
    for route in (elevated, street):
        _assert_route(route, graphs[SiteId.HIGH_LINE])
    assert elevated.graph_version == street.graph_version == comparison.graph_version
    assert elevated.diagnostics.origin_snap == street.diagnostics.origin_snap
    assert elevated.diagnostics.destination_snap == street.diagnostics.destination_snap
    assert elevated.diagnostics.deck_share_ratio >= 0.40
    assert elevated.diagnostics.transfer_event_count >= 2
    assert street.diagnostics.deck_share_ratio == 0 and street.diagnostics.transfer_event_count == 0
    assert {e.segment_class for e in street.edges} <= {SegmentClass.STREET, SegmentClass.UNDERPASS}
    diff = comparison.diff
    assert diff.snaps_identical_origin and diff.snaps_identical_destination
    assert diff.deck_share_delta == elevated.diagnostics.deck_share_ratio
    assert diff.transfer_event_delta == elevated.diagnostics.transfer_event_count
    assert diff.unique_way_ids_only_in_arm_a and diff.unique_way_ids_only_in_arm_b
    assert diff.generalized_cost_delta == pytest.approx(elevated.generalized_cost - street.generalized_cost)


@pytest.mark.parametrize("identifier", ["S5", "S6"])
def test_step_free_routing_uses_only_verified_mapped_connectors(router, graphs, scenario_cases, identifier):
    fixture = scenario_cases[identifier]
    route = router.route(fixture.request)
    _assert_route(route, graphs[fixture.site])
    if identifier == "S5":
        (lift,) = (e for e in route.edges if e.segment_class == SegmentClass.ELEVATOR)
        assert lift.osm_node_ids == ("2823300832",)
        assert lift.generalized_cost == 45 and lift.physical_length_m == 0
        covered = [e for e in route.edges if e.osm_way_id in {"277885765", "277951750"}]
        assert covered and all(e.segment_class == SegmentClass.ELEVATED_PATH for e in covered)
    else:
        assert {"375157261", "46177118", "607096788", "1154283454"} <= set(route.diagnostics.traversed_osm_way_ids)
        assert 2100 <= route.physical_distance_m <= 2700


@pytest.mark.parametrize("reverse", [False, True])
def test_same_edge_interiors_follow_the_actual_direction(import_fixture, reverse):
    graph = build_graph_from_dataset(import_fixture("""
        <node id="1" lat="40.7400" lon="-74.0040"/>
        <node id="2" lat="40.7404" lon="-74.0036"/>
        <way id="12"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
    """))
    router = Router({SiteId.HIGH_LINE: graph})
    endpoints = (Coordinate(lat=40.7401, lon=-74.0039), Coordinate(lat=40.7403, lon=-74.0037))
    origin, destination = endpoints[::-1] if reverse else endpoints
    result = router.route(RouteRequest(origin=origin, destination=destination, mode=RoutingMode.ELEVATION_AWARE))
    _assert_route(result, graph)
    (edge,) = result.edges
    assert edge.edge_id.endswith(":r" if reverse else ":f") and edge.is_partial_edge
    assert (edge.start_fraction, edge.end_fraction) == pytest.approx((0.25, 0.75))
    assert edge.physical_length_m == pytest.approx(graph.edges[edge.edge_id].length_m / 2)
    assert edge.geometry_lonlat[0] == pytest.approx(origin.as_lon_lat())
    assert edge.geometry_lonlat[-1] == pytest.approx(destination.as_lon_lat())

    stationary = router.route(RouteRequest(origin=origin, destination=origin, mode=RoutingMode.STANDARD_2D))
    _assert_route(stationary, graph)
    assert not stationary.edges
    assert len(stationary.coordinates) == 1
    assert stationary.generalized_cost == stationary.physical_distance_m == 0
    assert stationary.diagnostics.transfer_event_count == 0
    assert stationary.to_geojson_geometry()["type"] == "Point"


@pytest.mark.parametrize("detour", [False, True])
def test_reversed_one_way_uses_only_a_real_detour(import_fixture, detour):
    loop = """<way id="13"><nd ref="2"/><nd ref="3"/><nd ref="1"/><tag k="highway" v="footway"/></way>""" if detour else ""
    graph = build_graph_from_dataset(import_fixture(f"""
        <node id="1" lat="40.7400" lon="-74.0040"/>
        <node id="2" lat="40.7404" lon="-74.0036"/>
        <node id="3" lat="40.7400" lon="-74.003"/>
        <way id="12"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/><tag k="oneway:foot" v="yes"/></way>
        {loop}
    """))
    router = Router({SiteId.HIGH_LINE: graph})
    request = RouteRequest(
        origin=Coordinate(lat=40.7403, lon=-74.0037), destination=Coordinate(lat=40.7401, lon=-74.0039),
        mode=RoutingMode.STANDARD_2D,
    )
    result = router.route(request)
    if detour:
        _assert_route(result, graph)
        assert [e.osm_way_id for e in result.edges] == ["12", "13", "13", "12"]
        assert all(e.edge_id.endswith(":f") for e in result.edges if e.osm_way_id == "12")
        assert not any(e.from_node == e.to_node for e in result.edges)
    else:
        assert result.status == RouteStatus.NO_PATH
        assert not result.edges and not result.coordinates
        assert result.diagnostics.origin_snap is not None and result.diagnostics.destination_snap is not None


def test_unknown_link_cannot_bridge_two_known_planes(import_fixture):
    graph = build_graph_from_dataset(import_fixture("""
        <node id="1" lat="40.7400" lon="-74.0040"/>
        <node id="2" lat="40.7402" lon="-74.0038"/>
        <node id="3" lat="40.7404" lon="-74.0036"/>
        <node id="4" lat="40.7406" lon="-74.0034"/>
        <way id="11"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/><tag k="footway" v="sidewalk"/></way>
        <way id="12"><nd ref="2"/><nd ref="3"/><tag k="highway" v="footway"/><tag k="level" v="0;1"/></way>
        <way id="13"><nd ref="3"/><nd ref="4"/><tag k="highway" v="footway"/><tag k="layer" v="1"/></way>
    """))
    router = Router({SiteId.HIGH_LINE: graph})
    pair = router.compare(CompareRequest(
        origin=graph.nodes["1"], destination=graph.nodes["4"], origin_level=LevelHint.GROUND,
        destination_level=LevelHint.ELEVATED, comparison_type=ComparisonType.BASELINE_VS_ELEVATION_AWARE,
    ))
    assert pair.diff is None
    for route in pair.routes.values():
        assert route.status == RouteStatus.NO_PATH
        assert route.diagnostics.origin_snap and route.diagnostics.destination_snap
        assert not route.edges and route.to_geojson_geometry() is None


def test_comparison_reports_when_horizontal_and_level_aware_snaps_differ(import_fixture):
    graph = build_graph_from_dataset(import_fixture("""
        <node id="1" lat="40.74000" lon="-74.0040"/>
        <node id="2" lat="40.74000" lon="-74.0030"/>
        <node id="3" lat="40.74005" lon="-74.0040"/>
        <node id="4" lat="40.74005" lon="-74.0030"/>
        <way id="11"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
        <way id="12"><nd ref="3"/><nd ref="4"/><tag k="highway" v="footway"/><tag k="layer" v="1"/></way>
    """))
    router = Router({SiteId.HIGH_LINE: graph})
    pair = router.compare(CompareRequest(
        origin=Coordinate(lat=40.74004, lon=-74.0038), destination=Coordinate(lat=40.74004, lon=-74.0032),
        origin_level=LevelHint.GROUND, destination_level=LevelHint.GROUND,
        comparison_type=ComparisonType.BASELINE_VS_ELEVATION_AWARE,
    ))
    for route in pair.routes.values():
        _assert_route(route, graph)
    assert not pair.diff.snaps_identical_origin and not pair.diff.snaps_identical_destination
    assert pair.diff.unique_way_ids_only_in_arm_a == ("12",)
    assert pair.diff.unique_way_ids_only_in_arm_b == ("11",)
    assert [meta.origin_effective_layer for meta in pair.diff.metadata_differences] == [1, 0]
    assert all(meta.origin_ambiguity for meta in pair.diff.metadata_differences)


def test_non_preset_routes_are_continuous_and_offline(router, graphs, scenario_cases, monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("Routing attempted to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    requests = []
    for identifier in ("S4A", "S4B"):
        fixture = scenario_cases[identifier].request
        origin = Coordinate(lat=fixture.origin.lat + 0.000001, lon=fixture.origin.lon - 0.000001)
        destination = Coordinate(lat=fixture.destination.lat - 0.000001, lon=fixture.destination.lon + 0.000001)
        for mode in RoutingMode:
            for start, end in ((origin, destination), (destination, origin)):
                requests.append(RouteRequest(
                    site=fixture.site, origin=start, destination=end, mode=mode,
                    origin_level=LevelHint.GROUND, destination_level=LevelHint.GROUND,
                ))
    initial = [router.route(request) for request in requests]
    with ThreadPoolExecutor(max_workers=4) as pool:
        reversed_results = list(pool.map(router.route, reversed(requests)))
    assert initial == reversed_results[::-1]
    for index, route in enumerate(initial):
        _assert_route(route, graphs[requests[index].site])
