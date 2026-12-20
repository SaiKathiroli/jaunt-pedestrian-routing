#!/usr/bin/env python3
"""Build the offline M3 elevation assets from pinned public sources.

terrain  Sample the pinned USGS 3DEP 1 m bare-earth DEM onto a regular grid per site and write
         data/terrain-cache-<site>.json plus data/terrain-cache-report.json.
anchors  Sample NOAA class 17 lidar along every verified elevated way and write
         data/structural-anchors.json.

This runs during asset preparation only. The application reads the JSON outputs offline.
Requires the elevation-prep extra (rasterio, pyproj, laspy with lazrs, requests, numpy).
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
import statistics
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT))

from app.elevation import load_terrain_input  # noqa: E402
from app.elevation.structural_anchors import (  # noqa: E402
    load_structural_anchors, project_to_way, station_coordinate, way_length,
)
from app.graph import load_site_graph  # noqa: E402
from app.graph.builder import PedestrianGraph  # noqa: E402
from app.models import SegmentClass, SiteId, SurfaceKind  # noqa: E402
from app.snapping.spatial_index import LAT_SCALE, LON_SCALE  # noqa: E402

DEM_PROJECT = "NY_CMPG_2013"
DEM_BASE = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/NY_CMPG_2013/TIFF/"
# Pinned source tiles. The ScienceBase records state metres referenced to NAVD88.
DEM_TILES = {
    "USGS_one_meter_x58y451_NY_CMPG_2013.tif": "212a8b14b1f2b4976c88f8bcd7f54f6b8d12e202856c89e6ffe49f91173d1aaa",
    "USGS_one_meter_x58y452_NY_CMPG_2013.tif": "5d7d24e5ed9c5d74c856b3e12cb2c264cbd837645a0edbab279715da34950fb8",
}
DEM_METADATA = "https://www.sciencebase.gov/catalog/item/5eacfcc382cefae35a25102c"
DEM_CRS = "EPSG:26918"
NOAA_BASE = "https://noaa-nos-coastal-lidar-pds.s3.amazonaws.com/laz/geoid18/9306/"
NOAA_INDEX = "tileindex_2017_nyc_topobathy_m9306.gpkg"
NOAA_TABLE = "tileindex_2017_nyc_topobathy_m9306"
NOAA_CRS = "EPSG:6347"
NOAA_SOURCE_REF = "noaa_2017_nyc_topobathy"
NOAA_NOMINAL_ACCURACY_M = 0.10

KERNEL_CELLS = 9  # 9 x 9 native cells; chosen by lowest RMSE against 1500 random graph nodes, not by witnesses
KERNEL_MIN_VALID = 41  # a post needs a valid majority of its kernel cells

MODEL_VERSION = "structural-anchors-v1.0"
DECK_CLASS = 17  # ASPRS bridge deck
STATION_SPACING_M = 10.0
SEARCH_RADIUS_M = 1.25  # the radius documented for the M1 spot checks
MIN_POINTS = 5
BAND_GAP_M = 0.4
MAX_BRACKETING_GAP_M = 2 * STATION_SPACING_M

# Documented M1 class-17 spot checks (docs/elevation-methodology.md), in EPSG:6347 metres.
LIDAR_SPOT_CHECKS = {
    "hl_w19_lidar_c17": ("high-line", 583880.923, 4510973.514),
    "hl_w23_lidar_c17": ("high-line", 584026.770, 4511250.643),
    "bb_dumbo_upper_lidar": ("brooklyn-bridge", 585327.047, 4506019.639),
}

# M3-T02 Phase A outcome. No Tier 1 to 3 interior control qualified, so the river span stays unsupported.
TIER4_UNSUPPORTED_WAYS = {"brooklyn-bridge": ("375157261",)}
TIER4_NOTE = ("Brooklyn Bridge Tier 4: no qualified interior promenade control. M3-T03 must not interpolate "
              "across this span, and M3-A04 stays null.")
COVERED_NOTE = ("Covered building passage on the same elevated surface. Lidar sees the roof, so the deck is "
                "carried by the bracketing deck controls.")
BRIDGE_TRIAGE = {
    "tier": "4",
    "decision": "Tier 4. Keep the supported approach controls and the upper DUMBO control, and leave the river span unsupported.",
    "m3_a04": "null",
    "evidence": [
        "Tier 1: no published promenade elevation profile in NAVD88 was found. Published 135 ft and 127 ft "
        "figures are underside clearances above mean high water, and 18 ft is a roadway-to-promenade offset.",
        "Tier 2, NOAA 2017: tiles 20170504_982195 and 20170504_985195 hold no class 17 returns along most of "
        "way 375157261. Class 17 returns exist only near the Brooklyn tower.",
        "Tier 2, USGS 3DEP EPT NY_NewYorkCity: continuous unclassified returns form a centreline arch with a "
        "crest of about 44.8 m. The EPT declares no vertical datum, and its ept-sources list is empty. Class 1 "
        "returns cannot separate the promenade from girders, so the bar for verified NAVD88 is not met.",
        "Tier 3: no individually sourced NAVD88 promenade control with an error band was found.",
    ],
}

def _sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url: str, path: Path, expected: str | None = None) -> str:
    import requests

    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(path.suffix + ".part")
        with requests.get(url, stream=True, timeout=120) as response:
            response.raise_for_status()
            with partial.open("wb") as handle:
                for block in response.iter_content(1 << 20):
                    handle.write(block)
        partial.replace(path)
    checksum = _sha256(path)
    if expected is not None and checksum != expected:
        raise SystemExit(f"Checksum mismatch for {path.name}: {checksum} != {expected}")
    return checksum


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _write_json(path: Path, payload: dict, *, record_keys: tuple[str, ...] = ()) -> None:
    """Write deterministic JSON with LF endings. Listed record arrays get one compact record per line."""
    text = json.dumps({k: v for k, v in payload.items() if k not in record_keys}, indent=2, ensure_ascii=False,
                      allow_nan=False)
    if record_keys:
        parts = [text[:-2]]
        for key in record_keys:
            rows = ",\n".join("    " + json.dumps(r, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                               for r in payload[key])
            parts.append(f'  "{key}": [\n{rows}\n  ]' if rows else f'  "{key}": []')
        text = ",\n".join(parts) + "\n}"
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------- terrain caches

def _axis(low: float, high: float, spacing_deg: float) -> list[float]:
    """Posts from low in a fixed 1e-7 degree step until high is enclosed. Every post is an exact 7-decimal value."""
    step = round(spacing_deg, 7)
    count = math.ceil(round((high - low) / step, 9)) + 1
    return [round(low + i * step, 7) for i in range(count)]


def _kernel_values(dem_dir: Path, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Median of the KERNEL x KERNEL native cells centred on each post. NaN marks a post with too few valid cells."""
    import rasterio
    from rasterio.windows import Window

    half = KERNEL_CELLS // 2
    values = np.full(len(xs), np.nan)
    pending = np.ones(len(xs), dtype=bool)
    for name in DEM_TILES:
        with rasterio.open(dem_dir / name) as raster:
            box = raster.bounds
            inside = pending & (xs >= box.left) & (xs < box.right) & (ys > box.bottom) & (ys <= box.top)
            if not inside.any():
                continue
            cols, rows = (~raster.transform) * (xs[inside], ys[inside])
            rows, cols = np.floor(rows).astype(int), np.floor(cols).astype(int)
            r0, c0 = rows.min() - half, cols.min() - half
            window = Window(c0, r0, cols.max() - c0 + half + 1, rows.max() - r0 + half + 1)
            block = raster.read(1, window=window, boundless=True, fill_value=raster.nodata).astype(float)
            block[(block <= -999.0) | (block >= 9000.0)] = np.nan
            stack = np.lib.stride_tricks.sliding_window_view(block, (KERNEL_CELLS, KERNEL_CELLS))
            cells = stack[rows - half - r0, cols - half - c0].reshape(len(rows), -1)
            valid = np.isfinite(cells).sum(axis=1)
            with np.errstate(all="ignore"):
                medians = np.nanmedian(np.where(valid[:, None] > 0, cells, 0.0), axis=1)
            medians[valid < KERNEL_MIN_VALID] = np.nan
            values[np.flatnonzero(inside)] = medians
            pending &= ~inside
    return values


