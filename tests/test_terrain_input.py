"""M2-V11 checks for terrain provenance, missing data and offline lookup."""

from hashlib import sha256
import json
import socket
from urllib.request import OpenerDirector

import pytest
from pydantic import ValidationError

from app.elevation import TerrainInputError, load_terrain_input
from app.graph import load_site_graph
from app.models import Coordinate, ElevationConfidence, SiteId


@pytest.fixture
def grid(graphs):
    graph = graphs[SiteId.HIGH_LINE].metadata
    bounds = graph.bounds
    posts = [
        (bounds.south, bounds.west, -1.62),
        (bounds.south, bounds.east, 0.0),
        (bounds.north, bounds.west, 6.0),
        (bounds.north, bounds.east, 11.62),
    ]
    return {
        "schema_version": "1.0",
        "generated_at_utc": "2026-12-20T16:17:33Z",
        "site": graph.site,
        "graph_version": graph.graph_version,
        "coverage_bounds": bounds.model_dump(),
        "terrain_source": "Test bare-earth DEM",
        "source_identifier": "fixture/terrain.tif",
        "units": "meters",
        "vertical_datum": "NAVD88",
        "nominal_resolution_m": 1.0,
        "storage_mode": "regular_grid",
        "osm_snapshot_sha256": {graph.site: graph.snapshot.sha256},
        "records": [
            {
                "record_id": f"post-{index}", "site": graph.site, "lat": lat, "lon": lon,
                "surface_class": "ground", "terrain_elevation_m": terrain, "walking_surface_elevation_m": None,
                "confidence": "terrain",
            }
            for index, (lat, lon, terrain) in enumerate(posts)
        ],
    }


@pytest.fixture
def load_json(tmp_path):
    def load(payload):
        path = tmp_path / "terrain.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return load_terrain_input(path)

    return load


def test_preserved_m1_evidence_is_immutable_and_keeps_original_measurements(data_dir):
    path = data_dir / "elevation-samples.json"
    before = path.read_bytes()
    raw = json.loads(before)
    store = load_terrain_input(path)
    evidence = store.get_sample_evidence()
    assert len(evidence) == 12
    assert [r.record_id for r in evidence] == [raw_sample["id"] for raw_sample in raw["samples"]]
    assert [r.terrain_elevation_m for r in evidence] == [r["terrain_elevation_m"] for r in raw["samples"]]
    assert len(store.get_sample_evidence(SiteId.HIGH_LINE)) == 5
    assert len(store.get_sample_evidence(SiteId.BROOKLYN_BRIDGE)) == 7
    midspan = next(record for record in evidence if record.record_id == "bb_midspan")
    assert midspan.terrain_elevation_m == -1.620000005
    assert midspan.walking_surface_elevation_m is None
    assert midspan.osm_refs == ("node/1390643953", "way/375157261")
    assert midspan.model_dump()["walking_surface_elevation_m"] is None
    with pytest.raises(ValidationError, match="frozen"):
        midspan.walking_surface_elevation_m = 0
    with pytest.raises(TypeError):
        store.metadata.osm_snapshot_sha256[SiteId.HIGH_LINE] = "0" * 64

    provenance = store.get_provenance_metadata()
    assert provenance["units"] == "meters"
    assert provenance["vertical_datum"] == "NAVD88"
    assert provenance["vertical_datum_verified"] is False
    assert provenance["vertical_datum_note"] == raw["vertical_reference"]
    assert provenance["source_identifier"] == raw["service"]
    assert provenance["nominal_resolution_m"] == 1.0
    assert provenance["artifact_sha256"] == sha256(before).hexdigest()
    assert path.read_bytes() == before


