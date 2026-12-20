#!/usr/bin/env python3
"""Audit High Line geometry and shared-node access in the pinned NYC OSM extract."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
LAT_ORIGIN, LON_ORIGIN = 40.748, -74.004
LON_SCALE = 111_195 * math.cos(math.radians(LAT_ORIGIN))
DECK_NAMES = {"High Line", "Moynihan Connector", "Spur", "Coach Passage"}
# The named West 14th Street landing sits between two stair flights.
DECK_EXCEPTIONS = {277885768}
STREET_CLASSES = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street"}
CORRIDOR_AVENUES = {"10th Avenue", "11th Avenue", "12th Avenue", "Washington Street", "Dyer Avenue"}
RESTRICTIONS = {"no", "private", "use_sidepath"}
PALETTE = {
    "deck": ("Deck and park links", "#6d28d9"),
    "missing_layer": ("Park link with no layer tag", "#ad5205"),
    "street": ("Street centreline", "#49657b"),
    "sidewalk": ("Nearby sidewalk", "#6b7b86"),
    "separated": ("Disconnected stacked crossing", "#b91c1c"),
    "crossing_review": ("Other crossing evidence", "#374151"),
    "stairs": ("Mapped stairs", "#06734d"),
    "elevator": ("Mapped elevator", "#a23066"),
    "step_free": ("Mapped park-level approach", "#087b9a"),
    "review": ("Restricted or unresolved access", "#9b3a18"),
}


@dataclass(frozen=True)
class Way:
    nodes: tuple[int, ...]
    tags: dict[str, str]


@dataclass(frozen=True)
class Access:
    place: str
    kind: str
    # A reviewed local set of actual ways from a street/plaza witness to a deck witness.
    ways: tuple[int, ...] = ()
    elevator_node: int | None = None
    note: str = ""
    unresolved: bool = False


# Candidate IDs were matched against the pinned extract and the operator's entrance
# locations. The audit recomputes the topology inside each local group.
ACCESSES = (
    Access("Gansevoort Street", "stairs", (
        888695585, 111772925, 277885763, 277885762, 277885761, 277885760, 277885759, 277885764,
    )),
    Access("Gansevoort Street", "elevator", (888695585, 1275409965, 1275409962, 1275409964),
           note="Elevator footprint with distinct lower and upper interfaces. Treat it as a portal."),
    Access("West 14th Street", "stairs", (196117075, 261569316, 277885767, 277885768, 277885769, 277885776)),
    Access("West 14th Street", "elevator", (1054120756, 1184565792, 277885775), 2823300832,
           "Both sides meet the same node. The lower approach has an unusual layer=-1 tag."),
    Access("West 16th Street", "stairs", (1523410347, 350565058, 1501251547),
           note="Operator shop notice lists a temporary closure for repairs."),
    Access("West 16th Street", "elevator", (), 5208498559,
           "No incident ways in the extract. Operator shop notice lists a temporary closure for repairs."),
    Access("West 17th Street vicinity", "stairs", (1234764334, 1234764335, 1234764336, 1234764338, 1234764337),
           note="Mapped staircase near West 17th. The temporary public entrance was reported removed.",
           unresolved=True),
    Access("West 18th Street", "stairs", (
        194923794, 261569305, 277945793, 277945792, 277945789, 277945788, 277945786, 277945785,
        277945787, 1501251547,
    ), note="The street crossing and the nearby stair entrance are distinct features."),
    Access("West 20th Street", "stairs", (
        5669643, 261569307, 277945791, 277945790, 277945784, 277945783, 277945782, 261569309,
        277945781, 350563861,
    ), note="The December 7 access-chart check reported a temporary reconstruction closure."),
    Access("West 23rd Street", "stairs", (1111964121, 277945798, 277945799, 277945800, 277945801)),
    Access("West 23rd Street", "elevator", (), 5208498560,
           "Official access is documented. The mapped node has no incident ways."),
    Access("West 26th Street", "stairs", (888695648, 469001908, 1169896440),
           note="The December 7 access-chart check reported a temporary reconstruction closure."),
    Access("West 28th Street", "stairs", (
        1549124940, 277945809, 277945807, 277945808, 277945806, 277945805, 277945803,
        277945804, 558490192,
    )),
    Access("West 30th Street southwest", "stairs", (
        888552488, 277945814, 1239241133, 181375637, 277945812, 277945811, 1023817125, 277945810,
    )),
    Access("West 30th Street southwest", "elevator", (888552488, 277945814, 277945810), 2823833584,
           "Both sides meet the same elevator node. Served levels are absent."),
    Access("West 30th Street, Spur north-side candidate", "stairs", (
        1021481778, 1021481779, 1021481784, 1185582162,
    ), note="Mapped north-side Spur stairs. Confirm the match to the operator's named northwest entrance.",
           unresolved=True),
    Access("West 30th Street, Spur south-side candidate", "stairs", (
        1111993973, 1021481780, 1021481782, 1184564891, 1021481781, 1184564890, 1185582162,
    ), note="Mapped south-side Spur stairs. Confirm the match to the operator's named southeast entrance.",
           unresolved=True),
    Access("West 30th Street, Hudson Yards", "step_free", (888552424, 1203138824, 1239197095),
           note="The operator calls this a ramp from the Hudson Yards plaza. The link has no incline value."),
    Access("West 30th Street and 11th Avenue", "stairs", (
        575622907, 888552359, 1021760873, 1021760872, 1021760871, 1021760870, 1021760869,
        305761606, 1021760868, 1021760874, 1239166223, 1239197095,
    )),
    Access("West 31st Street and Dyer Avenue", "stairs", (
        1184564592, 1184564591, 1184564588, 1184564589, 1184032984, 1080012421,
    )),
    Access("West 31st Street and Dyer Avenue", "elevator", (), 11002532986,
           "The elevator point touches one approach only. The opposite landing is unresolved."),
    Access("Manhattan West plaza", "step_free", (1021258258, 1184032988, 1184032984, 1080012421),
           note="Continuous pedestrian approach from the plaza. This is separate from the Dyer Avenue elevator."),
    Access("West 34th Street and 12th Avenue", "step_free", (888552503, 1239156642, 277945778),
           note="Park-level entry via the CSX gate. The operator documents reopening and an earlier dusk closure."),
)


def osm_tags(element: ET.Element) -> dict:
    return {tag.attrib["k"]: tag.attrib["v"] for tag in element.findall("tag")}


def read_osm(path: Path):
    root = ET.parse(path).getroot()
    nodes = {int(e.attrib["id"]): (float(e.attrib["lat"]), float(e.attrib["lon"])) for e in root.findall("node")}
    node_tags = {int(e.attrib["id"]): osm_tags(e) for e in root.findall("node") if e.find("tag") is not None}
    ways = {
        int(e.attrib["id"]): Way(tuple(int(nd.attrib["ref"]) for nd in e.findall("nd")), osm_tags(e))
        for e in root.findall("way")
    }
    relations = [
        {"id": int(e.attrib["id"]), "tags": osm_tags(e), "members": [
            {"type": m.attrib["type"], "ref": int(m.attrib["ref"]), "role": m.get("role", "")}
            for m in e.findall("member")
        ]}
        for e in root.findall("relation")
    ]
    for way in ways.values():
        if len(way.nodes) < 2 or any(n not in nodes for n in way.nodes):
            raise ValueError("The OSM extract contains an incomplete way")
    return nodes, node_tags, ways, relations


def xy(point):
    lat, lon = point
    return (lon - LON_ORIGIN) * LON_SCALE, (lat - LAT_ORIGIN) * 111_195


def latlon(point):
    x, y = point
    return round(LAT_ORIGIN + y / 111_195, 7), round(LON_ORIGIN + x / LON_SCALE, 7)


def subtract(a, b):
    return a[0] - b[0], a[1] - b[1]


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def intersection(a, b, c, d):
    """Find a single projected intersection. Collinear segments have no unique crossing."""
    if any(max(a[i], b[i]) < min(c[i], d[i]) or max(c[i], d[i]) < min(a[i], b[i]) for i in (0, 1)):
        return None
    v, w = subtract(b, a), subtract(d, c)
    determinant = cross(v, w)
    if abs(determinant) < 1e-9:
        return None
    offset = subtract(c, a)
    t, u = cross(offset, w) / determinant, cross(offset, v) / determinant
    if 0 <= t <= 1 and 0 <= u <= 1:
        return a[0] + t * v[0], a[1] + t * v[1]
    return None


def distance_to_segment(point, a, b):
    v, w = subtract(b, a), subtract(point, a)
    length_squared = v[0] ** 2 + v[1] ** 2
    if not length_squared:
        return math.dist(point, a)
    t = max(0, min(1, (v[0] * w[0] + v[1] * w[1]) / length_squared))
    return math.dist(point, (a[0] + t * v[0], a[1] + t * v[1]))


def segments(way, points):
    return [(points[a], points[b]) for a, b in zip(way.nodes, way.nodes[1:]) if points[a] != points[b]]


def tagged_above(tags):
    try:
        positive_layer = float(tags.get("layer", "0")) > 0
    except ValueError:
        positive_layer = False
    return positive_layer or tags.get("bridge", "no") not in {"", "no"}


def local_street(tag):
    if tag.get("highway") not in STREET_CLASSES or tagged_above(tag):
        return False
    numbered_street = re.fullmatch(r"West (1[4-9]|2[0-9]|3[0-4])(?:th|st|nd|rd) Street", tag.get("name", ""))
    return bool(numbered_street or tag.get("name") in CORRIDOR_AVENUES)


def street_evidence(ways, deck, points):
    deck_segments = {i: segments(ways[i], points) for i in sorted(deck)}
    crossings, parallel, streets = [], [], set()
    for street_id, street in sorted(ways.items()):
        if not local_street(street.tags):
            continue
        street_name = street.tags["name"]
        street_lines = segments(street, points)
        for deck_id, deck_lines in deck_segments.items():
            pair_points = set()
            shared = sorted(set(ways[deck_id].nodes).intersection(street.nodes))
            for a, b in deck_lines:
                for c, d in street_lines:
                    hit = intersection(a, b, c, d)
                    if hit is not None:
                        spot = latlon(hit)
                        if spot in pair_points:
                            continue
                        pair_points.add(spot)
                        at_crossing = [n for n in shared if math.dist(hit, points[n]) <= 0.5]
                        if at_crossing:
                            status = "SHARED_NODE_AT_CROSSING"
                        elif tagged_above(ways[deck_id].tags):
                            status = "GRADE_SEPARATED_DISCONNECTED"
                        else:
                            status = "DISCONNECTED_UNCONFIRMED_LEVEL"
                        crossings.append({
                            "street": street_name, "street_way": street_id, "deck_way": deck_id,
                            "lat_lon": spot, "shared_nodes": shared,
                            "shared_nodes_at_crossing": at_crossing, "status": status,
                        })
                        streets.add(street_id)
            if street_name not in CORRIDOR_AVENUES:
                continue
            adjacent = nearby_parallel(deck_lines, street_lines)
            if adjacent is not None:
                parallel.append({
                    "street": street_name, "street_way": street_id, "deck_way": deck_id,
                    "sample_offset_metres": round(adjacent, 1),
                })
                streets.add(street_id)
    return sorted(crossings, key=lambda c: (c["lat_lon"], c["street_way"])), parallel, streets


def nearby_parallel(first, second):
    best = 65.0
    matched = False
    for a, b in first:
        v = subtract(b, a)
        for c, d in second:
            w = subtract(d, c)
            scale = math.hypot(*v) * math.hypot(*w)
            if abs(v[0] * w[0] + v[1] * w[1]) < 0.94 * scale:
                continue
            midpoint = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            offset = distance_to_segment(midpoint, c, d)
            if offset <= best:
                best, matched = offset, True
    return best if matched else None


def way_trace(ids, ways, incident, excluded_nodes=()):
    """Find a path of ways using only shared OSM nodes within the reviewed candidate set."""
    if not ids:
        return []
    allowed = set(ids)
    queue = deque([(ids[0], [])])
    visited = {ids[0]}
    while queue:
        way, path = queue.popleft()
        if way == ids[-1]:
            return path
        for node in ways[way].nodes:
            if node in excluded_nodes:
                continue
            for linked in sorted((incident[node] & allowed) - visited):
                visited.add(linked)
                queue.append((linked, path + [{"from_way": way, "node": node, "to_way": linked}]))
    return []


def audit_access(access, ways, nodes, node_tags, incident, deck):
    nonwalking_junctions = {
        node for way_id in access.ways for node in ways[way_id].nodes
        if access.kind != "elevator" and node_tags.get(node, {}).get("highway") == "elevator"
    }
    trace = way_trace(access.ways, ways, incident, nonwalking_junctions)
    ordered = [trace[0]["from_way"]] + [hop["to_way"] for hop in trace] if trace else []
    blocked = [i for i in ordered if ways[i].tags.get("foot", ways[i].tags.get("access")) in RESTRICTIONS]
    gate_nodes = [hop["node"] for hop in trace if node_tags.get(hop["node"], {}).get("barrier") == "gate"]
    gate_nodes = sorted(set(gate_nodes))
    stairs = [i for i in ordered if ways[i].tags.get("highway") == "steps"]
    elevator_areas = [i for i in ordered if ways[i].tags.get("highway") == "elevator"]
    profile_matches = (
        access.kind == "stairs" and bool(stairs)
        or access.kind == "step_free" and not stairs and not elevator_areas
        or access.kind == "elevator" and (
            bool(elevator_areas) or any(hop["node"] == access.elevator_node for hop in trace)
        )
    )
    connected = bool(trace and ordered[-1] in deck and profile_matches)
    status = "mapped_connection" if connected else "unresolved"
    if connected and (blocked or gate_nodes or access.unresolved):
        status = "review_required"
    marker = access.elevator_node or (trace[0]["node"] if trace else None)
    return {
        "name": access.place, "kind": access.kind, "status": status, "note": access.note,
        "lat_lon": nodes[marker] if marker else None,
        "candidate_way_ids": access.ways, "street_to_deck_way_ids": ordered,
        "junctions": trace, "stairs": stairs, "elevator_ways": elevator_areas,
        "elevator_node": access.elevator_node,
        "elevator_node_tags": node_tags.get(access.elevator_node, {}),
        "elevator_incident_ways": sorted(incident.get(access.elevator_node, set())),
        "restricted_ways": blocked, "gate_nodes": gate_nodes,
    }


def components(way_ids, ways, incident):
    remaining = set(way_ids)
    groups = []
    while remaining:
        start = min(remaining)
        remaining.remove(start)
        pending = [start]
        group = [start]
        while pending:
            joined = remaining.intersection(j for n in ways[pending.pop()].nodes for j in incident[n])
            remaining.difference_update(joined)
            group.extend(joined)
            pending.extend(joined)
        groups.append(sorted(group))
    return sorted(groups, key=lambda group: (-len(group), group[0]))


def build_report(path, manifest):
    checksum = sha256(path.read_bytes()).hexdigest()
    if checksum != manifest["sha256"]:
        raise ValueError("High Line extract differs from the pinned manifest")
    nodes, node_tags, ways, relations = read_osm(path)
    projected = {node: xy(coord) for node, coord in nodes.items()}
    incident = defaultdict(set)
    for way_id, way in ways.items():
        for node in way.nodes:
            incident[node].add(way_id)
    deck = {i for i, w in ways.items() if w.tags.get("name") in DECK_NAMES
            and w.tags.get("highway") in {"footway", "path", "pedestrian"} and i not in DECK_EXCEPTIONS}
    crossings, parallel, street_ids = street_evidence(ways, deck, projected)
    groups = components(deck, ways, incident)
    connector = sorted(i for i in deck if ways[i].tags.get("name") == "Moynihan Connector")
    access = sorted(
        (audit_access(item, ways, nodes, node_tags, incident, deck) for item in ACCESSES),
        key=lambda item: item["lat_lon"] or (0, 0),
    )
    relevant_ways = deck.union(i for a in access for i in a["candidate_way_ids"])
    relevant_ways.add(1239145223)
    tagged_park_ways = {i for i, w in ways.items() if w.tags.get("name") in {"High Line", "The High Line"}}
    relevant_ways |= tagged_park_ways
    relevant_nodes = {n for a in access if (n := a["elevator_node"]) is not None}
    relevant_nodes |= {n for i in relevant_ways for n in ways[i].nodes}
    selected_relations = [
        relation for relation in relations
        if relation["tags"].get("name") in DECK_NAMES | {"The High Line"}
        or any(m["type"] == "way" and m["ref"] in deck for m in relation["members"])
    ]
    hours = [
        {"type": kind, "id": i, "opening_hours": t["opening_hours"]}
        for kind, entries in (
            ("way", [(i, ways[i].tags) for i in sorted(relevant_ways)]),
            ("node", [(i, node_tags.get(i, {})) for i in sorted(relevant_nodes)]),
            ("relation", [(r["id"], r["tags"]) for r in selected_relations]),
        )
        for i, t in entries if "opening_hours" in t
    ]
    gaps = {
        "missing_layer": sorted(i for i in deck if "layer" not in ways[i].tags),
        "missing_ele": sorted(i for i in deck if "ele" not in ways[i].tags),
        "deck_nodes_with_ele": sorted(n for n in {n for i in deck for n in ways[i].nodes}
                                      if "ele" in node_tags.get(n, {})),
        "building_passages": [
            {"way": i, "tags": ways[i].tags} for i in sorted(deck)
            if "building_passage" in (ways[i].tags.get("covered"), ways[i].tags.get("tunnel"))
        ],
        "stair_flights_missing_incline": sorted({i for a in access for i in a["stairs"]
                                                if "incline" not in ways[i].tags}),
        "stair_flights_missing_step_count": sorted({i for a in access for i in a["stairs"]
                                                    if "step_count" not in ways[i].tags}),
        "rail_yard_access_conflict": {
            "way": 1239145223, "tags": ways[1239145223].tags,
            "gate_nodes": [n for n in ways[1239145223].nodes if node_tags.get(n, {}).get("barrier") == "gate"],
        },
    }
    report = {
        "source": {"file": manifest["file"], "sha256": checksum,
                   "osm_base_timestamp": manifest["osm_base_timestamp"]},
        "method": {
            "deck": "Named linear High Line, Spur, Coach Passage, and Moynihan Connector ways. "
                    "West 14th intermediate stair landing is counted as access.",
            "overlap": "Local planar projection and pairwise segment intersections. "
                       "Parallel samples require directions within about 20 degrees and offset at most 65 m.",
            "access": "Shared-node BFS restricted to reviewed facility ways. "
                      "A mapped connection describes topology only. Operator closures are recorded separately.",
        },
        "deck_ways": [
            {"id": i, "nodes": ways[i].nodes, "tags": ways[i].tags,
             "horizontal_length_metres": round(sum(math.dist(a, b) for a, b in segments(ways[i], projected)), 1)}
            for i in sorted(deck)
        ],
        "deck_components": groups,
        "relations": selected_relations,
        "layers": dict(Counter(ways[i].tags.get("layer", "missing") for i in sorted(deck))),
        "street_ways": [{"id": i, "tags": ways[i].tags} for i in sorted(street_ids)],
        "crossings": crossings, "parallel_samples": parallel, "access": access,
        "moynihan_connector": {
            "way_ids": connector,
            "from_high_line_to_manhattan_west": way_trace(
                (1239197095, 304580974, 304580881, 1185582162, 1185582164, 1021481785, 1080012421, 1184032984),
                ways, incident,
            ),
        },
        "opening_hours_records": hours, "data_gaps": gaps,
    }
    return report, nodes, ways, projected


def osm_link(kind, ident):
    short = "w" if kind == "way" else "n"
    return f"[{short}{ident}](https://www.openstreetmap.org/{kind}/{ident})"


def render_evidence(report):
    lines = [
        "# High Line audit evidence", "",
        "Generated by `python scripts/inspect_data.py --site high-line` from the committed OSM snapshot.", "",
        "## Geometric street crossings", "",
        "| Crossing | Deck way | Street way | Shared node IDs | Result |",
        "| --- | --- | --- | --- | --- |",
    ]
    for c in report["crossings"]:
        shared = ", ".join(map(str, c["shared_nodes"])) or "None"
        lines.append(f"| {c['street']} | {osm_link('way', c['deck_way'])} | {osm_link('way', c['street_way'])} "
                     f"| {shared} | {c['status']} |")
    lines += [
        "", "## Access traces", "",
        "| Site and method | Topology | Ordered OSM ways from approach to deck | Junction node IDs |",
        "| --- | --- | --- | --- |",
    ]
    for entry in report["access"]:
        path = " → ".join(osm_link("way", i) for i in entry["street_to_deck_way_ids"]) or "Unresolved"
        junctions = ", ".join(osm_link("node", hop["node"]) for hop in entry["junctions"]) or "None"
        if entry["elevator_node"]:
            junctions += f" · Elevator {osm_link('node', entry['elevator_node'])}"
        lines.append(f"| {entry['name']} · {entry['kind']} | {entry['status'].replace('_', ' ')} "
                     f"| {path} | {junctions} |")
    lines += ["", "## Parallel street samples", "",
              "| Street | Ground way IDs |", "| --- | --- |"]
    avenues = defaultdict(set)
    for sample in report["parallel_samples"]:
        avenues[sample["street"]].add(sample["street_way"])
    for name, ids in sorted(avenues.items()):
        lines.append(f"| {name} | {', '.join(osm_link('way', i) for i in sorted(ids))} |")
    lines += ["", "## Missing tags and building passages", ""]
    for title, key in (
        ("Deck ways without layer", "missing_layer"),
        ("Stair flights without incline", "stair_flights_missing_incline"),
        ("Stair flights without step count", "stair_flights_missing_step_count"),
    ):
        ids = report["data_gaps"][key]
        lines.append(f"- **{title}** · {', '.join(osm_link('way', i) for i in ids) or 'None'}")
    lines.extend(
        f"- **Building passage** · {osm_link('way', record['way'])} at layer {record['tags'].get('layer', 'unknown')}"
        for record in report["data_gaps"]["building_passages"]
    )
    lines += ["", "Data © OpenStreetMap contributors, ODbL 1.0. [Attribution](https://www.openstreetmap.org/copyright)"]
    return "\n".join(lines) + "\n"


def render_map(report, nodes, ways, projected):
    features = []

    def add(category, label, coords, description, osm_id=None):
        features.append({
            "category": category, "label": label, "coords": [xy(p) for p in coords],
            "description": description, "osm_id": osm_id,
        })

    deck_segments = [line for row in report["deck_ways"] for line in segments(ways[row["id"]], projected)]
    for way_id, way in sorted(ways.items()):
        if way.tags.get("footway") != "sidewalk":
            continue
        near_deck = any(
            distance_to_segment(projected[n], a, b) < 40 for n in way.nodes for a, b in deck_segments
        )
        if near_deck:
            add("sidewalk", "Sidewalk", [nodes[n] for n in way.nodes], str(way.tags), f"way/{way_id}")
    for row in report["street_ways"]:
        way_id = row["id"]
        add("street", row["tags"]["name"], [nodes[n] for n in ways[way_id].nodes], str(row["tags"]), f"way/{way_id}")
    for row in report["deck_ways"]:
        category = "missing_layer" if "layer" not in row["tags"] else "deck"
        add(category, row["tags"]["name"], [nodes[n] for n in row["nodes"]], str(row["tags"]), f"way/{row['id']}")
    for entry in report["access"]:
        category = entry["kind"] if entry["status"] == "mapped_connection" else "review"
        for way_id in entry["street_to_deck_way_ids"][1:-1]:
            add(category, entry["name"], [nodes[n] for n in ways[way_id].nodes], entry["note"], f"way/{way_id}")
        if entry["lat_lon"]:
            node = entry["elevator_node"]
            relation = f"node/{node}" if node else None
            add(category, entry["name"] + " · " + entry["kind"], [entry["lat_lon"]],
                entry["status"].replace("_", " ") + ". " + entry["note"], relation)
    for crossing in report["crossings"]:
        category = "separated" if crossing["status"] == "GRADE_SEPARATED_DISCONNECTED" else "crossing_review"
        add(category, crossing["street"], [crossing["lat_lon"]],
            f"Deck way {crossing['deck_way']} and street way {crossing['street_way']}. "
            f"Shared nodes at the crossing {crossing['shared_nodes_at_crossing']}.", f"way/{crossing['street_way']}")
    packed = json.dumps({"palette": PALETTE, "features": features}, ensure_ascii=False, separators=(",", ":"))
    template = Path(__file__).with_name("high_line_audit_map.html").read_text(encoding="utf-8")
    return template.replace("__AUDIT_DATA__", packed.replace("<", "\\u003c"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", choices=("high-line",), required=True)
    args = parser.parse_args()
    manifest = json.loads((ROOT / "data/manifest.json").read_text(encoding="utf-8"))["datasets"][args.site]
    report, nodes, ways, projected = build_report(ROOT / manifest["file"], manifest)
    outputs = {
        "data/audit-high-line.json": json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        "docs/data-audit-high-line-evidence.md": render_evidence(report),
        "docs/maps/high-line-audit.html": render_map(report, nodes, ways, projected),
    }
    for filename, text in outputs.items():
        path = ROOT / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    print(f"High Line: {len(report['deck_ways'])} deck and park links, "
          f"{len(report['crossings'])} street crossings and {len(report['access'])} access records.")
    print("Access:", dict(Counter(item["status"] for item in report["access"])))
    print("Crossings:", dict(Counter(item["status"] for item in report["crossings"])))


if __name__ == "__main__":
    main()
