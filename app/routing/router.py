"""Public routing and paired comparisons over the loaded site graphs."""

from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from app.graph.builder import PedestrianGraph, load_site_graph
from app.models import (
    CompareRequest, CompareResult, ComparisonDiff, ComparisonType, Coordinate, CostPolicyConfig, LevelHint, RoutePreference,
    RouteRequest, RouteResult, RouteStatus, RoutingMode, SiteId, SnapResult, TraversalDiagnostics,
)
from app.models.routing import ComparisonArmMetadata, TripRequest, comparison_arm_names
from app.routing.assembler import assemble_route, ignored_request_fields
from app.routing.cost_policy import CostPolicy
from app.routing.pathfinder import shortest_path
from app.snapping.resolver import resolve_snap
from app.snapping.spatial_index import project


def _comparison_diff(first: RouteResult, second: RouteResult) -> ComparisonDiff:
    def same(first_snap: SnapResult | None, second_snap: SnapResult | None) -> bool:
        return first_snap is not None and second_snap is not None and (
            first_snap.selected_edge_id, first_snap.edge_fraction
        ) == (second_snap.selected_edge_id, second_snap.edge_fraction)

    def metadata(route: RouteResult) -> ComparisonArmMetadata:
        origin, destination = route.diagnostics.origin_snap, route.diagnostics.destination_snap
        return ComparisonArmMetadata(
            mode=route.mode, preference=route.preference,
            origin_surface=origin.selected_surface_kind if origin else None,
            destination_surface=destination.selected_surface_kind if destination else None,
            origin_effective_layer=origin.selected_effective_layer if origin else None,
            destination_effective_layer=destination.selected_effective_layer if destination else None,
            origin_ambiguity=bool(origin and origin.ambiguity_detected),
            destination_ambiguity=bool(destination and destination.ambiguity_detected),
        )

    a, b = first.diagnostics, second.diagnostics
    first_ways, second_ways = set(a.traversed_osm_way_ids), set(b.traversed_osm_way_ids)
    return ComparisonDiff(
        snaps_identical_origin=same(a.origin_snap, b.origin_snap),
        snaps_identical_destination=same(a.destination_snap, b.destination_snap),
        physical_distance_delta_m=first.physical_distance_m - second.physical_distance_m,
        generalized_cost_delta=first.generalized_cost - second.generalized_cost,
        deck_share_delta=a.deck_share_ratio - b.deck_share_ratio,
        transfer_event_delta=a.transfer_event_count - b.transfer_event_count,
        unique_way_ids_only_in_arm_a=tuple(i for i in a.traversed_osm_way_ids if i not in second_ways),
        unique_way_ids_only_in_arm_b=tuple(i for i in b.traversed_osm_way_ids if i not in first_ways),
        metadata_differences=(metadata(first), metadata(second)),
    )


