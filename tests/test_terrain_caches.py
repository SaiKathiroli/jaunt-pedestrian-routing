"""M3-V02 and M3-V07 checks for the committed offline terrain caches."""

from hashlib import sha256
import json
import socket

import pytest

from app.elevation import load_terrain_input
from app.models import Coordinate, ElevationConfidence, SiteId

SAMPLES_SHA256 = "8e27d49dcdc035c274ff127ed40515be9ddb80c7bb7672bded942ef196a537dc"
WITNESS_WINDOWS = {
    "hl_w19_crossing": (SiteId.HIGH_LINE, 1.7, 2.7),
    "bb_midspan": (SiteId.BROOKLYN_BRIDGE, -2.12, -1.12),
}


@pytest.fixture(scope="module")
def caches(data_dir):
    return {site: load_terrain_input(data_dir / f"terrain-cache-{site.value}.json") for site in SiteId}


@pytest.fixture(scope="module")
def report(data_dir):
    payload = json.loads((data_dir / "terrain-cache-report.json").read_text(encoding="utf-8"))
    return {row["site"]: row for row in payload["sites"]}


@pytest.fixture(scope="module")
def samples(data_dir):
    return load_terrain_input(data_dir / "elevation-samples.json")


def _lattice(store):
    lats = sorted({r.lat for r in store.records})
    lons = sorted({r.lon for r in store.records})
    cells = {(r.lat, r.lon): r for r in store.records}
    return lats, lons, cells


