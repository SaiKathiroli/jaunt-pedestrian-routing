"""Live assertions and independent audits for the pinned Milestone 2 fixtures."""

from dataclasses import replace
from itertools import groupby
from math import dist, isclose
from pathlib import Path
from types import MappingProxyType

from app.graph import DataIntegrityError, build_graph_from_dataset, compute_sha256, verify_snapshot_matches_fixture
from app.graph.builder import BUILDER_RULES_VERSION, PedestrianGraph
from app.models import (
    AssertionOperator, ConnectorStatus, ConnectorType, GraphMetadata, OSMWay, RouteRequest, RouteResult, RouteStatus,
    SegmentClass, SiteId, StepFreeStatus, SurfaceKind,
)
from app.models.fixtures import (
    ConnectedLiftRegression, CoveredPassageRegression, FixtureAssertion, IsolatedLiftRegression,
    StructureTagOmissionRegression, UnresolvedLayerRegression, is_number,
)
from app.snapping.spatial_index import project


def validate_graph_identity(graph, dataset, audit, snapshot):
    verify_snapshot_matches_fixture(graph.metadata.snapshot, snapshot.sha256)
    rules = f"{BUILDER_RULES_VERSION}:continuity=1"
    expected = GraphMetadata.derive_version(dataset.metadata, rules, {"corridor_audit": audit.checksum})
    if (
        graph.graph_version != expected or graph.metadata.builder_rules_version != rules
        or graph.metadata.snapshot != dataset.metadata or snapshot.osm_base_timestamp != dataset.metadata.osm_base_timestamp
    ):
        raise DataIntegrityError(f"Graph version or snapshot metadata mismatch for {graph.metadata.site}")


def _same_value(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, float):
        return isclose(actual, expected, abs_tol=1e-6, rel_tol=0)
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(_same_value(a, b) for a, b in zip(actual, expected))
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_same_value(actual[k], v) for k, v in expected.items())
    return actual == expected


def _missing(values, candidates):
    return [value for value in values if not any(_same_value(value, candidate) for candidate in candidates)]


def evaluate(check: FixtureAssertion, actual) -> tuple[bool, dict]:
    expected, operator = check.value, check.operator
    if operator == AssertionOperator.EQUALS:
        return _same_value(actual, expected), {"type_mismatch": type(actual) is not type(expected)}
    if operator == AssertionOperator.GTE:
        numeric = is_number(actual)
        return numeric and actual >= expected, {"shortfall": max(0, expected - actual) if numeric else None}
    if operator == AssertionOperator.BETWEEN_INCLUSIVE:
        numeric = is_number(actual)
        lo, hi = expected
        return numeric and lo <= actual <= hi, {"out_of_range_by": max(0, lo - actual, actual - hi) if numeric else None}
    if not isinstance(actual, list):
        return False, {"type_mismatch": True}
    if operator == AssertionOperator.CONTAINS_ALL:
        missing = _missing(expected, actual)
        return not missing, {"missing_items": missing}
    if operator == AssertionOperator.INTERSECTS:
        return len(_missing(expected, actual)) < len(expected), {"actual_sample": actual[:8]}
    if operator == AssertionOperator.SUBSET_OF:
        extra = _missing(actual, expected)
        return not extra, {"unexpected_items": extra}
    raise ValueError(f"Unimplemented assertion operator {operator}")


def _plane(surface):
    if surface in {SurfaceKind.GROUND, SurfaceKind.BELOW_GROUND}:
        return "lower"
    return "upper" if surface == SurfaceKind.ELEVATED else None


def _portal(connector, state):
    if state in connector.lower_state_node_ids:
        return "lower"
    return "upper" if state in connector.upper_state_node_ids else None


