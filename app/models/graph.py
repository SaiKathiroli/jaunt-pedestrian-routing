"""Typed 2.5D graph, evidence and connector records."""

import json
from collections.abc import Mapping
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, NonNegativeInt, PlainSerializer, StrictBool, model_validator

from app.models.common import (
    BoundingBox,
    ConnectorStatus,
    ConnectorType,
    Coordinate,
    Distance,
    EffectiveLayer,
    ElevationConfidence,
    Model,
    NonEmptyString,
    OsmId,
    Position,
    SegmentClass,
    Sha256,
    SiteId,
    StepFreeStatus,
    SurfaceKind,
)
from app.models.osm import DatasetSnapshotMetadata, OsmTags


class ElevationObservation(Model):
    elevation_m: float | None
    datum: NonEmptyString
    method: ElevationConfidence
    source_ref: NonEmptyString
    range_m: tuple[float, float] | None = None

    @model_validator(mode="after")
    def validate_observation(self) -> Self:
        if self.elevation_m is None and self.range_m is None:
            raise ValueError("an elevation observation needs a height or a bounded range")
        if self.range_m is not None:
            low, high = self.range_m
            if low > high or (self.elevation_m is not None and not low <= self.elevation_m <= high):
                raise ValueError("elevation range must be ordered and contain the observed height")
        return self


class LayerEvidence(Model):
    kind: Literal["explicit", "propagated", "audited", "unknown"] = "unknown"
    source_ref: NonEmptyString | None = None

    @model_validator(mode="after")
    def validate_source(self) -> Self:
        if self.kind != "unknown" and self.source_ref is None:
            raise ValueError("resolved layer evidence needs a source reference")
        return self


class GraphNode(Coordinate):
    node_id: NonEmptyString
    osm_node_id: OsmId | None = None
    site: SiteId
    surface_id: NonEmptyString | None = None
    surface_kind: SurfaceKind = SurfaceKind.UNKNOWN
    effective_layer: EffectiveLayer | None = None
    raw_layer: str | None = None
    osm_level: str | None = None
    landing_ref: NonEmptyString | None = None
    layer_evidence: LayerEvidence = Field(default_factory=LayerEvidence)
    ground_z: ElevationObservation | None = None
    walking_z: ElevationObservation | None = None


class PhysicalConnector(Model):
    connector_id: NonEmptyString
    site: SiteId
    connector_type: ConnectorType
    status: ConnectorStatus
    source_osm_type: Literal["node", "way", "multi_way"]
    source_osm_ids: Annotated[tuple[OsmId, ...], Field(min_length=1)]
    lower_state_node_ids: tuple[NonEmptyString, ...] = ()
    upper_state_node_ids: tuple[NonEmptyString, ...] = ()
    step_free_status: StepFreeStatus = StepFreeStatus.UNKNOWN
    near_street: str | None = None
    evidence_note: NonEmptyString

    @model_validator(mode="after")
    def validate_landings(self) -> Self:
        if self.source_osm_type != "multi_way" and len(self.source_osm_ids) != 1:
            raise ValueError("a single node or way connector needs exactly one source OSM ID")
        if self.status == ConnectorStatus.RESOLVED:
            lower, upper = set(self.lower_state_node_ids), set(self.upper_state_node_ids)
            if not lower or not upper or lower & upper:
                raise ValueError("a resolved connector needs distinct lower and upper landing states")
        if self.step_free_status == StepFreeStatus.ELIGIBLE and (
            self.status != ConnectorStatus.RESOLVED or self.connector_type == ConnectorType.STAIRS
        ):
            raise ValueError("step-free connectors need resolved access and cannot be stairs")
        return self


class DirectedEdge(Model):
    edge_id: NonEmptyString
    from_node: NonEmptyString
    to_node: NonEmptyString
    site: SiteId
    osm_way_id: OsmId | None = None
    osm_node_ids: Annotated[tuple[OsmId, ...], Field(min_length=1)]
    original_tags: OsmTags = Field(default_factory=dict)
    name: str | None = None
    geometry_lonlat: Annotated[tuple[Position, ...], Field(min_length=1)]
    length_m: Distance
    surface_id: NonEmptyString | None = None
    surface_kind: SurfaceKind = SurfaceKind.UNKNOWN
    raw_layer: str | None = None
    effective_layer: EffectiveLayer | None = None
    layer_evidence: LayerEvidence = Field(default_factory=LayerEvidence)
    segment_class: SegmentClass
    connector_id: NonEmptyString | None = None
    from_surface_id: NonEmptyString | None = None
    to_surface_id: NonEmptyString | None = None
    under_structure_id: NonEmptyString | None = None
    access: StrictBool
    step_free_status: StepFreeStatus = StepFreeStatus.UNKNOWN
    conditions: OsmTags = Field(default_factory=dict)
    incline_raw: str | None = None
    step_count: NonNegativeInt | None = None
    vertical_delta_m: float | None = None
    grade_pct: float | None = None

    @model_validator(mode="after")
    def validate_geometry_and_access(self) -> Self:
        if self.length_m == 0:
            if (
                self.segment_class != SegmentClass.ELEVATOR
                or self.connector_id is None
                or self.from_node == self.to_node
                or self.grade_pct is not None
                or len(self.geometry_lonlat) != 1
            ):
                raise ValueError("zero length requires a point elevator with distinct landings and no grade")
        elif len(set(self.geometry_lonlat)) < 2:
            raise ValueError("a positive-length edge needs at least two distinct positions")
        if self.osm_way_id is None and self.segment_class != SegmentClass.ELEVATOR:
            raise ValueError("non-elevator edges need an original OSM way ID")
        if self.step_free_status == StepFreeStatus.ELIGIBLE and (
            not self.access or self.segment_class == SegmentClass.STAIRS
        ):
            raise ValueError("step-free eligibility requires pedestrian access and excludes stairs")
        return self


class GraphMetadata(Model):
    site: SiteId
    graph_version: NonEmptyString
    builder_rules_version: NonEmptyString
    snapshot: DatasetSnapshotMetadata
    bounds: BoundingBox
    node_count: NonNegativeInt
    directed_edge_count: NonNegativeInt
    resolved_connector_count: NonNegativeInt = 0
    unresolved_connector_count: NonNegativeInt = 0
    excluded_way_counts: Annotated[
        Mapping[NonEmptyString, NonNegativeInt],
        AfterValidator(MappingProxyType),
        PlainSerializer(dict, return_type=dict[str, int]),
    ] = Field(default_factory=dict)
    limitations: tuple[str, ...] = ()

    @staticmethod
    def derive_version(
        snapshot: DatasetSnapshotMetadata, builder_rules_version: str, input_hashes: Mapping[str, Sha256]
    ) -> str:
        """Identify a graph build from its pinned data, rules and other input assets."""
        inputs = {
            "site": snapshot.site,
            "snapshot_sha256": snapshot.sha256,
            "builder_rules_version": builder_rules_version,
            "input_hashes": dict(input_hashes),
        }
        return sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    @model_validator(mode="after")
    def validate_snapshot_site(self) -> Self:
        if self.snapshot.site != self.site:
            raise ValueError("graph site must match its OSM snapshot site")
        return self
