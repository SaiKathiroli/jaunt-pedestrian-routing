"""OSM XML, geometry, and rendering shared by the corridor audits."""

from dataclasses import dataclass
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

LAT_ORIGIN, LON_ORIGIN = 40.748, -74.004
LON_SCALE = 111_195 * math.cos(math.radians(LAT_ORIGIN))


@dataclass(frozen=True)
class Way:
    nodes: tuple[int, ...]
    tags: dict[str, str]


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


def osm_link(kind, ident):
    short = kind[0]
    return f"[{short}{ident}](https://www.openstreetmap.org/{kind}/{ident})"


def render_map_document(title, site, palette, features):
    packed = json.dumps({"palette": palette, "features": features}, ensure_ascii=False, separators=(",", ":"))
    template = Path(__file__).with_name("audit_map.html").read_text(encoding="utf-8")
    map_label = "High Line map" if site == "high-line" else "Brooklyn Bridge map"
    return (template.replace("__AUDIT_TITLE__", title)
            .replace("__AUDIT_SITE__", site)
            .replace("__AUDIT_MAP_LABEL__", map_label)
            .replace("__AUDIT_DATA__", packed.replace("<", "\\u003c")))