def build_terrain_cache(graph: PedestrianGraph, dem_dir: Path, spacing_m: float, buffer_m: float) -> dict:
    from rasterio.warp import transform

    meta = graph.metadata
    bounds = meta.bounds
    buffer_lat, buffer_lon = buffer_m / LAT_SCALE, buffer_m / LON_SCALE
    south, west = round(bounds.south - buffer_lat, 7), round(bounds.west - buffer_lon, 7)
    lats = _axis(south, bounds.north + buffer_lat, spacing_m / LAT_SCALE)
    lons = _axis(west, bounds.east + buffer_lon, spacing_m / LON_SCALE)
    north, east = lats[-1], lons[-1]
    grid_lon, grid_lat = np.meshgrid(lons, lats)
    xs, ys = transform("EPSG:4326", DEM_CRS, grid_lon.ravel().tolist(), grid_lat.ravel().tolist())
    values = _kernel_values(dem_dir, np.asarray(xs), np.asarray(ys))
    prefix = "hl" if meta.site == SiteId.HIGH_LINE else "bb"
    records = []
    for index, value in enumerate(values):
        row, col = divmod(index, len(lons))
        known = not np.isnan(value)
        records.append({
            "record_id": f"{prefix}-r{row:03d}-c{col:03d}", "site": meta.site.value,
            "lat": lats[row], "lon": lons[col], "surface_class": "ground",
            "terrain_elevation_m": round(value, 3) if known else None, "walking_surface_elevation_m": None,
            "confidence": "terrain" if known else "unknown",
        })
    nulls = sum(r["terrain_elevation_m"] is None for r in records)
    return {
        "schema_version": "1.0",
        "generated_at_utc": _now(),
        "site": meta.site.value,
        "graph_version": meta.graph_version,
        "coverage_bounds": {"south": south, "west": west, "north": north, "east": east},
        "terrain_source": f"USGS 3DEP standard 1 m bare-earth DEM, project {DEM_PROJECT}",
        "source_identifier": DEM_METADATA,
        "units": "meters",
        "vertical_datum": "NAVD88",
        "vertical_datum_verified": True,
        "vertical_datum_note": "USGS product metadata: bare-earth elevations in metres referenced to NAVD88.",
        "nominal_resolution_m": 1.0,
        "storage_mode": "regular_grid",
        "osm_snapshot_sha256": {meta.site.value: meta.snapshot.sha256},
        "source_assets": [{"identifier": DEM_BASE + name, "sha256": digest} for name, digest in DEM_TILES.items()],
        "limitations": [
            f"Grid posts every {spacing_m:g} m (lat {len(lats)} x lon {len(lons)}) enclose the graph bounds plus "
            f"at least {buffer_m:g} m. Each post is the median of the {KERNEL_CELLS} x {KERNEL_CELLS} native 1 m cells "
            f"around it in {DEM_CRS} (null with fewer than {KERNEL_MIN_VALID} valid cells). "
            "Lookups interpolate bilinearly between posts.",
            "Bare earth from 2013 to 2014 lidar. Later regrading is not represented.",
            "Water surfaces are hydro-flattened by the producer. Bare earth is never a walking height on a structure.",
            f"{nulls} posts outside the {DEM_PROJECT} project coverage (New Jersey and open water) are null.",
        ],
        "records": records,
    }


