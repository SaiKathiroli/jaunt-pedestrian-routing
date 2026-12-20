"""M3-V04 to M3-V07: profiles, connectors, statistics and the five pinned M3 assertions."""

import json
import socket

import pytest

from app.elevation import (
    FUSION_MODEL, TERRAIN_MODEL, ElevationProfile, ProfileSample, build_elevation_profile,
    compare_models_on_held_geometry, compute_statistics, load_elevation_contexts, sample_profile_at_chainage,
    summarize_profile_slice,
)
from app.elevation.profile import MAX_SAMPLE_SPACING_M
from app.models import (
    CompareRequest, ElevationConfidence, LevelHint, RouteRequest, RoutingMode, SegmentClass, SiteId,
)
from m2_acceptance import evaluate

W19_CHAINAGE, MIDSPAN_CHAINAGE = 674.37, 971.18
LIFT = "high-line:elevator:2823300832"


@pytest.fixture(scope="module")
def contexts(graphs, data_dir):
    return load_elevation_contexts(graphs, data_dir)


@pytest.fixture(scope="module")
def arms(router, scenario_cases, contexts):
    """Every fixture arm with its route, profile and statistics."""
    out = {}
    for case_id, case in scenario_cases.items():
        if isinstance(case.request, RouteRequest):
            routes = {"route": router.route(case.request)}
        else:
            routes = dict(router.compare(case.request).routes)
        for arm, route in routes.items():
            profile = build_elevation_profile(route, contexts[route.site])
            out[case_id, arm] = (route, profile, compute_statistics(profile))
    return out


def _synthetic(points, *, model=FUSION_MODEL, transitions=()):
    """Profile from (distance, height, confidence, step) tuples."""
    samples = []
    for d, h, confidence, step in points:
        samples.append(ProfileSample(
            distance_m=float(d), edge_index=0, segment_index=0, lat=40.75, lon=-74.0,
            elevation_m=None if h is None else float(h), ground_dtm_m=None,
            confidence=ElevationConfidence.UNKNOWN if h is None else confidence, step=step,
        ))
    return ElevationProfile(
        site="high-line", graph_version="synthetic", mode=RoutingMode.ELEVATION_AWARE, elevation_model=model,
        elevation_status="available", vertical_datum_verified=True, route_distance_m=samples[-1].distance_m,
        samples=tuple(samples), connector_transitions=transitions,
    )


def _deck(points):
    return _synthetic([(d, h, ElevationConfidence.STRUCTURAL_ANCHOR, "surface") for d, h in points])


# ------------------------------------------------------------------ geometry alignment

def test_every_arm_profile_follows_its_route(arms):
    assert len(arms) == 14
    for (case_id, arm), (route, profile, _) in arms.items():
        samples = profile.samples
        assert samples[0].distance_m == 0.0, case_id
        assert samples[-1].distance_m == pytest.approx(route.physical_distance_m, abs=1e-3), case_id
        assert (samples[0].lon, samples[0].lat) == route.coordinates[0].as_lon_lat()
        assert (samples[-1].lon, samples[-1].lat) == route.coordinates[-1].as_lon_lat()
        steps = [b.distance_m - a.distance_m for a, b in zip(samples, samples[1:])]
        assert min(steps) >= 0.0 and max(steps) <= MAX_SAMPLE_SPACING_M + 1e-6, (case_id, arm)
        assert {s.edge_index for s in samples} == set(range(len(route.edges))), (case_id, arm)
        assert profile.elevation_model == (TERRAIN_MODEL if route.mode == RoutingMode.STANDARD_2D else FUSION_MODEL)


def test_coincident_route_has_one_sample(router, contexts, scenario_cases):
    fixture = scenario_cases["S4A"].request
    request = RouteRequest(site=fixture.site, origin=fixture.origin, destination=fixture.origin,
                           mode=RoutingMode.ELEVATION_AWARE)
    route = router.route(request)
    profile = build_elevation_profile(route, contexts[route.site])
    (sample,) = profile.samples
    assert sample.distance_m == 0.0 and sample.grade_pct is None and sample.segment_index is None
    assert sample.confidence == ElevationConfidence.TERRAIN and compute_statistics(profile).profile_complete


