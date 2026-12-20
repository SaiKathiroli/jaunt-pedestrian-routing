"""Read-only queries about a directed edge and its mapped landings."""

from app.graph.builder import PedestrianGraph
from app.models import ConnectorStatus, DirectedEdge, PhysicalConnector, SegmentClass, StepFreeStatus, SurfaceKind


def reverse_twin(graph: PedestrianGraph, edge: DirectedEdge) -> DirectedEdge | None:
    stem, _, direction = edge.edge_id.rpartition(":")
    if direction not in {"f", "r"}:
        return None
    other = graph.edges.get(f"{stem}:{'r' if direction == 'f' else 'f'}")
    if (
        other is not None and (other.from_node, other.to_node) == (edge.to_node, edge.from_node)
        and other.osm_way_id == edge.osm_way_id and other.osm_node_ids == edge.osm_node_ids[::-1]
        and other.geometry_lonlat == edge.geometry_lonlat[::-1]
    ):
        return other
    return None


def resolved_connector(graph: PedestrianGraph, edge: DirectedEdge) -> PhysicalConnector | None:
    connector = graph.connectors.get(edge.connector_id)
    if connector is not None and connector.status == ConnectorStatus.RESOLVED:
        return connector
    return None


def landing_surface(connector: PhysicalConnector, node_id: str) -> SurfaceKind | None:
    if node_id in connector.lower_state_node_ids:
        return SurfaceKind.GROUND
    if node_id in connector.upper_state_node_ids:
        return SurfaceKind.ELEVATED
    return None


def edge_is_eligible(graph: PedestrianGraph, edge: DirectedEdge, *, step_free: bool) -> bool:
    if not edge.access or edge.osm_way_id in graph.forbidden_bridge_way_ids:
        return False
    connector = resolved_connector(graph, edge)
    if edge.segment_class == SegmentClass.ELEVATOR and connector is None:
        return False
    if not step_free:
        return True
    return (
        edge.segment_class != SegmentClass.STAIRS and edge.step_free_status == StepFreeStatus.ELIGIBLE
        and (edge.connector_id is None or (
            connector is not None and connector.step_free_status == StepFreeStatus.ELIGIBLE
        ))
    )
