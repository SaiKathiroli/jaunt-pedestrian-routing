"""M3-V08: semantic and raw segment classification, grouping and GeoJSON features."""

import json

import pytest

from app.classification import classify_edge, segment_route
from app.elevation import build_elevation_profile, load_elevation_contexts
from app.models import RouteRequest, RoutingMode, SegmentClass, SiteId

SEMANTIC = {c.value for c in SegmentClass}
DUMBO = "brooklyn-bridge:stairs:39513382"
LIFT = "high-line:elevator:2823300832"
SEGMENT_KEYS = ["segment_index", "segment_class", "name", "distance_m", "ascent_m", "descent_m", "avg_grade_pct",
                "effective_layer", "connector_id", "edge_ids"]
FEATURE_KEYS = ["segment_index", "segment_class", "name", "length_m", "effective_layer", "elevation_start_m",
                "elevation_end_m", "grade_pct", "osm_way_ids"]


def _segments(enriched_arms, key):
    return enriched_arms[key][2].segments


def test_models_and_class_sets(enriched_arms, graphs):
    for (case_id, arm), (route, _, routed, _) in enriched_arms.items():
        classes = {s.segment_class for s in routed.segments}
        if route.mode == RoutingMode.ELEVATION_AWARE:
            assert routed.classification_model == "semantic" and classes <= SEMANTIC, (case_id, arm)
        else:
            assert routed.classification_model == "osm_raw", case_id
            raw = {graphs[route.site].edges[e.edge_id].original_tags.get("highway") for e in route.edges}
            assert classes <= raw and "elevated-path" not in classes and "bridge" not in classes


def test_segments_conserve_length_order_and_profile_binding(enriched_arms):
    for key, (route, _, routed, _) in enriched_arms.items():
        segments = routed.segments
        assert [s.segment_index for s in segments] == list(range(len(segments)))
        assert sum(s.distance_m for s in segments) == pytest.approx(route.physical_distance_m, abs=1e-2), key
        assert sum(routed.segment_class_breakdown_m.values()) == pytest.approx(route.physical_distance_m, abs=1e-2)
        assert [i for s in segments for i in s.edge_ids] == [e.edge_id for e in route.edges]
        for a, b in zip(segments, segments[1:]):
            assert a.end_distance_m == pytest.approx(b.start_distance_m)
        for sample in routed.profile.samples:
            segment = segments[sample.segment_index]
            assert segment.start_distance_m - 1e-6 <= sample.distance_m <= segment.end_distance_m + 1e-6
        assert routed.vertical_transitions_count == len(routed.profile.connector_transitions)


def test_public_segments_and_features_follow_t08(enriched_arms):
    for _, (_, _, routed, _) in enriched_arms.items():
        collection = routed.to_feature_collection()
        assert collection["type"] == "FeatureCollection"
        assert len(collection["features"]) == len(routed.segments)
        for segment, feature in zip(routed.segments, collection["features"]):
            assert list(segment.to_public()) == SEGMENT_KEYS
            assert list(feature["properties"]) == FEATURE_KEYS
            geometry = feature["geometry"]
            positions = [geometry["coordinates"]] if geometry["type"] == "Point" else geometry["coordinates"]
            assert all(len(p) == 2 for p in positions)
            if geometry["type"] == "LineString":
                assert all(a != b for a, b in zip(positions, positions[1:])) and len(positions) >= 2
            assert feature["properties"]["grade_pct"] == segment.avg_grade_pct
        json.dumps(collection, allow_nan=False)


def test_connector_edges_inherit_the_connector_class(graphs, enriched_arms):
    route = enriched_arms["S3", "elevation_aware"][0]
    graph = graphs[SiteId.BROOKLYN_BRIDGE]
    dumbo = [e for e in route.edges if e.connector_id == DUMBO]
    assert {e.segment_class for e in dumbo} == {SegmentClass.STREET, SegmentClass.STAIRS}
    assert {classify_edge(graph, e, "semantic") for e in dumbo} == {"stairs"}
    assert {classify_edge(graph, e, "osm_raw") for e in dumbo} == {"footway", "steps"}


