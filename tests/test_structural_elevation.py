"""M3-V03 and M3-V07: the runtime surface evaluator keeps terrain, decks and gaps apart."""

import copy
import json

import pytest

from app.elevation import (
    ElevationContext, build_elevation_profile, compute_statistics, load_elevation_contexts, load_structural_anchors,
    load_terrain_input,
)
from app.elevation.structural_anchors import project_to_way, station_coordinate, way_length
from app.models import ElevationConfidence, LevelHint, RouteRequest, RoutingMode, SiteId

W19_EDGE = "high-line:350563861:18:r"
CHELSEA_MARKET_WAYS = ("277885765", "277945776", "277951750")
FORBIDDEN_PASSAGES = ("304580881", "975459587", "1234760704")
MIDSPAN_WAY, MIDSPAN_NODE = "375157261", "1390643953"


@pytest.fixture(scope="module")
def contexts(graphs, data_dir):
    return load_elevation_contexts(graphs, data_dir)


def _structural_at_mid(context, way):
    station = way_length(context.graph, way) / 2
    corridor = context.graph.way_annotations[way].surface_id
    return context.structural(way, station, corridor)


def test_contexts_bind_both_assets_for_both_sites(contexts):
    for site, context in contexts.items():
        assert context.elevation_status == "available" and context.asset_notes == []
        assert context.vertical_datum_verified
        assert context.terrain_ref.startswith(f"terrain-cache-{site.value}@")


def test_overlapping_coordinates_keep_deck_and_terrain_apart(contexts):
    context = contexts[SiteId.HIGH_LINE]
    anchors = context.anchors
    control = anchors.control("hl_w19_lidar_c17")
    deck = context.graph.edges[W19_EDGE]
    coord = station_coordinate(context.graph, control.osm_way_id, control.way_station_m)
    located = [f for f in (i / 1000 for i in range(1001))
               if abs(context.way_station(W19_EDGE, f)[1] - control.way_station_m) < 0.02]
    walking = context.walking(deck, coord, located[0])
    terrain = context.ground(coord)
    assert walking.confidence == ElevationConfidence.STRUCTURAL_ANCHOR and 10.8 <= walking.elevation_m <= 11.8
    assert terrain.confidence == ElevationConfidence.TERRAIN and 1.7 <= terrain.elevation_m <= 2.7
    assert walking.elevation_m - terrain.elevation_m > 8.0


def test_ground_edges_ignore_overhead_structural_controls(contexts):
    context = contexts[SiteId.HIGH_LINE]
    street = context.graph.edges["high-line:22914182:1:f"]
    point = station_coordinate(context.graph, "350563861", context.anchors.control("hl_w19_lidar_c17").way_station_m)
    reading = context.walking(street, point, 0.5)
    assert reading.confidence == ElevationConfidence.TERRAIN and reading.elevation_m < 5.0


@pytest.mark.parametrize("way", CHELSEA_MARKET_WAYS)
def test_chelsea_market_passages_bracket_on_the_deck(contexts, way):
    reading = _structural_at_mid(contexts[SiteId.HIGH_LINE], way)
    assert reading.confidence == ElevationConfidence.STRUCTURAL_ANCHOR
    assert 9.5 <= reading.elevation_m <= 12.5
    assert len(reading.control_ids) == 2 and ".." in reading.source_ref


@pytest.mark.parametrize("way", FORBIDDEN_PASSAGES)
def test_forbidden_passages_stay_null(contexts, way):
    reading = _structural_at_mid(contexts[SiteId.HIGH_LINE], way)
    assert reading.elevation_m is None and reading.confidence == ElevationConfidence.UNKNOWN
    assert reading.gap_policy == "forbidden"


def test_brooklyn_bridge_tier4_span_is_null_never_terrain(contexts):
    context = contexts[SiteId.BROOKLYN_BRIDGE]
    node = context.graph.nodes[MIDSPAN_NODE]
    station, _ = project_to_way(context.graph, MIDSPAN_WAY, node.as_lon_lat())
    reading = context.structural(MIDSPAN_WAY, station, "brooklyn-bridge:deck")
    assert reading.elevation_m is None and reading.confidence == ElevationConfidence.UNKNOWN
    assert reading.gap_policy == "forbidden" and reading.source_ref.startswith("brooklyn-bridge:375157261:")
    assert context.ground(node).elevation_m == pytest.approx(-1.62, abs=0.01)
    for f in (0.0, 0.25, 0.5, 0.75, 1.0):
        edge = context.graph.edges["brooklyn-bridge:375157261:1:f"]
        assert context.walking(edge, node, f).elevation_m is None


