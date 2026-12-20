"""Shared primitives for the graph, routing and fixture contracts."""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
OsmId = Annotated[str, StringConstraints(pattern=r"^-?[1-9][0-9]*$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Latitude = Annotated[float, Field(strict=True, ge=-90, le=90)]
Longitude = Annotated[float, Field(strict=True, ge=-180, le=180)]
Position = tuple[Longitude, Latitude]
Distance = Annotated[float, Field(strict=True, ge=0)]
Fraction = Annotated[float, Field(strict=True, ge=0, le=1)]
EffectiveLayer = Literal[-1, 0, 1]


class Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False, validate_default=True)


class SiteId(StrEnum):
    HIGH_LINE = "high-line"
    BROOKLYN_BRIDGE = "brooklyn-bridge"


class RoutingMode(StrEnum):
    STANDARD_2D = "standard_2d"
    ELEVATION_AWARE = "elevation_aware"


class LevelHint(StrEnum):
    AUTO = "auto"
    GROUND = "ground"
    ELEVATED = "elevated"


class RoutePreference(StrEnum):
    AUTO = "auto"
    ELEVATED = "elevated"
    STREET = "street"


class ComparisonType(StrEnum):
    BASELINE_VS_ELEVATION_AWARE = "baseline_vs_elevation_aware"
    ELEVATED_VS_STREET = "elevated_vs_street"


class SurfaceKind(StrEnum):
    GROUND = "ground"
    ELEVATED = "elevated"
    BELOW_GROUND = "below_ground"
    UNKNOWN = "unknown"


class SegmentClass(StrEnum):
    STREET = "street"
    STAIRS = "stairs"
    RAMP = "ramp"
    ELEVATOR = "elevator"
    ELEVATED_PATH = "elevated-path"
    BRIDGE = "bridge"
    UNDERPASS = "underpass"


class StepFreeStatus(StrEnum):
    ELIGIBLE = "eligible"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


class ConnectorType(StrEnum):
    STAIRS = "stairs"
    RAMP = "ramp"
    ELEVATOR = "elevator"


class ConnectorStatus(StrEnum):
    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"
    BLOCKED = "blocked"


class ElevationConfidence(StrEnum):
    TERRAIN = "terrain"
    STRUCTURAL_ANCHOR = "structural_anchor"
    OSM_ELE = "osm_ele"
    CONNECTOR_INFERRED = "connector_inferred"
    BOUNDED_ESTIMATE = "bounded_estimate"
    UNKNOWN = "unknown"


class RouteStatus(StrEnum):
    OK = "ok"
    NO_SNAP = "no_snap"
    NO_PATH = "no_path"
    OUTSIDE_COVERAGE = "outside_coverage"
    INVALID_REQUEST = "invalid_request"
    GRAPH_UNAVAILABLE = "graph_unavailable"


class Coordinate(Model):
    """WGS84 point. Positional GeoJSON output is longitude first."""

    lat: Latitude
    lon: Longitude

    def as_lon_lat(self) -> Position:
        return self.lon, self.lat

    def as_lat_lon(self) -> tuple[Latitude, Longitude]:
        return self.lat, self.lon


class BoundingBox(Model):
    """Non-wrapping WGS84 bounds for a local extract."""

    south: Latitude
    west: Longitude
    north: Latitude
    east: Longitude

    @model_validator(mode="after")
    def validate_bounds(self) -> Self:
        if self.south >= self.north or self.west >= self.east:
            raise ValueError("south must be below north and west must be below east")
        return self

    def contains(self, coordinate: Coordinate) -> bool:
        return self.south <= coordinate.lat <= self.north and self.west <= coordinate.lon <= self.east