def _grid_slice(path, values):
    """A 2 x 2 regular grid cut from a committed cache, keeping its real metadata."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload["records"]
    lats = sorted({r["lat"] for r in rows})[:2]
    lons = sorted({r["lon"] for r in rows})[:2]
    corners = [r for r in rows if r["lat"] in lats and r["lon"] in lons]
    for record, value in zip(sorted(corners, key=lambda r: (r["lat"], r["lon"])), values):
        record["terrain_elevation_m"] = value
        record["confidence"] = "terrain" if value is not None else "unknown"
    payload["records"] = corners
    payload["coverage_bounds"] = {"south": lats[0], "west": lons[0], "north": lats[1], "east": lons[1]}
    return payload


@pytest.mark.parametrize("site", list(SiteId))
def test_caches_bind_to_live_graphs_and_cover_their_bounds(caches, graphs, data_dir, site):
    store, graph = caches[site], graphs[site]
    meta = store.metadata
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest["datasets"][site.value]
    assert meta.storage_mode == "regular_grid" and meta.site == site
    assert meta.graph_version == graph.graph_version
    assert meta.osm_snapshot_sha256 == {site: graph.metadata.snapshot.sha256} == {site: entry["sha256"]}
    assert meta.units == "meters" and meta.vertical_datum == "NAVD88" and meta.vertical_datum_verified
    assert meta.nominal_resolution_m == 1.0
    assert len(meta.source_assets) == 2 and all(len(asset.sha256) == 64 for asset in meta.source_assets)
    report = store.validate_graph_coverage(graph.metadata)
    assert report.covered and report.graph_version_matches and report.snapshot_matches
    assert report.uncovered_margins_deg.model_dump() == {"south": 0.0, "west": 0.0, "north": 0.0, "east": 0.0}
    nodes_with_terrain = [store.lookup_ground_terrain(node, site).terrain_elevation_m for node in graph.nodes.values()]
    assert None not in nodes_with_terrain


@pytest.mark.parametrize("site", list(SiteId))
def test_report_separates_native_resolution_from_grid_spacing(caches, report, site):
    row = report[site.value]
    lats, lons, _ = _lattice(caches[site])
    assert row["artifact_sha256"] == caches[site].artifact_sha256
    assert row["native_raster_resolution_m"] == 1.0 and row["grid_spacing_m"] == 15.0
    assert (row["rows"], row["cols"]) == (len(lats), len(lons))
    assert row["covered"] and row["graph_nodes_without_terrain"] == 0
    assert any("15 m" in item for item in caches[site].metadata.limitations)


def test_report_residuals_cover_every_epqs_sample(report, samples, caches):
    rows = [r for site in report.values() for r in site["epqs_residuals"]]
    assert sorted(r["record_id"] for r in rows) == sorted(r.record_id for r in samples.records)
    for row in rows:
        record = next(r for r in samples.records if r.record_id == row["record_id"])
        live = caches[record.site].lookup_ground_terrain(record, record.site).terrain_elevation_m
        assert row["cache_m"] == pytest.approx(live, abs=1e-9)
        assert abs(row["residual_m"]) <= 0.5


@pytest.mark.parametrize("record_id", sorted(WITNESS_WINDOWS))
def test_terrain_witnesses_land_in_their_windows(caches, samples, record_id):
    site, low, high = WITNESS_WINDOWS[record_id]
    record = next(r for r in samples.records if r.record_id == record_id)
    result = caches[site].lookup_ground_terrain(record, site)
    assert result.confidence == ElevationConfidence.TERRAIN and result.is_interpolated
    assert low <= result.terrain_elevation_m <= high


def test_midspan_terrain_stays_a_negative_number_at_the_witness_node(caches, graphs):
    node = graphs[SiteId.BROOKLYN_BRIDGE].nodes["1390643953"]
    value = caches[SiteId.BROOKLYN_BRIDGE].lookup_ground_terrain(node, SiteId.BROOKLYN_BRIDGE).terrain_elevation_m
    assert -2.12 <= value <= -1.12


def test_grid_posts_bilinear_cells_and_boundaries_are_deterministic(caches):
    store = caches[SiteId.BROOKLYN_BRIDGE]
    lats, lons, cells = _lattice(store)
    i, j = len(lats) // 2, len(lons) // 2
    corners = [cells[lats[a], lons[b]].terrain_elevation_m for a in (i, i + 1) for b in (j, j + 1)]
    assert None not in corners
    post = store.lookup_ground_terrain(Coordinate(lat=lats[i], lon=lons[j]), SiteId.BROOKLYN_BRIDGE)
    assert post.terrain_elevation_m == corners[0]
    middle = Coordinate(lat=(lats[i] + lats[i + 1]) / 2, lon=(lons[j] + lons[j + 1]) / 2)
    first = store.lookup_ground_terrain(middle, SiteId.BROOKLYN_BRIDGE)
    assert first.terrain_elevation_m == pytest.approx(sum(corners) / 4, abs=1e-9)
    assert first == store.lookup_ground_terrain(middle, SiteId.BROOKLYN_BRIDGE)
    corner = store.lookup_ground_terrain(Coordinate(lat=lats[-1], lon=lons[-1]), SiteId.BROOKLYN_BRIDGE)
    assert corner.terrain_elevation_m == cells[lats[-1], lons[-1]].terrain_elevation_m
    outside = store.lookup_ground_terrain(Coordinate(lat=lats[-1] + 0.001, lon=lons[-1]), SiteId.BROOKLYN_BRIDGE)
    assert outside.terrain_elevation_m is None


def test_cell_with_a_null_corner_returns_null(caches):
    store = caches[SiteId.HIGH_LINE]
    lats, lons, cells = _lattice(store)
    for a in range(len(lats) - 1):
        for b in range(len(lons) - 1):
            values = [cells[lats[a + da], lons[b + db]].terrain_elevation_m for da in (0, 1) for db in (0, 1)]
            if values.count(None) == 1:
                middle = Coordinate(lat=(lats[a] + lats[a + 1]) / 2, lon=(lons[b] + lons[b + 1]) / 2)
                result = store.lookup_ground_terrain(middle, SiteId.HIGH_LINE)
                assert result.terrain_elevation_m is None and result.confidence == ElevationConfidence.UNKNOWN
                return
    pytest.fail("the High Line cache has no cell with exactly one null corner")


def test_sentinels_zero_and_negative_heights_on_a_real_cache_slice(data_dir, tmp_path):
    payload = _grid_slice(data_dir / "terrain-cache-brooklyn-bridge.json", [-1000000.0, -9999.0, 0.0, -1.62])
    path = tmp_path / "slice.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    store = load_terrain_input(path)
    values = sorted(((r.lat, r.lon), r.terrain_elevation_m) for r in store.records)
    assert [v for _, v in values] == [None, None, 0.0, -1.62]
    zero = store.lookup_ground_terrain(Coordinate(lat=values[2][0][0], lon=values[2][0][1]), SiteId.BROOKLYN_BRIDGE)
    assert zero.terrain_elevation_m == 0.0 and zero.confidence == ElevationConfidence.TERRAIN


def test_stale_graph_binding_is_reported_not_raised(data_dir, graphs, tmp_path):
    payload = _grid_slice(data_dir / "terrain-cache-high-line.json", [1.0, 2.0, 3.0, 4.0])
    payload["graph_version"] = "0" * 64
    payload["osm_snapshot_sha256"] = {"high-line": "f" * 64}
    path = tmp_path / "stale.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    report = load_terrain_input(path).validate_graph_coverage(graphs[SiteId.HIGH_LINE].metadata)
    assert not report.covered and report.graph_version_matches is False and report.snapshot_matches is False


def test_m1_evidence_samples_are_untouched(data_dir, samples):
    assert sha256((data_dir / "elevation-samples.json").read_bytes()).hexdigest() == SAMPLES_SHA256
    assert len(samples.records) == 12
    assert all(record.walking_surface_elevation_m is None for record in samples.records)


def test_cache_loading_and_lookup_need_no_network(data_dir, monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("terrain cache access attempted to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    for site in SiteId:
        store = load_terrain_input(data_dir / f"terrain-cache-{site.value}.json")
        record = store.records[len(store.records) // 2]
        store.lookup_ground_terrain(record, site)