def _audit_transfers(graph, route):
    """Verify the route trace against full contiguous runs between recorded landings."""
    origin = route.diagnostics.origin_snap
    plane = _plane(origin.selected_surface_kind) if origin else None
    transfers = illegal = 0
    for connector_id, group in groupby(route.edges, key=lambda x: x.connector_id):
        edges = tuple(group)
        connector = graph.connectors.get(connector_id)
        if connector and connector.status == ConnectorStatus.RESOLVED:
            entry, exit_ = _portal(connector, edges[0].from_node), _portal(connector, edges[-1].to_node)
            if entry is not None and plane is not None and entry != plane:
                illegal += 1
            if exit_ is not None:
                if entry is not None:
                    transfers += entry != exit_
                elif plane is not None and plane != exit_:
                    illegal += 1
                plane = exit_
        else:
            for edge in edges:
                observed = _plane(edge.surface_kind)
                if observed is not None:
                    illegal += plane is not None and plane != observed
                    plane = observed
    return transfers, illegal


def _parent_provenance(graph, edge):
    parent = graph.edges.get(edge.edge_id)
    if parent is None:
        return False
    return (
        edge.osm_node_ids == parent.osm_node_ids and edge.osm_way_id == parent.osm_way_id
        and edge.segment_class == parent.segment_class and edge.surface_kind == parent.surface_kind
        and edge.effective_layer == parent.effective_layer and edge.connector_id == parent.connector_id
        and edge.step_free_status == parent.step_free_status
        and (edge.osm_way_id is not None or (edge.segment_class == SegmentClass.ELEVATOR and edge.connector_id is not None))
        and (edge.from_node == parent.from_node if edge.start_fraction == 0 else edge.from_node == "__ORIGIN__")
        and (edge.to_node == parent.to_node if edge.end_fraction == 1 else edge.to_node == "__DEST__")
        and isclose(
            edge.physical_length_m, parent.length_m * (edge.end_fraction - edge.start_fraction), abs_tol=1e-6, rel_tol=0,
        )
    )


def _sliced_position(parent, fraction):
    if fraction in (0, 1):
        return parent.geometry_lonlat[0 if fraction == 0 else -1]
    meters = parent.length_m * fraction
    for start, end in zip(parent.geometry_lonlat, parent.geometry_lonlat[1:]):
        length = dist(project(start), project(end))
        if 0 < length and meters <= length:
            offset = meters / length
            return tuple(a + (b - a) * offset for a, b in zip(start, end))
        meters -= length
    return parent.geometry_lonlat[-1]


def _sliced_geometry(graph, edge):
    parent = graph.edges.get(edge.edge_id)
    if parent is None:
        return False
    if not edge.is_partial_edge:
        return edge.geometry_lonlat == parent.geometry_lonlat
    projected = tuple(map(project, edge.geometry_lonlat))
    length = sum(dist(a, b) for a, b in zip(projected, projected[1:]))
    return (
        isclose(length, edge.physical_length_m, abs_tol=1e-6, rel_tol=0)
        and dist(projected[0], project(_sliced_position(parent, edge.start_fraction))) <= 1e-6
        and dist(projected[-1], project(_sliced_position(parent, edge.end_fraction))) <= 1e-6
    )


def _ordered_int_ids(values):
    return list(dict.fromkeys(int(v) for v in values if v is not None))


