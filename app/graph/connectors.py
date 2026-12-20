"""Resolve reviewed portals, staircase groups and explicit elevator transfers."""

from collections import defaultdict, deque
from collections.abc import Mapping
from dataclasses import dataclass
from math import dist
from types import MappingProxyType

from app.graph.access import AccessDecision, access_restriction, pedestrian_directions, step_free_status
from app.graph.annotations import INTERIOR_PATHS, STREET_FOOTWAYS, WayAnnotation, index_ways_by_node
from app.graph.evidence import AccessTrace, CorridorEvidence
from app.models import (
    ConnectorStatus, ConnectorType, LayerEvidence, OSMNode, OSMWay, PhysicalConnector,
    SegmentClass, SiteId, StepFreeStatus, SurfaceKind,
)
from app.snapping.spatial_index import project

LOWER_SURFACES = {SurfaceKind.GROUND, SurfaceKind.BELOW_GROUND}
MAX_UPPER_LANDING_STUB_M = 30.0


@dataclass(frozen=True, slots=True)
class ElevatorResolution:
    connector_id: str
    lower_node_id: str
    upper_node_id: str
    lower_source_node_id: str
    upper_source_node_id: str
    source_way_id: str | None
    allow_forward: bool
    allow_backward: bool


@dataclass(frozen=True, slots=True)
class ConnectorResolutionBundle:
    connectors: tuple[PhysicalConnector, ...]
    way_to_connector_id: Mapping[str, str]
    landing_states: Mapping[tuple[str, str], str]
    elevators: tuple[ElevatorResolution, ...]
    upper_stub_annotations: Mapping[str, WayAnnotation]


def _upper_landing_stub(
    lift_id: str, way: OSMWay, nodes: Mapping[str, OSMNode], incident: Mapping[str, set[str]],
    annotations: Mapping[str, WayAnnotation],
) -> WayAnnotation | None:
    if (
        way.tags["highway"] not in INTERIOR_PATHS or way.tags.get("footway") in STREET_FOOTWAYS
        or any(tag in way.tags for tag in ("layer", "level", "bridge", "tunnel"))
        or lift_id not in (way.node_ids[0], way.node_ids[-1])
    ):
        return None
    other = way.node_ids[-1] if way.node_ids[0] == lift_id else way.node_ids[0]
    neighbors = incident.get(other, set()) - {way.osm_id}
    if not neighbors or any(annotations[i].surface_kind != SurfaceKind.ELEVATED for i in neighbors):
        return None
    if any(incident.get(node, set()) - {way.osm_id} for node in way.node_ids[1:-1]) or any(
        access_restriction(nodes[n].tags) for n in way.node_ids
    ):
        return None
    points = [project(nodes[node].as_lon_lat()) for node in way.node_ids]
    if not 0 < sum(dist(a, b) for a, b in zip(points, points[1:])) <= MAX_UPPER_LANDING_STUB_M:
        return None
    surfaces = {annotations[i].surface_id for i in neighbors}
    if len(surfaces) != 1:
        return None
    return WayAnnotation(
        SegmentClass.ELEVATED_PATH, SurfaceKind.ELEVATED, 1, surfaces.pop(),
        LayerEvidence(kind="propagated", source_ref=",".join(f"way/{i}" for i in sorted(neighbors))),
    )


def _has_incident_segment(node_id: str, way: OSMWay, nodes: Mapping[str, OSMNode]) -> bool:
    position = nodes[node_id].as_lon_lat()
    for a, b in zip(way.node_ids, way.node_ids[1:]):
        if node_id in (a, b):
            other = nodes[b if a == node_id else a]
            if other.as_lon_lat() != position and not access_restriction(other.tags):
                return True
    return False


