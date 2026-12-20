"""Load and query offline bare-earth terrain and preserved elevation evidence."""

from bisect import bisect_left
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import json
from math import dist, isclose, isfinite
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, AwareDatetime, BeforeValidator, Field, PlainSerializer, field_validator, model_validator

from app.models import BoundingBox, Coordinate, ElevationConfidence, GraphMetadata, SegmentClass, SiteId, SurfaceKind
from app.models.common import Distance, Model, NonEmptyString, Sha256
from app.models.fixtures import reject_nonfinite_json_value
from app.snapping.spatial_index import project

StorageMode = Literal["evidence_samples", "regular_grid", "node_lookup"]
DEFAULT_SAMPLE_TOLERANCE_M = 2.0


class TerrainInputError(ValueError):
    """An offline terrain asset cannot be read or does not match its contract."""


def _normalize_elevation(value: object) -> object:
    # The two sentinel ranges apply to these NYC inputs. Valid coastal negatives and zero are retained.
    if isinstance(value, float) and not isfinite(value):
        return value
    if type(value) in (int, float) and (value <= -999.0 or value >= 9000.0):
        return None
    return value


ElevationMetres = Annotated[float | None, Field(strict=True), BeforeValidator(_normalize_elevation)]
ResolutionMetres = Annotated[float, Field(strict=True, gt=0)]
SnapshotHashes = Annotated[
    Mapping[SiteId, Sha256], AfterValidator(MappingProxyType), PlainSerializer(dict, return_type=dict[SiteId, str]),
]


class TerrainRecord(Coordinate):
    record_id: NonEmptyString
    site: SiteId
    surface_class: SurfaceKind | SegmentClass
    terrain_elevation_m: ElevationMetres
    walking_surface_elevation_m: ElevationMetres
    confidence: ElevationConfidence
    uncertainty_m: Distance | None = None
    source_note: NonEmptyString | None = None
    source_identifier: NonEmptyString | None = None
    source_resolution_m: ResolutionMetres | None = None
    osm_refs: tuple[NonEmptyString, ...] = ()


class TerrainSourceAsset(Model):
    identifier: NonEmptyString
    sha256: Sha256


class TerrainMetadata(Model):
    schema_version: Literal["1.0"]
    generated_at_utc: AwareDatetime
    site: SiteId | Literal["multi"]
    graph_version: NonEmptyString | None = None
    coverage_bounds: BoundingBox
    terrain_source: NonEmptyString
    source_identifier: NonEmptyString
    units: Literal["meters"]
    vertical_datum: NonEmptyString
    vertical_datum_verified: bool = True
    vertical_datum_note: NonEmptyString | None = None
    nominal_resolution_m: ResolutionMetres | None
    storage_mode: StorageMode
    osm_snapshot_sha256: SnapshotHashes = Field(default_factory=dict)
    source_assets: tuple[TerrainSourceAsset, ...] = ()
    limitations: tuple[NonEmptyString, ...] = ()

    @field_validator("generated_at_utc", mode="before")
    @classmethod
    def _require_timestamp(cls, value: object) -> object:
        if isinstance(value, str):
            return datetime.fromisoformat(value)
        if isinstance(value, datetime):
            return value
        raise ValueError("generated_at_utc must be an ISO-8601 UTC timestamp")

    @model_validator(mode="after")
    def _validate_metadata(self) -> Self:
        if self.generated_at_utc.utcoffset() != timedelta(0):
            raise ValueError("generated_at_utc must be in UTC")
        if self.storage_mode != "evidence_samples" and (self.site == "multi" or self.graph_version is None):
            raise ValueError("a terrain cache requires one site and a graph_version")
        if self.site == "multi" and self.graph_version is not None:
            raise ValueError("multi-site evidence cannot reference a single graph_version")
        if not self.vertical_datum_verified and self.vertical_datum_note is None:
            raise ValueError("an unverified vertical datum requires a provenance note")
        return self


