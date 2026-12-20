"""Classify traversed edges and group them into T08 segments and GeoJSON features.

`semantic` (elevation-aware) uses the M2 seven-class ladder already carried by each traversed edge.
Every edge of one physical connector, landings included, takes the connector's class, so one
staircase stays one segment. `osm_raw` (baseline) reports each source way's OSM `highway` value.
Segments split when class, normalized name, surface, layer or connector changes, and at every turn
that needs a cue (architecture §3.5). Nothing here writes to the graph or the route.
"""

from collections import defaultdict
from typing import Literal

from pydantic import NonNegativeInt

from app.elevation.profile import ElevationProfile, ProfileSample
from app.elevation.statistics import summarize_profile_slice
from app.graph.builder import PedestrianGraph
from app.models import RouteResult, RoutingMode, SegmentClass, SurfaceKind, TraversedEdge
from app.models.common import Distance, EffectiveLayer, Model, NonEmptyString, OsmId, Position
from app.navigation.turns import TurnPoint, is_connector, turn_points

SEMANTIC_CLASSES = tuple(c.value for c in SegmentClass)
ClassificationModel = Literal["osm_raw", "semantic"]
_EPS = 1e-6


class RouteSegment(Model):
    segment_index: NonNegativeInt
    segment_class: NonEmptyString
    name: str | None
    distance_m: Distance
    ascent_m: float | None
    descent_m: float | None
    avg_grade_pct: float | None
    effective_layer: EffectiveLayer | None
    connector_id: NonEmptyString | None
    edge_ids: tuple[NonEmptyString, ...]
    edge_indexes: tuple[NonNegativeInt, ...]
    start_distance_m: Distance
    end_distance_m: Distance
    surface_kind: SurfaceKind
    corridor_id: str | None
    under_structure_id: str | None
    osm_way_ids: tuple[OsmId, ...]
    geometry_lonlat: tuple[Position, ...]
    elevation_start_m: float | None
    elevation_end_m: float | None

    @property
    def is_point_lift(self) -> bool:
        return self.segment_class == SegmentClass.ELEVATOR and self.distance_m == 0.0

    def to_public(self) -> dict:
        """The ten T08 `segments[]` keys."""
        return {
            "segment_index": self.segment_index, "segment_class": self.segment_class, "name": self.name,
            "distance_m": round(self.distance_m, 2), "ascent_m": self.ascent_m, "descent_m": self.descent_m,
            "avg_grade_pct": self.avg_grade_pct, "effective_layer": self.effective_layer,
            "connector_id": self.connector_id, "edge_ids": list(self.edge_ids),
        }

    def to_feature(self) -> dict:
        """One GeoJSON feature: a Point for a point lift, otherwise a LineString, both without a third ordinate."""
        positions = [list(p) for p in self.geometry_lonlat]
        geometry = ({"type": "Point", "coordinates": positions[0]} if self.is_point_lift or len(positions) == 1
                    else {"type": "LineString", "coordinates": positions})
        rounded = (lambda v: None if v is None else round(v, 2))
        return {"type": "Feature", "geometry": geometry, "properties": {
            "segment_index": self.segment_index, "segment_class": self.segment_class, "name": self.name,
            "length_m": round(self.distance_m, 2), "effective_layer": self.effective_layer,
            "elevation_start_m": rounded(self.elevation_start_m), "elevation_end_m": rounded(self.elevation_end_m),
            "grade_pct": self.avg_grade_pct, "osm_way_ids": list(self.osm_way_ids),
        }}


class SegmentedRoute(Model):
    classification_model: ClassificationModel
    segments: tuple[RouteSegment, ...]
    profile: ElevationProfile
    turns: tuple[tuple[NonNegativeInt, float, float], ...]
    segment_class_breakdown_m: dict[str, Distance]
    uses_elevated_structure: bool
    vertical_transitions_count: NonNegativeInt
    unknown_surface_edge_ids: tuple[NonEmptyString, ...]

    def to_feature_collection(self) -> dict:
        return {"type": "FeatureCollection", "features": [s.to_feature() for s in self.segments]}

    def segment_for_edge(self, edge_index: int) -> RouteSegment:
        return next(s for s in self.segments if edge_index in s.edge_indexes)

    @property
    def turn_points(self) -> tuple[TurnPoint, ...]:
        return tuple(TurnPoint(*row) for row in self.turns)


def normalize_name(name: str | None) -> str | None:
    return " ".join(name.split()).casefold() if name else None


def connector_class(graph: PedestrianGraph, edge: TraversedEdge) -> SegmentClass | None:
    connector = graph.connectors.get(edge.connector_id) if edge.connector_id else None
    return SegmentClass(connector.connector_type.value) if connector is not None else None


def classify_edge(graph: PedestrianGraph, edge: TraversedEdge, model: ClassificationModel) -> str:
    if model == "osm_raw":
        parent = graph.edges.get(edge.edge_id)
        return (parent.original_tags.get("highway") if parent is not None else None) or "unknown"
    inherited = connector_class(graph, edge)
    return (inherited or edge.segment_class).value


