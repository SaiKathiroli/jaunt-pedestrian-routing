"""Request contracts and internal traces used by snapping and routing."""

from collections.abc import Mapping
from math import isclose
from types import MappingProxyType
from typing import Annotated, Literal, Self, TypedDict

from pydantic import AfterValidator, Field, NonNegativeInt, PlainSerializer, StrictBool, model_validator

from app.models.common import (
    ComparisonType,
    Coordinate,
    Distance,
    EffectiveLayer,
    Fraction,
    LevelHint,
    Model,
    NonEmptyString,
    OsmId,
    Position,
    RoutePreference,
    RouteStatus,
    RoutingMode,
    SegmentClass,
    SiteId,
    StepFreeStatus,
    SurfaceKind,
)

PositiveDistance = Annotated[float, Field(strict=True, gt=0)]


class CostPolicyConfig(Model):
    """Initial T08 weights in equivalent horizontal metres."""

    street_weight: PositiveDistance = 1.0
    street_weight_elevated_pref: PositiveDistance = 1.15
    elevated_weight_auto: PositiveDistance = 0.85
    elevated_weight_elevated_pref: PositiveDistance = 0.55
    elevated_weight_street_pref: PositiveDistance = 4.0
    bridge_weight_auto: PositiveDistance = 1.0
    bridge_weight_elevated_pref: PositiveDistance = 0.70
    bridge_weight_street_pref: PositiveDistance = 1.50
    stairs_length_multiplier: PositiveDistance = 1.20
    stairs_ascent_multiplier: Distance = 6.0
    stairs_descent_multiplier: Distance = 2.5
    stairs_fallback_transition_cost_m: Distance = 12.0
    ramp_length_multiplier: PositiveDistance = 1.05
    ramp_ascent_multiplier: Distance = 3.0
    ramp_descent_multiplier: Distance = 1.0
    ramp_fallback_transition_cost_m: Distance = 4.0
    elevator_fixed_cost_m: PositiveDistance = 45.0
    baseline_elevator_cost_m: PositiveDistance = 1.0
    snap_search_radius_m: PositiveDistance = 60.0
    snap_fallback_radius_m: PositiveDistance = 150.0
    snap_ambiguity_radius_m: PositiveDistance = 20.0
    snap_ground_prior_radius_m: PositiveDistance = 25.0
    snap_elevated_auto_prior_penalty_m: Distance = 25.0

    @model_validator(mode="after")
    def validate_search_radii(self) -> Self:
        if self.snap_fallback_radius_m <= self.snap_search_radius_m:
            raise ValueError("fallback snap radius must exceed initial search radius")
        return self


class TripRequest(Model):
    site: SiteId | None = None
    origin: Coordinate
    destination: Coordinate
    origin_level: LevelHint = LevelHint.AUTO
    destination_level: LevelHint = LevelHint.AUTO
    step_free: StrictBool = False


class RouteRequest(TripRequest):
    mode: RoutingMode
    preference: RoutePreference = RoutePreference.AUTO


class CompareRequest(TripRequest):
    comparison_type: ComparisonType


class SnapCandidate(Model):
    edge_id: NonEmptyString
    osm_way_id: OsmId | None = None
    surface_kind: SurfaceKind
    effective_layer: EffectiveLayer | None = None
    projected_coord: Coordinate
    horizontal_distance_m: Distance
    edge_fraction: Fraction
    score: Distance


class SnapResult(Model):
    input_coord: Coordinate
    requested_level: LevelHint
    selected_edge_id: NonEmptyString
    selected_osm_way_id: OsmId | None = None
    edge_fraction: Fraction
    snapped_coord: Coordinate
    horizontal_snap_distance_m: Distance
    selected_surface_kind: SurfaceKind
    selected_effective_layer: EffectiveLayer | None = None
    nearest_ground_m: Distance | None = None
    nearest_elevated_m: Distance | None = None
    ambiguity_detected: StrictBool = False
    competing_surfaces: tuple[SurfaceKind, ...] = ()
    selection_reason: NonEmptyString
    top_candidates: tuple[SnapCandidate, ...] = ()


