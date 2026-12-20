#!/usr/bin/env python3
"""Download or verify the two NYC pedestrian-network extracts using Python 3.10+."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://ovp.dresel.systems/api-na/interpreter",
)
DATASETS = {
    "high-line": {
        "bbox": (40.7365, -74.0120, 40.7585, -73.9935),
        "landmarks": {
            "gansevoort_south": (40.7395, -74.0082),
            "west_19th_street_corridor": (40.7452, -74.0066),
            "west_34th_street": (40.7556, -74.0023),
            "moynihan_connector_east": (40.7518, -73.9970),
        },
    },
    "brooklyn-bridge": {
        "bbox": (40.6930, -74.0100, 40.7160, -73.9830),
        "landmarks": {
            "city_hall_manhattan": (40.7128, -74.0060),
            "bridge_midspan": (40.7061, -73.9969),
            "washington_street_stairs": (40.7005, -73.9895),
            "tillary_adams_approach": (40.6960, -73.9890),
        },
    },
}
PEDESTRIAN_WAYS = {"footway", "pedestrian", "path", "steps", "living_street"}
LANDMARK_RADIUS_METRES = 150


def build_query(bounds: tuple[float, ...]) -> str:
    bbox = ",".join(f"{coordinate:.4f}" for coordinate in bounds)
    return f"""[out:xml][timeout:50];