def terrain_report(graph: PedestrianGraph, cache_path: Path, spacing_m: float, buffer_m: float) -> dict:
    store = load_terrain_input(cache_path)
    coverage = store.validate_graph_coverage(graph.metadata)
    evidence = load_terrain_input(DATA / "elevation-samples.json").get_sample_evidence(graph.metadata.site)
    residuals = []
    for record in evidence:
        lookup = store.lookup_ground_terrain(record, record.site)
        residuals.append({
            "record_id": record.record_id, "epqs_m": record.terrain_elevation_m, "cache_m": lookup.terrain_elevation_m,
            "residual_m": None if lookup.terrain_elevation_m is None
            else round(lookup.terrain_elevation_m - record.terrain_elevation_m, 3),
        })
    node_nulls = sum(store.lookup_ground_terrain(n, n.site).terrain_elevation_m is None for n in graph.nodes.values())
    known = [abs(r["residual_m"]) for r in residuals if r["residual_m"] is not None]
    return {
        "site": graph.metadata.site.value, "file": cache_path.name, "artifact_sha256": store.artifact_sha256,
        "graph_version": graph.graph_version, "grid_spacing_m": spacing_m, "buffer_m": buffer_m,
        "native_raster_resolution_m": 1.0, "sampling_method": f"native_crs_median_{KERNEL_CELLS}x{KERNEL_CELLS}_then_bilinear_lookup",
        "rows": len({r.lat for r in store.records}), "cols": len({r.lon for r in store.records}),
        "graph_bounds": graph.metadata.bounds.model_dump(), "cache_bounds": store.metadata.coverage_bounds.model_dump(),
        "covered": coverage.covered, "graph_version_matches": coverage.graph_version_matches,
        "snapshot_matches": coverage.snapshot_matches, "no_data_posts": coverage.no_data_records,
        "graph_nodes_without_terrain": node_nulls, "graph_node_count": len(graph.nodes),
        "epqs_residuals": residuals,
        "max_abs_residual_m": max(known) if known else None,
        "mean_abs_residual_m": round(statistics.fmean(known), 3) if known else None,
    }


