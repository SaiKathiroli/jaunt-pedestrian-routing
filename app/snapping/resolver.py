"""Resolve endpoints against the shared spatial index and pedestrian permissions."""

from app.graph.builder import PedestrianGraph
from app.graph.traversal import edge_is_eligible, landing_surface, reverse_twin
from app.models import Coordinate, CostPolicyConfig, LevelHint, RoutingMode, SegmentClass, SnapCandidate, SnapResult, SurfaceKind
from app.snapping.spatial_index import IndexedEdgeHit

GROUND_SURFACES = frozenset({SurfaceKind.GROUND, SurfaceKind.BELOW_GROUND})


def _coordinates_at_hit(hit: IndexedEdgeHit) -> Coordinate:
    if hit.edge_fraction not in (0.0, 1.0):
        return hit.projected_coord
    lon, lat = hit.edge.geometry_lonlat[0 if hit.edge_fraction == 0.0 else -1]
    return Coordinate(lat=lat, lon=lon)


def _surface_at_hit(graph: PedestrianGraph, hit: IndexedEdgeHit) -> tuple[SurfaceKind, int | None]:
    edge = hit.edge
    connector = graph.connectors.get(edge.connector_id)
    if connector is None:
        return edge.surface_kind, edge.effective_layer
    if hit.edge_fraction in (0.0, 1.0):
        node_id = edge.from_node if hit.edge_fraction == 0.0 else edge.to_node
        surface = landing_surface(connector, node_id)
        if surface is not None:
            node = graph.nodes[node_id]
            layer = 1 if surface == SurfaceKind.ELEVATED else 0
            if surface == SurfaceKind.GROUND and node.surface_kind == SurfaceKind.BELOW_GROUND:
                return node.surface_kind, node.effective_layer
            return surface, layer
    return SurfaceKind.UNKNOWN, None


def _physical_hits(graph: PedestrianGraph, coord: Coordinate, radius: float, step_free: bool) -> list[IndexedEdgeHit]:
    hits = {hit.edge.edge_id: hit for hit in graph.spatial_index.query_nearby(coord, radius)
            if hit.edge.segment_class != SegmentClass.ELEVATOR and edge_is_eligible(graph, hit.edge, step_free=step_free)}
    result = []
    for hit in hits.values():
        twin = reverse_twin(graph, hit.edge)
        if twin is None or twin.edge_id not in hits or hit.edge.edge_id < twin.edge_id:
            result.append(hit)
    return result


def resolve_snap(
    graph: PedestrianGraph, coord: Coordinate, level: LevelHint, mode: RoutingMode, *, step_free: bool = False,
    config: CostPolicyConfig | None = None,
) -> SnapResult | None:
    config = config or CostPolicyConfig()
    explicit = None
    if mode == RoutingMode.ELEVATION_AWARE and level != LevelHint.AUTO:
        explicit = GROUND_SURFACES if level == LevelHint.GROUND else {SurfaceKind.ELEVATED}
    for radius in (config.snap_search_radius_m, config.snap_fallback_radius_m):
        pool = [(hit, *_surface_at_hit(graph, hit)) for hit in _physical_hits(graph, coord, radius, step_free)]
        eligible = [item for item in pool if explicit is None or item[1] in explicit]
        if eligible:
            break
    else:
        return None

    nearest_ground = min((h.horizontal_distance_m for h, s, _ in pool if s in GROUND_SURFACES), default=None)
    nearest_elevated = min((h.horizontal_distance_m for h, s, _ in pool if s == SurfaceKind.ELEVATED), default=None)
    ambiguous = (
        nearest_ground is not None and nearest_elevated is not None
        and max(nearest_ground, nearest_elevated) <= config.snap_ambiguity_radius_m
    )
    competing = tuple(sorted({
        surface for hit, surface, _ in pool if hit.horizontal_distance_m <= config.snap_ambiguity_radius_m
        and surface != SurfaceKind.UNKNOWN
    })) if ambiguous else ()
    prior = (
        mode == RoutingMode.ELEVATION_AWARE and level == LevelHint.AUTO and nearest_ground is not None
        and nearest_ground <= config.snap_ground_prior_radius_m
    )
    candidates = [SnapCandidate(
        edge_id=h.edge.edge_id, osm_way_id=h.edge.osm_way_id, surface_kind=surface, effective_layer=layer,
        projected_coord=_coordinates_at_hit(h), horizontal_distance_m=h.horizontal_distance_m, edge_fraction=h.edge_fraction,
        score=h.horizontal_distance_m + (config.snap_elevated_auto_prior_penalty_m if prior and surface not in GROUND_SURFACES else 0),
    ) for h, surface, layer in eligible]
    candidates.sort(key=lambda hit: (hit.score, hit.horizontal_distance_m, hit.edge_id, hit.edge_fraction))
    selected = candidates[0]
    if mode == RoutingMode.STANDARD_2D:
        reason = "standard_2d_nearest_horizontal"
    elif explicit is not None:
        reason = f"explicit_{level}_level_hint"
    elif prior:
        reason = "auto_ground_prior_under_overlap"
    else:
        reason = "auto_nearest_compatible_surface"
    return SnapResult(
        input_coord=coord, requested_level=level, selected_edge_id=selected.edge_id,
        selected_osm_way_id=selected.osm_way_id, edge_fraction=selected.edge_fraction,
        snapped_coord=selected.projected_coord, horizontal_snap_distance_m=selected.horizontal_distance_m,
        selected_surface_kind=selected.surface_kind, selected_effective_layer=selected.effective_layer,
        nearest_ground_m=nearest_ground, nearest_elevated_m=nearest_elevated,
        ambiguity_detected=ambiguous, competing_surfaces=competing, selection_reason=reason,
        top_candidates=tuple(candidates[:5]),
    )