def _point_lifts(
    site: SiteId, nodes: Mapping[str, OSMNode], walkable_ways: Mapping[str, OSMWay],
    annotations: Mapping[str, WayAnnotation], incident: Mapping[str, set[str]],
) -> tuple[list[PhysicalConnector], list[ElevatorResolution], dict[tuple[str, str], str], dict[str, WayAnnotation]]:
    connectors, transfers, states, stub_annotations = [], [], {}, {}
    for identifier, node in sorted(nodes.items()):
        if node.tags.get("highway") != "elevator":
            continue
        connector_id = f"{site}:elevator:{identifier}"
        lower, upper, unknown = set(), set(), set()
        stubs = {}
        for way_id in incident.get(identifier, ()):
            way = walkable_ways[way_id]
            if not _has_incident_segment(identifier, way, nodes):
                continue
            annotation = annotations[way_id]
            stub = _upper_landing_stub(identifier, way, nodes, incident, annotations)
            if annotation.surface_kind == SurfaceKind.ELEVATED or stub:
                upper.add(way_id)
                if stub:
                    stubs[way_id] = stub
            elif annotation.surface_kind in LOWER_SURFACES:
                lower.add(way_id)
            else:
                unknown.add(way_id)

        lower_id, upper_id = f"{identifier}:ground", f"{identifier}:elevated"
        # Unclassified approaches never inherit one of the two landing states.
        if (lower and upper) or (unknown and (lower or upper or len(unknown) > 1)):
            states.update(((identifier, i), lower_id) for i in lower)
            states.update(((identifier, i), upper_id) for i in upper)
            states.update(((identifier, i), f"{identifier}:approach:{i}") for i in unknown)
        forward, backward = pedestrian_directions(node.tags)
        blocked = bool(access_restriction(node.tags)) or not (forward or backward)
        resolved = bool(lower and upper) and not blocked
        status = ConnectorStatus.RESOLVED if resolved else (
            ConnectorStatus.BLOCKED if blocked else ConnectorStatus.UNRESOLVED
        )
        if resolved:
            stub_annotations.update(stubs)
            transfers.append(ElevatorResolution(
                connector_id, lower_id, upper_id, identifier, identifier, None, forward, backward,
            ))
        sole_approach_tags = [
            walkable_ways[next(iter(landing))].tags for landing in (lower, upper) if len(landing) == 1
        ]
        note = (
            f"Shared OSM elevator point has {len(lower)} lower and {len(upper)} upper approaches."
            if resolved else
            f"Transfer unavailable in this snapshot ({len(lower)} lower, {len(upper)} upper approaches)."
        )
        connectors.append(PhysicalConnector(
            connector_id=connector_id, site=site, connector_type=ConnectorType.ELEVATOR,
            status=status, source_osm_type="node", source_osm_ids=(identifier,),
            lower_state_node_ids=(lower_id,) if resolved else (),
            upper_state_node_ids=(upper_id,) if resolved else (),
            step_free_status=step_free_status(node.tags, *sole_approach_tags) if resolved else StepFreeStatus.UNKNOWN,
            near_street=node.tags.get("name"), evidence_note=note,
        ))
    return connectors, transfers, states, stub_annotations


def _reachable_within(
    start: str, dest: str, group: Mapping[str, OSMWay], directions: Mapping[str, AccessDecision],
    nodes: Mapping[str, OSMNode],
) -> bool:
    adjacent = defaultdict(set)
    for identifier, way in group.items():
        policy = directions[identifier]
        for a, b in zip(way.node_ids, way.node_ids[1:]):
            if a == b or nodes[a].as_lon_lat() == nodes[b].as_lon_lat():
                continue
            if access_restriction(nodes[a].tags) or access_restriction(nodes[b].tags):
                continue
            if policy.allow_forward:
                adjacent[a].add(b)
            if policy.allow_backward:
                adjacent[b].add(a)
    for origin, target in ((start, dest), (dest, start)):
        visited = {origin}
        pending = deque([origin])
        while pending:
            current = pending.popleft()
            if current == target:
                return True
            fresh = adjacent[current] - visited
            visited.update(fresh)
            pending.extend(fresh)
    return False


def _connector(
    site: SiteId, trace: AccessTrace, ways: Mapping[str, OSMWay], nodes: Mapping[str, OSMNode],
    annotations: Mapping[str, WayAnnotation], incident: Mapping[str, set[str]],
    directions: Mapping[str, AccessDecision],
) -> PhysicalConnector:
    members = set(trace.way_ids)
    group = {i: ways[i] for i in trace.way_ids if i in ways}
    lower = any(annotations[i].surface_kind in LOWER_SURFACES
                for i in incident.get(trace.street_node_id, set()) - members)
    upper = any(annotations[i].surface_kind == SurfaceKind.ELEVATED
                for i in incident.get(trace.deck_node_id, set()) - members)
    connected = lower and upper and set(group) == members and _reachable_within(
        trace.street_node_id, trace.deck_node_id, group, directions, nodes,
    )
    resolved = trace.reviewed and connected
    status = ConnectorStatus.RESOLVED if resolved else ConnectorStatus.UNRESOLVED
    if trace.kind == ConnectorType.STAIRS:
        free = StepFreeStatus.BLOCKED
    elif resolved:
        free = step_free_status(
            *(w.tags for w in group.values()),
            *(nodes[n].tags for n in {n for w in group.values() for n in w.node_ids}),
        )
    else:
        free = StepFreeStatus.UNKNOWN
    note = f"Audited {trace.name} connection." if resolved else (
        f"Unresolved {trace.name} access (lower link={lower}, upper link={upper}, reviewed={trace.reviewed})."
    )
    return PhysicalConnector(
        connector_id=f"{site}:{trace.kind}:{trace.way_ids[0]}", site=site, connector_type=trace.kind, status=status,
        source_osm_type="multi_way" if len(trace.way_ids) > 1 else "way", source_osm_ids=trace.way_ids,
        lower_state_node_ids=(trace.street_node_id,) if lower else (),
        upper_state_node_ids=(trace.deck_node_id,) if upper else (), step_free_status=free,
        near_street=trace.name, evidence_note=f"{note} {trace.note}".strip(),
    )


