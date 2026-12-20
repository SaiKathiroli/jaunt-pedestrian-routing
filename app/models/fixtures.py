"""Load the snapshot-bound scenario and graph regression records from M1."""

import json
import math
from collections import Counter
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    Field,
    JsonValue,
    NonNegativeInt,
    PlainSerializer,
    ValidationError,
    model_validator,
)

from app.models.common import ComparisonType, Coordinate, Distance, Model, NonEmptyString, Sha256, SiteId, SurfaceKind
from app.models.routing import CompareRequest, RouteRequest

FixtureOsmId = Annotated[int, Field(strict=True, gt=0)]
FixtureArm = Literal["route", "baseline", "elevation_aware", "elevated", "street", "comparison"]


class FixtureValidationError(ValueError):
    """A scenario file could not be read or failed its fixture contract."""


class AssertionOperator(StrEnum):
    EQUALS = "equals"
    GTE = "gte"
    BETWEEN_INCLUSIVE = "between_inclusive"
    CONTAINS_ALL = "contains_all"
    INTERSECTS = "intersects"
    SUBSET_OF = "subset_of"


def is_number(value: JsonValue) -> bool:
    return type(value) is int or (isinstance(value, float) and math.isfinite(value))


class FixtureAssertion(Model):
    stage: Literal["M2", "M3", "M4", "M5"]
    arm: FixtureArm
    metric: NonEmptyString
    operator: AssertionOperator
    value: JsonValue

    @model_validator(mode="after")
    def validate_operand(self) -> Self:
        if self.operator == AssertionOperator.GTE and not is_number(self.value):
            raise ValueError("gte requires a finite numeric value")
        if self.operator == AssertionOperator.BETWEEN_INCLUSIVE:
            bounds = self.value
            if not isinstance(bounds, list) or len(bounds) != 2 or not all(map(is_number, bounds)):
                raise ValueError("between_inclusive requires two finite numeric bounds")
            if bounds[0] > bounds[1]:
                raise ValueError("between_inclusive bounds must be in ascending order")
        if self.operator in {
            AssertionOperator.CONTAINS_ALL, AssertionOperator.INTERSECTS, AssertionOperator.SUBSET_OF
        } and not isinstance(self.value, list):
            raise ValueError(f"{self.operator} requires a list value")
        return self


class OSMNodeWitness(Coordinate):
    label: NonEmptyString
    kind: Literal["osm_node"]
    node_id: FixtureOsmId
    way_id: FixtureOsmId


class ProjectedCrossingWitness(Coordinate):
    label: NonEmptyString
    kind: Literal["projected_crossing"]
    deck_way_id: FixtureOsmId
    street_way_id: FixtureOsmId
    ground_witness_way_id: FixtureOsmId


Witness = Annotated[OSMNodeWitness | ProjectedCrossingWitness, Field(discriminator="kind")]


class ScenarioWitnesses(Model):
    origin: Witness
    destination: Witness


