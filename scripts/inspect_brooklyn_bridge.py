"""Audit mapped pedestrian access and grade separation at the Brooklyn Bridge."""

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import math

from osm_audit import (
    components, intersection, latlon, osm_link, read_osm, render_map_document, segments, tagged_above, xy,
)


@dataclass(frozen=True)
class Portal:
    key: str
    name: str
    kind: str
    street_node: int
    promenade_node: int
    approach_ways: tuple[int, ...]


CENTRE = Portal(
    "centre_street", "Centre Street, Manhattan", "step_free", 9368823898, 9368522410,
    (779745482, 1015701500, 1015670115, 1015670116),
)
PARK_ROW = Portal(
    "park_row", "Park Row, Manhattan", "stairs", 11349528537, 5119807678,
    (1228927335, 1228927336, 1015725200, 1015725207, 808611266, 1228693965, 526503348),
)
DUMBO = Portal(
    "dumbo", "Washington and Prospect streets, Brooklyn (DUMBO)", "stairs", 9368823924, 11678027432,
    (1153282558, 1256175368, 1256165022, 1256165020, 39513382, 1256165019,
     1256165018, 1256165017, 1256165016, 1256165015),
)
TILLARY = Portal(
    "tillary", "Tillary and Adams streets, Brooklyn", "step_free", 9368823921, 4019305747,
    (607096788, 1154283454),
)
PORTALS = (CENTRE, PARK_ROW, DUMBO, TILLARY)
SPAN_WAY = 375157261
SPAN_ROADS = {432550255, 46177152}
SPAN_BIKE = 931223087
BRIDGE_RELATION = 14075750
BIKE_RELATION = 3007378
MANHATTAN_BIKE_CROSSING_WAY = 983374933
MANHATTAN_BIKE_CROSSING_NODE = 8866504932
ROAD_NAMES = {"Brooklyn Bridge", "Brooklyn Bridge Boulevard"}
BRIDGE_RAMPS = {25562077, 46116316, 46121879, 46177164, 379498038, 808611026, 1539100762}
BIKE_APPROACHES = {983374934, 1518758013, 1518758014}
STREET_CANDIDATES = {
    "Manhattan": {"Centre Street", "Park Row", "Frankfort Street", "Pearl Street", "Water Street",
                  "South Street", "FDR Drive"},
    "Brooklyn": {"Cadman Plaza East", "Furman Street", "Brooklyn–Queens Expressway", "Prospect Street",
                 "Sands Street", "Water Street", "York Street"},
}
ROAD_CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
                "residential", "living_street", "service"}
PEDESTRIAN_CLASSES = {"footway", "pedestrian", "path", "steps"}
ALLOWED = {"yes", "designated", "permissive"}
RESTRICTED = {"no", "private", "use_sidepath", "destination", "customers", "permit"}


def nodes_on(way_ids, ways):
    return {node_id for way_id in way_ids for node_id in ways[way_id].nodes}


def allows_pedestrians(tags):
    if tags.get("area") == "yes" or tags.get("foot") in RESTRICTED:
        return False
    if tags.get("access") in RESTRICTED and tags.get("foot") not in ALLOWED:
        return False
    highway = tags.get("highway")
    return highway in PEDESTRIAN_CLASSES or highway == "cycleway" and tags.get("foot") in ALLOWED


def walkway_graph(way_ids, ways, node_tags, *, step_free):
    graph = defaultdict(list)
    for way_id in sorted(way_ids):
        way = ways[way_id]
        tags = way.tags
        if not allows_pedestrians(tags):
            continue
        if step_free and (tags["highway"] == "steps" or tags.get("wheelchair") == "no"):
            continue
        direction = tags.get("oneway:foot", tags.get("conveying"))
        for start, end in zip(way.nodes, way.nodes[1:]):
            if start == end:
                continue
            if step_free and any(
                node_tags.get(node, {}).get("kerb") in {"raised", "rolled"}
                or node_tags.get(node, {}).get("wheelchair") == "no" for node in (start, end)
            ):
                continue
            if direction not in {"-1", "backward"}:
                graph[start].append((end, way_id))
            if direction not in {"yes", "1", "true", "forward"}:
                graph[end].append((start, way_id))
    return graph


