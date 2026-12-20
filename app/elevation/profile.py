"""Ordered elevation profiles along an M2 route trace.

Chainage is the cumulative `physical_length_m` of the traversed edges. Samples sit at every edge
boundary, every geometry vertex, every structural control station and interval boundary inside
the traversed window, and at most MAX_SAMPLE_SPACING_M apart (architecture §3.5). A point lift adds
two samples at one distance. The profile is derived from the route and read-only assets only.
"""

from dataclasses import dataclass
from math import dist, hypot
from typing import Literal

from pydantic import NonNegativeInt

from app.elevation.connector_model import (
    ConnectorTransition, build_transition, connector_runs, interior_reading, is_connector_edge,
)
from app.elevation.statistics import local_grade_pct
from app.elevation.structural_model import (
    ELEVATION_DATUM, FUSION_MODEL, MAX_COVERED_BRACKET_M, STRUCTURAL_CLASSES, TERRAIN_MODEL, ElevationContext,
    SurfaceReading,
)
from app.models import Coordinate, ElevationConfidence, RouteResult, RouteStatus, RoutingMode, SurfaceKind, TraversedEdge
from app.models.common import Distance, Latitude, Longitude, Model, NonEmptyString
from app.snapping.spatial_index import project, unproject

MAX_SAMPLE_SPACING_M = 5.0
MERGE_TOLERANCE_M = 1e-4
HEIGHT_TOLERANCE_M = 1e-4
CHAINAGE_TOLERANCE_M = 0.05

SampleStep = Literal["surface", "connector", "lift_entry", "lift_exit", "discontinuity"]
ElevationModel = Literal["terrain_dtm_v1", "structural_fusion_v1"]


class ProfileSample(Model):
    distance_m: Distance
    edge_index: NonNegativeInt | None
    segment_index: NonNegativeInt | None
    lat: Latitude
    lon: Longitude
    elevation_m: float | None
    ground_dtm_m: float | None
    grade_pct: float | None = None
    confidence: ElevationConfidence
    source_ref: NonEmptyString | None = None
    range_m: tuple[float, float] | None = None
    uncertainty_m: Distance | None = None
    step: SampleStep = "surface"
    note: str | None = None

    def to_public(self) -> dict:
        """The eight T08 `elevation_profile[]` keys, rounded for presentation."""
        rounded = (lambda v: None if v is None else round(v, 3))
        return {
            "distance_m": round(self.distance_m, 3), "segment_index": self.segment_index,
            "elevation_m": rounded(self.elevation_m), "ground_dtm_m": rounded(self.ground_dtm_m),
            "grade_pct": self.grade_pct, "confidence": self.confidence.value, "source_ref": self.source_ref,
            "range_m": None if self.range_m is None else [round(self.range_m[0], 3), round(self.range_m[1], 3)],
        }


class DiscontinuityEvent(Model):
    """Two different known heights at one distance without a connector between them."""

    distance_m: Distance
    edge_index_before: NonNegativeInt | None
    edge_index_after: NonNegativeInt | None
    elevation_before_m: float
    elevation_after_m: float


class ElevationProfile(Model):
    site: NonEmptyString
    graph_version: NonEmptyString
    mode: RoutingMode
    elevation_model: ElevationModel
    elevation_status: Literal["available", "partial", "unavailable"]
    elevation_datum: Literal["NAVD88"] = ELEVATION_DATUM
    vertical_datum_verified: bool
    route_distance_m: Distance
    samples: tuple[ProfileSample, ...]
    connector_transitions: tuple[ConnectorTransition, ...] = ()
    discontinuities: tuple[DiscontinuityEvent, ...] = ()
    terrain_ref: str | None = None
    anchor_model_version: str | None = None
    notes: tuple[str, ...] = ()

    def to_public(self) -> list[dict]:
        return [sample.to_public() for sample in self.samples]

    def remap_segment_indices(self, edge_to_segment: dict[int, int]) -> "ElevationProfile":
        """A copy whose samples carry M3-T04 segment indexes. Edge indexes are kept."""
        samples = tuple(
            s.model_copy(update={"segment_index": None if s.edge_index is None else edge_to_segment[s.edge_index]})
            for s in self.samples
        )
        return self.model_copy(update={"samples": samples})