def test_partial_edges_sample_their_sliced_geometry(arms, router, contexts, graphs):
    route, profile, _ = arms["S2A", "elevation_aware"]
    first = route.edges[0]
    assert first.is_partial_edge and first.start_fraction > 0
    head = [s for s in profile.samples if s.edge_index == 0]
    assert (head[0].lon, head[0].lat) == route.diagnostics.origin_snap.snapped_coord.as_lon_lat()
    assert head[-1].distance_m == pytest.approx(first.physical_length_m, abs=1e-9)
    edge = graphs[SiteId.HIGH_LINE].edges["high-line:350563861:18:r"]
    (x0, y0), (x1, y1) = edge.geometry_lonlat

    def at(t):
        return {"lon": x0 + t * (x1 - x0), "lat": y0 + t * (y1 - y0)}

    request = RouteRequest(site="high-line", origin=at(0.25), destination=at(0.75), mode=RoutingMode.ELEVATION_AWARE,
                           origin_level=LevelHint.ELEVATED, destination_level=LevelHint.ELEVATED)
    same_edge = router.route(request)
    sliced = build_elevation_profile(same_edge, contexts[SiteId.HIGH_LINE])
    assert len(same_edge.edges) == 1 and same_edge.edges[0].is_partial_edge
    assert sliced.samples[-1].distance_m == pytest.approx(0.5 * edge.length_m, abs=1e-3)
    assert (sliced.samples[0].lon, sliced.samples[0].lat) == same_edge.coordinates[0].as_lon_lat()
    assert {s.confidence for s in sliced.samples} == {ElevationConfidence.STRUCTURAL_ANCHOR}
    assert all(s.edge_index == 0 for s in sliced.samples)


# ------------------------------------------------------------------ pinned M3 assertions

def _metric(arms, case_id, arm, metric):
    _, profile, _ = arms[case_id, arm]
    if metric in {"w19_elevation_m", "w19_terrain_elevation_m"}:
        return sample_profile_at_chainage(profile, W19_CHAINAGE).elevation_m
    if metric in {"brooklyn_midspan_terrain_elevation_m", "brooklyn_midspan_walking_elevation_m"}:
        return sample_profile_at_chainage(profile, MIDSPAN_CHAINAGE).elevation_m
    if metric == "elevator_grade_pct":
        (lift,) = [t for t in profile.connector_transitions if t.connector_id == LIFT]
        samples = [s for s in profile.samples if s.edge_index == lift.edge_indexes[0]]
        assert all(s.grade_pct is None for s in samples)
        return lift.grade_pct
    raise KeyError(metric)


def test_all_five_pinned_m3_assertions_pass(arms, scenario_cases):
    evaluated = []
    for case_id, case in scenario_cases.items():
        for check in case.checks:
            if check.stage == "M3":
                actual = _metric(arms, case_id, check.arm, check.metric)
                passed, evidence = evaluate(check, actual)
                assert passed, (case_id, check.metric, actual, evidence)
                evaluated.append(check.metric)
    assert sorted(evaluated) == sorted([
        "w19_elevation_m", "w19_terrain_elevation_m", "brooklyn_midspan_terrain_elevation_m",
        "brooklyn_midspan_walking_elevation_m", "elevator_grade_pct",
    ])


def test_witnesses_have_exact_samples_and_sources(arms):
    w19 = sample_profile_at_chainage(arms["S1", "elevation_aware"][1], W19_CHAINAGE)
    assert not w19.interpolated and w19.source_ref == "hl_w19_lidar_c17" and w19.elevation_m == pytest.approx(11.309)
    midspan = sample_profile_at_chainage(arms["S3", "elevation_aware"][1], MIDSPAN_CHAINAGE)
    assert not midspan.interpolated and midspan.elevation_m is None
    assert midspan.confidence == ElevationConfidence.UNKNOWN and midspan.ground_dtm_m == pytest.approx(-1.62, abs=0.01)


def test_held_geometry_contrasts_terrain_and_deck(arms, contexts):
    route = arms["S1", "elevation_aware"][0]
    terrain, fusion = compare_models_on_held_geometry(route, contexts[SiteId.HIGH_LINE])
    assert [(s.distance_m, s.lat, s.lon) for s in terrain.samples] == [(s.distance_m, s.lat, s.lon) for s in fusion.samples]
    assert all(a.ground_dtm_m == b.ground_dtm_m for a, b in zip(terrain.samples, fusion.samples))
    a = sample_profile_at_chainage(terrain, W19_CHAINAGE)
    b = sample_profile_at_chainage(fusion, W19_CHAINAGE)
    assert a.elevation_m == a.ground_dtm_m == b.ground_dtm_m
    assert b.elevation_m - a.elevation_m == pytest.approx(9.6, abs=0.2)


# ------------------------------------------------------------------ fixture behaviour