def shortest_node_path(graph, start, end):
    """Breadth-first search by edge count, returning original node-to-node way segments."""
    pending = deque([start])
    predecessor = {start: None}
    while pending and end not in predecessor:
        node = pending.popleft()
        for neighbor, way_id in graph.get(node, ()):
            if neighbor not in predecessor:
                predecessor[neighbor] = (node, way_id)
                pending.append(neighbor)
    if end not in predecessor:
        return None
    edges = []
    while end != start:
        node, way_id = predecessor[end]
        edges.append((node, end, way_id))
        end = node
    return list(reversed(edges))


def trace(graph, start, end, ways, points, promenade):
    edges = shortest_node_path(graph, start, end)
    if edges is None:
        return {"reachable": False, "start_node": start, "end_node": end}
    way_ids = list(dict.fromkeys(way_id for _, _, way_id in edges))
    return {
        "reachable": True,
        "start_node": start,
        "end_node": end,
        "path_nodes": [start, *(end for _, end, _ in edges)],
        "segments": [{"from_node": a, "to_node": b, "way_id": way_id} for a, b, way_id in edges],
        "way_ids": way_ids,
        "distance_metres_2d": round(sum(math.dist(points[a], points[b]) for a, b, _ in edges), 1),
        "steps_way_ids": [way_id for way_id in way_ids if ways[way_id].tags.get("highway") == "steps"],
        "uses_promenade": bool(promenade.intersection(way_ids)),
        "uses_main_span": SPAN_WAY in way_ids,
    }


def layer(tags, default=None):
    try:
        return int(tags["layer"])
    except (KeyError, ValueError):
        return default


def street_crossings(ways, promenade, roadways, points):
    projected = {way_id: segments(ways[way_id], points) for way_id in promenade}
    candidate_names = set.union(*STREET_CANDIDATES.values())
    found = {}
    for street_id, street in sorted(ways.items()):
        street_name = street.tags.get("name")
        if (street_id in roadways or street_name not in candidate_names
                or street.tags.get("highway", "").removesuffix("_link") not in ROAD_CLASSES):
            continue
        for c, d in segments(street, points):
            for deck_id, deck_segments in projected.items():
                deck = ways[deck_id]
                shared = sorted(set(deck.nodes).intersection(street.nodes))
                road_layer, deck_layer = layer(street.tags, 0), layer(deck.tags)
                deck_over_road = tagged_above(deck.tags) and (
                    (deck_layer is not None and deck_layer > road_layer)
                    or (deck_layer is None and road_layer == 0 and not tagged_above(street.tags))
                )
                for a, b in deck_segments:
                    position = intersection(a, b, c, d)
                    if position is None:
                        continue
                    lat, lon = latlon(position)
                    # The midpoint longitude separates the two bridge approaches in this extract.
                    shore = "Manhattan" if lon < -73.996 else "Brooklyn"
                    if street_name not in STREET_CANDIDATES[shore]:
                        continue
                    if shared:
                        status = "SHARED_WAY_NODES_REVIEW"
                    elif deck_over_road:
                        status = "GRADE_SEPARATED_DISCONNECTED"
                    else:
                        status = "NO_SHARED_NODES_STACKING_UNCLEAR"
                    found[(shore, street_name, deck_id, street_id, lat, lon)] = {
                        "shore": shore, "street": street_name, "lat_lon": [lat, lon], "status": status,
                        "promenade_way": deck_id, "street_way": street_id, "shared_way_nodes": shared,
                        "promenade_tags": deck.tags, "street_tags": street.tags,
                    }
    return [found[key] for key in sorted(found)]