def route_observations(graph: PedestrianGraph, route: RouteResult, covered_way_ids: frozenset[int]):
    diagnostics, edges = route.diagnostics, route.edges
    origin, destination = diagnostics.origin_snap, diagnostics.destination_snap
    transitions = tuple(zip(edges, edges[1:]))
    distance = sum(e.physical_length_m for e in edges)
    cost = sum(e.generalized_cost for e in edges)
    deck_class = SegmentClass.ELEVATED_PATH if graph.metadata.site == SiteId.HIGH_LINE else SegmentClass.BRIDGE
    deck = sum(e.physical_length_m for e in edges if e.segment_class == deck_class) / distance if distance else 0.0
    ways = _ordered_int_ids(e.osm_way_id for e in edges)
    stair_ways = _ordered_int_ids(e.osm_way_id for e in edges if e.segment_class == SegmentClass.STAIRS)
    connector_ids = list(dict.fromkeys(
        e.connector_id for e in edges
        if e.connector_id in graph.connectors and graph.connectors[e.connector_id].status == ConnectorStatus.RESOLVED
    ))
    transfers, illegal = _audit_transfers(graph, route)
    forbidden = sorted(set(ways) & {int(i) for i in graph.forbidden_bridge_way_ids})
    crossing_pairs = {frozenset((x.ground_way_id, x.elevated_way_id)) for x in graph.disconnected_projected_crossings}
    crossing_changes = [(a.osm_way_id, b.osm_way_id) for a, b in transitions
                        if frozenset((a.osm_way_id, b.osm_way_id)) in crossing_pairs]
    covered_classes = sorted({
        e.segment_class.value for e in edges
        if e.osm_way_id is not None and int(e.osm_way_id) in covered_way_ids
        and graph.edges[e.edge_id].original_tags.get("covered") == "building_passage"
    })
    invariant_checks = {
        "successful_route": route.status == RouteStatus.OK,
        "graph_identity": (route.site, route.graph_version) == (graph.metadata.site, graph.graph_version),
        "ordered_directed_provenance": all(e.sequence_index == i and _parent_provenance(graph, e)
                                            for i, e in enumerate(edges)),
        "continuous_geometry": bool(origin and destination and route.coordinates) and (
            route.coordinates[0] == origin.snapped_coord and route.coordinates[-1] == destination.snapped_coord
            and all(a.to_node == b.from_node and a.geometry_lonlat[-1] == b.geometry_lonlat[0] for a, b in transitions)
            and all(_sliced_geometry(graph, e) for e in edges)
        ),
        "legal_pedestrian_access": all(e.edge_id in graph.edges and graph.edges[e.edge_id].access for e in edges),
        "no_projected_crossing_transfers": not crossing_changes,
        "audited_surface_changes": illegal == diagnostics.illegal_transfer_count == 0,
        "no_forbidden_bridge_ways": not forbidden,
        "step_free_compliance": not route.step_free or (
            not stair_ways and all(
                e.step_free_status == StepFreeStatus.ELIGIBLE and (
                    e.connector_id is None or (e.connector_id in graph.connectors
                    and graph.connectors[e.connector_id].status == ConnectorStatus.RESOLVED
                    and graph.connectors[e.connector_id].step_free_status == StepFreeStatus.ELIGIBLE)
                ) for e in edges
            )
        ),
        "distance_cost_and_diagnostics_agree": (
            isclose(distance, route.physical_distance_m, abs_tol=1e-6)
            and isclose(cost, route.generalized_cost, abs_tol=1e-6)
            and isclose(deck, diagnostics.deck_share_ratio, abs_tol=1e-6)
            and transfers == diagnostics.transfer_event_count
            and ways == _ordered_int_ids(diagnostics.traversed_osm_way_ids)
            and stair_ways == _ordered_int_ids(diagnostics.stair_osm_way_ids)
            and connector_ids == list(diagnostics.verified_connector_ids_used)
        ),
    }
    def selected(snap):
        if snap is None:
            return None
        return snap.model_dump(mode="json", exclude={"top_candidates"})

    return {
        "status": route.status.value, "graph_version": route.graph_version, "mode": route.mode.value,
        "preference": route.preference.value if route.preference else None, "step_free": route.step_free,
        "snaps": {"origin": selected(origin), "destination": selected(destination)},
        "distance_m": distance, "generalized_cost": cost,
        "deck_distance_fraction": deck, "verified_transfer_count": transfers,
        "verified_connector_ids": connector_ids, "stair_osm_way_ids": stair_ways, "distinct_stair_way_count": len(stair_ways),
        "traversed_osm_way_ids": ways, "traversed_segment_classes": sorted({e.segment_class.value for e in edges}),
        "illegal_transfer_count": illegal, "forbidden_way_ids": forbidden,
        "unsupported_crossing_transitions": crossing_changes, "traversal_edge_count": len(edges),
        "snapped_surface_kinds": [snap.selected_surface_kind.value if snap else None for snap in (origin, destination)],
        "origin_vertical_ambiguity": origin.ambiguity_detected if origin else None,
        "traversed_source_elevator_node_ids": _ordered_int_ids(
            node for e in edges if e.segment_class == SegmentClass.ELEVATOR and e.osm_way_id is None
            for node in e.osm_node_ids
        ),
        "covered_passage_class": covered_classes[0] if len(covered_classes) == 1 else None,
        "invariants": invariant_checks, "failure_reason": diagnostics.failure_reason,
        "unresolved_notes": list(diagnostics.unresolved_notes),
    }