(
  way["highway"]({bbox});
  way["bridge"]({bbox});
  way["tunnel"]({bbox});
  way["man_made"="bridge"]({bbox});
)->.ways;
(
  .ways;
  node(w.ways);
  node["highway"="elevator"]({bbox});
  node["entrance"]({bbox});
  rel(bw.ways)["type"~"^(bridge|site|multipolygon|restriction)$"];
  rel(bw.ways)["name"~"High Line|Brooklyn Bridge",i];
);
out body;
"""


def tags(element: ET.Element) -> dict[str, str]:
    return {tag.attrib["k"]: tag.attrib["v"] for tag in element.findall("tag")}


def inspect(raw: bytes, config: dict) -> dict:
    root = ET.fromstring(raw)
    if root.tag != "osm" or root.get("version") != "0.6" or root.find("remark") is not None:
        raise ValueError("expected complete OSM 0.6 XML with no server remarks")

    elements = {}
    for kind in ("node", "way", "relation"):
        group = root.findall(kind)
        ids = {int(element.attrib["id"]): element for element in group}
        if len(ids) != len(group) or any(object_id <= 0 for object_id in ids):
            raise ValueError(f"invalid or duplicate {kind} ID")
        elements[kind] = ids

    nodes = {
        node_id: (float(node.attrib["lat"]), float(node.attrib["lon"]))
        for node_id, node in elements["node"].items()
    }
    if not nodes or not elements["way"]:
        raise ValueError("extract has no nodes or ways")
    if any(not (-90 <= lat <= 90 and -180 <= lon <= 180) for lat, lon in nodes.values()):
        raise ValueError("extract contains invalid coordinates")

    snapshot = Counter(dict.fromkeys((
        "ways_with_highway", "ways_steps", "ways_bridge", "ways_tunnel",
        "ways_layer", "ways_level", "ways_incline", "ways_ramp", "ways_ele",
        "nodes_elevator", "ways_elevator", "nodes_ele",
    ), 0))
    for node in elements["node"].values():
        attributes = tags(node)
        snapshot["nodes_elevator"] += attributes.get("highway") == "elevator"
        snapshot["nodes_ele"] += "ele" in attributes

    pedestrian_nodes = set()
    for way_id, way in elements["way"].items():
        refs = [int(nd.attrib["ref"]) for nd in way.findall("nd")]
        if len(refs) < 2:
            raise ValueError(f"way {way_id} has fewer than two nodes")
        for ref in refs:
            if ref not in nodes:
                raise ValueError(f"way {way_id} references missing node {ref}")

        attributes = tags(way)
        highway = attributes.get("highway")
        if highway in PEDESTRIAN_WAYS and attributes.get("foot", attributes.get("access")) not in {
            "no", "private",
        }:
            pedestrian_nodes.update(refs)
        snapshot["ways_with_highway"] += highway is not None
        snapshot["ways_steps"] += highway == "steps"
        snapshot["ways_elevator"] += highway == "elevator"
        snapshot["ways_ramp"] += any(k == "ramp" or k.startswith("ramp:") for k in attributes)
        for key in ("bridge", "tunnel", "layer", "level", "incline", "ele"):
            snapshot[f"ways_{key}"] += key in attributes and attributes[key] != "no"

    if not pedestrian_nodes:
        raise ValueError("extract has no pedestrian way vertices")
    if any(snapshot[key] == 0 for key in ("ways_steps", "ways_bridge", "ways_layer")):
        raise ValueError("extract lacks tagged stairs, a bridge, or layered ways")
    if snapshot["nodes_elevator"] + snapshot["ways_elevator"] == 0:
        raise ValueError("extract lacks a tagged elevator")

    south, west, north, east = config["bbox"]
    distance_to_path = {}
    for name, (lat, lon) in config["landmarks"].items():
        longitude_scale = math.cos(math.radians(lat))
        nearest = min(
            math.hypot(nodes[ref][0] - lat, (nodes[ref][1] - lon) * longitude_scale)
            for ref in pedestrian_nodes
        ) * 111_195
        if not (south <= lat <= north and west <= lon <= east) or nearest > LANDMARK_RADIUS_METRES:
            raise ValueError(f"landmark {name} has no nearby pedestrian way vertex ({nearest:.1f} m)")
        distance_to_path[name] = round(nearest, 1)

    latitudes, longitudes = zip(*nodes.values())
    return {
        "file_size_bytes": len(raw),
        "sha256": sha256(raw).hexdigest(),
        "counts": {kind + "s": len(group) for kind, group in elements.items()},
        "actual_bounds_swne": [min(latitudes), min(longitudes), max(latitudes), max(longitudes)],
        "integrity": {
            "status": "PASS",
            "parseable": True,
            "dangling_node_refs_count": 0,
            "short_ways_count": 0,
            "relation_members_outside_extract": sum(
                int(member.attrib["ref"]) not in elements[member.attrib["type"]]
                for relation in elements["relation"].values()
                for member in relation.findall("member")
            ),
            "landmarks_covered": dict.fromkeys(distance_to_path, True),
            "nearest_pedestrian_vertex_metres": distance_to_path,
        },
        "vertical_tag_snapshot": dict(snapshot),
    }


def snapshot_time(raw: bytes) -> str | None:
    meta = ET.fromstring(raw).find("meta")
    return meta.get("osm_base") if meta is not None else None


def fetch(name: str, config: dict, endpoints: tuple[str, ...]) -> tuple[bytes, dict, dict]:
    query = build_query(config["bbox"])
    payload = urlencode({"data": query}).encode()
    errors = []
    for endpoint in endpoints:
        print(f"{name}: requesting {endpoint}", flush=True)
        request = Request(endpoint, data=payload, headers={
            "User-Agent": "JauntPedestrianRouting/0.1 (one-time OSM research extracts)",
            "Accept": "application/osm3s+xml, application/xml, text/xml",
        })
        try:
            with urlopen(request, timeout=65) as response:
                raw = response.read()
                source_endpoint = response.geturl()
            metrics = inspect(raw, config)
            timestamp = snapshot_time(raw)
            if not timestamp:
                raise ValueError("Overpass response is missing its OSM snapshot timestamp")
            return raw, {
                "source_method": "overpass",
                "source_endpoint": source_endpoint,
                "osm_base_timestamp": timestamp,
                "overpass_query": query,
            }, metrics
        except (OSError, ValueError, KeyError, ET.ParseError) as exc:
            error = f"{endpoint}: {exc}"
            errors.append(error)
            print(f"  {error}", file=sys.stderr, flush=True)
    raise ValueError(f"{name}: all Overpass endpoints failed\n" + "\n".join(errors))


def atomic_write(path: Path, content: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(content)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def print_report(name: str, record: dict) -> None:
    counts = record["counts"]
    print(
        f"{name}: PASS, {counts['nodes']:,} nodes, {counts['ways']:,} ways, "
        f"{counts['relations']:,} relations, {record['file_size_bytes']:,} bytes, "
        f"0 unresolved way-node references, {record['osm_base_timestamp']}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--force", action="store_true", help="fetch fresh Overpass snapshots")
    mode.add_argument("--import-dir", type=Path, help="import two locally clipped Geofabrik XML files")
    parser.add_argument("--source-url", help="exact snapshot URL for --import-dir")
    parser.add_argument("--source-timestamp", help="PBF replication timestamp for --import-dir")
    parser.add_argument("--endpoint", action="append", help="override Overpass endpoints, repeatable")
    args = parser.parse_args()
    if args.import_dir and not (args.source_url and args.source_timestamp):
        parser.error("--import-dir requires --source-url and --source-timestamp")
    if not args.import_dir and (args.source_url or args.source_timestamp):
        parser.error("source arguments require --import-dir")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = DATA_DIR / "manifest.json"
    if not args.force and not args.import_dir and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for name, config in DATASETS.items():
            record = manifest["datasets"][name]
            metrics = inspect((DATA_DIR / f"{name}.osm").read_bytes(), config)
            if record["target_bbox_swne"] != list(config["bbox"]) or any(
                record.get(key) != value for key, value in metrics.items()
            ):
                raise ValueError(f"{name}: dataset differs from manifest")
            print_report(name, record)
        return

    if not args.force and not args.import_dir and any(DATA_DIR.glob("*.osm")):
        raise ValueError("existing extracts have no manifest; explicitly refresh or import them")

    manifest = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "attribution": "© OpenStreetMap contributors",
        "license": "ODbL-1.0",
        "copyright_url": "https://www.openstreetmap.org/copyright",
        "landmark_radius_metres": LANDMARK_RADIUS_METRES,
        "datasets": {},
    }
    extracts = {}
    for name, config in DATASETS.items():
        filename = f"{name}.osm"
        if args.import_dir:
            raw = (args.import_dir / filename).read_bytes()
            metrics = inspect(raw, config)
            source = {
                "source_method": "geofabrik-local-extract",
                "source_endpoint": args.source_url,
                "osm_base_timestamp": args.source_timestamp,
                "overpass_query": None,
            }
        else:
            raw, source, metrics = fetch(name, config, tuple(args.endpoint or ENDPOINTS))
        extracts[filename] = raw
        manifest["datasets"][name] = {
            "file": f"data/{filename}",
            "target_bbox_swne": config["bbox"],
            "landmark_coordinates_lat_lon": config["landmarks"],
            **source,
            **metrics,
        }
        print_report(name, manifest["datasets"][name])

    # Validate both extracts before replacing either existing file.
    for filename, raw in extracts.items():
        atomic_write(DATA_DIR / filename, raw)
    atomic_write(manifest_path, (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, ET.ParseError) as error:
        sys.exit(f"Integrity check failed: {error}")
