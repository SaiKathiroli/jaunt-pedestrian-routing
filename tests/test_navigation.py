"""M3-V09: ordered cues, connector provenance, numeric honesty, warnings and the M4 cue capabilities."""

import re

import pytest

from app.classification import segment_route
from app.elevation import build_elevation_profile, compute_statistics, load_elevation_contexts
from app.models import CompareRequest, LevelHint, RouteRequest, RoutingMode, SiteId
from app.navigation.cues import CUE_TYPES, build_cues, route_warnings, vertical_entry_action
from m2_acceptance import evaluate

CUE_KEYS = ["cue_index", "distance_from_start_m", "cue_type", "segment_class", "elevation_change_m", "instruction"]


def _types(cues):
    return [c.cue_type for c in cues]


def _enrich(route, graphs, data_dir):
    context = load_elevation_contexts(graphs, data_dir)[route.site]
    profile = build_elevation_profile(route, context)
    statistics = compute_statistics(profile)
    routed = segment_route(route, graphs[route.site], profile)
    return statistics, routed, build_cues(route, graphs[route.site], routed, statistics)


def _route_request(request, *, reverse=False):
    if isinstance(request, CompareRequest):
        request = RouteRequest(site=request.site, origin=request.origin, destination=request.destination,
                               origin_level=request.origin_level, destination_level=request.destination_level,
                               step_free=request.step_free, mode=RoutingMode.ELEVATION_AWARE)
    if reverse:
        request = request.model_copy(update={
            "origin": request.destination, "destination": request.origin,
            "origin_level": request.destination_level, "destination_level": request.origin_level,
        })
    return request


def test_cues_are_ordered_bounded_and_t08_shaped(enriched_arms):
    for key, (route, _, _, cues) in enriched_arms.items():
        assert [c.cue_index for c in cues] == list(range(len(cues)))
        assert cues[0].cue_type == "start" and cues[0].distance_from_start_m == 0.0
        assert cues[-1].cue_type == "arrival"
        assert cues[-1].distance_from_start_m == pytest.approx(route.physical_distance_m)
        distances = [c.distance_from_start_m for c in cues]
        assert distances == sorted(distances), key
        assert all(c.cue_type in CUE_TYPES for c in cues)
        assert all(list(c.to_public()) == CUE_KEYS for c in cues)
        assert _types(cues).count("start") == _types(cues).count("arrival") == 1


def test_baseline_uses_only_start_turn_and_arrival(enriched_arms):
    for (case_id, arm), (route, _, _, cues) in enriched_arms.items():
        if route.mode == RoutingMode.STANDARD_2D:
            assert set(_types(cues)) <= {"start", "turn", "arrival"}, case_id
            assert all(c.elevation_change_m is None for c in cues)
            assert not any(w in c.instruction for c in cues for w in ("street level", "elevated", "stairs"))


def test_m4_cue_capabilities_pass_now(enriched_arms, scenario_cases):
    checked = []
    for case_id, case in scenario_cases.items():
        for check in case.checks:
            if check.stage != "M4":
                continue
            cues = enriched_arms[case_id, check.arm][3]
            actual = _types(cues) if check.metric == "cue_types" else vertical_entry_action(cues)
            passed, evidence = evaluate(check, actual)
            assert passed, (case_id, check.metric, actual, evidence)
            checked.append(case_id)
    assert sorted(checked) == ["S2A", "S2B", "S3", "S5", "S5"]


def test_entry_fires_at_the_start_of_the_climb(enriched_arms):
    for key, connector in ((("S2A", "elevation_aware"), "high-line:stairs:277945798"),
                           (("S2B", "elevated"), "high-line:stairs:261569305")):
        _, _, routed, cues = enriched_arms[key]
        (segment,) = [s for s in routed.segments if s.connector_id == connector]
        (transition,) = [t for t in routed.profile.connector_transitions if t.connector_id == connector]
        (entry,) = [c for c in cues if c.cue_type == "vertical_entry"]
        assert entry.distance_from_start_m == segment.start_distance_m == transition.entry_distance_m
        assert entry.segment_class == "stairs" and entry.elevation_change_m > 8.0 and " up " in entry.instruction
    s2a = [c for c in enriched_arms["S2A", "elevation_aware"][3] if c.cue_type == "vertical_entry"][0]
    assert s2a.elevation_change_m == pytest.approx(8.2) and "about 8.2 m" in s2a.instruction


def test_s2b_names_the_traversed_stairs_never_west_28th(enriched_arms):
    cues = enriched_arms["S2B", "elevated"][3]
    (entry,) = [c for c in cues if c.cue_type == "vertical_entry"]
    (exit_,) = [c for c in cues if c.cue_type == "vertical_exit"]
    assert "West 18th Street" in entry.instruction
    assert "West 26th Street" in exit_.instruction and "closure" in exit_.instruction
    assert exit_.elevation_change_m is None and "unknown" in exit_.instruction
    assert not any("28th" in c.instruction for c in cues)


def test_reversed_route_swaps_entry_and_exit(router, scenario_cases, graphs, data_dir, enriched_arms):
    forward = [c for c in enriched_arms["S2A", "elevation_aware"][3] if c.cue_type.startswith("vertical")]
    route = router.route(_route_request(scenario_cases["S2A"].request, reverse=True))
    _, _, cues = _enrich(route, graphs, data_dir)
    backward = [c for c in cues if c.cue_type.startswith("vertical")]
    assert _types(forward) == ["vertical_entry"] and _types(backward) == ["vertical_exit"]
    assert backward[0].segment_class == forward[0].segment_class == "stairs"
    assert backward[0].elevation_change_m == pytest.approx(-forward[0].elevation_change_m)
    assert " down " in backward[0].instruction and "street level" in backward[0].instruction
    assert "West 23rd Street" in backward[0].instruction and "West 23rd Street" in forward[0].instruction