def test_sample_lookup_respects_site_tolerance_and_ground_surface_separation(data_dir):
    store = load_terrain_input(data_dir / "elevation-samples.json")
    record = next(r for r in store.get_sample_evidence("brooklyn-bridge") if r.record_id == "bb_midspan")
    exact = store.lookup_ground_terrain(record, record.site, tolerance_m=0)
    assert exact.terrain_elevation_m == record.terrain_elevation_m
    assert exact.source_identifier == record.source_identifier
    assert exact.record_ids == ("bb_midspan",)
    assert not exact.is_interpolated and exact.confidence == ElevationConfidence.TERRAIN

    nearby = Coordinate(lat=record.lat + 0.000005, lon=record.lon)
    assert store.lookup_ground_terrain(nearby, record.site).record_ids == ("bb_midspan",)
    for result in (
        store.lookup_ground_terrain(nearby, record.site, tolerance_m=0),
        store.lookup_ground_terrain(record, "high-line"),
    ):
        assert result.terrain_elevation_m is None and result.confidence == ElevationConfidence.UNKNOWN
    with pytest.raises(ValueError, match="tolerance"):
        store.lookup_ground_terrain(record, record.site, tolerance_m=float("nan"))


@pytest.mark.parametrize(("field", "value"), [
    ("schema_version", "2.0"),
    ("units", "feet"),
    ("vertical_datum", ""),
    ("coverage_bounds", {"south": 40, "north": 39, "west": -75, "east": -73}),
    ("source_identifier", ""),
    ("generated_at_utc", "0000"),
    ("generated_at_utc", "2026-12-20T16:17:33+01:00"),
    ("graph_version", None),
])
def test_invalid_terrain_metadata_rejected(grid, load_json, field, value):
    grid[field] = value
    with pytest.raises(TerrainInputError, match="Invalid terrain input"):
        load_json(grid)


def test_requires_datum_and_explicit_unknown_elevation(grid, load_json):
    del grid["vertical_datum"]
    with pytest.raises(TerrainInputError, match="vertical_datum"):
        load_json(grid)
    grid["vertical_datum"] = "NAVD88"
    del grid["records"][0]["walking_surface_elevation_m"]
    with pytest.raises(TerrainInputError, match="walking_surface_elevation_m"):
        load_json(grid)


@pytest.mark.parametrize("bad_height", ["-1000000", True, float("nan"), float("inf")])
def test_bad_numeric_types_rejected(grid, load_json, bad_height):
    grid["records"][0]["terrain_elevation_m"] = bad_height
    with pytest.raises(TerrainInputError, match="Invalid terrain input"):
        load_json(grid)


def test_json_numeric_overflow_cannot_masquerade_as_no_data(grid, tmp_path):
    path = tmp_path / "overflow.json"
    path.write_text(json.dumps(grid).replace("-1.62", "1e309"), encoding="utf-8")
    with pytest.raises(TerrainInputError, match="finite"):
        load_terrain_input(path)


def test_grid_interpolation_uses_terrain_and_preserves_zero_and_negative(grid, load_json):
    store = load_json(grid)
    southwest, southeast = store.records[:2]
    center = Coordinate(
        lat=(store.metadata.coverage_bounds.south + store.metadata.coverage_bounds.north) / 2,
        lon=(store.metadata.coverage_bounds.west + store.metadata.coverage_bounds.east) / 2,
    )
    assert store.lookup_ground_terrain(southwest, "high-line").terrain_elevation_m == -1.62
    assert store.lookup_ground_terrain(southeast, "high-line").terrain_elevation_m == 0.0
    interpolated = store.lookup_ground_terrain(center, "high-line")
    assert interpolated.terrain_elevation_m == pytest.approx(4.0)
    assert interpolated.is_interpolated and interpolated.record_ids == ("post-0", "post-1", "post-2", "post-3")
    assert store.lookup_ground_terrain(center, "brooklyn-bridge").terrain_elevation_m is None
    outside = Coordinate(lat=store.metadata.coverage_bounds.north + 0.00001, lon=center.lon)
    assert store.lookup_ground_terrain(outside, "high-line").terrain_elevation_m is None
    assert store.get_sample_evidence() == ()