class Router:
    def __init__(self, graphs: Mapping[SiteId, PedestrianGraph], config: CostPolicyConfig | None = None) -> None:
        self.config = config or CostPolicyConfig()
        if any(site != graph.metadata.site for site, graph in graphs.items()):
            raise ValueError("each graph must be keyed by its site")
        self._policies = MappingProxyType({site: CostPolicy.for_graph(graph, self.config) for site, graph in graphs.items()})

    @classmethod
    def from_data(cls, data_dir: Path | str = "data", config: CostPolicyConfig | None = None) -> "Router":
        return cls({site: load_site_graph(site, data_dir) for site in SiteId}, config)

    def _within_padding(self, graph: PedestrianGraph, coord: Coordinate) -> bool:
        bounds = graph.metadata.bounds
        west, south = project((bounds.west, bounds.south))
        east, north = project((bounds.east, bounds.north))
        x, y = project(coord.as_lon_lat())
        pad = self.config.snap_fallback_radius_m
        return west - pad <= x <= east + pad and south - pad <= y <= north + pad

    def _resolve_site(self, request: TripRequest) -> tuple[CostPolicy | None, RouteStatus, str | None]:
        if request.site is not None:
            policy = self._policies.get(request.site)
            if policy is None:
                return None, RouteStatus.GRAPH_UNAVAILABLE, "requested_site_graph_not_loaded"
            if not all(self._within_padding(policy.graph, point) for point in (request.origin, request.destination)):
                return policy, RouteStatus.OUTSIDE_COVERAGE, "endpoint_outside_site_coverage"
            return policy, RouteStatus.OK, None
        if not self._policies:
            return None, RouteStatus.GRAPH_UNAVAILABLE, "no_site_graph_loaded"
        points = (request.origin, request.destination)
        matches = [policy for policy in self._policies.values()
                   if all(self._within_padding(policy.graph, point) for point in points)]
        exact = [policy for policy in matches if all(policy.graph.metadata.bounds.contains(point) for point in points)]
        matches = exact or matches
        if not matches:
            return None, RouteStatus.OUTSIDE_COVERAGE, "endpoints_do_not_share_site_coverage"
        if len(matches) > 1:
            return None, RouteStatus.INVALID_REQUEST, "ambiguous_site_select_explicit_site"
        return matches[0], RouteStatus.OK, None

    def _fail(
        self, request: RouteRequest, policy: CostPolicy | None, status: RouteStatus, reason: str,
        origin: SnapResult | None = None, destination: SnapResult | None = None,
    ) -> RouteResult:
        failed = () if status != RouteStatus.NO_SNAP else tuple(
            (label, level) for label, level, snap in (
                ("origin", request.origin_level, origin), ("destination", request.destination_level, destination),
            ) if snap is None
        )
        if failed and request.mode == RoutingMode.ELEVATION_AWARE:
            levels = {level for _, level in failed}
            if levels in ({LevelHint.GROUND}, {LevelHint.ELEVATED}):
                reason = f"no_compatible_{next(iter(levels))}_edge_within_radius"
        return RouteResult(
            status=status, site=policy.graph.metadata.site if policy else request.site,
            graph_version=policy.graph.graph_version if policy else None,
            step_free=request.step_free, mode=request.mode,
            preference=request.preference if request.mode == RoutingMode.ELEVATION_AWARE else None,
            diagnostics=TraversalDiagnostics(
                origin_snap=origin, destination_snap=destination, failure_reason=reason,
                ignored_fields=ignored_request_fields(request.mode),
                unsnapped_endpoints=tuple(label for label, _ in failed),
                unsnapped_level_hints=tuple(level for _, level in failed),
                snap_final_radius_m=self.config.snap_fallback_radius_m if status == RouteStatus.NO_SNAP else None,
            ),
        )

    def _snaps(self, policy: CostPolicy, request: RouteRequest) -> tuple[SnapResult | None, SnapResult | None]:
        return (
            resolve_snap(policy.graph, request.origin, request.origin_level, request.mode,
                         step_free=request.step_free, config=self.config),
            resolve_snap(policy.graph, request.destination, request.destination_level, request.mode,
                         step_free=request.step_free, config=self.config),
        )

    def _route_between(
        self, policy: CostPolicy, request: RouteRequest, origin: SnapResult | None, destination: SnapResult | None,
    ) -> RouteResult:
        if origin is None or destination is None:
            return self._fail(request, policy, RouteStatus.NO_SNAP, "no_compatible_edge_within_radius", origin, destination)
        steps = shortest_path(policy, request, origin, destination)
        if steps is None:
            return self._fail(request, policy, RouteStatus.NO_PATH, "no_legal_path_between_snaps", origin, destination)
        return assemble_route(policy.graph, request, steps, origin, destination)

    def route(self, request: RouteRequest) -> RouteResult:
        policy, status, reason = self._resolve_site(request)
        if status != RouteStatus.OK:
            return self._fail(request, policy, status, reason)
        return self._route_between(policy, request, *self._snaps(policy, request))

    def compare(self, request: CompareRequest) -> CompareResult:
        policy, status, reason = self._resolve_site(request)
        names = comparison_arm_names(request.comparison_type)
        trip = request.model_dump(exclude={"comparison_type"})
        if request.comparison_type == ComparisonType.ELEVATED_VS_STREET:
            arms = tuple(
                RouteRequest(**trip, mode=RoutingMode.ELEVATION_AWARE, preference=preference)
                for preference in (RoutePreference.ELEVATED, RoutePreference.STREET)
            )
        else:
            arms = tuple(RouteRequest(**trip, mode=mode) for mode in (RoutingMode.STANDARD_2D, RoutingMode.ELEVATION_AWARE))
        if status != RouteStatus.OK:
            first, second = (self._fail(arm, policy, status, reason) for arm in arms)
        elif request.comparison_type == ComparisonType.ELEVATED_VS_STREET:
            snaps = self._snaps(policy, arms[0])
            first, second = (self._route_between(policy, arm, *snaps) for arm in arms)
        else:
            first, second = (self._route_between(policy, arm, *self._snaps(policy, arm)) for arm in arms)
        diff = _comparison_diff(first, second) if first.status == second.status == RouteStatus.OK else None
        return CompareResult(
            comparison_type=request.comparison_type, site=first.site, graph_version=first.graph_version,
            routes={names[0]: first, names[1]: second}, diff=diff,
        )
