"""Detect turns along a route trace from 10 m legs on either side of each walking-surface joint."""

from dataclasses import dataclass
from math import atan2, degrees, dist, hypot

from app.models import RouteResult, SegmentClass, TraversedEdge
from app.snapping.spatial_index import project

TURN_THRESHOLD_DEG = 40.0
LEG_M = 10.0
MIN_LEG_M = 1.0
MERGE_M = 15.0
CONNECTOR_CLEARANCE_M = 10.0
CONNECTOR_CLASSES = frozenset({SegmentClass.STAIRS, SegmentClass.RAMP, SegmentClass.ELEVATOR})


def is_connector(edge: TraversedEdge) -> bool:
    return edge.connector_id is not None or edge.segment_class in CONNECTOR_CLASSES


@dataclass(frozen=True, slots=True)
class TurnPoint:
    edge_index: int
    distance_m: float
    angle_deg: float

    @property
    def side(self) -> str:
        return "left" if self.angle_deg > 0 else "right"


def _polyline(route: RouteResult) -> list[tuple[float, float, float]]:
    """(chainage, x, y) along the trace, scaling each edge's geometry to its physical length."""
    points, travelled = [], 0.0
    for edge in route.edges:
        xy = [project(p) for p in edge.geometry_lonlat]
        geometry = sum(dist(a, b) for a, b in zip(xy, xy[1:]))
        scale = edge.physical_length_m / geometry if geometry else 0.0
        along = 0.0
        for index, point in enumerate(xy):
            if index:
                along += dist(xy[index - 1], point) * scale
            points.append((travelled + along, *point))
        travelled += edge.physical_length_m
    return points


def _at(points, chainage: float) -> tuple[float, float]:
    for (d0, x0, y0), (d1, x1, y1) in zip(points, points[1:]):
        if d0 <= chainage <= d1:
            t = 0.0 if d1 == d0 else (chainage - d0) / (d1 - d0)
            return x0 + t * (x1 - x0), y0 + t * (y1 - y0)
    return points[-1][1], points[-1][2]


def turn_points(route: RouteResult) -> tuple[TurnPoint, ...]:
    """Joints between two non-connector edges where the walking direction changes by at least 40°.

    A joint within 10 m of a connector is the connector's own decision point, so its cue describes
    the action. Within 15 m only the sharpest turn is kept, so a short kerb jog does not become two cues.
    """
    if len(route.edges) < 2:
        return ()
    points = _polyline(route)
    total = route.physical_distance_m
    connectors, travelled = [], 0.0
    for edge in route.edges:
        if is_connector(edge):
            connectors.append((travelled, travelled + edge.physical_length_m))
        travelled += edge.physical_length_m
    candidates, travelled = [], 0.0
    for index, edge in enumerate(route.edges[:-1]):
        travelled += edge.physical_length_m
        following = route.edges[index + 1]
        if is_connector(edge) or is_connector(following) or not edge.physical_length_m or not following.physical_length_m:
            continue
        if any(start - CONNECTOR_CLEARANCE_M <= travelled <= end + CONNECTOR_CLEARANCE_M for start, end in connectors):
            continue
        before, here, after = (_at(points, max(travelled - LEG_M, 0.0)), _at(points, travelled),
                               _at(points, min(travelled + LEG_M, total)))
        incoming = (here[0] - before[0], here[1] - before[1])
        outgoing = (after[0] - here[0], after[1] - here[1])
        if hypot(*incoming) < MIN_LEG_M or hypot(*outgoing) < MIN_LEG_M:
            continue
        cross = incoming[0] * outgoing[1] - incoming[1] * outgoing[0]
        dot = incoming[0] * outgoing[0] + incoming[1] * outgoing[1]
        angle = degrees(atan2(cross, dot))
        if abs(angle) >= TURN_THRESHOLD_DEG:
            candidates.append(TurnPoint(index + 1, travelled, angle))
    kept: list[TurnPoint] = []
    for turn in candidates:
        if kept and turn.distance_m - kept[-1].distance_m < MERGE_M:
            if abs(turn.angle_deg) > abs(kept[-1].angle_deg):
                kept[-1] = turn
            continue
        kept.append(turn)
    return tuple(kept)
