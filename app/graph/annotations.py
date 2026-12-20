"""Surface evidence and disjoint projected stacking without edits to topology."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from shapely.geometry import LineString
from shapely.strtree import STRtree

from app.graph.access import FOOT_PATHS, STREETS
from app.graph.evidence import CorridorEvidence
from app.models import ConnectorType, LayerEvidence, OSMNode, OSMWay, SegmentClass, SiteId, SurfaceKind
from app.models.common import EffectiveLayer
from app.snapping.spatial_index import project

INTERIOR_PATHS = FOOT_PATHS - {"steps"}
STREET_FOOTWAYS = frozenset({"sidewalk", "crossing"})


@dataclass(frozen=True, slots=True)
class WayAnnotation:
    segment_class: SegmentClass
    surface_kind: SurfaceKind
    effective_layer: EffectiveLayer | None
    surface_id: str | None
    layer_evidence: LayerEvidence

    @property
    def layer_inferred(self) -> bool:
        return self.layer_evidence.kind == "propagated"


def index_ways_by_node(ways: Mapping[str, OSMWay]) -> dict[str, set[str]]:
    index = defaultdict(set)
    for identifier, way in ways.items():
        for node_id in way.node_ids:
            index[node_id].add(identifier)
    return index


def _raw_layer(way: OSMWay) -> int | None:
    try:
        return int(way.tags["layer"])
    except (ValueError, KeyError):
        return None


def _elevated_class(site: SiteId, way: OSMWay, evidence: CorridorEvidence) -> SegmentClass:
    if site == SiteId.BROOKLYN_BRIDGE and (
        way.osm_id in evidence.deck_way_ids or way.tags.get("name") == "Brooklyn Bridge Promenade"
    ):
        return SegmentClass.BRIDGE
    return SegmentClass.ELEVATED_PATH


def _initial_annotation(site: SiteId, way: OSMWay, evidence: CorridorEvidence) -> WayAnnotation:
    tags = way.tags
    reference = LayerEvidence(kind="explicit", source_ref=f"way/{way.osm_id}")
    highway = tags["highway"]
    if highway == "steps":
        return WayAnnotation(SegmentClass.STAIRS, SurfaceKind.UNKNOWN, None, None, reference)
    if highway == "elevator":
        return WayAnnotation(SegmentClass.ELEVATOR, SurfaceKind.UNKNOWN, None, None, reference)
    if tags.get("ramp") == "yes" or tags.get("ramp:wheelchair") == "yes":
        return WayAnnotation(SegmentClass.RAMP, SurfaceKind.UNKNOWN, None, None, reference)
    if way.osm_id in evidence.unresolved_deck_way_ids:
        return WayAnnotation(SegmentClass.STREET, SurfaceKind.UNKNOWN, None, None, LayerEvidence())

    layer = _raw_layer(way)
    is_bridge = tags.get("bridge", "no") not in {"no", ""}
    is_tunnel = tags.get("tunnel") in {"yes", "culvert"}
    if (layer is not None and layer > 0) or (layer is None and is_bridge and not is_tunnel):
        surface_id = f"{site}:deck" if way.osm_id in evidence.deck_way_ids else f"{site}:way:{way.osm_id}"
        return WayAnnotation(_elevated_class(site, way, evidence), SurfaceKind.ELEVATED, 1, surface_id, reference)
    if is_tunnel or (layer is not None and layer < 0):
        return WayAnnotation(SegmentClass.UNDERPASS if is_tunnel else SegmentClass.STREET,
                             SurfaceKind.BELOW_GROUND, -1, f"{site}:below-ground", reference)
    if "level" in tags or ("layer" in tags and layer is None):
        return WayAnnotation(SegmentClass.STREET, SurfaceKind.UNKNOWN, None, None, reference)
    covered = tags.get("covered") == "yes"
    return WayAnnotation(
        SegmentClass.UNDERPASS if covered else SegmentClass.STREET, SurfaceKind.GROUND, 0, f"{site}:ground",
        reference if layer == 0 or covered else LayerEvidence(),
    )


def annotate_walkable_ways(
    site: SiteId,
    nodes: Mapping[str, OSMNode],
    walkable_ways: Mapping[str, OSMWay],
    evidence: CorridorEvidence,
    *,
    enable_continuity_recovery: bool = True,
) -> dict[str, WayAnnotation]:
    annotations = {i: _initial_annotation(site, way, evidence) for i, way in walkable_ways.items()}
    ramps = {
        i for trace in evidence.access_traces if trace.kind == ConnectorType.RAMP and trace.reviewed
        for i in trace.way_ids
    }
    for identifier in ramps & walkable_ways.keys():
        if annotations[identifier].segment_class == SegmentClass.STREET and (
            walkable_ways[identifier].tags.get("footway") not in STREET_FOOTWAYS
        ):
            annotations[identifier] = WayAnnotation(
                SegmentClass.RAMP, SurfaceKind.UNKNOWN, None, None,
                LayerEvidence(kind="audited", source_ref=f"{evidence.source_ref}/way/{identifier}"),
            )
    if not enable_continuity_recovery:
        return annotations

    incident = index_ways_by_node(walkable_ways)
    candidates = {}
    for identifier, way in walkable_ways.items():
        tags = way.tags
        original = annotations[identifier]
        if (
            original.segment_class != SegmentClass.STREET or tags["highway"] not in INTERIOR_PATHS
            or tags.get("footway") in STREET_FOOTWAYS or identifier in evidence.unresolved_deck_way_ids
            or any(key in tags for key in ("layer", "level", "bridge"))
        ):
            continue
        ends = (way.node_ids[0], way.node_ids[-1])
        if ends[0] == ends[1] or any(
            nodes[n].tags.get("barrier") or nodes[n].tags.get("highway") == "elevator" for n in ends
        ):
            continue
        neighbors = [incident[n] - {identifier} for n in ends]
        if any(
            annotations[i].segment_class in {SegmentClass.STAIRS, SegmentClass.RAMP, SegmentClass.ELEVATOR}
            or walkable_ways[i].tags.get("highway") in STREETS
            or walkable_ways[i].tags.get("footway") in STREET_FOOTWAYS
            or _raw_layer(walkable_ways[i]) == 0
            for ids in neighbors for i in ids
        ):
            continue
        covered = "building_passage" in {tags.get("covered"), tags.get("tunnel")}
        candidates[identifier] = (neighbors, covered and identifier in evidence.deck_way_ids)

    # An inferred segment can supply evidence at an interior junction of a
    # previously visited way. Repeat until every supported bracket is resolved.
    while candidates:
        promoted = []
        for identifier, (neighbors, covered) in candidates.items():
            elevated = [{i for i in ids if annotations[i].surface_kind == SurfaceKind.ELEVATED} for ids in neighbors]
            if not ((all(elevated) and neighbors == elevated) or (covered and any(elevated))):
                continue
            witnesses = set.union(*elevated)
            surfaces = {annotations[i].surface_id for i in witnesses}
            if len(surfaces) != 1:
                continue
            annotations[identifier] = WayAnnotation(
                _elevated_class(site, walkable_ways[identifier], evidence), SurfaceKind.ELEVATED, 1, surfaces.pop(),
                LayerEvidence(kind="propagated", source_ref=",".join(f"way/{i}" for i in sorted(witnesses))),
            )
            promoted.append(identifier)
        if not promoted:
            break
        for identifier in promoted:
            del candidates[identifier]
    return annotations


def find_underpass_segments(
    nodes: Mapping[str, OSMNode], ways: Mapping[str, OSMWay], annotations: Mapping[str, WayAnnotation],
) -> dict[tuple[str, int], str]:
    """Label actual intersections between disjoint ground and elevated way geometries."""
    points = {i: project(node.as_lon_lat()) for i, node in nodes.items()}
    way_nodes = {i: set(way.node_ids) for i, way in ways.items()}
    elevated_lines, elevated_ids = [], []
    for identifier, way in ways.items():
        if annotations[identifier].surface_kind == SurfaceKind.ELEVATED:
            elevated_lines.append(LineString([points[n] for n in way.node_ids]))
            elevated_ids.append(identifier)
    tree = STRtree(elevated_lines)
    underpasses = {}
    for identifier, way in ways.items():
        annotation = annotations[identifier]
        if annotation.surface_kind != SurfaceKind.GROUND or annotation.segment_class != SegmentClass.STREET:
            continue
        for index, (a, b) in enumerate(zip(way.node_ids, way.node_ids[1:])):
            if points[a] == points[b]:
                continue
            segment = LineString((points[a], points[b]))
            hits = [
                elevated_ids[i] for i in tree.query(segment, predicate="intersects")
                if way_nodes[identifier].isdisjoint(way_nodes[elevated_ids[i]])
                and segment.intersection(elevated_lines[i]).geom_type in {"Point", "MultiPoint"}
            ]
            if hits:
                structure = annotations[min(hits)].surface_id
                if structure is not None:
                    underpasses[identifier, index] = structure
    return underpasses
