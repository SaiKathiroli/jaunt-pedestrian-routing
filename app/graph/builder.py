"""Build the immutable graph from accepted, directed OSM source segments."""

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from math import dist
from pathlib import Path
from types import MappingProxyType

import networkx as nx

from app.graph.access import access_restriction, evaluate_pedestrian_access, step_free_status
from app.graph.annotations import WayAnnotation, annotate_walkable_ways, find_underpass_segments
from app.graph.connectors import ConnectorResolutionBundle, resolve_physical_connectors
from app.graph.evidence import CorridorEvidence, ProjectedCrossing, load_corridor_evidence
from app.graph.importer import ParsedOSMDataset, import_osm_extract
from app.models import (
    ConnectorStatus, DirectedEdge, GraphMetadata, GraphNode, LayerEvidence, PhysicalConnector,
    SegmentClass, SiteId, StepFreeStatus, SurfaceKind,
)
from app.snapping.spatial_index import EdgeSpatialIndex, project

BUILDER_RULES_VERSION = "m2-t04-v1"


@dataclass(frozen=True, slots=True)
class PedestrianGraph:
    metadata: GraphMetadata
    nodes: Mapping[str, GraphNode]
    edges: Mapping[str, DirectedEdge]
    outgoing: Mapping[str, tuple[str, ...]]
    incoming: Mapping[str, tuple[str, ...]]
    connectors: Mapping[str, PhysicalConnector]
    spatial_index: EdgeSpatialIndex
    forbidden_bridge_way_ids: frozenset[str]
    excluded_way_ids_by_reason: Mapping[str, frozenset[str]]
    disconnected_projected_crossings: tuple[ProjectedCrossing, ...]
    way_annotations: Mapping[str, WayAnnotation]
    duplicate_zero_segments_skipped: int
    blocked_node_segments_skipped: int
    _by_way: Mapping[str, tuple[str, ...]]

    @property
    def graph_version(self) -> str:
        return self.metadata.graph_version

    @property
    def nx_graph(self) -> nx.MultiDiGraph:
        """Independent frozen NetworkX snapshot for graph algorithms and diagnostics."""
        graph = nx.MultiDiGraph()
        graph.add_nodes_from(self.nodes)
        for edge in self.edges.values():
            graph.add_edge(edge.from_node, edge.to_node, key=edge.edge_id, length_m=edge.length_m)
        return nx.freeze(graph)

    def get_outgoing_edges(self, node_id: str) -> tuple[DirectedEdge, ...]:
        return tuple(self.edges[i] for i in self.outgoing.get(node_id, ()))

    def get_way_edges(self, osm_way_id: str) -> tuple[DirectedEdge, ...]:
        return tuple(self.edges[i] for i in self._by_way.get(osm_way_id, ()))


def _edge_step_free(way, a, b, connector):
    status = step_free_status(way.tags, a.tags, b.tags)
    if connector and connector.step_free_status == StepFreeStatus.BLOCKED:
        return StepFreeStatus.BLOCKED
    if status == StepFreeStatus.ELIGIBLE and (
        connector and connector.step_free_status == StepFreeStatus.UNKNOWN
    ):
        return StepFreeStatus.UNKNOWN
    return status


