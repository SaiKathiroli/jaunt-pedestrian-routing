"""Directed Dijkstra over a query-local edge overlay."""

from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
import heapq
from types import MappingProxyType
from typing import NamedTuple

from app.graph.builder import PedestrianGraph
from app.graph.traversal import landing_surface, resolved_connector, reverse_twin
from app.models import DirectedEdge, RouteRequest, SnapResult, SurfaceKind
from app.routing.cost_policy import CostPolicy

_ORIGIN = "__ORIGIN__"
_DESTINATION = "__DEST__"
_UNKNOWN_PLANE = -1


def _plane(surface: SurfaceKind | None) -> int:
    if surface == SurfaceKind.ELEVATED:
        return 1
    if surface in {SurfaceKind.GROUND, SurfaceKind.BELOW_GROUND}:
        return 0
    return _UNKNOWN_PLANE


class _State(NamedTuple):
    node_id: str
    plane: int
    connector_id: str = ""


@dataclass(frozen=True, slots=True)
class QueryArc:
    edge: DirectedEdge
    from_node: str
    to_node: str
    start_fraction: float = 0.0
    end_fraction: float = 1.0

    @property
    def fraction(self) -> float:
        return self.end_fraction - self.start_fraction


@dataclass(frozen=True, slots=True)
class _QueryOverlay:
    graph: PedestrianGraph
    start: _State
    target_node: str
    target_plane: int
    extra: Mapping[str, tuple[QueryArc, ...]]

    def outgoing(self, node: str) -> Iterator[QueryArc]:
        for edge in self.graph.get_outgoing_edges(node):
            yield QueryArc(edge, node, edge.to_node)
        yield from self.extra.get(node, ())


def _directed_positions(graph: PedestrianGraph, snap: SnapResult) -> tuple[tuple[DirectedEdge, float], ...]:
    edge = graph.edges[snap.selected_edge_id]
    reverse = reverse_twin(graph, edge)
    base = ((edge, snap.edge_fraction),)
    return (*base, (reverse, 1.0 - snap.edge_fraction)) if reverse is not None else base


def _endpoint(edge: DirectedEdge, fraction: float, virtual: str) -> str:
    if fraction == 0.0:
        return edge.from_node
    if fraction == 1.0:
        return edge.to_node
    return virtual


def _overlay(graph: PedestrianGraph, origin: SnapResult, destination: SnapResult) -> _QueryOverlay:
    origins, destinations = _directed_positions(graph, origin), _directed_positions(graph, destination)
    source = _endpoint(*origins[0], _ORIGIN)
    target = _endpoint(*destinations[0], _DESTINATION)
    extra = defaultdict(list)
    if source == _ORIGIN:
        for edge, fraction in origins:
            extra[source].append(QueryArc(edge, source, edge.to_node, start_fraction=fraction))
    if target == _DESTINATION:
        for edge, fraction in destinations:
            extra[edge.from_node].append(QueryArc(edge, edge.from_node, target, end_fraction=fraction))
    if source == _ORIGIN and target == _DESTINATION:
        destination_fractions = {edge.edge_id: fraction for edge, fraction in destinations}
        for edge, start in origins:
            end = destination_fractions.get(edge.edge_id)
            if end is not None and end > start:
                extra[source].append(QueryArc(edge, source, target, start, end))
    start_plane = _plane(origin.selected_surface_kind)
    origin_connector = resolved_connector(graph, origins[0][0])
    active = origin_connector.connector_id if origin_connector is not None and start_plane == _UNKNOWN_PLANE else ""
    return _QueryOverlay(
        graph, _State(source, start_plane, active), target, _plane(destination.selected_surface_kind),
        MappingProxyType({node: tuple(arcs) for node, arcs in extra.items()}),
    )


def _advance(graph: PedestrianGraph, state: _State, arc: QueryArc) -> tuple[_State, bool] | None:
    """Keep the last evidenced plane until a resolved connector reaches a documented landing."""
    connector = resolved_connector(graph, arc.edge)
    if connector is not None:
        entry = landing_surface(connector, arc.from_node)
        if entry is not None or state.connector_id == connector.connector_id or state.node_id == _ORIGIN:
            entry_plane = _plane(entry)
            if entry_plane != _UNKNOWN_PLANE and state.plane not in (_UNKNOWN_PLANE, entry_plane):
                return None
            active_plane = entry_plane if entry_plane != _UNKNOWN_PLANE else state.plane
            exit_plane = _plane(landing_surface(connector, arc.to_node))
            if exit_plane == _UNKNOWN_PLANE:
                return _State(arc.to_node, active_plane, connector.connector_id), False
            changed = active_plane != _UNKNOWN_PLANE and exit_plane != active_plane
            return _State(arc.to_node, exit_plane, connector.connector_id), changed
    plane = _plane(arc.edge.surface_kind)
    if plane != _UNKNOWN_PLANE and state.plane not in (_UNKNOWN_PLANE, plane):
        return None
    return _State(arc.to_node, state.plane if plane == _UNKNOWN_PLANE else plane), False


@dataclass(frozen=True, slots=True)
class PathStep:
    arc: QueryArc
    cost: float
    completed_transfer: bool


def _same_snap(graph: PedestrianGraph, first: SnapResult, second: SnapResult) -> bool:
    return any(
        edge.edge_id == second.selected_edge_id
        and (fraction == second.edge_fraction or first.snapped_coord == second.snapped_coord)
        for edge, fraction in _directed_positions(graph, first)
    )


def shortest_path(
    policy: CostPolicy, request: RouteRequest, origin: SnapResult, destination: SnapResult,
) -> tuple[PathStep, ...] | None:
    graph = policy.graph
    overlay = _overlay(graph, origin, destination)
    if _same_snap(graph, origin, destination):
        return ()
    start = overlay.start
    distances = {start: 0.0}
    previous: dict[_State, tuple[_State, PathStep]] = {}
    queue = [(0.0, start)]
    while queue:
        distance, state = heapq.heappop(queue)
        if distance != distances[state]:
            continue
        if state.node_id == overlay.target_node and (
            overlay.target_plane == _UNKNOWN_PLANE or overlay.target_plane == state.plane
        ):
            steps = []
            while state != start:
                state, step = previous[state]
                steps.append(step)
            return tuple(reversed(steps))
        for arc in sorted(overlay.outgoing(state.node_id), key=lambda item: (item.edge.edge_id, item.to_node)):
            next_step = _advance(graph, state, arc)
            if next_step is None:
                continue
            cost = policy.compute_edge_cost(
                arc.edge, request.mode, request.preference, step_free=request.step_free, fraction=arc.fraction,
            )
            if cost is None:
                continue
            target, transferred = next_step
            candidate = distance + cost
            if candidate < distances.get(target, float("inf")):
                distances[target] = candidate
                previous[target] = (state, PathStep(arc, cost, transferred))
                heapq.heappush(queue, (candidate, target))
    return None