def evaluate_scenario(case, router, graph, covered_way_ids):
    if isinstance(case.request, RouteRequest):
        routes = {"route": router.route(case.request)}
        comparison = {}
    else:
        result = router.compare(case.request)
        routes = result.routes
        a, b = (route.diagnostics for route in routes.values())
        snaps_equal = all(
            x is not None and y is not None and (x.selected_edge_id, x.edge_fraction) == (y.selected_edge_id, y.edge_fraction)
            for x, y in ((a.origin_snap, b.origin_snap), (a.destination_snap, b.destination_snap))
        )
        comparison = {
            "identical_snaps": snaps_equal,
            "same_graph_version": result.graph_version == graph.graph_version
            and all(arm.graph_version == result.graph_version for arm in routes.values()),
        }
    observations = {name: route_observations(graph, route, covered_way_ids) for name, route in routes.items()}
    metrics = {**observations, "comparison": comparison}
    checks = []
    for check in case.checks:
        actual, details, status = None, {}, "deferred_future_milestone"
        if check.stage == "M2":
            if check.metric not in metrics[check.arm]:
                raise ValueError(f"{case.id}/{check.arm} has an unknown M2 metric {check.metric}")
            actual = metrics[check.arm][check.metric]
            passed, evidence = evaluate(check, actual)
            status = "pass" if passed else "fail"
            details = evidence if not passed else {}
        checks.append({
            "arm": check.arm, "metric": check.metric, "operator": str(check.operator), "expected": check.value,
            "actual": actual, "milestone": check.stage, "status": status, "details": details,
        })
    return {
        "id": case.id, "site": case.site.value, "request": case.request.model_dump(mode="json"),
        "arms": observations, "comparison": comparison, "assertions": checks,
    }


def _result(regression, expected, observed):
    return {
        "id": regression.id, "site": regression.site.value, "check": regression.check,
        "expected": expected, "actual": observed, "status": "pass" if _same_value(observed, expected) else "fail",
    }