def _build_way_edges(dataset, ways, directions, annotations, resolved, connectors, underpasses):
    site, nodes = dataset.metadata.site, dataset.nodes
    edges = {}
    zero_skips = blocked_skips = 0
    denied_nodes = {i for i, node in nodes.items() if access_restriction(node.tags)}
    for identifier, way in ways.items():
        policy, annotation = directions[identifier], annotations[identifier]
        connector_id = resolved.way_to_connector_id.get(identifier)
        connector = connectors.get(connector_id)
        if annotation.segment_class == SegmentClass.ELEVATOR and (
            connector is None or connector.status != ConnectorStatus.RESOLVED
        ):
            continue
        for index, (a, b) in enumerate(zip(way.node_ids, way.node_ids[1:])):
            positions = (nodes[a].as_lon_lat(), nodes[b].as_lon_lat())
            if positions[0] == positions[1]:
                zero_skips += 1
                continue
            if a in denied_nodes or b in denied_nodes:
                blocked_skips += 1
                continue
            structure = underpasses.get((identifier, index))
            segment_class = SegmentClass.UNDERPASS if structure else annotation.segment_class
            length = dist(*map(project, positions))
            tags = way.tags
            step_count = tags.get("step_count", "")
            for allowed, suffix, source, target, points in (
                (policy.allow_forward, "f", a, b, positions), (policy.allow_backward, "r", b, a, positions[::-1]),
            ):
                if not allowed:
                    continue
                edge_id = f"{site}:{identifier}:{index}:{suffix}"
                edge = DirectedEdge(
                    edge_id=edge_id,
                    from_node=resolved.landing_states.get((source, identifier), source),
                    to_node=resolved.landing_states.get((target, identifier), target),
                    site=site, osm_way_id=identifier, osm_node_ids=(source, target), geometry_lonlat=points,
                    name=tags.get("name"), length_m=length, segment_class=segment_class, access=True,
                    surface_id=annotation.surface_id, surface_kind=annotation.surface_kind,
                    effective_layer=annotation.effective_layer, raw_layer=tags.get("layer"),
                    layer_evidence=annotation.layer_evidence, connector_id=connector_id,
                    under_structure_id=structure, step_free_status=_edge_step_free(way, nodes[a], nodes[b], connector),
                    incline_raw=tags.get("incline"), step_count=int(step_count) if step_count.isdecimal() else None,
                    original_tags=tags, conditions={key: value for key, value in tags.items()
                                                     if key.endswith(":conditional") or key == "opening_hours"},
                )
                edges[edge_id] = edge
    return edges, zero_skips, blocked_skips


def _add_elevator_edges(dataset: ParsedOSMDataset, edges, resolved: ConnectorResolutionBundle, connectors):
    site, nodes = dataset.metadata.site, dataset.nodes
    for lift in resolved.elevators:
        connector = connectors[lift.connector_id]
        a, b = lift.lower_source_node_id, lift.upper_source_node_id
        tags = nodes[a].tags if lift.source_way_id is None else dataset.ways[lift.source_way_id].tags
        for allowed, direction, start, end, source, target in (
            (lift.allow_forward, "up", lift.lower_node_id, lift.upper_node_id, a, b),
            (lift.allow_backward, "down", lift.upper_node_id, lift.lower_node_id, b, a),
        ):
            if not allowed:
                continue
            points = tuple(dict.fromkeys((nodes[source].as_lon_lat(), nodes[target].as_lon_lat())))
            edge_id = f"{lift.connector_id}:{direction}"
            edges[edge_id] = DirectedEdge(
                edge_id=edge_id, site=site, from_node=start, to_node=end, geometry_lonlat=points,
                osm_way_id=lift.source_way_id, osm_node_ids=tuple(dict.fromkeys((source, target))),
                length_m=dist(*map(project, points)) if len(points) == 2 else 0.0,
                access=True, segment_class=SegmentClass.ELEVATOR, connector_id=lift.connector_id,
                step_free_status=connector.step_free_status, original_tags=tags, name=connector.near_street,
                layer_evidence=LayerEvidence(kind="audited", source_ref=lift.connector_id),
            )


def _node_states(dataset, edges, connectors):
    outgoing, incoming, by_way, incident = (defaultdict(list) for _ in range(4))
    source_nodes = {}
    for identifier, edge in edges.items():
        outgoing[edge.from_node].append(identifier)
        incoming[edge.to_node].append(identifier)
        incident[edge.from_node].append(edge)
        incident[edge.to_node].append(edge)
        source_nodes[edge.from_node] = edge.osm_node_ids[0]
        source_nodes[edge.to_node] = edge.osm_node_ids[-1]
        if edge.osm_way_id is not None:
            by_way[edge.osm_way_id].append(identifier)
    landing_refs = {}
    for c in connectors.values():
        if c.status == ConnectorStatus.RESOLVED:
            for i in (*c.lower_state_node_ids, *c.upper_state_node_ids):
                landing_refs.setdefault(i, c.connector_id)
    nodes = {}
    for identifier, source_id in source_nodes.items():
        source = dataset.nodes[source_id]
        candidates = {(e.surface_kind, e.effective_layer, e.surface_id) for e in incident[identifier]
                      if e.surface_kind != SurfaceKind.UNKNOWN}
        if len(candidates) == 1:
            surface, layer, surface_id = next(iter(candidates))
            witness = next(e for e in incident[identifier] if e.surface_kind == surface)
            raw_layer, evidence = witness.raw_layer, witness.layer_evidence
        else:
            surface, layer, surface_id, raw_layer = SurfaceKind.UNKNOWN, None, None, None
            evidence = LayerEvidence()
        nodes[identifier] = GraphNode(
            node_id=identifier, osm_node_id=source_id, site=dataset.metadata.site, lat=source.lat, lon=source.lon,
            surface_id=surface_id, surface_kind=surface, effective_layer=layer,
            raw_layer=source.tags.get("layer", raw_layer), osm_level=source.tags.get("level"),
            landing_ref=landing_refs.get(identifier), layer_evidence=evidence,
        )
    return (
        nodes, {i: tuple(outgoing[i]) for i in nodes}, {i: tuple(incoming[i]) for i in nodes},
        {i: tuple(items) for i, items in by_way.items()},
    )