def _area_lift(
    site: SiteId, trace: AccessTrace, all_ways: Mapping[str, OSMWay], walkable_ways: Mapping[str, OSMWay],
    nodes: Mapping[str, OSMNode], annotations: Mapping[str, WayAnnotation], incident: Mapping[str, set[str]],
) -> tuple[PhysicalConnector, ElevatorResolution | None]:
    area = next((all_ways[i] for i in trace.way_ids if all_ways[i].tags.get("highway") == "elevator"), None)
    area_nodes = set(area.node_ids) if area else set()
    lower = {
        n for i in trace.way_ids if i in walkable_ways and annotations[i].surface_kind in LOWER_SURFACES
        for n in walkable_ways[i].node_ids if n in area_nodes
    }
    upper = trace.deck_node_id
    lower_id = next(iter(lower)) if len(lower) == 1 else None
    forward, backward = pedestrian_directions(area.tags) if area else (False, False)
    resolved = (
        area is not None and trace.reviewed and lower_id is not None and lower_id != upper
        and upper in area_nodes and not access_restriction(area.tags)
        and any(annotations[i].surface_kind == SurfaceKind.ELEVATED for i in incident.get(upper, ()))
        and not any(access_restriction(nodes[n].tags) for n in (lower_id, upper)) and (forward or backward)
    )
    source = area.osm_id if area else trace.way_ids[0]
    connector_id = f"{site}:elevator:{source}"
    connector = PhysicalConnector(
        connector_id=connector_id, site=site, connector_type=ConnectorType.ELEVATOR,
        status=ConnectorStatus.RESOLVED if resolved else ConnectorStatus.UNRESOLVED,
        source_osm_type="way", source_osm_ids=(source,),
        lower_state_node_ids=(lower_id,) if resolved else (), upper_state_node_ids=(upper,) if resolved else (),
        step_free_status=step_free_status(area.tags, nodes[lower_id].tags, nodes[upper].tags)
        if resolved else StepFreeStatus.UNKNOWN,
        near_street=trace.name, evidence_note=trace.note or "Audited area elevator entrances.",
    )
    transfer = ElevatorResolution(
        connector_id, lower_id, upper, lower_id, upper, source, forward, backward,
    ) if resolved else None
    return connector, transfer


def resolve_physical_connectors(
    site: SiteId, nodes: Mapping[str, OSMNode], all_ways: Mapping[str, OSMWay],
    walkable_ways: Mapping[str, OSMWay], annotations: Mapping[str, WayAnnotation],
    directions: Mapping[str, AccessDecision], evidence: CorridorEvidence,
) -> ConnectorResolutionBundle:
    incident = index_ways_by_node(walkable_ways)
    connectors, elevators, states, stub_annotations = _point_lifts(site, nodes, walkable_ways, annotations, incident)
    way_ids = {}
    for trace in evidence.access_traces:
        if trace.kind == ConnectorType.ELEVATOR:
            connector, transfer = _area_lift(site, trace, all_ways, walkable_ways, nodes, annotations, incident)
            connectors.append(connector)
            if transfer is not None:
                elevators.append(transfer)
            continue
        connector = _connector(site, trace, walkable_ways, nodes, annotations, incident, directions)
        connectors.append(connector)
        for identifier in trace.way_ids:
            way_ids.setdefault(identifier, connector.connector_id)

    # Preserve ordinary stair/ramp segmentation outside the reviewed portals.
    # Shared mid-flight landings in the audited portals are handled above.
    for segment_class in (SegmentClass.STAIRS, SegmentClass.RAMP, SegmentClass.ELEVATOR):
        remaining = {i for i, ann in annotations.items() if ann.segment_class == segment_class and i not in way_ids}
        for seed in sorted(remaining):
            if seed not in remaining:
                continue
            component = {seed}
            remaining.remove(seed)
            pending = [seed]
            while pending:
                current = pending.pop()
                others = remaining.intersection(i for n in walkable_ways[current].node_ids for i in incident[n])
                remaining.difference_update(others)
                component.update(others)
                pending.extend(others)
            members = tuple(sorted(component))
            kind = ConnectorType(segment_class.value)
            connector = PhysicalConnector(
                connector_id=f"{site}:{kind}:{seed}", site=site, connector_type=kind,
                status=ConnectorStatus.UNRESOLVED, source_osm_type="multi_way" if len(members) > 1 else "way",
                source_osm_ids=members, evidence_note="Mapped link has no reviewed cross-surface landing trace.",
                step_free_status=StepFreeStatus.BLOCKED if kind == ConnectorType.STAIRS else StepFreeStatus.UNKNOWN,
            )
            connectors.append(connector)
            way_ids.update((i, connector.connector_id) for i in members)
    return ConnectorResolutionBundle(tuple(connectors), MappingProxyType(way_ids),
                                     MappingProxyType(states), tuple(elevators), MappingProxyType(stub_annotations))