def test_s1_aware_profile_stays_on_the_deck(arms):
    _, profile, stats = arms["S1", "elevation_aware"]
    known = [s for s in profile.samples if s.elevation_m is not None]
    assert all(s.confidence == ElevationConfidence.STRUCTURAL_ANCHOR for s in known)
    assert 9.5 <= stats.min_elevation_m and stats.max_elevation_m <= 13.5
    assert stats.discontinuity_count == 0 and not profile.connector_transitions


def test_s3_bridge_profile_is_honestly_partial(arms):
    _, aware, stats = arms["S3", "elevation_aware"]
    assert not stats.profile_complete and stats.total_ascent_m is None and stats.total_descent_m is None
    assert "partial_elevation_profile" in stats.warnings and stats.profile_covered_distance_m > 0
    deck = [s for s in aware.samples if s.confidence == ElevationConfidence.STRUCTURAL_ANCHOR]
    assert deck and min(s.elevation_m for s in deck) > 10.0
    assert any(i.reason and "tier4" in i.reason for i in stats.unknown_intervals)
    (dumbo,) = [t for t in aware.connector_transitions if t.connector_type == SegmentClass.STAIRS]
    assert dumbo.elevation_entry_m == pytest.approx(22.324) and dumbo.elevation_delta_m < 0
    _, baseline, base_stats = arms["S3", "baseline"]
    assert base_stats.profile_complete and base_stats.min_elevation_m == pytest.approx(-1.62, abs=0.01)
    assert all(s.confidence == ElevationConfidence.TERRAIN for s in baseline.samples)


@pytest.mark.parametrize("key", [("S4A", "baseline"), ("S4A", "elevation_aware"), ("S4B", "baseline"),
                                 ("S4B", "elevation_aware"), ("S2B", "street")])
def test_ground_routes_are_complete_terrain_profiles(arms, key):
    _, profile, stats = arms[key]
    assert stats.profile_complete and stats.total_ascent_m is not None and stats.total_descent_m is not None
    assert all(s.confidence == ElevationConfidence.TERRAIN for s in profile.samples)
    assert stats.profile_covered_distance_m == pytest.approx(profile.route_distance_m)


def test_s2a_stairs_climb_from_terrain_to_deck(arms):
    _, profile, _ = arms["S2A", "elevation_aware"]
    (stairs,) = profile.connector_transitions
    assert stairs.connector_id == "high-line:stairs:277945798" and stairs.is_known
    assert stairs.elevation_entry_m < 4.0 and stairs.elevation_exit_m == pytest.approx(10.913)
    inside = [s for s in profile.samples if stairs.entry_distance_m < s.distance_m < stairs.exit_distance_m]
    assert inside and all(s.confidence == ElevationConfidence.CONNECTOR_INFERRED for s in inside)
    heights = [s.elevation_m for s in inside]
    assert heights == sorted(heights)
    _, baseline, _ = arms["S2A", "baseline"]
    (flat,) = baseline.connector_transitions
    base_inside = [s for s in baseline.samples if flat.entry_distance_m < s.distance_m < flat.exit_distance_m]
    assert all(s.confidence == ElevationConfidence.TERRAIN and s.elevation_m == s.ground_dtm_m for s in base_inside)


def test_unknown_connector_landing_stays_null(arms):
    _, profile, stats = arms["S2B", "elevated"]
    unknown = [t for t in profile.connector_transitions if not t.is_known]
    assert [t.connector_id for t in unknown] == ["high-line:stairs:469001908"]
    assert unknown[0].elevation_delta_m is None and unknown[0].grade_pct is None
    assert stats.unknown_vertical_transitions_count == 1
    assert set(stats.warnings) == {"partial_elevation_profile", "unknown_connector_cost"}
    inside = [s for s in profile.samples if unknown[0].entry_distance_m < s.distance_m < unknown[0].exit_distance_m]
    assert all(s.elevation_m is None for s in inside)


def test_point_lift_has_two_samples_at_one_distance_and_null_grade(arms):
    route, profile, stats = arms["S5", "route"]
    (lift,) = profile.connector_transitions
    assert lift.connector_id == LIFT and lift.horizontal_run_m == 0.0 and lift.grade_pct is None
    at = [s for s in profile.samples if s.distance_m == pytest.approx(lift.entry_distance_m)]
    assert len(at) >= 2 and at[-1].step == "lift_exit" and all(s.grade_pct is None for s in at[1:])
    assert not lift.is_known and stats.unknown_vertical_transitions_count == 1
    assert route.edges[lift.edge_indexes[0]].physical_length_m == 0.0


