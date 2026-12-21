#!/usr/bin/env python3
"""Build the offline map backdrop for each site from the pinned OSM extracts.

Writes app/static/map-context/<site>-context.geojson. Every feature comes from the manifest-verified
extract or the graph built from it, so the backdrop matches the routed data exactly. The extracts
are read only. They are walking-focused, so they contain roads, rail and footways but no water or
coastline features; the backdrop therefore has no water layer.

    python scripts/prepare_map_context.py
"""

from collections import defaultdict
import json
from pathlib import Path
import sys

from shapely.geometry import LineString

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.graph import import_osm_extract  # noqa: E402
from app.graph.builder import PedestrianGraph, build_graph_from_dataset  # noqa: E402
from app.graph.evidence import load_corridor_evidence  # noqa: E402
from app.models import SegmentClass, SiteId, SurfaceKind  # noqa: E402

OUTPUT_DIR = ROOT / "app" / "static" / "map-context"
MAJOR = {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link",
         "tertiary", "tertiary_link"}
MINOR = {"residential", "unclassified", "living_street", "service"}
RAIL = {"rail"}
SIMPLIFY_DEG = 1e-5  # about 1 m
DIGITS = 5
MAX_LABELS = 60


def _line(positions) -> list[list[float]] | None:
    if len(positions) < 2:
        return None
    simplified = LineString(positions).simplify(SIMPLIFY_DEG, preserve_topology=False)
    coords = []
    for lon, lat in simplified.coords:
        point = [round(lon, DIGITS), round(lat, DIGITS)]
        if not coords or coords[-1] != point:
            coords.append(point)
    return coords if len(coords) >= 2 else None


def _feature(kind: str, coords, name: str | None = None, geometry: str = "LineString") -> dict:
    properties = {"context_kind": kind}
    if name:
        properties["name"] = name
    return {"type": "Feature", "geometry": {"type": geometry, "coordinates": coords}, "properties": properties}


def _structure_lines(graph: PedestrianGraph) -> dict[str, list]:
    """One polyline per audited elevated way, in its own node order."""
    by_way = defaultdict(dict)
    for edge in graph.edges.values():
        if (edge.osm_way_id is None or edge.surface_kind != SurfaceKind.ELEVATED
                or edge.segment_class not in {SegmentClass.ELEVATED_PATH, SegmentClass.BRIDGE}):
            continue
        stem, _, direction = edge.edge_id.rpartition(":")
        index = int(stem.rpartition(":")[2])
        positions = edge.geometry_lonlat if direction == "f" else edge.geometry_lonlat[::-1]
        by_way[edge.osm_way_id][index] = positions
    lines = {}
    for way, segments in by_way.items():
        positions = []
        for index in sorted(segments):
            for point in segments[index]:
                if not positions or positions[-1] != point:
                    positions.append(point)
        lines[way] = positions
    return lines


def build_context(dataset, graph: PedestrianGraph) -> dict:
    """Deterministic FeatureCollection of roads, rail, elevated structures and street labels."""
    nodes = dataset.nodes
    features, label_candidates = [], defaultdict(list)
    for way_id in sorted(dataset.ways, key=int):
        way = dataset.ways[way_id]
        highway, railway = way.tags.get("highway"), way.tags.get("railway")
        kind = "road_major" if highway in MAJOR else "road_minor" if highway in MINOR else \
            "rail" if railway in RAIL and way.tags.get("tunnel") != "yes" else None
        if kind is None:
            continue
        positions = [nodes[n].as_lon_lat() for n in way.node_ids if n in nodes]
        coords = _line(positions)
        if coords is None:
            continue
        name = way.tags.get("name") if kind.startswith("road") else None
        features.append(_feature(kind, coords, name))
        if name and kind == "road_major" or name and highway == "residential":
            label_candidates[name].append(LineString(positions))
    structures = _structure_lines(graph)
    for way_id in sorted(structures, key=int):
        coords = _line(structures[way_id])
        if coords is not None:
            annotation = graph.way_annotations[way_id]
            name = graph.get_way_edges(way_id)[0].name
            features.append(_feature("structure_footprint", coords, name if annotation.surface_id.endswith(":deck") else None))
    labels = []
    for name, lines in label_candidates.items():
        longest = max(lines, key=lambda line: line.length)
        middle = longest.interpolate(0.5, normalized=True)
        labels.append((-sum(line.length for line in lines), name, [round(middle.x, DIGITS), round(middle.y, DIGITS)]))
    for _, name, point in sorted(labels)[:MAX_LABELS]:
        features.append(_feature("landmark_label", point, name, "Point"))
    return {
        "type": "FeatureCollection",
        "properties": {
            "site": graph.metadata.site.value, "graph_version": graph.graph_version,
            "osm_sha256": graph.metadata.snapshot.sha256,
            "attribution": "© OpenStreetMap contributors (pinned offline extract, ODbL)",
            "generator": "scripts/prepare_map_context.py",
            "note": "The pinned walking extracts contain no water or coastline features, so none are drawn.",
        },
        "features": features,
    }


def serialize(collection: dict) -> str:
    return json.dumps(collection, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    data = ROOT / "data"
    for site in SiteId:
        dataset = import_osm_extract(site, data / f"{site}.osm", data / "manifest.json")
        evidence = load_corridor_evidence(dataset, data / f"audit-{site}.json")
        graph = build_graph_from_dataset(dataset, evidence=evidence)
        text = serialize(build_context(dataset, graph))
        path = OUTPUT_DIR / f"{site.value}-context.geojson"
        path.write_text(text, encoding="utf-8", newline="\n")
        kinds = defaultdict(int)
        for feature in json.loads(text)["features"]:
            kinds[feature["properties"]["context_kind"]] += 1
        print(f"{path.name}: {len(text.encode()) / 1024:.0f} KB {dict(kinds)}")


if __name__ == "__main__":
    main()