def tag_summary(way_ids, ways, keys):
    return {
        key: dict(sorted(Counter(ways[way_id].tags.get(key, "(missing)") for way_id in way_ids).items()))
        for key in keys
    }


def audit_brooklyn_bridge(path, manifest):
    checksum = sha256(path.read_bytes()).hexdigest()
    if checksum != manifest["sha256"]:
        raise ValueError("Brooklyn Bridge extract does not match its pinned SHA-256")
    nodes, node_tags, ways, relations = read_osm(path)
    points = {node_id: xy(point) for node_id, point in nodes.items()}
    relations_by_id = {relation["id"]: relation for relation in relations}
    bike_members = {member["ref"] for member in relations_by_id[BIKE_RELATION]["members"]
                    if member["type"] == "way"}
    promenade = sorted(
        way_id for way_id, way in ways.items()
        if way.tags.get("name") == "Brooklyn Bridge Promenade"
        and way.tags.get("highway") == "footway" and way.tags.get("area") != "yes"
    )
    promenade_ids = set(promenade)
    roads = {
        way_id for way_id, way in ways.items() if way.tags.get("name") in ROAD_NAMES
        and way.tags.get("highway", "").removesuffix("_link") in ROAD_CLASSES
    } | BRIDGE_RAMPS
    cycleways = {
        way_id for way_id, way in ways.items() if way.tags.get("highway") == "cycleway"
        and (way.tags.get("name") in ROAD_NAMES | {"Brooklyn Bridge Promenade"}
             or way_id in bike_members | BIKE_APPROACHES)
    }
    shared_use = {way_id for way_id in cycleways if allows_pedestrians(ways[way_id].tags)}
    bike_only = cycleways - shared_use
    promenade_nodes = nodes_on(promenade, ways)
    roadway_nodes = nodes_on(roads, ways)
    bike_nodes = nodes_on(bike_only, ways)
    incident = defaultdict(set)
    for way_id in promenade:
        for node_id in ways[way_id].nodes:
            incident[node_id].add(way_id)
    path_ids = promenade_ids | shared_use | {way_id for portal in PORTALS for way_id in portal.approach_ways}
    walking = walkway_graph(path_ids, ways, node_tags, step_free=False)
    step_free = walkway_graph(path_ids, ways, node_tags, step_free=True)

    portals = []
    for portal in PORTALS:
        local = walkway_graph(set(portal.approach_ways) | shared_use, ways, node_tags,
                              step_free=portal.kind == "step_free")
        if portal.promenade_node not in promenade_nodes:
            raise ValueError(f"{portal.name} has no shared promenade node")
        portal_trace = trace(local, portal.street_node, portal.promenade_node, ways, points, promenade_ids)
        if not portal_trace["reachable"]:
            raise ValueError(f"{portal.name} has no mapped portal trace")
        portals.append({
            "key": portal.key, "name": portal.name, "kind": portal.kind,
            "street_lat_lon": nodes[portal.street_node], "street_node_tags": node_tags.get(portal.street_node, {}),
            "trace": portal_trace,
        })
    routes = []
    for portal, graph in ((DUMBO, walking), (TILLARY, step_free)):
        route = trace(graph, CENTRE.street_node, portal.street_node, ways, points, promenade_ids)
        if not route.get("uses_main_span") or bool(route["steps_way_ids"]) != (portal.kind == "stairs"):
            raise ValueError(f"{portal.name} does not have the expected bridge crossing")
        routes.append({"from": CENTRE.key, "to": portal.key, "profile": portal.kind, **route})

    crossings = street_crossings(ways, promenade, roads, points)
    crossing_tags = node_tags.get(MANHATTAN_BIKE_CROSSING_NODE, {})
    crossing_bikes = sorted(
        way_id for way_id in bike_only if MANHATTAN_BIKE_CROSSING_NODE in ways[way_id].nodes
    )
    return {
        "site": "brooklyn-bridge",
        "input_file": manifest["file"], "input_sha256": checksum,
        "osm_base_utc": manifest["osm_base_timestamp"],
        "method": {
            "routing": "BFS by shared OSM node ID and fewest segments within the reviewed promenade and portal ways",
            "distance": "Sum of projected segment lengths in metres along the returned path, without elevation",
            "step_free": "Excludes steps and ways or nodes tagged wheelchair=no, raised kerbs, and rolled kerbs",
            "crossings": "2D intersections of selected named road centrelines and promenade segments",
        },
        "corridors": {
            name: [{"id": way_id, "nodes": ways[way_id].nodes, "tags": ways[way_id].tags}
                   for way_id in sorted(ids)]
            for name, ids in (("promenade", promenade), ("bike_only", bike_only),
                              ("shared_use", shared_use), ("roadway", roads))
        },
        "promenade_length_metres_2d": round(sum(
            math.dist(a, b) for way_id in promenade for a, b in segments(ways[way_id], points)
        ), 1),
        "promenade_components": components(promenade, ways, incident),
        "span_witness": {"promenade_way": SPAN_WAY, "road_ways": sorted(SPAN_ROADS), "bike_way": SPAN_BIKE},
        "relations": [relations_by_id[relation_id] for relation_id in (BRIDGE_RELATION, BIKE_RELATION)],
        "promenade_roadway_shared_nodes": sorted(promenade_nodes & roadway_nodes),
        "promenade_bike_lane_shared_nodes": sorted(promenade_nodes & bike_nodes),
        "promenade_shared_use_nodes": sorted(promenade_nodes & nodes_on(shared_use, ways)),
        "manhattan_bike_crossing": {
            "node": MANHATTAN_BIKE_CROSSING_NODE, "tags": crossing_tags,
            "pedestrian_way": MANHATTAN_BIKE_CROSSING_WAY, "bike_only_ways": crossing_bikes,
        },
        "portals": portals,
        "end_to_end_feasibility_tests": routes,
        "dumbo_stair_portal_reachable_without_steps": shortest_node_path(
            step_free, CENTRE.street_node, DUMBO.street_node
        ) is not None,
        "crossings": crossings,
        "streets_without_projected_intersection": {
            shore: sorted(names - {row["street"] for row in crossings if row["shore"] == shore})
            for shore, names in STREET_CANDIDATES.items()
        },
        "tags": {
            "promenade": tag_summary(promenade, ways, ("foot", "bicycle", "layer", "bridge", "incline", "ele")),
            "bike_only": tag_summary(bike_only, ways, ("foot", "bicycle")),
            "shared_use": tag_summary(shared_use, ways, ("foot", "bicycle")),
            "roadway": tag_summary(roads, ways, ("foot",)),
            "promenade_missing_bicycle": [way_id for way_id in promenade if "bicycle" not in ways[way_id].tags],
            "promenade_explicit_bicycle_access": [way_id for way_id in promenade
                                                 if ways[way_id].tags.get("bicycle") in ALLOWED],
            "roadways_missing_foot": sorted(way_id for way_id in roads if "foot" not in ways[way_id].tags),
            "promenade_nodes_with_ele": sorted(node_id for node_id in promenade_nodes
                                               if "ele" in node_tags.get(node_id, {})),
        },
    }, nodes, ways