def test_s5_lift_is_an_elevator_entry_with_no_invented_height(enriched_arms):
    _, statistics, _, cues = enriched_arms["S5", "route"]
    entry = next(c for c in cues if c.cue_type == "vertical_entry")
    assert entry.segment_class == "elevator" and entry.elevation_change_m is None
    assert "elevator" in entry.instruction and "stairs" not in entry.instruction
    assert not re.search(r"\d\s*m\b", entry.instruction)
    assert "availability" in entry.instruction and "wheelchair" in entry.instruction
    assert vertical_entry_action(cues) == "elevator"


@pytest.mark.parametrize("key", [("S3", "elevation_aware"), ("S6", "route")])
def test_bridge_cues_claim_no_height_over_the_tier4_span(enriched_arms, key):
    _, statistics, _, cues = enriched_arms[key]
    tier4 = [i for i in statistics.unknown_intervals if i.reason and "tier4" in i.reason]
    assert tier4
    for cue in cues:
        for interval in statistics.unknown_intervals:
            if cue.cue_type == "sustained_grade":
                assert not interval.start_distance_m <= cue.distance_from_start_m < interval.end_distance_m
    assert any("not available" in c.instruction for c in cues)
    exits = [c for c in cues if c.cue_type == "vertical_exit"]
    assert len(exits) == 1 and exits[0].elevation_change_m is not None and exits[0].elevation_change_m < 0


def test_dumbo_and_tillary_exits_carry_known_descents(enriched_arms):
    (dumbo,) = [c for c in enriched_arms["S3", "elevation_aware"][3] if c.cue_type == "vertical_exit"]
    assert dumbo.segment_class == "stairs" and dumbo.elevation_change_m == pytest.approx(-1.6)
    assert "Washington and Prospect" in dumbo.instruction
    (tillary,) = [c for c in enriched_arms["S6", "route"][3] if c.cue_type == "vertical_exit"]
    assert tillary.segment_class == "ramp" and tillary.elevation_change_m == pytest.approx(-5.4)
    assert "Tillary" in tillary.instruction and "wheelchair" in tillary.instruction


def test_long_corridors_do_not_spam_cues(enriched_arms):
    route, _, routed, cues = enriched_arms["S1", "elevation_aware"]
    assert len(route.edges) == 68 and len(cues) <= 6
    assert _types(cues).count("turn") == len(routed.turn_points)


def test_held_geometry_aware_cues_add_structure_context(enriched_arms):
    for case_id in ("S1", "S3"):
        baseline = enriched_arms[case_id, "baseline"][3]
        aware = enriched_arms[case_id, "elevation_aware"][3]
        same = [[e.edge_id for e in enriched_arms[case_id, arm][0].edges] for arm in ("baseline", "elevation_aware")]
        assert same[0] == same[1]
        aware_text = " ".join(c.instruction for c in aware)
        assert ("the High Line" if case_id == "S1" else "the Brooklyn Bridge promenade") in aware_text
        assert not any(c.cue_type.startswith("vertical") for c in baseline)
    assert {"vertical_entry", "vertical_exit"} <= set(_types(enriched_arms["S3", "elevation_aware"][3]))


def test_underpasses_announce_only_verified_structures(enriched_arms):
    cues = enriched_arms["S2B", "street"][3]
    (under,) = [c for c in cues if c.cue_type == "pass_under"]
    assert under.instruction == "Pass under the High Line." and under.segment_class == "underpass"
    assert not any(c.cue_type == "pass_under" for c in enriched_arms["S4B", "elevation_aware"][3])


@pytest.mark.parametrize(("key", "expected"), [
    (("S5", "route"), ("partial_elevation_profile", "unknown_connector_cost", "step_free_data_limited")),
    (("S6", "route"), ("partial_elevation_profile", "step_free_data_limited")),
    (("S4A", "elevation_aware"), ()),
    (("S2B", "street"), ()),
])
def test_warnings_use_the_locked_codes(enriched_arms, key, expected):
    route, statistics, _, _ = enriched_arms[key]
    assert route_warnings(route, statistics) == expected


def test_auto_level_ambiguity_warning(router, scenario_cases, graphs, data_dir):
    request = _route_request(scenario_cases["S2A"].request).model_copy(update={
        "origin_level": LevelHint.AUTO, "destination_level": LevelHint.AUTO})
    route = router.route(request)
    statistics, _, _ = _enrich(route, graphs, data_dir)
    ambiguous = route.diagnostics.origin_snap.ambiguity_detected or route.diagnostics.destination_snap.ambiguity_detected
    assert ambiguous and "auto_level_ambiguity" in route_warnings(route, statistics)


def test_zero_distance_trip_reports_start_and_arrival(router, scenario_cases, graphs, data_dir):
    fixture = scenario_cases["S4A"].request
    route = router.route(RouteRequest(site=fixture.site, origin=fixture.origin, destination=fixture.origin,
                                      mode=RoutingMode.ELEVATION_AWARE))
    _, routed, cues = _enrich(route, graphs, data_dir)
    assert _types(cues) == ["start", "arrival"]
    assert [c.distance_from_start_m for c in cues] == [0.0, 0.0] and cues[0].segment_class == "street"


def test_cues_are_deterministic(enriched_arms, graphs):
    for route, statistics, routed, cues in enriched_arms.values():
        assert build_cues(route, graphs[route.site], routed, statistics) == cues
    assert SiteId.HIGH_LINE in graphs