def run_terrain(args) -> None:
    dem_dir = Path(args.cache_dir) / "dem"
    for name, digest in DEM_TILES.items():
        _download(DEM_BASE + name, dem_dir / name, digest)
    reports = []
    for site in args.sites:
        graph = load_site_graph(site, DATA)
        payload = build_terrain_cache(graph, dem_dir, args.spacing, args.buffer)
        path = DATA / f"terrain-cache-{site}.json"
        _write_json(path, payload, record_keys=("records",))
        report = terrain_report(graph, path, args.spacing, args.buffer)
        reports.append(report)
        print(json.dumps({k: v for k, v in report.items() if k != "epqs_residuals"}, indent=1))
    existing = json.loads((DATA / "terrain-cache-report.json").read_text()) if (DATA / "terrain-cache-report.json").exists() else {}
    sites = {row["site"]: row for row in existing.get("sites", [])} | {row["site"]: row for row in reports}
    _write_json(DATA / "terrain-cache-report.json", {
        "schema_version": "1.0", "generated_at_utc": _now(),
        "command": "python scripts/prepare_elevation_data.py terrain",
        "dem_tiles": [{"identifier": DEM_BASE + n, "sha256": d} for n, d in DEM_TILES.items()],
        "sites": [sites[s] for s in sorted(sites)],
    })


# --------------------------------------------------------------------------- lidar

def _index_tiles(index_path: Path) -> list[tuple[str, str, object]]:
    from shapely import wkb

    tiles = []
    with sqlite3.connect(index_path) as con:
        for blob, name, url in con.execute(f"select geom, filename, url from {NOAA_TABLE}"):
            envelope = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(blob[3] >> 1) & 7]
            tiles.append((name, url, wkb.loads(bytes(blob[8 + envelope:]))))
    return tiles