def test_supported_bridge_controls_and_dumbo_return_heights(contexts):
    context = contexts[SiteId.BROOKLYN_BRIDGE]
    dumbo = context.anchors.control("bb_dumbo_upper_lidar")
    reading = context.structural(dumbo.osm_way_id, dumbo.way_station_m, dumbo.surface_identity.corridor_id)
    assert reading.elevation_m == pytest.approx(22.32, abs=0.01) and reading.source_ref == "bb_dumbo_upper_lidar"
    approach = _structural_at_mid(context, "808611022")
    assert approach.confidence == ElevationConfidence.STRUCTURAL_ANCHOR and approach.elevation_m > 10.0


def test_below_ground_lift_landing_has_no_terrain_substitute(contexts):
    context = contexts[SiteId.HIGH_LINE]
    lift = context.graph.connectors["high-line:elevator:2823300832"]
    lower = context.landing("2823300832:ground", lift)
    assert lower.elevation_m is None and "below_ground" in lower.note
    upper = context.landing("2823300832:elevated", lift)
    assert upper.elevation_m is None or 9.0 <= upper.elevation_m <= 13.0


@pytest.mark.parametrize(("site", "origin_control", "destination_control"), [
    ("high-line", "high-line:1169896439:10.0", "high-line:1501251547:100.0"),
    ("brooklyn-bridge", "brooklyn-bridge:808611022:100.0", "brooklyn-bridge:439842790:100.0"),
])
def test_arbitrary_non_preset_deck_routes_profile_from_the_asset(router, contexts, site, origin_control,
                                                                 destination_control):
    anchors = contexts[SiteId(site)].anchors
    a, b = anchors.control(origin_control), anchors.control(destination_control)
    request = RouteRequest(
        site=site, origin={"lat": a.position.lat, "lon": a.position.lon},
        destination={"lat": b.position.lat, "lon": b.position.lon}, mode=RoutingMode.ELEVATION_AWARE,
        origin_level=LevelHint.ELEVATED, destination_level=LevelHint.ELEVATED,
    )
    route = router.route(request)
    profile = build_elevation_profile(route, contexts[SiteId(site)])
    structural = [s for s in profile.samples if s.confidence == ElevationConfidence.STRUCTURAL_ANCHOR]
    assert len(structural) >= len(profile.samples) // 2
    assert profile.samples[0].elevation_m == pytest.approx(a.elevation_m, abs=0.05)
    assert profile.samples[-1].elevation_m == pytest.approx(b.elevation_m, abs=0.05)


def test_missing_assets_degrade_to_nulls_without_raising(router, graphs, scenario_cases):
    route = router.compare(scenario_cases["S1"].request).routes["elevation_aware"]
    context = ElevationContext(graphs[SiteId.HIGH_LINE])
    assert context.elevation_status == "unavailable" and not context.vertical_datum_verified
    profile = build_elevation_profile(route, context)
    stats = compute_statistics(profile)
    assert all(s.elevation_m is None and s.ground_dtm_m is None for s in profile.samples)
    assert not stats.profile_complete and stats.total_ascent_m is None and stats.min_elevation_m is None
    assert stats.elevation_datum is None and "partial_elevation_profile" in stats.warnings


def test_stale_assets_are_ignored_for_that_site(router, graphs, scenario_cases, data_dir, tmp_path):
    payload = json.loads((data_dir / "structural-anchors.json").read_text(encoding="utf-8"))
    stale = copy.deepcopy(payload)
    stale["site_bindings"]["high-line"]["graph_version"] = "0" * 64
    path = tmp_path / "anchors.json"
    path.write_text(json.dumps(stale), encoding="utf-8")
    anchors = load_structural_anchors(path)
    terrain = load_terrain_input(data_dir / "terrain-cache-high-line.json")
    context = ElevationContext(graphs[SiteId.HIGH_LINE], terrain, anchors)
    assert context.anchors is None and context.elevation_status == "partial" and context.asset_notes
    wrong_site = ElevationContext(graphs[SiteId.HIGH_LINE], load_terrain_input(data_dir / "terrain-cache-brooklyn-bridge.json"))
    assert wrong_site.terrain is None
    route = router.compare(scenario_cases["S1"].request).routes["elevation_aware"]
    profile = build_elevation_profile(route, context)
    assert all(s.elevation_m is None for s in profile.samples)
    assert all(s.ground_dtm_m is not None for s in profile.samples)
    assert profile.elevation_status == "partial" and profile.notes