def links(kind, ids):
    return ", ".join(osm_link(kind, ident) for ident in ids) or "None"


def render_brooklyn_evidence(report):
    lines = [
        "# Brooklyn Bridge OSM audit evidence", "",
        f"Generated from `{report['input_file']}` with OSM base `{report['osm_base_utc']}`.",
        f"SHA-256 `{report['input_sha256']}`.", "",
        "The [JSON report](../data/audit-brooklyn-bridge.json) retains every inventory way, original tags, "
        "route segment, node ID and relation member. [Interactive map](maps/brooklyn-bridge-audit.html).", "",
        "## Corridor inventory", "",
        "| Corridor | Ways | Shared promenade nodes |",
        "| --- | ---: | --- |",
    ]
    shared = {
        "promenade": "—",
        "bike_only": links("node", report["promenade_bike_lane_shared_nodes"]),
        "shared_use": links("node", report["promenade_shared_use_nodes"]),
        "roadway": links("node", report["promenade_roadway_shared_nodes"]),
    }
    names = {"promenade": "Pedestrian promenade", "bike_only": "Bicycle-only lane and approaches",
             "shared_use": "Shared-use Tillary links", "roadway": "Vehicle carriageways and ramps"}
    for name, entries in report["corridors"].items():
        lines.append(f"| {names[name]} | {len(entries)} | {shared[name]} |")
    lines.extend([
        "",
        f"Promenade inventory length {report['promenade_length_metres_2d']:.1f} m in "
        f"{len(report['promenade_components'])} connected component. "
        f"Relations {links('relation', [row['id'] for row in report['relations']])}.",
        "", "## Access traces", "",
        "| Portal, street to promenade | Street node | Promenade node | Ordered ways | Stair flights |",
        "| --- | --- | --- | --- | --- |",
    ])
    for portal in report["portals"]:
        route = portal["trace"]
        lines.append(f"| {portal['name']} | {osm_link('node', route['start_node'])} | "
                     f"{osm_link('node', route['end_node'])} | {links('way', route['way_ids'])} | "
                     f"{links('way', route['steps_way_ids'])} |")
    lines.extend([
        "", "## End-to-end pedestrian routes", "",
        "Breadth-first search uses consecutive OSM node IDs on eligible pedestrian and explicitly "
        "shared-use ways within the reviewed corridor. Distances are horizontal path lengths. "
        "The step-free profile excludes steps, tagged wheelchair restrictions and raised or rolled kerbs.",
        "", "| Centre Street to | Reachable | Main span | Distance | Stair flights |",
        "| --- | --- | --- | ---: | --- |",
    ])
    portal_names = {portal["key"]: portal["name"] for portal in report["portals"]}
    for route in report["end_to_end_feasibility_tests"]:
        lines.append(f"| {portal_names[route['to']]} | Yes | {osm_link('way', SPAN_WAY)} | "
                     f"{route['distance_metres_2d']:.1f} m | {links('way', route['steps_way_ids'])} |")
    dumbo_step_free = "reachable" if report["dumbo_stair_portal_reachable_without_steps"] else "unreachable"
    lines.extend(["", f"The DUMBO stairs anchor is {dumbo_step_free} in the reviewed step-free graph.",
                  "", "## Projected crossings", "",
                  "A grade-separated record requires a 2D intersection, disjoint way-node sets and "
                  "structural tags indicating that the promenade is above the road. Way IDs are paired independently.",
                  "", "| Shore | Street | Coordinates | Promenade way | Street way | Shared nodes | Result |",
                  "| --- | --- | --- | --- | --- | --- | --- |"])
    for row in report["crossings"]:
        lat, lon = row["lat_lon"]
        lines.append(f"| {row['shore']} | {row['street']} | `{lat:.7f}, {lon:.7f}` | "
                     f"{osm_link('way', row['promenade_way'])} | {osm_link('way', row['street_way'])} | "
                     f"{links('node', row['shared_way_nodes'])} | `{row['status']}` |")
    lines.append("")
    for shore, streets in report["streets_without_projected_intersection"].items():
        if streets:
            lines.append(f"- {shore} candidates with no projected centreline intersection in this extract include "
                         f"{', '.join(streets)}.")
    lines.extend(["", "## Access and structural tags", "",
                  "| Corridor | Tag | Value counts |", "| --- | --- | --- |"])
    for name in names:
        for tag, values in report["tags"][name].items():
            counts = ", ".join(f"`{value}` × {count}" for value, count in values.items())
            lines.append(f"| {names[name]} | `{tag}` | {counts} |")
    for label, key in (
        ("Promenade ways with no bicycle tag", "promenade_missing_bicycle"),
        ("Promenade ways with explicit bicycle access", "promenade_explicit_bicycle_access"),
        ("Vehicle ways with no foot tag", "roadways_missing_foot"),
        ("Promenade nodes with an elevation tag", "promenade_nodes_with_ele"),
    ):
        kind = "node" if key == "promenade_nodes_with_ele" else "way"
        lines.extend(["", f"{label} — {links(kind, report['tags'][key])}."])
    crossing = report["manhattan_bike_crossing"]
    lines.extend(["", "The Manhattan signalized pedestrian bike crossing joins "
                  f"{osm_link('way', crossing['pedestrian_way'])} and "
                  f"{links('way', crossing['bike_only_ways'])} at {osm_link('node', crossing['node'])}.",
                  "", "Data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0."])
    return "\n".join(lines) + "\n"