def _read_tile(path: Path, area, classes: set[int]) -> dict[int, np.ndarray]:
    """Return {class: N x 3 array} for returns of the given classes inside the area polygon."""
    import laspy
    import shapely

    x0, y0, x1, y1 = area.bounds
    shapely.prepare(area)
    found = defaultdict(list)
    with laspy.open(path) as reader:
        for points in reader.chunk_iterator(4_000_000):
            cls = np.asarray(points.classification)
            keep = np.isin(cls, list(classes))
            if not keep.any():
                continue
            x, y, z = (np.asarray(v)[keep] for v in (points.x, points.y, points.z))
            cls = cls[keep]
            box = (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
            x, y, z, cls = x[box], y[box], z[box], cls[box]
            inside = shapely.contains_xy(area, x, y)
            for code in classes:
                mask = inside & (cls == code)
                if mask.any():
                    found[code].append(np.column_stack([x[mask], y[mask], z[mask]]))
    return {code: np.concatenate(parts) for code, parts in found.items()}


class _PointGrid:
    def __init__(self, points: np.ndarray, cell: float = 4.0):
        self.points, self.cell = points, cell
        self.cells: dict[tuple[int, int], np.ndarray] = {}
        if len(points):
            keys = np.floor(points[:, :2] / cell).astype(np.int64)
            order = np.lexsort((keys[:, 1], keys[:, 0]))
            ordered = keys[order]
            splits = np.flatnonzero(np.any(np.diff(ordered, axis=0), axis=1)) + 1
            for group in np.split(order, splits):
                self.cells[int(keys[group[0], 0]), int(keys[group[0], 1])] = group

    def near(self, x: float, y: float, radius: float) -> np.ndarray:
        cx, cy = math.floor(x / self.cell), math.floor(y / self.cell)
        span = math.ceil(radius / self.cell)
        groups = [self.cells[k] for dx in range(-span, span + 1) for dy in range(-span, span + 1)
                  if (k := (cx + dx, cy + dy)) in self.cells]
        if not groups:
            return np.empty(0)
        ids = np.concatenate(groups)
        d = np.hypot(self.points[ids, 0] - x, self.points[ids, 1] - y)
        return np.sort(self.points[ids[d <= radius], 2])


def _bands(z: np.ndarray) -> list[np.ndarray]:
    if not len(z):
        return []
    return [b for b in np.split(z, np.flatnonzero(np.diff(z) > BAND_GAP_M) + 1) if len(b) >= MIN_POINTS]


# --------------------------------------------------------------------------- structural anchors

def _elevated_ways(graph: PedestrianGraph) -> list[str]:
    return sorted(
        (i for i, a in graph.way_annotations.items()
         if a.surface_kind == SurfaceKind.ELEVATED and a.segment_class in {SegmentClass.ELEVATED_PATH, SegmentClass.BRIDGE}
         and graph.get_way_edges(i)),
        key=int,
    )


def _identity(graph: PedestrianGraph, way_id: str) -> dict:
    annotation = graph.way_annotations[way_id]
    return {"allowed_surface_kind": "elevated", "segment_class": annotation.segment_class.value,
            "corridor_id": annotation.surface_id, "osm_way_id": way_id}


def _covered(tags: dict) -> bool:
    return (tags.get("covered") in {"yes", "building_passage"} or tags.get("tunnel") == "building_passage"
            or tags.get("bridge") == "covered")


def _witness_stations(graph: PedestrianGraph, to_wgs) -> dict[str, list[tuple[float, str, tuple[float, float], float]]]:
    """Documented M1 lidar spot checks, placed at their nearest elevated way of this site."""
    out = defaultdict(list)
    ways = _elevated_ways(graph)
    for control_id, (site, easting, northing) in LIDAR_SPOT_CHECKS.items():
        if site != graph.metadata.site.value:
            continue
        lonlat = to_wgs.transform(easting, northing)
        station, offset, way = min(((*project_to_way(graph, w, lonlat), w) for w in ways), key=lambda r: r[1])
        out[way].append((round(station, 2), control_id, (easting, northing), round(offset, 2)))
    return out


def _way_end_nodes(graph: PedestrianGraph, way_id: str) -> tuple[str, str]:
    """First and last OSM node of the way in its own node order."""
    segments = {}
    for edge in graph.get_way_edges(way_id):
        stem, _, direction = edge.edge_id.rpartition(":")
        a, b = edge.osm_node_ids if direction == "f" else edge.osm_node_ids[::-1]
        segments[int(stem.rpartition(":")[2])] = (a, b)
    ordered = [segments[i] for i in sorted(segments)]
    return ordered[0][0], ordered[-1][1]


def _surface_bracket(graph, site, way_id, node, by_way, limit_m: float = 400.0) -> str | None:
    """Nearest control beyond `node` on ways of the same structural surface, walking way to way.

    A neighbour may meet `node` at its end or mid-way. The search stops at the first neighbour that has
    controls and takes the control nearest the junction along that way.
    """
    corridor = graph.way_annotations[way_id].surface_id
    members = {w: {n for e in graph.get_way_edges(w) for n in e.osm_node_ids}
               for w in _elevated_ways(graph) if graph.way_annotations[w].surface_id == corridor}
    frontier, seen = [(0.0, node)], {way_id}
    while frontier:
        frontier.sort()
        travelled, at = frontier.pop(0)
        for other in sorted(members, key=int):
            if other in seen or at not in members[other]:
                continue
            seen.add(other)
            junction, _ = project_to_way(graph, other, graph.nodes[at].as_lon_lat())
            controls = by_way.get((site, other), [])
            if controls:
                station, control_id = min(controls, key=lambda c: abs(c[0] - junction))
                if travelled + abs(station - junction) <= limit_m:
                    return control_id
                continue
            length = way_length(graph, other)
            for end, end_station in zip(_way_end_nodes(graph, other), (0.0, length)):
                if travelled + abs(end_station - junction) <= limit_m:
                    frontier.append((travelled + abs(end_station - junction), end))
    return None


def build_structural_anchors(graphs: dict[SiteId, PedestrianGraph], cache_dir: Path) -> dict:
    from pyproj import Transformer
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union

    to_utm = Transformer.from_crs("EPSG:4326", NOAA_CRS, always_xy=True)
    to_wgs = Transformer.from_crs(NOAA_CRS, "EPSG:4326", always_xy=True)
    index_path = cache_dir / "noaa" / NOAA_INDEX
    index_sha = _download(NOAA_BASE + NOAA_INDEX, index_path)
    tiles = _index_tiles(index_path)

    plan, deck_areas = {}, []
    for site, graph in graphs.items():
        witnesses = _witness_stations(graph, to_wgs)
        for way_id in _elevated_ways(graph):
            tags = graph.get_way_edges(way_id)[0].original_tags
            length = way_length(graph, way_id)
            stations = [round(float(s), 2) for s in np.arange(0.0, length, STATION_SPACING_M)]
            if not stations or length - stations[-1] > 1.0:
                stations.append(round(length, 2))
            named = witnesses.get(way_id, [])
            stations = [s for s in stations if all(abs(s - w[0]) > STATION_SPACING_M / 2 for w in named)]
            rows = [{"station": s, "control_id": None, "centre": to_utm.transform(*station_coordinate(graph, way_id, s).as_lon_lat()),
                     "offset": None} for s in stations]
            rows += [{"station": s, "control_id": cid, "centre": centre, "offset": off} for s, cid, centre, off in named]
            rows.sort(key=lambda r: r["station"])
            plan[site, way_id] = (tags, length, rows)
            line = LineString([to_utm.transform(*p) for e in graph.get_way_edges(way_id) for p in e.geometry_lonlat])
            region = line.buffer(SEARCH_RADIUS_M + 1.0) if line.length else Point(rows[0]["centre"]).buffer(SEARCH_RADIUS_M + 1.0)
            region = unary_union([region, *(Point(r["centre"]).buffer(SEARCH_RADIUS_M + 0.5) for r in rows if r["control_id"])])
            deck_areas.append(region)
    area = unary_union(deck_areas)

    deck, assets = [], []
    for name, url, geometry in sorted(tiles, key=lambda t: t[0]):
        if not geometry.intersects(area):
            continue
        path = cache_dir / "noaa" / name
        digest = _download(url, path)
        assets.append({"identifier": url, "sha256": digest})
        piece = geometry.intersection(area).buffer(0.01)
        extract = cache_dir / "noaa" / f"{name}.{sha256(piece.wkb + digest.encode()).hexdigest()[:16]}.npz"
        if extract.exists():
            with np.load(extract) as saved:
                found = {int(k): saved[k] for k in saved.files}
        else:
            found = _read_tile(path, piece, {DECK_CLASS})
            np.savez(extract, **{str(k): v for k, v in found.items()})
        deck.append(found.get(DECK_CLASS, np.empty((0, 3))))
        print(f"{name}: {len(deck[-1])} deck returns", flush=True)
    deck_grid = _PointGrid(np.concatenate(deck) if deck else np.empty((0, 3)))

    controls, intervals, pending = [], [], []
    by_way: dict[tuple[SiteId, str], list[tuple[float, str]]] = {}
    for (site, way_id), (tags, length, rows) in sorted(plan.items(), key=lambda kv: (kv[0][0].value, int(kv[0][1]))):
        graph = graphs[site]
        identity = _identity(graph, way_id)
        tier4 = way_id in TIER4_UNSUPPORTED_WAYS.get(site.value, ())
        status = []
        for row in rows:
            if tier4:
                status.append(("tier4_unsupported_span", None))
                continue
            if _covered(tags):
                status.append(("covered_passage", None))
                continue
            bands = _bands(deck_grid.near(*row["centre"], SEARCH_RADIUS_M))
            if len(bands) == 1:
                status.append(("control", bands[0]))
            else:
                status.append(("ambiguous_deck_bands" if bands else "no_qualified_lidar_return", None))
        way_controls = []
        for row, (state, band) in zip(rows, status):
            if state != "control":
                continue
            median = round(float(np.median(band)), 3)
            spread = float(np.percentile(band, 90) - np.percentile(band, 10)) / 2
            coord = station_coordinate(graph, way_id, min(row["station"], length))
            control = {
                "control_id": row["control_id"] or f"{site.value}:{way_id}:{row['station']:.1f}",
                "site": site.value, "surface_identity": identity,
                "position": {"lat": round(coord.lat, 7), "lon": round(coord.lon, 7), "way_station_m": row["station"]},
                "elevation_m": median,
                "range_m": [round(float(band.min()), 3), round(float(band.max()), 3)],
                "vertical_datum": "NAVD88", "vertical_datum_verified": True,
                "source_ref": NOAA_SOURCE_REF, "confidence": "structural_anchor",
                "uncertainty_m": round(math.hypot(NOAA_NOMINAL_ACCURACY_M, spread), 3),
                "method": "observed", "version": MODEL_VERSION, "sample_count": int(len(band)),
            }
            if row["control_id"]:
                control["observation_offset_m"] = row["offset"]
                control["note"] = "Documented M1 lidar spot check, sampled at its recorded UTM centre."
            controls.append(control)
            way_controls.append((row["station"], control["control_id"]))
        by_way[site, way_id] = way_controls
        pending.append((site, way_id, length, rows, status))

    # Each maximal run of stations without a control becomes one interval between its bracketing controls.
    for site, way_id, length, rows, status in pending:
        graph, way_controls = graphs[site], by_way[site, way_id]
        identity = _identity(graph, way_id)
        index = 0
        while index < len(rows):
            if status[index][0] == "control":
                index += 1
                continue
            end = index
            while end + 1 < len(rows) and status[end + 1][0] != "control":
                end += 1
            reasons = {s for s, _ in status[index:end + 1]}
            reason = next(r for r in ("tier4_unsupported_span", "covered_passage", "ambiguous_deck_bands",
                                      "no_qualified_lidar_return") if r in reasons)
            before = next((c for s, c in reversed(way_controls) if s < rows[index]["station"]), None)
            after = next((c for s, c in way_controls if s > rows[end]["station"]), None)
            if reason == "covered_passage":
                ends = _way_end_nodes(graph, way_id)
                before = before or _surface_bracket(graph, site, way_id, ends[0], by_way)
                after = after or _surface_bracket(graph, site, way_id, ends[1], by_way)
            start_station = rows[index - 1]["station"] if index else 0.0
            end_station = rows[end + 1]["station"] if end + 1 < len(rows) else round(length, 2)
            bracketing = reason == "covered_passage" and before is not None and after is not None
            intervals.append({
                "interval_id": f"{site.value}:{way_id}:{start_station:.1f}-{end_station:.1f}",
                "site": site.value, "surface_identity": identity,
                "from_station_m": start_station, "to_station_m": end_station, "reason": reason,
                "interpolation": "bracketing_same_surface" if bracketing else "forbidden",
                "bracketing_control_ids": [before, after], "elevation_m": None, "confidence": "unknown",
                **({"note": TIER4_NOTE} if reason == "tier4_unsupported_span" else {}),
                **({"note": COVERED_NOTE} if reason == "covered_passage" else {}),
            })
            index = end + 1

    return {
        "schema_version": "1.0",
        "model_version": MODEL_VERSION,
        "generated_at_utc": _now(),
        "units": "meters",
        "vertical_datum": "NAVD88",
        "station_spacing_m": STATION_SPACING_M,
        "search_radius_m": SEARCH_RADIUS_M,
        "max_bracketing_gap_m": MAX_BRACKETING_GAP_M,
        "bridge_triage": BRIDGE_TRIAGE,
        "site_bindings": {
            site.value: {"graph_version": g.graph_version, "osm_snapshot_sha256": g.metadata.snapshot.sha256}
            for site, g in sorted(graphs.items())
        },
        "sources": [{
            "source_ref": NOAA_SOURCE_REF,
            "title": "2017 USACE NCMP topobathy lidar, New York City (NOAA Digital Coast dataset 9306)",
            "identifier": NOAA_BASE,
            "horizontal_crs": NOAA_CRS,
            "vertical_datum": "NAVD88",
            "vertical_datum_verified": True,
            "datum_verification": "COPC headers declare NAD83(2011) UTM 18N with NAVD88 height (EPSG:5703, GEOID18). "
                                  "Heights are stored in metres, so no unit conversion is applied.",
            "selection": f"ASPRS class {DECK_CLASS} returns within {SEARCH_RADIUS_M} m of each station. Sorted heights split "
                         f"where consecutive returns differ by more than {BAND_GAP_M} m, and bands keep at least "
                         f"{MIN_POINTS} returns. Exactly one band makes a control. Two or more bands are ambiguous.",
            "nominal_vertical_accuracy_m": NOAA_NOMINAL_ACCURACY_M,
            "source_assets": [{"identifier": NOAA_BASE + NOAA_INDEX, "sha256": index_sha}, *assets],
        }],
        "controls": controls,
        "unsupported_intervals": intervals,
        "limitations": [
            "Controls describe the lidar surface in May 2017. Later resurfacing or construction is not represented.",
            f"uncertainty_m combines a nominal {NOAA_NOMINAL_ACCURACY_M} m source term with half the 10th to 90th "
            "percentile spread of the band. It is not a survey accuracy statement.",
            "Class 17 marks bridge decks generally. A single band is taken as the walking deck only on ways that "
            "the M2 audit verified as elevated pedestrian surfaces.",
            "Promenade ends mapped with embankment=yes are raised approaches and carry class 17 deck controls. "
            "They are not treated as grade.",
        ],
    }


def run_anchors(args) -> None:
    graphs = {SiteId(site): load_site_graph(site, DATA) for site in sorted(SiteId)}
    payload = build_structural_anchors(graphs, Path(args.cache_dir))
    path = DATA / "structural-anchors.json"
    _write_json(path, payload, record_keys=("controls", "unsupported_intervals"))
    store = load_structural_anchors(path)
    for site, graph in graphs.items():
        problems = store.validate_against_graph(graph)
        reasons = defaultdict(int)
        for interval in store.asset.unsupported_intervals:
            if interval.site == site:
                reasons[interval.reason] += 1
        print(site.value, "controls", len(store.controls_for_site(site)), "intervals", dict(reasons),
              "problems", problems)
        if problems:
            raise SystemExit(1)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cache-dir", default=str(ROOT.parent / "m3-elevation-sources"),
                        help="Download cache for raw sources. Keep it outside git.")
    sub = parser.add_subparsers(dest="command", required=True)
    terrain = sub.add_parser("terrain")
    terrain.add_argument("--sites", nargs="+", default=[s.value for s in SiteId], choices=[s.value for s in SiteId])
    terrain.add_argument("--spacing", type=float, default=15.0)
    terrain.add_argument("--buffer", type=float, default=50.0)
    sub.add_parser("anchors")
    args = parser.parse_args(argv)
    {"terrain": run_terrain, "anchors": run_anchors}[args.command](args)


if __name__ == "__main__":
    main()