def test_grid_nodata_does_not_cross_fill_or_block_unrelated_boundary_posts(grid, load_json):
    grid["records"][0]["terrain_elevation_m"] = -1_000_000
    grid["records"][2]["walking_surface_elevation_m"] = 9000
    store = load_json(grid)
    southwest, southeast, northwest, northeast = store.records
    assert southwest.terrain_elevation_m is None
    assert northwest.walking_surface_elevation_m is None
    center = Coordinate(lat=(southwest.lat + northeast.lat) / 2, lon=(southwest.lon + northeast.lon) / 2)
    assert store.lookup_ground_terrain(southwest, "high-line").confidence == ElevationConfidence.UNKNOWN
    gap = store.lookup_ground_terrain(center, "high-line")
    assert not gap.is_interpolated and gap.terrain_elevation_m is None
    east_side = Coordinate(lat=center.lat, lon=southeast.lon)
    assert store.lookup_ground_terrain(east_side, "high-line").terrain_elevation_m == pytest.approx(5.81)


def test_grid_rejects_incomplete_lattice_and_node_cache_requires_exact_point(grid, load_json):
    grid["records"].pop()
    with pytest.raises(TerrainInputError, match="complete rectangular lattice"):
        load_json(grid)
    grid["storage_mode"] = "node_lookup"
    store = load_json(grid)
    node = store.records[0]
    assert store.lookup_ground_terrain(node, "high-line").terrain_elevation_m == -1.62
    nearby = Coordinate(lat=node.lat + 0.0000001, lon=node.lon)
    assert store.lookup_ground_terrain(nearby, "high-line").terrain_elevation_m is None


def test_coverage_uses_pinned_graph_bounds_and_checks_graph_binding(grid, load_json, data_dir, graphs):
    evidence = load_terrain_input(data_dir / "elevation-samples.json")
    for graph in graphs.values():
        report = evidence.validate_graph_coverage(graph.metadata)
        assert report.mode == "evidence_samples"
        assert report.graph_bounds == graph.metadata.bounds
        assert report.uncovered_margins_deg.east > 0
        assert report.snapshot_matches is True
        assert not report.covered
    graph = graphs[SiteId.HIGH_LINE].metadata
    full = load_json(grid)
    report = full.validate_graph_coverage(graph)
    assert report.covered and report.terrain_bounds == graph.bounds and report.snapshot_matches is True
    assert report.graph_version_matches is True
    assert set(report.uncovered_margins_deg.model_dump().values()) == {0}
    assert not full.validate_graph_coverage(graphs[SiteId.BROOKLYN_BRIDGE].metadata).covered

    grid["graph_version"] = "other-build"
    stale = load_json(grid).validate_graph_coverage(graph)
    assert not stale.covered and stale.graph_version_matches is False
    grid["graph_version"] = graph.graph_version
    grid["coverage_bounds"]["east"] -= 0.001
    for record in grid["records"]:
        if record["lon"] == graph.bounds.east:
            record["lon"] -= 0.001
    partial = load_json(grid).validate_graph_coverage(graph)
    assert not partial.covered
    assert partial.uncovered_margins_deg.east == pytest.approx(0.001)


def test_terrain_input_and_graph_query_work_with_network_blocked(monkeypatch, data_dir, grid, load_json):
    def blocked(*args, **kwargs):
        pytest.fail("Unexpected network request while loading or querying offline terrain")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(OpenerDirector, "open", blocked)

    graph = load_site_graph("high-line", data_dir)
    store = load_terrain_input(data_dir / "elevation-samples.json")
    first = store.get_sample_evidence(graph.metadata.site)[0]
    assert store.lookup_ground_terrain(first, first.site).terrain_elevation_m == first.terrain_elevation_m
    assert graph.spatial_index.query_nearby(first, 10.0)
    full = load_json(grid)
    assert full.validate_graph_coverage(graph.metadata).covered
    assert full.lookup_ground_terrain(full.records[0], graph.metadata.site).terrain_elevation_m == -1.62