class ScenarioFixture(Model):
    id: NonEmptyString
    site: SiteId
    title: NonEmptyString
    description: NonEmptyString
    requirements: Annotated[tuple[NonEmptyString, ...], Field(min_length=1)]
    endpoint: Literal["/api/route", "/api/compare"]
    request: RouteRequest | CompareRequest
    witnesses: ScenarioWitnesses
    checks: Annotated[tuple[FixtureAssertion, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def validate_request_and_witnesses(self) -> Self:
        if self.request.site != self.site:
            raise ValueError("fixture request site must match its pinned site")
        is_route = isinstance(self.request, RouteRequest)
        if is_route != (self.endpoint == "/api/route"):
            raise ValueError("fixture endpoint must match the request type")
        if self.request.origin.as_lat_lon() != self.witnesses.origin.as_lat_lon():
            raise ValueError("request origin must match its witness coordinate")
        if self.request.destination.as_lat_lon() != self.witnesses.destination.as_lat_lon():
            raise ValueError("request destination must match its witness coordinate")
        if is_route:
            arms = {"route"}
        elif self.request.comparison_type == ComparisonType.ELEVATED_VS_STREET:
            arms = {"elevated", "street", "comparison"}
        else:
            arms = {"baseline", "elevation_aware", "comparison"}
        for check in self.checks:
            if check.arm not in arms:
                raise ValueError(f"assertion arm {check.arm!r} does not exist for this request")
        return self


class FixtureSnapshot(Model):
    osm_base_timestamp: AwareDatetime
    sha256: Sha256


SnapshotMap = Annotated[
    Mapping[SiteId, FixtureSnapshot],
    AfterValidator(MappingProxyType),
    PlainSerializer(dict, return_type=dict[SiteId, FixtureSnapshot]),
]


class BridgeForbiddenWayInventory(Model):
    file: NonEmptyString
    corridor_keys: Annotated[tuple[Literal["roadway", "bike_only"], ...], Field(min_length=1)]


class GraphRegression(Model):
    id: NonEmptyString
    site: SiteId
    check: NonEmptyString


class CoveredPassageRegression(GraphRegression):
    reviewed_osm_way_ids: Annotated[tuple[FixtureOsmId, ...], Field(min_length=1)]


class IsolatedLiftRegression(GraphRegression):
    osm_node_id: FixtureOsmId
    expected_incident_osm_ways: NonNegativeInt
    expected_transfer_edges: NonNegativeInt


class ConnectedLiftRegression(GraphRegression):
    osm_node_id: FixtureOsmId
    landing_osm_way_ids: Annotated[tuple[FixtureOsmId, ...], Field(min_length=2)]
    expected_landing_states: Annotated[int, Field(strict=True, ge=2)]
    expected_horizontal_length_m: Distance


class UnresolvedLayerRegression(GraphRegression):
    osm_way_id: FixtureOsmId
    expected_raw_layer: str | None


class StructureTagOmissionRegression(GraphRegression):
    osm_way_id: FixtureOsmId
    remove_tags_from_test_copy: Annotated[tuple[NonEmptyString, ...], Field(min_length=1)]
    neighbor_osm_way_ids: Annotated[tuple[FixtureOsmId, ...], Field(min_length=1)]
    expected_surface_kind: SurfaceKind


class ScenarioFixtureBundle(Model):
    schema_version: Literal["1.0"]
    osm_snapshots: SnapshotMap
    bridge_forbidden_way_inventory: BridgeForbiddenWayInventory
    scenarios: Annotated[tuple[ScenarioFixture, ...], Field(min_length=1)]
    graph_regressions: tuple[
        CoveredPassageRegression | IsolatedLiftRegression | ConnectedLiftRegression |
        UnresolvedLayerRegression | StructureTagOmissionRegression, ...
    ]

    @model_validator(mode="after")
    def validate_ids_and_sites(self) -> Self:
        records = (*self.scenarios, *self.graph_regressions)
        duplicates = sorted(key for key, count in Counter(record.id for record in records).items() if count > 1)
        if duplicates:
            raise ValueError(f"duplicate fixture IDs: {', '.join(duplicates)}")
        missing = {record.site for record in records} - self.osm_snapshots.keys()
        if missing:
            raise ValueError(f"missing pinned snapshots for: {', '.join(sorted(missing))}")
        return self


def reject_nonfinite_json_value(token: str) -> None:
    raise ValueError(f"{token} is not a JSON number")


def load_scenario_fixtures(path: Path | str) -> ScenarioFixtureBundle:
    """Report file, JSON and schema errors with the fixture path."""
    fixture_path = Path(path)
    try:
        source = fixture_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise FixtureValidationError(f"fixture file not found: {fixture_path}") from exc
    except (OSError, UnicodeError) as exc:
        raise FixtureValidationError(f"could not read fixture file {fixture_path}: {exc}") from exc

    try:
        payload = json.loads(source, parse_constant=reject_nonfinite_json_value)
    except ValueError as exc:
        raise FixtureValidationError(f"invalid JSON in fixture file {fixture_path}: {exc}") from exc

    try:
        return ScenarioFixtureBundle.model_validate(payload)
    except ValidationError as exc:
        raise FixtureValidationError(f"fixture schema validation failed for {fixture_path}:\n{exc}") from exc