def test_s5_chelsea_market_end_is_bracketed(arms):
    _, profile, _ = arms["S5", "route"]
    tail = [s for s in profile.samples if s.distance_m > 140.0]
    assert tail and all(s.confidence == ElevationConfidence.STRUCTURAL_ANCHOR and 9.5 <= s.elevation_m <= 12.5
                        for s in tail)


# ------------------------------------------------------------------ reversal

def _reverse(router, request):
    return router.route(RouteRequest(
        site=request.site, origin=request.destination, destination=request.origin,
        origin_level=request.destination_level, destination_level=request.origin_level, step_free=request.step_free,
        mode=RoutingMode.ELEVATION_AWARE,
    ))


@pytest.mark.parametrize(("case_id", "connector_id"), [
    ("S2A", "high-line:stairs:277945798"), ("S6", "brooklyn-bridge:ramp:46177118"),
])
def test_connectors_reverse_exactly(router, scenario_cases, arms, contexts, case_id, connector_id):
    arm = "route" if (case_id, "route") in arms else "elevation_aware"
    forward_route, forward, _ = arms[case_id, arm]
    request = scenario_cases[case_id].request
    if isinstance(request, CompareRequest):
        request = RouteRequest(site=request.site, origin=request.origin, destination=request.destination,
                               origin_level=request.origin_level, destination_level=request.destination_level,
                               step_free=request.step_free, mode=RoutingMode.ELEVATION_AWARE)
    backward = build_elevation_profile(_reverse(router, request), contexts[forward_route.site])
    (ahead,) = [t for t in forward.connector_transitions if t.connector_id == connector_id]
    (back,) = [t for t in backward.connector_transitions if t.connector_id == connector_id]
    assert ahead.is_known and back.is_known
    assert back.elevation_delta_m == pytest.approx(-ahead.elevation_delta_m, abs=1e-6)
    assert back.horizontal_run_m == pytest.approx(ahead.horizontal_run_m, abs=1e-6)
    assert (back.elevation_entry_m, back.elevation_exit_m) == pytest.approx((ahead.elevation_exit_m, ahead.elevation_entry_m))

    def interior(profile, transition):
        return [s.elevation_m for s in profile.samples
                if transition.entry_distance_m < s.distance_m < transition.exit_distance_m]

    assert interior(backward, back)[::-1] == pytest.approx(interior(forward, ahead), abs=1e-6)


# ------------------------------------------------------------------ synthetic statistics

def test_null_gap_never_invents_ascent():
    stats = compute_statistics(_deck([(0, 5), (10, 8), (20, None), (30, 20), (40, 17)]))
    assert stats.known_ascent_m == pytest.approx(3.0) and stats.known_descent_m == pytest.approx(3.0)
    assert not stats.profile_complete and stats.total_ascent_m is None and stats.total_descent_m is None
    assert (stats.min_elevation_m, stats.max_elevation_m) == (5.0, 20.0)
    assert stats.profile_covered_distance_m == pytest.approx(20.0)
    (gap,) = stats.unknown_intervals
    assert (gap.start_distance_m, gap.end_distance_m) == (10.0, 30.0)


def test_complete_profile_totals_and_reversal():
    points = [(0, 10), (10, 12), (20, 11), (30, 15)]
    forward = compute_statistics(_deck(points))
    backward = compute_statistics(_deck([(30 - d, h) for d, h in reversed(points)]))
    assert forward.profile_complete and forward.total_ascent_m == 6.0 and forward.total_descent_m == 1.0
    assert (backward.total_ascent_m, backward.total_descent_m) == (forward.total_descent_m, forward.total_ascent_m)
    assert forward.total_ascent_m - forward.total_descent_m == pytest.approx(15 - 10)


def test_flat_profile_has_zero_ascent_and_grade():
    profile = _deck([(0, 4), (5, 4), (10, 4)])
    stats = compute_statistics(profile)
    assert (stats.total_ascent_m, stats.total_descent_m) == (0.0, 0.0)
    assert summarize_profile_slice(profile.samples).avg_grade_pct == 0.0


def test_zero_run_lift_gain_counts_with_null_grade():
    profile = _synthetic([
        (0, 2, ElevationConfidence.TERRAIN, "surface"), (5, 2, ElevationConfidence.TERRAIN, "surface"),
        (5, 11, ElevationConfidence.STRUCTURAL_ANCHOR, "lift_exit"), (10, 11, ElevationConfidence.STRUCTURAL_ANCHOR, "surface"),
    ])
    stats = compute_statistics(profile)
    assert stats.profile_complete and stats.total_ascent_m == 9.0 and stats.total_descent_m == 0.0
    assert summarize_profile_slice(profile.samples[1:3]).avg_grade_pct is None


