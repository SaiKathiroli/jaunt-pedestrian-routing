"""M3-V03 and M3-V07 checks for the versioned structural walking-surface asset."""

import copy
import json
import socket

import pytest

from app.elevation.structural_anchors import (
    StructuralAnchorError, load_structural_anchors, project_to_way, way_length,
)
from app.models import ElevationConfidence, SegmentClass, SiteId, SurfaceKind

MIDSPAN_WAY = "375157261"
MIDSPAN_NODE = "1390643953"
CHELSEA_MARKET_WAYS = ("277885765", "277945776", "277951750")
REQUIRED = ("control_id", "site", "surface_identity", "position", "elevation_m", "range_m", "vertical_datum",
            "vertical_datum_verified", "source_ref", "confidence", "uncertainty_m", "method", "version")


@pytest.fixture(scope="module")
def asset_path(data_dir):
    return data_dir / "structural-anchors.json"


@pytest.fixture(scope="module")
def raw(asset_path):
    return json.loads(asset_path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def store(asset_path):
    return load_structural_anchors(asset_path)


def _write(tmp_path, payload):
    path = tmp_path / "anchors.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _first_control(payload, site):
    return next(c for c in payload["controls"] if c["site"] == site)


@pytest.mark.parametrize("site", list(SiteId))
def test_asset_binds_to_live_graphs_without_violations(store, graphs, site):
    graph = graphs[site]
    binding = store.asset.site_bindings[site]
    assert (binding.graph_version, binding.osm_snapshot_sha256) == (graph.graph_version, graph.metadata.snapshot.sha256)
    assert store.binding_matches(graph)
    assert store.validate_against_graph(graph) == []
    assert store.controls_for_site(site)


def test_every_control_carries_the_mandatory_attributes(raw, store):
    assert raw["model_version"] == store.asset.model_version and raw["units"] == "meters"
    assert raw["vertical_datum"] == "NAVD88"
    for control in raw["controls"]:
        assert set(REQUIRED) <= set(control)
    for control in store.controls:
        assert control.confidence == ElevationConfidence.STRUCTURAL_ANCHOR and control.method == "observed"
        assert control.vertical_datum == "NAVD88" and control.vertical_datum_verified
        assert control.surface_identity.segment_class in {"elevated-path", "bridge"}
        assert control.range_m[0] <= control.elevation_m <= control.range_m[1]
        assert control.uncertainty_m is not None and control.uncertainty_m >= 0.1
        assert control.version == store.asset.model_version
    sources = {s.source_ref: s for s in store.asset.sources}
    assert all(sources[c.source_ref].vertical_datum_verified for c in store.controls)
    assert all(len(a.sha256) == 64 for s in sources.values() for a in s.source_assets)


def test_controls_sit_on_elevated_surfaces_of_their_graph(store, graphs):
    for control in store.controls:
        annotation = graphs[control.site].way_annotations[control.osm_way_id]
        assert annotation.surface_kind == SurfaceKind.ELEVATED
        assert annotation.segment_class in {SegmentClass.ELEVATED_PATH, SegmentClass.BRIDGE}
        assert control.surface_identity.corridor_id == annotation.surface_id


def test_west_19th_street_deck_control_meets_m3_a01(store, graphs):
    control = store.control("hl_w19_lidar_c17")
    assert control.site == SiteId.HIGH_LINE and control.surface_identity.corridor_id == "high-line:deck"
    assert 10.8 <= control.elevation_m <= 11.8
    assert control.elevation_m == pytest.approx(11.31, abs=0.05)
    assert control.observation_offset_m <= 1.0
    height, used = store.walking_elevation_on_way(SiteId.HIGH_LINE, control.osm_way_id, control.way_station_m)
    assert (height, used) == (control.elevation_m, ("hl_w19_lidar_c17",))


def test_documented_spot_checks_reproduce(store):
    assert store.control("hl_w23_lidar_c17").elevation_m == pytest.approx(10.92, abs=0.05)
    dumbo = store.control("bb_dumbo_upper_lidar")
    assert dumbo.site == SiteId.BROOKLYN_BRIDGE and dumbo.elevation_m == pytest.approx(22.32, abs=0.05)


def test_chelsea_market_passage_keeps_deck_continuity(store, graphs):
    graph = graphs[SiteId.HIGH_LINE]
    for way in CHELSEA_MARKET_WAYS:
        intervals = store.unsupported_for_way(SiteId.HIGH_LINE, way)
        assert intervals, way
        assert not store.controls_for_way(SiteId.HIGH_LINE, way)
        for interval in intervals:
            assert interval.reason == "covered_passage"
            assert interval.surface_identity.segment_class == "elevated-path"
            assert interval.surface_identity.corridor_id == "high-line:deck"
            assert interval.interpolation == "bracketing_same_surface"
            assert interval.elevation_m is None and interval.confidence == "unknown"
            for control_id in interval.bracketing_control_ids:
                control = store.control(control_id)
                assert control.surface_identity.corridor_id == "high-line:deck"
                assert 8.0 <= control.elevation_m <= 13.0
        assert intervals[0].from_station_m == 0.0
        assert intervals[-1].to_station_m == pytest.approx(way_length(graph, way), abs=0.01)


def test_brooklyn_bridge_span_is_tier4_unsupported(store, graphs, raw):
    graph = graphs[SiteId.BROOKLYN_BRIDGE]
    assert raw["bridge_triage"]["tier"] == "4" and raw["bridge_triage"]["m3_a04"] == "null"
    assert not store.controls_for_way(SiteId.BROOKLYN_BRIDGE, MIDSPAN_WAY)
    (interval,) = store.unsupported_for_way(SiteId.BROOKLYN_BRIDGE, MIDSPAN_WAY)
    assert interval.reason == "tier4_unsupported_span" and interval.interpolation == "forbidden"
    assert interval.elevation_m is None and interval.confidence == "unknown"
    assert (interval.from_station_m, interval.to_station_m) == (0.0, pytest.approx(way_length(graph, MIDSPAN_WAY), abs=0.01))
    node = graph.nodes[MIDSPAN_NODE]
    station, offset = project_to_way(graph, MIDSPAN_WAY, node.as_lon_lat())
    assert offset < 0.01 and interval.from_station_m < station < interval.to_station_m
    assert store.walking_elevation_on_way(SiteId.BROOKLYN_BRIDGE, MIDSPAN_WAY, station) == (None, ())


@pytest.mark.parametrize("way", ["808611019", "40534362"])
def test_raised_promenade_approaches_carry_deck_controls(store, graphs, way):
    graph = graphs[SiteId.BROOKLYN_BRIDGE]
    assert graph.get_way_edges(way)[0].original_tags.get("embankment") == "yes"
    controls = store.controls_for_way(SiteId.BROOKLYN_BRIDGE, way)
    assert controls and all(c.surface_identity.corridor_id == "brooklyn-bridge:deck" for c in controls)


def test_promenade_controls_never_take_bare_earth_heights(store):
    deck = [c for c in store.controls_for_site(SiteId.BROOKLYN_BRIDGE)
            if c.surface_identity.corridor_id == "brooklyn-bridge:deck"]
    assert deck and min(c.elevation_m for c in deck) > 10.0


def test_unsupported_intervals_never_carry_point_heights(store):
    for interval in store.asset.unsupported_intervals:
        assert interval.elevation_m is None and interval.confidence == "unknown"
        if interval.interpolation == "bracketing_same_surface":
            assert interval.reason == "covered_passage" and None not in interval.bracketing_control_ids


def test_long_gaps_are_not_bridged_and_short_gaps_are(store):
    checked = {"short": False, "long": False}
    for (site, way), controls in store._by_way.items():
        for low, high in zip(controls, controls[1:]):
            gap = high.way_station_m - low.way_station_m
            middle = (low.way_station_m + high.way_station_m) / 2
            height, used = store.walking_elevation_on_way(site, way, middle)
            if gap <= store.asset.max_bracketing_gap_m and not checked["short"]:
                assert used == (low.control_id, high.control_id)
                assert height == pytest.approx((low.elevation_m + high.elevation_m) / 2)
                checked["short"] = True
            bracketed = any(i.interpolation == "bracketing_same_surface" for i in store.unsupported_for_way(site, way)
                            if i.from_station_m < high.way_station_m and i.to_station_m > low.way_station_m)
            if gap > store.asset.max_bracketing_gap_m and not bracketed and not checked["long"]:
                assert (height, used) == (None, ())
                checked["long"] = True
    assert checked["short"]


@pytest.mark.parametrize("segment_class", ["street", "underpass"])
def test_wrong_surface_class_is_rejected_at_load(raw, tmp_path, segment_class):
    payload = copy.deepcopy(raw)
    _first_control(payload, "high-line")["surface_identity"]["segment_class"] = segment_class
    with pytest.raises(StructuralAnchorError):
        load_structural_anchors(_write(tmp_path, payload))


def test_anchor_on_a_ground_street_way_is_rejected_against_the_graph(raw, graphs, tmp_path):
    graph = graphs[SiteId.HIGH_LINE]
    street = next(i for i, a in graph.way_annotations.items()
                  if a.segment_class == SegmentClass.STREET and graph.get_way_edges(i))
    payload = copy.deepcopy(raw)
    _first_control(payload, "high-line")["surface_identity"]["osm_way_id"] = street
    problems = load_structural_anchors(_write(tmp_path, payload)).validate_against_graph(graph)
    assert any(street in p and "not an elevated walking surface" in p for p in problems)


@pytest.mark.parametrize("field, value", [("vertical_datum", "MHW"), ("vertical_datum_verified", False)])
def test_incompatible_or_unverified_datum_is_rejected(raw, tmp_path, field, value):
    payload = copy.deepcopy(raw)
    _first_control(payload, "brooklyn-bridge")[field] = value
    with pytest.raises(StructuralAnchorError):
        load_structural_anchors(_write(tmp_path, payload))


def test_terrain_confidence_and_fabricated_bounded_points_are_rejected(raw, tmp_path):
    payload = copy.deepcopy(raw)
    _first_control(payload, "high-line")["confidence"] = "terrain"
    with pytest.raises(StructuralAnchorError):
        load_structural_anchors(_write(tmp_path, payload))
    payload = copy.deepcopy(raw)
    control = _first_control(payload, "high-line")
    control.update(confidence="bounded_estimate", method="bounded_estimate")
    with pytest.raises(StructuralAnchorError):
        load_structural_anchors(_write(tmp_path, payload))
    control.update(elevation_m=None, range_m=[40.0, 46.0])
    assert load_structural_anchors(_write(tmp_path, payload)).control(control["control_id"]).elevation_m is None


def test_tier4_interval_cannot_permit_interpolation(raw, tmp_path):
    payload = copy.deepcopy(raw)
    interval = next(i for i in payload["unsupported_intervals"] if i["reason"] == "tier4_unsupported_span")
    interval["interpolation"] = "bracketing_same_surface"
    with pytest.raises(StructuralAnchorError):
        load_structural_anchors(_write(tmp_path, payload))


def test_stale_binding_degrades_instead_of_raising(raw, graphs, tmp_path):
    payload = copy.deepcopy(raw)
    payload["site_bindings"]["brooklyn-bridge"]["graph_version"] = "0" * 64
    store = load_structural_anchors(_write(tmp_path, payload))
    graph = graphs[SiteId.BROOKLYN_BRIDGE]
    assert not store.binding_matches(graph)
    assert store.validate_against_graph(graph) == ["brooklyn-bridge: asset is bound to a different graph version or OSM snapshot"]
    assert store.binding_matches(graphs[SiteId.HIGH_LINE])


def test_asset_is_geographic_not_per_fixture(raw):
    text = json.dumps(raw)
    for fixture in ("S1", "S2", "S3", "S4", "S5", "S6"):
        assert f'"{fixture}' not in text


def test_loading_and_lookup_need_no_network(asset_path, monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("structural anchor access attempted to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    store = load_structural_anchors(asset_path)
    control = store.control("hl_w19_lidar_c17")
    assert store.walking_elevation_on_way(control.site, control.osm_way_id, control.way_station_m)[0] is not None