def test_covered_chelsea_market_passages_stay_elevated(enriched_arms):
    for key in (("S1", "elevation_aware"), ("S5", "route")):
        route, _, routed, _ = enriched_arms[key]
        for way in ("277885765", "277945776", "277951750"):
            for segment in routed.segments:
                if way in segment.osm_way_ids:
                    assert segment.segment_class == "elevated-path", (key, way)
        assert "underpass" not in {s.segment_class for s in routed.segments}
    assert {s.segment_class for s in _segments(enriched_arms, ("S1", "elevation_aware"))} == {"elevated-path"}


def test_s3_keeps_the_bridge_and_one_dumbo_staircase(enriched_arms):
    segments = _segments(enriched_arms, ("S3", "elevation_aware"))
    bridge = [s for s in segments if "375157261" in s.osm_way_ids]
    assert len(bridge) == 1 and bridge[0].segment_class == "bridge"
    (stairs,) = [s for s in segments if s.segment_class == "stairs"]
    assert stairs.connector_id == DUMBO and "39513382" in stairs.osm_way_ids and len(stairs.osm_way_ids) == 6
    assert stairs.descent_m == pytest.approx(1.56, abs=0.01) and stairs.ascent_m == 0.0
    baseline = _segments(enriched_arms, ("S3", "baseline"))
    assert "bridge" not in {s.segment_class for s in baseline}


def test_elevated_and_street_arms_are_distinguishable(enriched_arms):
    elevated = enriched_arms["S2B", "elevated"][2]
    street = enriched_arms["S2B", "street"][2]
    assert elevated.uses_elevated_structure and not street.uses_elevated_structure
    assert {s.segment_class for s in street.segments} <= {"street", "underpass"}
    assert elevated.segment_class_breakdown_m["stairs"] > 0 and elevated.vertical_transitions_count == 2


def test_ground_route_by_the_bridge_has_no_proximity_underpass(enriched_arms):
    for arm in ("baseline", "elevation_aware"):
        routed = enriched_arms["S4B", arm][2]
        assert not routed.uses_elevated_structure
    assert {s.segment_class for s in _segments(enriched_arms, ("S4B", "elevation_aware"))} == {"street"}


def test_point_lift_is_its_own_point_segment(enriched_arms):
    segments = _segments(enriched_arms, ("S5", "route"))
    (lift,) = [s for s in segments if s.segment_class == "elevator"]
    assert lift.connector_id == LIFT and lift.distance_m == 0.0 and lift.is_point_lift
    assert lift.avg_grade_pct is None and lift.osm_way_ids == ()
    feature = lift.to_feature()
    assert feature["geometry"]["type"] == "Point" and len(feature["geometry"]["coordinates"]) == 2
    neighbours = segments[lift.segment_index - 1], segments[lift.segment_index + 1]
    assert all(s.distance_m > 0 for s in neighbours)


def test_segments_split_on_name_and_turn_but_not_per_edge(enriched_arms):
    route, _, routed, _ = enriched_arms["S1", "elevation_aware"]
    assert len(route.edges) == 68 and len(routed.segments) == len(routed.turn_points) + 1
    for turn in routed.turn_points:
        assert routed.segment_for_edge(turn.edge_index).edge_indexes[0] == turn.edge_index


def test_coincident_route_has_no_segments(router, graphs, scenario_cases, data_dir):
    fixture = scenario_cases["S4A"].request
    route = router.route(RouteRequest(site=fixture.site, origin=fixture.origin, destination=fixture.origin,
                                      mode=RoutingMode.ELEVATION_AWARE))
    contexts = load_elevation_contexts(graphs, data_dir)
    routed = segment_route(route, graphs[SiteId.HIGH_LINE], build_elevation_profile(route, contexts[SiteId.HIGH_LINE]))
    assert routed.segments == () and routed.segment_class_breakdown_m == {}
    assert not routed.uses_elevated_structure and routed.to_feature_collection()["features"] == []


def test_classification_leaves_the_graph_untouched(graphs, enriched_arms):
    for site, graph in graphs.items():
        assert all(e.vertical_delta_m is None and e.grade_pct is None for e in graph.edges.values())
    assert enriched_arms