def test_non_connector_jump_is_a_discontinuity_not_ascent():
    profile = _synthetic([
        (0, 2, ElevationConfidence.TERRAIN, "surface"), (5, 2, ElevationConfidence.TERRAIN, "surface"),
        (5, 11, ElevationConfidence.STRUCTURAL_ANCHOR, "discontinuity"), (10, 11, ElevationConfidence.STRUCTURAL_ANCHOR, "surface"),
    ])
    stats = compute_statistics(profile)
    assert stats.discontinuity_count == 1 and stats.known_ascent_m == 0.0
    assert not stats.profile_complete and stats.total_ascent_m is None


def test_terrain_hysteresis_suppresses_small_reversals_and_keeps_net_change():
    wiggle = [(0, 5.0), (5, 5.2), (10, 5.0), (15, 5.25), (20, 5.1)]
    profile = _synthetic([(d, h, ElevationConfidence.TERRAIN, "surface") for d, h in wiggle], model=TERRAIN_MODEL)
    stats = compute_statistics(profile)
    assert stats.total_ascent_m == 0.1 and stats.total_descent_m == 0.0
    deck = compute_statistics(_deck(wiggle))
    assert deck.total_ascent_m == pytest.approx(0.45) and deck.total_descent_m == pytest.approx(0.35)


def test_grades_are_finite_and_null_where_undefined(arms):
    for _, profile, _ in arms.values():
        for low, high in zip(profile.samples, profile.samples[1:]):
            if high.distance_m - low.distance_m <= 1e-6 or None in (low.elevation_m, high.elevation_m):
                assert high.grade_pct is None
            else:
                expected = 100 * (high.elevation_m - low.elevation_m) / (high.distance_m - low.distance_m)
                assert high.grade_pct == pytest.approx(expected, abs=0.006)
        assert profile.samples[0].grade_pct is None


def test_slice_summary_matches_segment_contract():
    profile = _deck([(0, 10), (10, 12), (20, 11)])
    summary = summarize_profile_slice(profile.samples)
    assert (summary.elevation_start_m, summary.elevation_end_m, summary.distance_m) == (10.0, 11.0, 20.0)
    assert (summary.ascent_m, summary.descent_m, summary.avg_grade_pct) == (2.0, 1.0, 5.0)
    partial = summarize_profile_slice(_deck([(0, 10), (10, None), (20, 11)]).samples)
    assert partial.ascent_m is None and partial.avg_grade_pct == 5.0


def test_segment_indexes_remap_without_mutation(arms):
    route, profile, _ = arms["S2A", "elevation_aware"]
    mapping = {i: 0 if i < 18 else 1 for i in range(len(route.edges))}
    remapped = profile.remap_segment_indices(mapping)
    assert {s.segment_index for s in remapped.samples} == {0, 1}
    assert [s.edge_index for s in remapped.samples] == [s.edge_index for s in profile.samples]
    assert {s.segment_index for s in profile.samples} == set(range(len(route.edges)))


# ------------------------------------------------------------------ safety

def test_public_profile_is_t08_shaped_and_json_safe(arms):
    keys = ["distance_m", "segment_index", "elevation_m", "ground_dtm_m", "grade_pct", "confidence", "source_ref", "range_m"]
    for _, profile, stats in arms.values():
        public = profile.to_public()
        assert all(list(row) == keys for row in public)
        json.dumps(public, allow_nan=False)
        json.dumps(stats.to_summary_fields(), allow_nan=False)
        assert {row["confidence"] for row in public} <= {c.value for c in ElevationConfidence}


def test_profiles_are_deterministic_offline_and_leave_the_graph_untouched(router, arms, contexts, graphs, monkeypatch):
    before = {site: [(e.edge_id, e.vertical_delta_m, e.grade_pct) for e in g.edges.values()] for site, g in graphs.items()}

    def blocked(*args, **kwargs):
        pytest.fail("profile generation attempted to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    for (route, profile, stats) in arms.values():
        again = build_elevation_profile(route, contexts[route.site])
        assert again.model_dump_json() == profile.model_dump_json()
        assert compute_statistics(again) == stats
    after = {site: [(e.edge_id, e.vertical_delta_m, e.grade_pct) for e in g.edges.values()] for site, g in graphs.items()}
    assert after == before


def test_profile_rejects_routes_from_another_graph(arms, contexts):
    route = arms["S1", "baseline"][0]
    with pytest.raises(ValueError):
        build_elevation_profile(route, contexts[SiteId.BROOKLYN_BRIDGE])