class _TerrainArtifact(TerrainMetadata):
    records: Annotated[tuple[TerrainRecord, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _validate_records(self) -> Self:
        if len({record.record_id for record in self.records}) != len(self.records):
            raise ValueError("terrain record IDs must be unique")
        for record in self.records:
            if self.site != "multi" and record.site != self.site:
                raise ValueError(f"record {record.record_id} belongs to a different site")
            if not self.coverage_bounds.contains(record):
                raise ValueError(f"record {record.record_id} is outside coverage_bounds")
        return self


class BoundsMargins(Model):
    south: Distance
    west: Distance
    north: Distance
    east: Distance


class BoundsCoverageReport(Model):
    covered: bool
    site: SiteId
    graph_bounds: BoundingBox
    terrain_bounds: BoundingBox | None
    uncovered_margins_deg: BoundsMargins | None
    mode: StorageMode
    graph_version_matches: bool | None
    snapshot_matches: bool | None
    no_data_records: int


class TerrainLookupResult(Model):
    terrain_elevation_m: float | None
    confidence: ElevationConfidence
    vertical_datum: NonEmptyString
    vertical_datum_verified: bool
    source_identifier: NonEmptyString
    is_interpolated: bool = False
    note: NonEmptyString | None = None
    record_ids: tuple[NonEmptyString, ...] = ()


def _record_bounds(records: tuple[TerrainRecord, ...]) -> BoundingBox | None:
    if not records:
        return None
    south, north = min(r.lat for r in records), max(r.lat for r in records)
    west, east = min(r.lon for r in records), max(r.lon for r in records)
    if south == north or west == east:
        return None
    return BoundingBox(south=south, west=west, north=north, east=east)


def _adapt_m1_evidence(raw: dict) -> dict:
    """Translate the pinned M1 EPQS envelope without rewriting its source file."""
    if raw["elevation_units"] != "metres" or raw["request_horizontal_crs"] != "EPSG:4326":
        raise ValueError("M1 evidence must declare metres and EPSG:4326")
    datum, separator, _ = raw["vertical_reference"].partition(" ")
    if not separator or datum != "NAVD88":
        raise ValueError("M1 evidence must preserve its documented NAVD88 datum assumption")
    records = tuple(TerrainRecord(
        record_id=sample["id"], site=sample["site"], surface_class=sample["surface_at_route"],
        lat=sample["lat"], lon=sample["lon"], source_note=sample["label"], osm_refs=sample["osm_refs"],
        terrain_elevation_m=sample["terrain_elevation_m"],
        walking_surface_elevation_m=sample.get("walking_surface_elevation_m"),
        confidence=ElevationConfidence.TERRAIN, source_identifier=sample["request_url"],
        source_resolution_m=sample["source_resolution_m"],
    ) for sample in raw["samples"])
    resolutions = {record.source_resolution_m for record in records}
    return {
        "schema_version": "1.0", "generated_at_utc": raw["retrieval_started_at_utc"], "site": "multi",
        "coverage_bounds": _record_bounds(records), "terrain_source": raw["product"], "source_identifier": raw["service"],
        "units": "meters", "vertical_datum": datum, "vertical_datum_verified": False,
        "vertical_datum_note": raw["vertical_reference"],
        "nominal_resolution_m": next(iter(resolutions)) if len(resolutions) == 1 else None,
        "storage_mode": "evidence_samples", "records": records,
        "osm_snapshot_sha256": {site: entry["sha256"] for site, entry in raw["osm_extracts"].items()},
        "limitations": (
            "Sparse point evidence. The sample envelope does not establish continuous terrain coverage.",
            "EPQS did not report a datum per response. NAVD88 is expected for these NYC samples.",
            "The Brooklyn Bridge main-span terrain witness has no measured walking-surface height.",
        ),
    }


def _axis_weights(axis: tuple[float, ...], value: float) -> tuple[tuple[float, float], ...]:
    upper = bisect_left(axis, value)
    if axis[upper] == value:
        return ((value, 1.0),)
    lower = upper - 1
    fraction = (value - axis[lower]) / (axis[upper] - axis[lower])
    return ((axis[lower], 1.0 - fraction), (axis[upper], fraction))


@dataclass(frozen=True, slots=True)
class OfflineTerrainStore:
    metadata: TerrainMetadata
    records: tuple[TerrainRecord, ...]
    artifact_sha256: str
    _point_index: Mapping[tuple[float, float], TerrainRecord]
    _latitudes: tuple[float, ...]
    _longitudes: tuple[float, ...]

    @classmethod
    def load(cls, path: Path | str) -> Self:
        """Load an M1 evidence file or a normalized terrain artifact from disk."""
        path = Path(path)
        try:
            source = path.read_bytes()
            raw = json.loads(source, parse_constant=reject_nonfinite_json_value)
            if not isinstance(raw, dict):
                raise ValueError("expected a JSON object")
            if "schema_version" not in raw and "samples" in raw:
                raw = _adapt_m1_evidence(raw)
            artifact = _TerrainArtifact.model_validate(raw)
            records = artifact.records
            metadata = TerrainMetadata.model_validate(artifact.model_dump(exclude={"records"}))
            point_index, latitudes, longitudes = {}, (), ()
            if metadata.storage_mode != "evidence_samples":
                point_index = {record.as_lat_lon(): record for record in records}
                if len(point_index) != len(records):
                    raise ValueError("duplicate point coordinates in terrain cache")
            if metadata.storage_mode == "regular_grid":
                latitudes = tuple(sorted({r.lat for r in records}))
                longitudes = tuple(sorted({r.lon for r in records}))
                if _record_bounds(records) != metadata.coverage_bounds or len(latitudes) * len(longitudes) != len(records):
                    raise ValueError("regular_grid requires a complete rectangular lattice spanning coverage_bounds")
                for axis in (latitudes, longitudes):
                    step = (axis[-1] - axis[0]) / (len(axis) - 1)
                    if any(not isclose(value, axis[0] + i * step, abs_tol=1e-9, rel_tol=0) for i, value in enumerate(axis)):
                        raise ValueError("regular_grid spacing must be uniform on each axis")
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise TerrainInputError(f"Invalid terrain input {path}: {exc}") from exc
        return cls(metadata, records, sha256(source).hexdigest(), MappingProxyType(point_index), latitudes, longitudes)

    def get_sample_evidence(self, site: SiteId | str | None = None) -> tuple[TerrainRecord, ...]:
        """Return original sample order and keep cache points distinct from M1 evidence."""
        selected = SiteId(site) if site is not None else None
        if self.metadata.storage_mode != "evidence_samples":
            return ()
        return tuple(r for r in self.records if selected is None or r.site == selected)

    def get_provenance_metadata(self) -> dict:
        return {**self.metadata.model_dump(mode="json"), "artifact_sha256": self.artifact_sha256}

    def validate_graph_coverage(self, graph: GraphMetadata) -> BoundsCoverageReport:
        """Compare extent and graph binding. Grid no-data is reported separately."""
        meta, bounds = self.metadata, graph.bounds
        records = tuple(r for r in self.records if r.site == graph.site)
        terrain = _record_bounds(records) if meta.storage_mode == "evidence_samples" else (
            meta.coverage_bounds if meta.site == graph.site else None
        )
        margins = BoundsMargins(
            south=max(0.0, terrain.south - bounds.south), west=max(0.0, terrain.west - bounds.west),
            north=max(0.0, bounds.north - terrain.north), east=max(0.0, bounds.east - terrain.east),
        ) if terrain is not None else None
        version_matches = meta.graph_version == graph.graph_version if meta.graph_version is not None else None
        expected_snapshot = meta.osm_snapshot_sha256.get(graph.site)
        snapshot_matches = expected_snapshot == graph.snapshot.sha256 if expected_snapshot is not None else None
        return BoundsCoverageReport(
            covered=(
                meta.storage_mode == "regular_grid" and version_matches is True and snapshot_matches is not False
                and margins is not None and not any(margins.model_dump().values())
            ),
            site=graph.site, graph_bounds=bounds, terrain_bounds=terrain, uncovered_margins_deg=margins,
            mode=meta.storage_mode, graph_version_matches=version_matches, snapshot_matches=snapshot_matches,
            no_data_records=sum(record.terrain_elevation_m is None for record in records),
        )

    def _result(
        self, elevation: float | None, *, records: tuple[TerrainRecord, ...] = (), interpolated: bool = False,
        note: str | None = None,
    ) -> TerrainLookupResult:
        exact = records[0] if len(records) == 1 else None
        confidence = exact.confidence if exact else ElevationConfidence.TERRAIN
        if elevation is None:
            confidence = ElevationConfidence.UNKNOWN
        return TerrainLookupResult(
            terrain_elevation_m=elevation, confidence=confidence, vertical_datum=self.metadata.vertical_datum,
            vertical_datum_verified=self.metadata.vertical_datum_verified,
            source_identifier=exact.source_identifier if exact and exact.source_identifier else self.metadata.source_identifier,
            is_interpolated=interpolated, note=note, record_ids=tuple(record.record_id for record in records),
        )

    def lookup_ground_terrain(
        self, coord: Coordinate, site: SiteId | str, *, tolerance_m: float = DEFAULT_SAMPLE_TOLERANCE_M,
    ) -> TerrainLookupResult:
        """Return a terrain-only reading. Tolerance applies to sparse evidence samples."""
        site = SiteId(site)
        if not isfinite(tolerance_m) or tolerance_m < 0:
            raise ValueError("sample tolerance must be finite and nonnegative")
        meta = self.metadata
        if meta.storage_mode == "evidence_samples":
            origin = project(coord.as_lon_lat())
            nearest = min(
                ((dist(origin, project(r.as_lon_lat())), r.record_id, r) for r in self.get_sample_evidence(site)),
                default=None,
            )
            if nearest is None or nearest[0] > tolerance_m:
                return self._result(None, note="No terrain evidence within the sample tolerance.")
            record = nearest[2]
            return self._result(record.terrain_elevation_m, records=(record,), note=record.source_note)

        if meta.site != site or not meta.coverage_bounds.contains(coord):
            return self._result(None, note="Coordinate is outside the site's terrain cache.")
        exact = self._point_index.get(coord.as_lat_lon())
        if exact is not None:
            return self._result(exact.terrain_elevation_m, records=(exact,), note=exact.source_note)
        if meta.storage_mode == "node_lookup":
            return self._result(None, note="No exact coordinate in the terrain node cache.")
        weighted = tuple(
            (self._point_index[lat, lon], lat_weight * lon_weight)
            for lat, lat_weight in _axis_weights(self._latitudes, coord.lat)
            for lon, lon_weight in _axis_weights(self._longitudes, coord.lon)
        )
        contributors = tuple(record for record, _ in weighted)
        if any(record.terrain_elevation_m is None for record in contributors):
            return self._result(None, records=contributors, note="A contributing grid post has no terrain data.")
        elevation = sum(record.terrain_elevation_m * weight for record, weight in weighted)
        return self._result(elevation, records=contributors, interpolated=True, note="Interpolated from local grid posts.")


def load_terrain_input(path: Path | str) -> OfflineTerrainStore:
    return OfflineTerrainStore.load(path)
