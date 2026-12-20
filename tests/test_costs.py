"""M2-V09 access constraints and reusable flat-equivalent cost policies."""

from itertools import product
from math import isfinite

import pytest

from app.graph import build_graph_from_dataset
from app.models import CostPolicyConfig, RoutePreference, RoutingMode, SegmentClass, SiteId
from app.routing.cost_policy import CostPolicy


def test_cost_is_finite_for_all_eligible_pinned_edges(graphs):
    settings = tuple(product(RoutingMode, RoutePreference, (False, True)))
    for graph in graphs.values():
        policy = CostPolicy.for_graph(graph)
        for edge in graph.edges.values():
            for mode, preference, step_free in settings:
                cost = policy.compute_edge_cost(edge, mode, preference, step_free=step_free)
                if edge.segment_class == SegmentClass.STAIRS and step_free:
                    assert cost is None
                if cost is not None:
                    assert isfinite(cost) and cost >= 0
                    if edge.segment_class == SegmentClass.ELEVATOR:
                        assert cost > 0


def test_zero_run_lift_is_positive_in_both_modes(graphs):
    graph = graphs[SiteId.HIGH_LINE]
    policy = CostPolicy.for_graph(graph)
    lifts = [e for e in graph.edges.values() if e.connector_id == "high-line:elevator:2823300832"]
    assert len(lifts) == 2 and all(e.length_m == 0 for e in lifts)
    assert [policy.compute_edge_cost(e, RoutingMode.STANDARD_2D, step_free=True) for e in lifts] == [1, 1]
    assert [policy.compute_edge_cost(e, RoutingMode.ELEVATION_AWARE, step_free=True) for e in lifts] == [45, 45]


@pytest.mark.parametrize("allowance", [12.0, 45.0])
def test_three_dumbo_flights_share_one_fallback_allowance(graphs, allowance):
    graph = graphs[SiteId.BROOKLYN_BRIDGE]
    config = CostPolicyConfig(stairs_fallback_transition_cost_m=allowance)
    policy = CostPolicy.for_graph(graph, config)
    for direction in (":f", ":r"):
        flights = [edge for identifier in ("39513382", "1256165018", "1256165016")
                   for edge in graph.get_way_edges(identifier) if edge.edge_id.endswith(direction)]
        assert len({edge.osm_way_id for edge in flights}) == 3
        assert all(edge.step_count is None for edge in flights)
        effort = sum(policy.compute_edge_cost(e, RoutingMode.ELEVATION_AWARE) for e in flights)
        length_cost = config.stairs_length_multiplier * sum(e.length_m for e in flights)
        assert effort - length_cost == pytest.approx(allowance)


def test_way_step_count_is_distributed_by_length_and_ramp_incline_is_directional(import_fixture):
    graph = build_graph_from_dataset(import_fixture("""
        <node id="1" lat="40.7400" lon="-74.0040"/>
        <node id="2" lat="40.7401" lon="-74.0040"/>
        <node id="3" lat="40.7403" lon="-74.0040"/>
        <node id="4" lat="40.7404" lon="-74.0038"/>
        <way id="12"><nd ref="1"/><nd ref="2"/><nd ref="3"/>
          <tag k="highway" v="steps"/><tag k="step_count" v="18"/>
        </way>
        <way id="13"><nd ref="3"/><nd ref="4"/>
          <tag k="highway" v="footway"/><tag k="ramp" v="yes"/><tag k="incline" v="10%"/>
        </way>
    """))
    policy = CostPolicy.for_graph(graph)
    mode = RoutingMode.ELEVATION_AWARE
    stairs = [edge for edge in graph.get_way_edges("12") if edge.edge_id.endswith(":f")]
    effort = sum(policy.compute_edge_cost(e, mode) - e.length_m * 1.20 for e in stairs)
    assert effort == pytest.approx(18 * 0.17 * 6.0)
    assert policy.compute_edge_cost(stairs[0], mode, fraction=0.5) == policy.compute_edge_cost(stairs[0], mode) / 2
    up, down = graph.get_way_edges("13")
    assert policy.compute_edge_cost(up, mode) == pytest.approx(up.length_m * (1.05 + 0.1 * 3))
    assert policy.compute_edge_cost(down, mode) == pytest.approx(down.length_m * 1.05)
    assert policy.compute_edge_cost(up, mode, step_free=True) is None


def test_preference_changes_only_the_aware_cost(graphs):
    graph = graphs[SiteId.HIGH_LINE]
    policy = CostPolicy.for_graph(graph)
    deck = next(e for e in graph.edges.values() if e.segment_class == SegmentClass.ELEVATED_PATH)
    street = next(e for e in graph.edges.values() if e.segment_class == SegmentClass.STREET)
    for edge in (deck, street):
        assert {policy.compute_edge_cost(edge, RoutingMode.STANDARD_2D, p) for p in RoutePreference} == {edge.length_m}
    elevated = RoutingMode.ELEVATION_AWARE
    assert policy.compute_edge_cost(deck, elevated, RoutePreference.ELEVATED) / deck.length_m < (
        policy.compute_edge_cost(street, elevated, RoutePreference.ELEVATED) / street.length_m
    )
    assert policy.compute_edge_cost(deck, elevated, RoutePreference.STREET) / deck.length_m > (
        policy.compute_edge_cost(street, elevated, RoutePreference.STREET) / street.length_m
    )
