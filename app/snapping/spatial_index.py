"""Read-only horizontal edge projection and proximity queries."""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from shapely.geometry import LineString, Point, box
from shapely.strtree import STRtree

from app.models import Coordinate, DirectedEdge
from app.models.common import Position

# Same local plane as the NYC audit scripts. Coordinates in the graph remain WGS84.
LAT_ORIGIN = 40.748
LON_ORIGIN = -74.004
LAT_SCALE = 111_195
LON_SCALE = LAT_SCALE * math.cos(math.radians(LAT_ORIGIN))


def project(position: Position) -> tuple[float, float]:
    lon, lat = position
    return (lon - LON_ORIGIN) * LON_SCALE, (lat - LAT_ORIGIN) * LAT_SCALE


def unproject(x: float, y: float) -> Coordinate:
    return Coordinate(lon=LON_ORIGIN + x / LON_SCALE, lat=LAT_ORIGIN + y / LAT_SCALE)


@dataclass(frozen=True, slots=True)
class IndexedEdgeHit:
    edge: DirectedEdge
    edge_fraction: float
    projected_coord: Coordinate
    horizontal_distance_m: float


@dataclass(frozen=True, slots=True, init=False, eq=False)
class EdgeSpatialIndex:
    """Indexes directed edges without selecting a routing mode or snap policy."""

    _edges: tuple[DirectedEdge, ...]
    _lines: tuple[LineString, ...]
    _tree: STRtree

    def __init__(self, edges: Mapping[str, DirectedEdge]) -> None:
        walkable = tuple(edge for edge in edges.values() if edge.access and edge.length_m > 0)
        lines = tuple(LineString(tuple(map(project, edge.geometry_lonlat))) for edge in walkable)
        object.__setattr__(self, "_edges", walkable)
        object.__setattr__(self, "_lines", lines)
        object.__setattr__(self, "_tree", STRtree(lines))

    @property
    def indexed_edge_count(self) -> int:
        return len(self._edges)

    def query_nearby(self, coord: Coordinate, radius_m: float) -> tuple[IndexedEdgeHit, ...]:
        if not math.isfinite(radius_m) or radius_m < 0:
            raise ValueError("search radius must be finite and nonnegative")
        x, y = project(coord.as_lon_lat())
        origin = Point(x, y)
        area = box(x - radius_m, y - radius_m, x + radius_m, y + radius_m) if radius_m else origin
        hits = []
        for index in self._tree.query(area):
            line = self._lines[index]
            fraction = line.project(origin, normalized=True)
            point = line.interpolate(fraction, normalized=True)
            distance = origin.distance(point)
            if distance <= radius_m:
                hits.append(IndexedEdgeHit(self._edges[index], fraction, unproject(point.x, point.y), distance))
        return tuple(sorted(hits, key=lambda hit: (hit.horizontal_distance_m, hit.edge.edge_id, hit.edge_fraction)))
