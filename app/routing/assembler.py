"""Assemble directed path geometry and evidence from the traversed arcs."""

from collections import defaultdict
from collections.abc import Iterable
from itertools import groupby

from shapely.geometry import LineString
from shapely.ops import substring

from app.graph.builder import PedestrianGraph
from app.graph.traversal import resolved_connector
from app.models import (
    Coordinate, RouteRequest, RouteResult, RouteStatus, RoutingMode, SegmentClass, SnapResult,
    SurfaceKind, TraversalDiagnostics, TraversedEdge,
)
from app.models.common import Position
from app.routing.cost_policy import signed_ramp_grade
from app.routing.pathfinder import PathStep, QueryArc
from app.snapping.spatial_index import project, unproject

_DECK_CLASSES = {SegmentClass.ELEVATED_PATH, SegmentClass.BRIDGE}


def _slice_geometry(arc: QueryArc) -> tuple[Position, ...]:
    positions = arc.edge.geometry_lonlat
    if arc.fraction == 1.0:
        return positions
    line = LineString(tuple(map(project, positions)))
    sliced = substring(line, arc.start_fraction, arc.end_fraction, normalized=True)
    return tuple(unproject(x, y).as_lon_lat() for x, y in sliced.coords)


def _ordered_ids(values: Iterable[str | None]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value is not None))


def _traversal_audit(
    graph: PedestrianGraph, request: RouteRequest, edges: tuple[TraversedEdge, ...], steps: tuple[PathStep, ...],
    origin: SnapResult, destination: SnapResult,
) -> TraversalDiagnostics:
    distances = defaultdict(float)
    illegal, transfers = 0, 0
    notes: list[str] = []
    verified: list[str] = []
    previous = None
    previous_plane = None
    transfer_since_known = False
    for traversed, step in zip(edges, steps):
        distances[traversed.segment_class] += traversed.physical_length_m
        if previous is not None and (
            previous.to_node != traversed.from_node or previous.geometry_lonlat[-1] != traversed.geometry_lonlat[0]
        ):
            illegal += 1
        previous = traversed
        witness = resolved_connector(graph, step.arc.edge)
        if witness is not None:
            verified.append(witness.connector_id)
            if traversed.segment_class == SegmentClass.ELEVATOR:
                notes.append("Mapped lift connectivity does not establish current elevator availability.")
        elif traversed.connector_id is not None:
            connector = graph.connectors.get(traversed.connector_id)
            if connector is not None:
                notes.append(connector.evidence_note)
        if request.mode == RoutingMode.ELEVATION_AWARE and step.arc.edge.vertical_delta_m is None:
            source = step.arc.edge
            if source.segment_class == SegmentClass.STAIRS and source.step_count is None:
                notes.append("Stair effort uses a provisional cost where step counts and heights are unavailable.")
            if source.segment_class == SegmentClass.RAMP and signed_ramp_grade(source) is None:
                notes.append("Ramp effort uses a provisional cost where incline and height are unavailable.")
        transfer_since_known |= step.completed_transfer
        if witness is None and traversed.surface_kind != SurfaceKind.UNKNOWN:
            plane = traversed.surface_kind == SurfaceKind.ELEVATED
            if previous_plane is not None and plane != previous_plane and not transfer_since_known:
                illegal += 1
            previous_plane, transfer_since_known = plane, False
    for connector_id, run in groupby(steps, key=lambda step: step.arc.edge.connector_id):
        if connector_id is not None and any(step.completed_transfer for step in run):
            transfers += 1

    total = sum(distances.values())
    return TraversalDiagnostics(
        origin_snap=origin, destination_snap=destination, transfer_event_count=transfers,
        verified_connector_ids_used=_ordered_ids(verified), traversed_osm_way_ids=_ordered_ids(e.osm_way_id for e in edges),
        stair_osm_way_ids=_ordered_ids(e.osm_way_id for e in edges if e.segment_class == SegmentClass.STAIRS),
        surface_distance_breakdown_m=distances,
        deck_share_ratio=sum(length for kind, length in distances.items() if kind in _DECK_CLASSES) / total if total else 0.0,
        illegal_transfer_count=illegal, unresolved_notes=_ordered_ids(notes),
        ignored_fields=ignored_request_fields(request.mode),
    )


def ignored_request_fields(mode: RoutingMode) -> tuple[str, ...]:
    return ("origin_level", "destination_level", "preference") if mode == RoutingMode.STANDARD_2D else ()


def assemble_route(
    graph: PedestrianGraph, request: RouteRequest, steps: tuple[PathStep, ...], origin: SnapResult, destination: SnapResult,
) -> RouteResult:
    edges = []
    for i, step in enumerate(steps):
        arc = step.arc
        edge = arc.edge
        geometry = _slice_geometry(arc)
        if i == 0 and arc.start_fraction > 0.0:
            geometry = (origin.snapped_coord.as_lon_lat(), *geometry[1:])
        if i == len(steps) - 1 and arc.end_fraction < 1.0:
            geometry = (*geometry[:-1], destination.snapped_coord.as_lon_lat())
        edges.append(TraversedEdge(
            sequence_index=i, edge_id=edge.edge_id, from_node=arc.from_node, to_node=arc.to_node,
            osm_way_id=edge.osm_way_id, osm_node_ids=edge.osm_node_ids, name=edge.name,
            surface_kind=edge.surface_kind, segment_class=edge.segment_class, effective_layer=edge.effective_layer,
            physical_length_m=edge.length_m * arc.fraction, generalized_cost=step.cost, geometry_lonlat=geometry,
            start_fraction=arc.start_fraction, end_fraction=arc.end_fraction, is_partial_edge=arc.fraction != 1.0,
            connector_id=edge.connector_id, step_free_status=edge.step_free_status,
        ))
    positions: list[Position] = []
    for edge in edges:
        for point in edge.geometry_lonlat:
            if not positions or positions[-1] != point:
                positions.append(point)
    coordinates = tuple(Coordinate(lon=lon, lat=lat) for lon, lat in positions) if positions else (origin.snapped_coord,)
    trace = tuple(edges)
    diagnostics = _traversal_audit(graph, request, trace, steps, origin, destination)
    if diagnostics.illegal_transfer_count:
        raise RuntimeError("Reconstructed path failed its continuity audit")
    return RouteResult(
        status=RouteStatus.OK, site=graph.metadata.site, graph_version=graph.graph_version,
        mode=request.mode, preference=request.preference if request.mode == RoutingMode.ELEVATION_AWARE else None,
        step_free=request.step_free, physical_distance_m=sum(e.physical_length_m for e in edges),
        generalized_cost=sum(e.generalized_cost for e in edges), edges=trace, coordinates=coordinates,
        diagnostics=diagnostics,
    )