class TraversedEdge(Model):
    """A traversed portion of a parent edge, with fractions in its directed order."""

    sequence_index: NonNegativeInt
    edge_id: NonEmptyString
    from_node: NonEmptyString
    to_node: NonEmptyString
    osm_way_id: OsmId | None = None
    osm_node_ids: Annotated[tuple[OsmId, ...], Field(min_length=1)]
    name: str | None = None
    surface_kind: SurfaceKind
    segment_class: SegmentClass
    effective_layer: EffectiveLayer | None = None
    physical_length_m: Distance
    generalized_cost: Distance
    geometry_lonlat: Annotated[tuple[Position, ...], Field(min_length=1)]
    start_fraction: Fraction = 0.0
    end_fraction: Fraction = 1.0
    is_partial_edge: StrictBool = False
    connector_id: NonEmptyString | None = None
    step_free_status: StepFreeStatus = StepFreeStatus.UNKNOWN

    @model_validator(mode="after")
    def validate_traversal(self) -> Self:
        if self.start_fraction >= self.end_fraction:
            raise ValueError("traversal fractions must increase along the directed edge")
        if self.is_partial_edge != ((self.start_fraction, self.end_fraction) != (0.0, 1.0)):
            raise ValueError("is_partial_edge must agree with traversal fractions")
        if self.physical_length_m == 0:
            if (
                self.segment_class != SegmentClass.ELEVATOR
                or self.connector_id is None
                or self.from_node == self.to_node
                or self.is_partial_edge
                or len(self.geometry_lonlat) != 1
            ):
                raise ValueError("zero-length traversal requires a complete point elevator transfer")
        elif len(set(self.geometry_lonlat)) < 2:
            raise ValueError("a positive-length traversal needs at least two distinct positions")
        if self.osm_way_id is None and self.segment_class != SegmentClass.ELEVATOR:
            raise ValueError("non-elevator traversals need an original OSM way ID")
        return self


class TraversalDiagnostics(Model):
    origin_snap: SnapResult | None = None
    destination_snap: SnapResult | None = None
    verified_connector_ids_used: tuple[NonEmptyString, ...] = ()
    transfer_event_count: NonNegativeInt = 0
    traversed_osm_way_ids: tuple[OsmId, ...] = ()
    stair_osm_way_ids: tuple[OsmId, ...] = ()
    surface_distance_breakdown_m: dict[SegmentClass, Distance] = Field(default_factory=dict)
    deck_share_ratio: Fraction = 0.0
    illegal_transfer_count: NonNegativeInt = 0
    unresolved_notes: tuple[str, ...] = ()
    ignored_fields: tuple[str, ...] = ()
    unsnapped_endpoints: tuple[Literal["origin", "destination"], ...] = ()
    unsnapped_level_hints: tuple[LevelHint, ...] = ()
    snap_final_radius_m: Distance | None = None
    failure_reason: NonEmptyString | None = None


class GeoJsonPoint(TypedDict):
    type: Literal["Point"]
    coordinates: list[float]


class GeoJsonLineString(TypedDict):
    type: Literal["LineString"]
    coordinates: list[list[float]]


