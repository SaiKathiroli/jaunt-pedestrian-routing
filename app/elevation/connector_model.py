"""Group traversed connector edges into physical transitions and interpolate their heights.

A multi-way staircase or ramp is one transition from the surface before it to the surface after
it. Heights inside the run follow `z(d) = z_entry + (d - d_entry) / run × (z_exit - z_entry)`. A
point lift has no horizontal run, so it contributes two samples at one distance and a null grade.
Reversing the traversal swaps the landings and negates the delta.
"""

from dataclasses import dataclass

from pydantic import NonNegativeInt

from app.elevation.structural_model import CONNECTOR_CLASSES, SurfaceReading, unknown_reading
from app.graph.builder import PedestrianGraph
from app.models import ElevationConfidence, SegmentClass, TraversedEdge
from app.models.common import Distance, Model, NonEmptyString

ZERO_RUN_M = 1e-6


def is_connector_edge(edge: TraversedEdge) -> bool:
    return edge.connector_id is not None or edge.segment_class in CONNECTOR_CLASSES


@dataclass(frozen=True, slots=True)
class ConnectorRun:
    edge_indexes: tuple[int, ...]
    connector_id: str | None
    connector_type: SegmentClass
    entry_node: str
    exit_node: str

    @property
    def first(self) -> int:
        return self.edge_indexes[0]

    @property
    def last(self) -> int:
        return self.edge_indexes[-1]


def connector_runs(edges: tuple[TraversedEdge, ...], graph: PedestrianGraph) -> tuple[ConnectorRun, ...]:
    """Maximal runs of consecutive connector edges with the same connector ID (or none)."""
    runs, index = [], 0
    while index < len(edges):
        if not is_connector_edge(edges[index]):
            index += 1
            continue
        key, end = edges[index].connector_id, index
        while end + 1 < len(edges) and is_connector_edge(edges[end + 1]) and edges[end + 1].connector_id == key:
            end += 1
        run_edges = edges[index:end + 1]
        connector = graph.connectors.get(key) if key is not None else None
        if connector is not None:
            kind = SegmentClass(connector.connector_type.value)
        else:
            kind = next(e.segment_class for e in run_edges if e.segment_class in CONNECTOR_CLASSES)
        runs.append(ConnectorRun(tuple(range(index, end + 1)), key, kind, run_edges[0].from_node, run_edges[-1].to_node))
        index = end + 1
    return tuple(runs)


class ConnectorTransition(Model):
    connector_id: NonEmptyString | None
    connector_type: SegmentClass
    edge_indexes: tuple[NonNegativeInt, ...]
    entry_distance_m: Distance
    exit_distance_m: Distance
    horizontal_run_m: Distance
    elevation_entry_m: float | None
    elevation_exit_m: float | None
    elevation_delta_m: float | None
    grade_pct: float | None
    is_known: bool
    entry_source_ref: str | None = None
    exit_source_ref: str | None = None


def build_transition(run: ConnectorRun, entry_distance: float, exit_distance: float,
                     entry: SurfaceReading, exit_: SurfaceReading) -> ConnectorTransition:
    horizontal = max(exit_distance - entry_distance, 0.0)
    known = entry.known and exit_.known
    delta = exit_.elevation_m - entry.elevation_m if known else None
    grade = round(100 * delta / horizontal, 2) if known and horizontal > ZERO_RUN_M else None
    return ConnectorTransition(
        connector_id=run.connector_id, connector_type=run.connector_type, edge_indexes=run.edge_indexes,
        entry_distance_m=entry_distance, exit_distance_m=exit_distance, horizontal_run_m=horizontal,
        elevation_entry_m=entry.elevation_m, elevation_exit_m=exit_.elevation_m, elevation_delta_m=delta,
        grade_pct=grade, is_known=known, entry_source_ref=entry.source_ref, exit_source_ref=exit_.source_ref,
    )


def interior_reading(transition: ConnectorTransition, distance: float) -> SurfaceReading:
    """Height at a distance strictly inside a connector run with positive horizontal length."""
    source = transition.connector_id or f"{transition.connector_type}:unlinked"
    if not transition.is_known or transition.horizontal_run_m <= ZERO_RUN_M:
        return unknown_reading("Connector landing height is unknown.", source_ref=source)
    t = (distance - transition.entry_distance_m) / transition.horizontal_run_m
    t = min(max(t, 0.0), 1.0)
    height = transition.elevation_entry_m + t * transition.elevation_delta_m
    return SurfaceReading(height, ElevationConfidence.CONNECTOR_INFERRED, source)