def build_graph_from_dataset(
    dataset: ParsedOSMDataset, *, evidence: CorridorEvidence | None = None,
    enable_continuity_recovery: bool = True,
) -> PedestrianGraph:
    site = dataset.metadata.site
    evidence = evidence or CorridorEvidence()
    excluded = defaultdict(set)
    ways, directions = {}, {}
    forbidden = set(evidence.forbidden_bridge_way_ids)
    for identifier, way in sorted(dataset.ways.items()):
        decision = evaluate_pedestrian_access(way, site, forbidden_way_ids=evidence.forbidden_bridge_way_ids)
        if decision.allowed:
            ways[identifier] = way
            directions[identifier] = decision
        else:
            excluded[decision.reason].add(identifier)
            if decision.is_forbidden_bridge_corridor:
                forbidden.add(identifier)
    annotations = annotate_walkable_ways(
        site, dataset.nodes, ways, evidence, enable_continuity_recovery=enable_continuity_recovery,
    )
    resolved = resolve_physical_connectors(site, dataset.nodes, dataset.ways, ways, annotations, directions, evidence)
    annotations.update(resolved.upper_stub_annotations)
    connectors = {c.connector_id: c for c in resolved.connectors}
    underpasses = find_underpass_segments(dataset.nodes, ways, annotations)
    edges, zero_skips, blocked_skips = _build_way_edges(
        dataset, ways, directions, annotations, resolved, connectors, underpasses,
    )
    _add_elevator_edges(dataset, edges, resolved, connectors)
    nodes, outgoing, incoming, by_way = _node_states(dataset, edges, connectors)
    counts = Counter(c.status for c in connectors.values())
    inputs = {"corridor_audit": evidence.checksum} if evidence.checksum else {}
    rules = f"{BUILDER_RULES_VERSION}:continuity={int(enable_continuity_recovery)}"
    metadata = GraphMetadata(
        site=site, graph_version=GraphMetadata.derive_version(dataset.metadata, rules, inputs),
        builder_rules_version=rules, snapshot=dataset.metadata, bounds=dataset.metadata.bounds,
        node_count=len(nodes), directed_edge_count=len(edges),
        resolved_connector_count=counts[ConnectorStatus.RESOLVED],
        unresolved_connector_count=counts[ConnectorStatus.UNRESOLVED],
        excluded_way_counts={reason: len(ids) for reason, ids in excluded.items()},
        limitations=("Static snapshot and modeled connectivity. Lift operations and walking heights are unverified.",),
    )
    return PedestrianGraph(
        metadata, MappingProxyType(nodes), MappingProxyType(edges), MappingProxyType(outgoing),
        MappingProxyType(incoming), MappingProxyType(connectors), EdgeSpatialIndex(edges), frozenset(forbidden),
        MappingProxyType({reason: frozenset(ids) for reason, ids in excluded.items()}),
        evidence.crossings, MappingProxyType(annotations), zero_skips, blocked_skips, MappingProxyType(by_way),
    )


def load_site_graph(
    site: SiteId | str, data_dir: Path | str = "data", *, enable_continuity_recovery: bool = True,
) -> PedestrianGraph:
    site, directory = SiteId(site), Path(data_dir)
    dataset = import_osm_extract(site, directory / f"{site}.osm", directory / "manifest.json")
    evidence = load_corridor_evidence(dataset, directory / f"audit-{site}.json")
    return build_graph_from_dataset(dataset, evidence=evidence, enable_continuity_recovery=enable_continuity_recovery)