class RouteResult(Model):
    """Internal route result. Response profiles and cues can build from its edge trace."""

    status: RouteStatus
    site: SiteId | None = None
    graph_version: NonEmptyString | None = None
    mode: RoutingMode
    preference: RoutePreference | None = None
    step_free: StrictBool = False
    physical_distance_m: Distance = 0.0
    generalized_cost: Distance = 0.0
    edges: tuple[TraversedEdge, ...] = ()
    coordinates: tuple[Coordinate, ...] = ()
    diagnostics: TraversalDiagnostics = Field(default_factory=TraversalDiagnostics)

    @model_validator(mode="after")
    def validate_route_trace(self) -> Self:
        if self.status != RouteStatus.OK:
            if self.edges or self.coordinates or self.physical_distance_m or self.generalized_cost:
                raise ValueError("failed routes cannot carry a path or route totals")
            return self
        if self.site is None or self.graph_version is None or not self.coordinates:
            raise ValueError("a successful route needs a site, graph version and positions")
        if (self.preference is None) != (self.mode == RoutingMode.STANDARD_2D):
            raise ValueError("route preference applies only to elevation-aware mode")
        if tuple(e.sequence_index for e in self.edges) != tuple(range(len(self.edges))) or any(
            first.to_node != second.from_node for first, second in zip(self.edges, self.edges[1:])
        ):
            raise ValueError("traversed edges must be ordered and connected")
        if self.edges:
            endpoints = (self.coordinates[0].as_lon_lat(), self.coordinates[-1].as_lon_lat())
            if endpoints != (self.edges[0].geometry_lonlat[0], self.edges[-1].geometry_lonlat[-1]):
                raise ValueError("route positions must agree with the traversed edge endpoints")
        elif len(self.coordinates) != 1:
            raise ValueError("a route without traversals needs one stationary position")
        if not isclose(self.physical_distance_m, sum(e.physical_length_m for e in self.edges), abs_tol=1e-6):
            raise ValueError("route distance must sum physical edge lengths")
        if not isclose(self.generalized_cost, sum(e.generalized_cost for e in self.edges), abs_tol=1e-6):
            raise ValueError("generalized route cost must sum weighted edge costs")
        return self

    def to_geojson_geometry(self) -> GeoJsonPoint | GeoJsonLineString | None:
        """Return display geometry in longitude/latitude order."""
        if not self.coordinates:
            return None
        positions = [list(coord.as_lon_lat()) for coord in self.coordinates]
        if all(position == positions[0] for position in positions):
            return {"type": "Point", "coordinates": positions[0]}
        return {"type": "LineString", "coordinates": positions}


class ComparisonArmMetadata(Model):
    mode: RoutingMode
    preference: RoutePreference | None
    origin_surface: SurfaceKind | None
    destination_surface: SurfaceKind | None
    origin_effective_layer: EffectiveLayer | None
    destination_effective_layer: EffectiveLayer | None
    origin_ambiguity: bool
    destination_ambiguity: bool


class ComparisonDiff(Model):
    """Deltas and unique ways in the first arm relative to the second arm."""

    snaps_identical_origin: bool
    snaps_identical_destination: bool
    physical_distance_delta_m: float
    generalized_cost_delta: float
    deck_share_delta: float
    transfer_event_delta: int
    unique_way_ids_only_in_arm_a: tuple[OsmId, ...]
    unique_way_ids_only_in_arm_b: tuple[OsmId, ...]
    metadata_differences: tuple[ComparisonArmMetadata, ComparisonArmMetadata]


def comparison_arm_names(kind: ComparisonType) -> tuple[str, str]:
    if kind == ComparisonType.ELEVATED_VS_STREET:
        return "elevated", "street"
    return "baseline", "elevation_aware"


class CompareResult(Model):
    comparison_type: ComparisonType
    site: SiteId | None = None
    graph_version: NonEmptyString | None = None
    routes: Annotated[
        Mapping[str, RouteResult],
        AfterValidator(MappingProxyType),
        PlainSerializer(dict, return_type=dict[str, RouteResult]),
    ]
    diff: ComparisonDiff | None = None

    @model_validator(mode="after")
    def validate_arms(self) -> Self:
        if set(self.routes) != set(comparison_arm_names(self.comparison_type)):
            raise ValueError("comparison routes must match the requested arms")
        if any((route.site, route.graph_version) != (self.site, self.graph_version) for route in self.routes.values()):
            raise ValueError("comparison arms must use one graph site and version")
        if (self.diff is not None) != all(route.status == RouteStatus.OK for route in self.routes.values()):
            raise ValueError("a comparison diff requires two successful routes")
        return self