def render_brooklyn_map(report, nodes, ways):
    palette = {
        "deck": ("Pedestrian promenade", "#6d28d9"),
        "bike_only": ("Protected bike lane and approaches", "#007b93"),
        "roadway": ("Vehicle carriageways and ramps", "#6e7280"),
        "shared_use": ("Shared-use Tillary links", "#955415"),
        "street": ("Intersecting street centrelines", "#49657b"),
        "step_free": ("Step-free portal and approach", "#06734d"),
        "stairs": ("Stair portal and approach", "#41631c"),
        "separated": ("Disconnected stacked crossing", "#b91c1c"),
        "review": ("Crossing requires review", "#913b19"),
        "bike_crossing": ("Signalized crossing of bike lane", "#a03879"),
    }
    features = []

    def add(category, label, coords, description, kind, ident):
        features.append({"category": category, "label": label, "coords": [xy(point) for point in coords],
                         "description": description, "osm_id": f"{kind}/{ident}"})

    def add_way(category, label, way_id):
        way = ways[way_id]
        tags = ", ".join(f"{key}={way.tags[key]}" for key in
                         ("highway", "foot", "bicycle", "surface", "bridge", "layer", "incline")
                         if key in way.tags)
        add(category, label, [nodes[node_id] for node_id in way.nodes], tags, "way", way_id)

    for category in ("roadway", "bike_only", "shared_use", "promenade"):
        map_layer = "deck" if category == "promenade" else category
        for item in report["corridors"][category]:
            add_way(map_layer, item["tags"].get("name", palette[map_layer][0]), item["id"])
    for way_id in sorted({row["street_way"] for row in report["crossings"]}):
        add_way("street", ways[way_id].tags["name"], way_id)
    for portal in report["portals"]:
        route = portal["trace"]
        for way_id in route["way_ids"]:
            add_way(portal["kind"], portal["name"], way_id)
        add(portal["kind"], portal["name"], [portal["street_lat_lon"]],
            f"Street node {route['start_node']} connects to promenade node {route['end_node']}. "
            f"{len(route['steps_way_ids'])} mapped stair flights in this approach.",
            "node", route["start_node"])
    for row in report["crossings"]:
        separated = row["status"] == "GRADE_SEPARATED_DISCONNECTED"
        shared_nodes = ", ".join(map(str, row["shared_way_nodes"])) or "none"
        add("separated" if separated else "review", f"{row['street']} · {row['shore']}", [row["lat_lon"]],
            f"Promenade way {row['promenade_way']} and street way {row['street_way']}. "
            f"Shared way nodes {shared_nodes}. {row['status'].replace('_', ' ').capitalize()}.",
            "way", row["street_way"])
    crossing = report["manhattan_bike_crossing"]
    add("bike_crossing", "Centre Street signalized bike crossing", [nodes[crossing["node"]]],
        f"Pedestrian crosswalk way {crossing['pedestrian_way']} meets the bicycle approach at this signalized node.",
        "node", crossing["node"])
    return render_map_document("Brooklyn Bridge network audit", "brooklyn-bridge", palette, features)