def _group_key(graph, edge: TraversedEdge, segment_class: str, model: ClassificationModel):
    if model == "semantic" and edge.connector_id is not None:
        return ("connector", edge.connector_id)
    if model == "osm_raw":
        return ("raw", segment_class, normalize_name(edge.name))
    parent = graph.edges.get(edge.edge_id)
    return ("surface", segment_class, normalize_name(edge.name), edge.surface_kind, edge.effective_layer,
            parent.surface_id if parent is not None else None, edge.connector_id)


def _slice(samples: tuple[ProfileSample, ...], start: float, end: float, point: bool) -> list[ProfileSample]:
    """Samples of one segment. A boundary shared with a point lift keeps only the samples on this side."""
    if point:
        return [s for s in samples if abs(s.distance_m - start) <= _EPS]
    inside = [s for s in samples if start - _EPS <= s.distance_m <= end + _EPS]
    head = [s for s in inside if abs(s.distance_m - start) <= _EPS]
    tail = [s for s in inside if abs(s.distance_m - end) <= _EPS]
    middle = [s for s in inside if start + _EPS < s.distance_m < end - _EPS]
    return ([head[-1]] if head else []) + middle + ([tail[0]] if tail else [])


def segment_route(route: RouteResult, graph: PedestrianGraph, profile: ElevationProfile) -> SegmentedRoute:
    """Classify, group and summarize one successful route against its profile."""
    model: ClassificationModel = "osm_raw" if route.mode == RoutingMode.STANDARD_2D else "semantic"
    turns = turn_points(route)
    splits = {t.edge_index for t in turns}
    groups: list[list[int]] = []
    previous_key = None
    for index, edge in enumerate(route.edges):
        key = _group_key(graph, edge, classify_edge(graph, edge, model), model)
        lift = edge.physical_length_m == 0.0
        after_lift = bool(groups) and route.edges[groups[-1][-1]].physical_length_m == 0.0
        if not groups or key != previous_key or index in splits or lift or after_lift:
            groups.append([index])
        else:
            groups[-1].append(index)
        previous_key = key
    edge_to_segment = {i: k for k, group in enumerate(groups) for i in group}
    remapped = profile.remap_segment_indices(edge_to_segment) if route.edges else profile
    segments, travelled = [], 0.0
    for k, group in enumerate(groups):
        edges = [route.edges[i] for i in group]
        length = sum(e.physical_length_m for e in edges)
        start, end = travelled, travelled + length
        travelled = end
        parents = [graph.edges.get(e.edge_id) for e in edges]
        positions: list[Position] = []
        for edge in edges:
            for point in edge.geometry_lonlat:
                if not positions or positions[-1] != point:
                    positions.append(point)
        layers = {e.effective_layer for e in edges}
        names = [e.name for e in edges if e.name]
        point = length == 0.0
        summary = summarize_profile_slice(_slice(remapped.samples, start, end, point))
        connector_ids = {e.connector_id for e in edges}
        surfaces = {e.surface_kind for e in edges}
        corridors = {p.surface_id for p in parents if p is not None}
        unders = {p.under_structure_id for p in parents if p is not None and p.under_structure_id}
        segments.append(RouteSegment(
            segment_index=k, segment_class=classify_edge(graph, edges[0], model), name=names[0] if names else None,
            distance_m=length, ascent_m=summary.ascent_m, descent_m=summary.descent_m,
            avg_grade_pct=None if point else summary.avg_grade_pct,
            effective_layer=layers.pop() if len(layers) == 1 else None,
            connector_id=connector_ids.pop() if len(connector_ids) == 1 else None,
            edge_ids=tuple(e.edge_id for e in edges), edge_indexes=tuple(group), start_distance_m=start,
            end_distance_m=end, surface_kind=surfaces.pop() if len(surfaces) == 1 else SurfaceKind.UNKNOWN,
            corridor_id=corridors.pop() if len(corridors) == 1 else None,
            under_structure_id=sorted(unders)[0] if unders else None,
            osm_way_ids=tuple(dict.fromkeys(e.osm_way_id for e in edges if e.osm_way_id is not None)),
            geometry_lonlat=tuple(positions), elevation_start_m=summary.elevation_start_m,
            elevation_end_m=summary.elevation_end_m,
        ))
    breakdown: dict[str, float] = defaultdict(float)
    for segment in segments:
        breakdown[segment.segment_class] += segment.distance_m
    return SegmentedRoute(
        classification_model=model, segments=tuple(segments), profile=remapped,
        turns=tuple((t.edge_index, t.distance_m, t.angle_deg) for t in turns),
        segment_class_breakdown_m=dict(breakdown),
        uses_elevated_structure=any(e.surface_kind == SurfaceKind.ELEVATED for e in route.edges),
        vertical_transitions_count=len(profile.connector_transitions),
        unknown_surface_edge_ids=tuple(e.edge_id for e in route.edges
                                       if e.surface_kind == SurfaceKind.UNKNOWN and not is_connector(e)),
    )