@dataclass(slots=True)
class _Raw:
    edge_index: int | None
    distance: float
    coord: Coordinate
    fraction: float
    at_start: bool
    at_end: bool
    step: SampleStep = "surface"
    ground: SurfaceReading | None = None
    reading: SurfaceReading | None = None


# ---------------------------------------------------------------------------- geometry

def _point_along(positions, target: float) -> Coordinate:
    points = [project(p) for p in positions]
    travelled = 0.0
    for a, b in zip(points, points[1:]):
        length = dist(a, b)
        if travelled + length >= target or b == points[-1]:
            t = 0.0 if length == 0 else min(max((target - travelled) / length, 0.0), 1.0)
            return unproject(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        travelled += length
    return unproject(*points[-1])


def _vertex_offsets(positions, scale: float) -> list[float]:
    points = [project(p) for p in positions]
    out, travelled = [], 0.0
    for a, b in zip(points[:-1], points[1:-1]):
        travelled += dist(a, b)
        out.append(travelled * scale)
    return out


def _edge_offsets(edge: TraversedEdge, context: ElevationContext) -> list[float]:
    """Local distances to sample along one positive-length traversed edge."""
    length = edge.physical_length_m
    points = [project(p) for p in edge.geometry_lonlat]
    geometry_length = sum(dist(a, b) for a, b in zip(points, points[1:]))
    offsets = {0.0, length}
    offsets.update(_vertex_offsets(edge.geometry_lonlat, length / geometry_length if geometry_length else 0.0))
    parent = context.graph.edges.get(edge.edge_id)
    if parent is not None and parent.surface_kind == SurfaceKind.ELEVATED and parent.segment_class in STRUCTURAL_CLASSES:
        span = edge.end_fraction - edge.start_fraction
        start = context.way_station(edge.edge_id, edge.start_fraction)
        end = context.way_station(edge.edge_id, edge.end_fraction)
        if start is not None and end is not None and span > 0:
            way, low, high = start[0], min(start[1], end[1]), max(start[1], end[1])
            for station in context.structural_control_stations(way):
                if low < station < high:
                    offsets.add(abs(station - start[1]) / abs(end[1] - start[1]) * length)
    ordered = sorted(offsets)
    merged = [ordered[0]]
    for value in ordered[1:]:
        if value - merged[-1] > MERGE_TOLERANCE_M:
            merged.append(value)
        elif value == length:
            merged[-1] = length
    dense = [merged[0]]
    for value in merged[1:]:
        start = dense[-1]
        gap = value - start
        if gap > MAX_SAMPLE_SPACING_M:
            pieces = int(gap // MAX_SAMPLE_SPACING_M) + 1
            dense.extend([start + gap * k / pieces for k in range(1, pieces)])
        dense.append(value)
    return dense


def _skeleton(route: RouteResult, context: ElevationContext) -> list[_Raw]:
    raws, travelled = [], 0.0
    for index, edge in enumerate(route.edges):
        if edge.physical_length_m == 0.0:
            coord = Coordinate(lon=edge.geometry_lonlat[0][0], lat=edge.geometry_lonlat[0][1])
            raws.append(_Raw(index, travelled, coord, 0.0, True, False, "lift_entry"))
            raws.append(_Raw(index, travelled, coord, 1.0, False, True, "lift_exit"))
            continue
        length = edge.physical_length_m
        span = edge.end_fraction - edge.start_fraction
        offsets = _edge_offsets(edge, context)
        points = [project(p) for p in edge.geometry_lonlat]
        geometry_length = sum(dist(a, b) for a, b in zip(points, points[1:]))
        for s in offsets:
            if s == 0.0:
                coord = Coordinate(lon=edge.geometry_lonlat[0][0], lat=edge.geometry_lonlat[0][1])
            elif s == length:
                coord = Coordinate(lon=edge.geometry_lonlat[-1][0], lat=edge.geometry_lonlat[-1][1])
            else:
                coord = _point_along(edge.geometry_lonlat, s * geometry_length / length)
            raws.append(_Raw(index, travelled + s, coord, edge.start_fraction + span * s / length,
                             s == 0.0, s == length))
        travelled += length
    return raws


# ---------------------------------------------------------------------------- evaluation

def _fill_deck_gaps(raws: list[_Raw], connector_edges: set[int], context: ElevationContext) -> None:
    """Bridge null deck readings between known controls of one corridor along the route."""
    if context.anchors is None:
        return
    limit = context.anchors.asset.max_bracketing_gap_m

    def fillable(raw: _Raw) -> bool:
        r = raw.reading
        return (raw.edge_index not in connector_edges and r is not None and not r.known
                and r.gap_policy in {"gap", "covered_bracketing"} and r.corridor_id is not None)

    def anchor(raw: _Raw) -> bool:
        r = raw.reading
        return (raw.edge_index not in connector_edges and r is not None and r.known
                and r.confidence == ElevationConfidence.STRUCTURAL_ANCHOR)

    index = 0
    while index < len(raws):
        if not fillable(raws[index]):
            index += 1
            continue
        end = index
        while end + 1 < len(raws) and fillable(raws[end + 1]):
            end += 1
        left, right = (raws[index - 1] if index else None), (raws[end + 1] if end + 1 < len(raws) else None)
        run = raws[index:end + 1]
        corridor = run[0].reading.corridor_id
        if (left is not None and right is not None and anchor(left) and anchor(right)
                and left.reading.corridor_id == right.reading.corridor_id == corridor
                and all(r.reading.corridor_id == corridor for r in run)):
            span = right.distance - left.distance
            covered = any(r.reading.gap_policy == "covered_bracketing" for r in run)
            if span > 0 and (span <= limit or (covered and span <= MAX_COVERED_BRACKET_M)):
                low, high = left.reading, right.reading
                ref = f"{low.control_ids[-1]}..{high.control_ids[0]}"
                uncertainty = max((u for u in (low.uncertainty_m, high.uncertainty_m) if u is not None), default=None)
                for raw in run:
                    t = (raw.distance - left.distance) / span
                    raw.reading = SurfaceReading(
                        low.elevation_m + t * (high.elevation_m - low.elevation_m),
                        ElevationConfidence.STRUCTURAL_ANCHOR, ref, uncertainty_m=uncertainty, corridor_id=corridor,
                        control_ids=(low.control_ids[-1], high.control_ids[0]),
                        note="Bridged between same-surface controls along the route.",
                    )
        index = end + 1


def _landing_reading(route: RouteResult, raws: list[_Raw], run, at_entry: bool, context: ElevationContext):
    edges = route.edges
    neighbour = run.first - 1 if at_entry else run.last + 1
    if 0 <= neighbour < len(edges) and not is_connector_edge(edges[neighbour]):
        candidates = [r for r in raws if r.edge_index == neighbour and (r.at_end if at_entry else r.at_start)]
        return candidates[0].reading
    boundary = edges[run.first] if at_entry else edges[run.last]
    if boundary.is_partial_edge:
        return SurfaceReading(None, ElevationConfidence.UNKNOWN, run.connector_id,
                              note="The route starts or ends inside the connector.")
    node = run.entry_node if at_entry else run.exit_node
    if node not in context.graph.nodes:
        return SurfaceReading(None, ElevationConfidence.UNKNOWN, run.connector_id, note="Landing node is not in the graph.")
    connector = context.graph.connectors.get(run.connector_id) if run.connector_id else None
    return context.landing(node, connector)


def _apply_connectors(route: RouteResult, raws: list[_Raw], context: ElevationContext, fusion: bool):
    transitions = []
    for run in connector_runs(route.edges, context.graph):
        members = [r for r in raws if r.edge_index in run.edge_indexes]
        entry_distance, exit_distance = members[0].distance, members[-1].distance
        if fusion:
            entry = _landing_reading(route, raws, run, True, context)
            exit_ = _landing_reading(route, raws, run, False, context)
        else:
            entry, exit_ = members[0].ground, members[-1].ground
        transition = build_transition(run, entry_distance, exit_distance, entry, exit_)
        transitions.append(transition)
        for raw in members:
            if raw.step == "lift_entry" or (raw is members[0] and raw.step != "lift_exit"):
                raw.reading = entry
            elif raw.step == "lift_exit" or raw is members[-1]:
                raw.reading = exit_
            elif fusion:
                raw.reading = interior_reading(transition, raw.distance)
            else:
                raw.reading = raw.ground
            if raw.step == "surface":
                raw.step = "connector"
    return tuple(transitions)


def _joint_tolerance(before: SurfaceReading, after: SurfaceReading) -> float:
    """Two deck readings of one corridor at a way joint agree within their combined control uncertainty."""
    if (before.confidence == after.confidence == ElevationConfidence.STRUCTURAL_ANCHOR
            and before.corridor_id is not None and before.corridor_id == after.corridor_id):
        return max(HEIGHT_TOLERANCE_M, hypot(before.uncertainty_m or 0.0, after.uncertainty_m or 0.0))
    return HEIGHT_TOLERANCE_M


def _finalize(raws: list[_Raw]) -> tuple[list[ProfileSample], list[DiscontinuityEvent]]:
    samples: list[ProfileSample] = []
    events: list[DiscontinuityEvent] = []
    previous: _Raw | None = None
    for raw in raws:
        reading, step = raw.reading, raw.step
        if previous is not None and abs(raw.distance - previous.distance) <= MERGE_TOLERANCE_M and step != "lift_exit":
            same = reading.same_height(previous.reading, _joint_tolerance(previous.reading, reading))
            if same and (reading.confidence == previous.reading.confidence or not reading.known):
                continue
            if reading.known and previous.reading.known and not same:
                step = "discontinuity"
                events.append(DiscontinuityEvent(
                    distance_m=previous.distance, edge_index_before=previous.edge_index, edge_index_after=raw.edge_index,
                    elevation_before_m=previous.reading.elevation_m, elevation_after_m=reading.elevation_m,
                ))
        distance = previous.distance if previous is not None and abs(raw.distance - previous.distance) <= MERGE_TOLERANCE_M \
            else raw.distance
        grade = None
        if samples:
            last = samples[-1]
            grade = local_grade_pct(last.distance_m, last.elevation_m, distance, reading.elevation_m)
        samples.append(ProfileSample(
            distance_m=distance, edge_index=raw.edge_index, segment_index=raw.edge_index,
            lat=raw.coord.lat, lon=raw.coord.lon, elevation_m=reading.elevation_m,
            ground_dtm_m=raw.ground.elevation_m if raw.ground is not None else None, grade_pct=grade,
            confidence=reading.confidence, source_ref=reading.source_ref, range_m=reading.range_m,
            uncertainty_m=reading.uncertainty_m, step=step, note=reading.note,
        ))
        previous = raw
    return samples, events


def build_elevation_profile(
    route: RouteResult, context: ElevationContext, *, elevation_model: ElevationModel | None = None,
) -> ElevationProfile:
    """Profile of one successful route. The model defaults to the route's mode."""
    if route.status != RouteStatus.OK:
        raise ValueError("an elevation profile needs a successful route")
    if route.site != context.site or route.graph_version != context.graph.graph_version:
        raise ValueError("route and elevation context must use the same graph")
    model = elevation_model or (TERRAIN_MODEL if route.mode == RoutingMode.STANDARD_2D else FUSION_MODEL)
    fusion = model == FUSION_MODEL
    if route.edges:
        raws = _skeleton(route, context)
    else:
        snap = route.diagnostics.origin_snap
        raws = [_Raw(None, 0.0, route.coordinates[0], snap.edge_fraction if snap else 0.0, True, True)]
    connector_edges = {i for i, e in enumerate(route.edges) if is_connector_edge(e)}
    for raw in raws:
        raw.ground = context.ground(raw.coord)
        if not fusion:
            raw.reading = raw.ground
        elif raw.edge_index is None:
            snap = route.diagnostics.origin_snap
            parent = context.graph.edges.get(snap.selected_edge_id) if snap else None
            raw.reading = context.walking(parent, raw.coord, raw.fraction) if parent is not None else raw.ground
        elif raw.edge_index not in connector_edges:
            parent = context.graph.edges[route.edges[raw.edge_index].edge_id]
            raw.reading = context.walking(parent, raw.coord, raw.fraction)
    if fusion:
        _fill_deck_gaps(raws, connector_edges, context)
    transitions = _apply_connectors(route, raws, context, fusion) if route.edges else ()
    samples, events = _finalize(raws)
    return ElevationProfile(
        site=context.site.value, graph_version=context.graph.graph_version, mode=route.mode, elevation_model=model,
        elevation_status=context.elevation_status, vertical_datum_verified=context.vertical_datum_verified,
        route_distance_m=route.physical_distance_m, samples=tuple(samples), connector_transitions=transitions,
        discontinuities=tuple(events), terrain_ref=context.terrain_ref,
        anchor_model_version=context.anchors.asset.model_version if context.anchors is not None else None,
        notes=tuple(context.asset_notes),
    )


def compare_models_on_held_geometry(route: RouteResult, context: ElevationContext) -> tuple[ElevationProfile, ElevationProfile]:
    """Terrain and fusion profiles over the exact same samples of one route."""
    return (build_elevation_profile(route, context, elevation_model=TERRAIN_MODEL),
            build_elevation_profile(route, context, elevation_model=FUSION_MODEL))


@dataclass(frozen=True, slots=True)
class ChainageReading:
    distance_m: float
    elevation_m: float | None
    ground_dtm_m: float | None
    confidence: ElevationConfidence
    source_ref: str | None
    interpolated: bool


def sample_profile_at_chainage(profile: ElevationProfile, target_distance_m: float) -> ChainageReading | None:
    """Height at a chainage: an exact sample within 5 cm, else interpolation between two known neighbours."""
    samples = profile.samples
    exact = [s for s in samples if abs(s.distance_m - target_distance_m) <= CHAINAGE_TOLERANCE_M]
    if exact:
        best = min(exact, key=lambda s: abs(s.distance_m - target_distance_m))
        return ChainageReading(best.distance_m, best.elevation_m, best.ground_dtm_m, best.confidence, best.source_ref, False)
    for low, high in zip(samples, samples[1:]):
        if low.distance_m < target_distance_m < high.distance_m:
            t = (target_distance_m - low.distance_m) / (high.distance_m - low.distance_m)
            ground = None if low.ground_dtm_m is None or high.ground_dtm_m is None else \
                low.ground_dtm_m + t * (high.ground_dtm_m - low.ground_dtm_m)
            if low.elevation_m is None or high.elevation_m is None:
                return ChainageReading(target_distance_m, None, ground, ElevationConfidence.UNKNOWN, None, True)
            height = low.elevation_m + t * (high.elevation_m - low.elevation_m)
            nearer = low if t <= 0.5 else high
            return ChainageReading(target_distance_m, height, ground, nearer.confidence, nearer.source_ref, True)
    return None