def evaluate_regression(regression, graph, dataset, audit, data_dir: Path):
    if isinstance(regression, CoveredPassageRegression):
        ids = list(regression.reviewed_osm_way_ids)
        observed = [i for i in ids if (edges := graph.get_way_edges(str(i)))
                    and all(e.segment_class == SegmentClass.ELEVATED_PATH
                            and e.original_tags.get("covered") == "building_passage" for e in edges)]
        return _result(regression, ids, observed)
    if isinstance(regression, IsolatedLiftRegression):
        source = str(regression.osm_node_id)
        lifts = [c for c in graph.connectors.values() if c.connector_type == ConnectorType.ELEVATOR
                 and c.source_osm_type == "node" and source in c.source_osm_ids]
        return _result(regression, {
            "incident_ways": regression.expected_incident_osm_ways, "status": "unresolved",
            "transfer_edges": regression.expected_transfer_edges,
        }, {
            "incident_ways": sum(source in w.node_ids for w in dataset.ways.values()),
            "status": lifts[0].status.value if len(lifts) == 1 else None,
            "transfer_edges": sum(e.segment_class == SegmentClass.ELEVATOR and source in e.osm_node_ids
                                  for e in graph.edges.values()),
        })
    if isinstance(regression, ConnectedLiftRegression):
        source = str(regression.osm_node_id)
        lift = graph.connectors.get(f"{regression.site}:elevator:{source}")
        if lift is None:
            return _result(regression, "resolved point lift", None)
        landings = set((*lift.lower_state_node_ids, *lift.upper_state_node_ids))
        transfers = tuple(e for e in graph.edges.values() if e.connector_id == lift.connector_id)
        approaches = [
            {e.from_node if e.osm_node_ids[0] == source else e.to_node for e in graph.get_way_edges(str(identifier))
             if source in e.osm_node_ids}
            for identifier in regression.landing_osm_way_ids
        ]
        return _result(regression, {
            "status": "resolved", "landing_count": regression.expected_landing_states, "transfer_count": 2,
            "bidirectional": True, "distinct_approaches": True, "bypass_edges": 0, "transfer_length_m": 0.0,
        }, {
            "status": lift.status.value, "landing_count": len(landings), "transfer_count": len(transfers),
            "bidirectional": source not in graph.nodes and len(landings) == 2
            and {(e.from_node, e.to_node) for e in transfers} == {(a, b) for a in landings for b in landings if a != b},
            "distinct_approaches": set.union(*approaches) == landings and all(len(a) == 1 for a in approaches),
            "bypass_edges": sum({e.from_node, e.to_node} == landings and e.connector_id != lift.connector_id
                                for e in graph.edges.values()),
            "transfer_length_m": max((e.length_m for e in transfers), default=None)
            if regression.expected_horizontal_length_m == 0 else None,
        })
    if isinstance(regression, UnresolvedLayerRegression):
        edges = graph.get_way_edges(str(regression.osm_way_id))
        return _result(regression, {
            "source_edges_present": True, "raw_layer": regression.expected_raw_layer,
            "all_unresolved": True, "transfer_edges": 0,
        }, {
            "source_edges_present": bool(edges), "raw_layer": dataset.ways[str(regression.osm_way_id)].tags.get("layer"),
            "all_unresolved": bool(edges) and all(e.surface_kind == SurfaceKind.UNKNOWN and e.effective_layer is None for e in edges),
            "transfer_edges": sum(e.connector_id is not None or e.segment_class == SegmentClass.ELEVATOR for e in edges),
        })
    if not isinstance(regression, StructureTagOmissionRegression):
        raise ValueError(f"Unimplemented graph regression {regression.id}")
    identifier = str(regression.osm_way_id)
    source_way = dataset.ways[identifier]
    path = data_dir / f"{regression.site}.osm"
    before = compute_sha256(path)
    way = OSMWay(
        osm_id=identifier, node_ids=source_way.node_ids,
        tags={k: v for k, v in source_way.tags.items() if k not in regression.remove_tags_from_test_copy},
    )
    copy = replace(dataset, ways=MappingProxyType({**dataset.ways, identifier: way}))
    naive = build_graph_from_dataset(copy, evidence=audit, enable_continuity_recovery=False)
    recovered = build_graph_from_dataset(copy, evidence=audit)
    annotation = recovered.way_annotations[identifier]
    references = set((annotation.layer_evidence.source_ref or "").split(","))
    return _result(regression, {
        "without_recovery": "ground", "recovered": regression.expected_surface_kind.value,
        "tags_removed_from_copy": True, "inferred_from_pinned_witnesses": True,
        "junctions_unchanged": True, "pinned_sha256_unchanged": True,
    }, {
        "without_recovery": naive.way_annotations[identifier].surface_kind.value,
        "recovered": annotation.surface_kind.value,
        "tags_removed_from_copy": set(source_way.tags) - set(way.tags) == set(regression.remove_tags_from_test_copy),
        "inferred_from_pinned_witnesses": annotation.layer_inferred
        and {f"way/{i}" for i in regression.neighbor_osm_way_ids} <= references,
        "junctions_unchanged": naive.outgoing == recovered.outgoing == graph.outgoing
        and naive.incoming == recovered.incoming == graph.incoming,
        "pinned_sha256_unchanged": before == compute_sha256(path) == dataset.metadata.sha256,
    })
