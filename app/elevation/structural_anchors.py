"""Load and validate the versioned walking-surface controls for elevated structures.

Deck heights live here. Bare-earth heights live only in the per-site terrain caches.
"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
from math import dist, isclose
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, AwareDatetime, ConfigDict, Field, NonNegativeInt, PlainSerializer, model_validator

from app.models import ElevationConfidence, SegmentClass, SiteId, SurfaceKind
from app.models.common import Distance, Latitude, Longitude, Model, NonEmptyString, OsmId, Sha256
from app.models.fixtures import reject_nonfinite_json_value
from app.snapping.spatial_index import project, unproject

STRUCTURAL_CLASSES = frozenset({SegmentClass.ELEVATED_PATH, SegmentClass.BRIDGE})
CONTROL_CONFIDENCE = frozenset({
    ElevationConfidence.STRUCTURAL_ANCHOR, ElevationConfidence.OSM_ELE,
    ElevationConfidence.CONNECTOR_INFERRED, ElevationConfidence.BOUNDED_ESTIMATE,
})
STATION_TOLERANCE_M = 0.05
POSITION_TOLERANCE_M = 0.5


class StructuralAnchorError(ValueError):
    """The structural walking-surface asset cannot be read or breaks its contract."""


class AssetModel(Model):
    model_config = ConfigDict(**Model.model_config, protected_namespaces=())


class SourceAsset(AssetModel):
    identifier: NonEmptyString
    sha256: Sha256


class StructuralSource(AssetModel):
    source_ref: NonEmptyString
    title: NonEmptyString
    identifier: NonEmptyString
    horizontal_crs: NonEmptyString
    vertical_datum: NonEmptyString
    vertical_datum_verified: bool
    datum_verification: NonEmptyString
    selection: NonEmptyString
    nominal_vertical_accuracy_m: Distance
    source_assets: Annotated[tuple[SourceAsset, ...], Field(min_length=1)]


class SiteBinding(AssetModel):
    graph_version: NonEmptyString
    osm_snapshot_sha256: Sha256


class SurfaceIdentity(AssetModel):
    allowed_surface_kind: Literal["elevated"]
    segment_class: Literal["elevated-path", "bridge"]
    corridor_id: NonEmptyString
    osm_way_id: OsmId


class WayPosition(AssetModel):
    lat: Latitude
    lon: Longitude
    way_station_m: Distance

    def as_lon_lat(self) -> tuple[float, float]:
        return self.lon, self.lat


class StructuralControl(AssetModel):
    control_id: NonEmptyString
    site: SiteId
    surface_identity: SurfaceIdentity
    position: WayPosition
    elevation_m: float | None
    range_m: tuple[float, float] | None = None
    vertical_datum: NonEmptyString
    vertical_datum_verified: bool
    source_ref: NonEmptyString
    confidence: ElevationConfidence
    uncertainty_m: Distance | None
    method: Literal["observed", "inferred", "interpolated", "bounded_estimate"]
    version: NonEmptyString
    sample_count: NonNegativeInt | None = None
    observation_offset_m: Distance | None = None
    note: NonEmptyString | None = None

    @model_validator(mode="after")
    def validate_height(self) -> Self:
        if self.confidence not in CONTROL_CONFIDENCE:
            raise ValueError(f"{self.control_id}: {self.confidence} cannot describe a structural walking surface")
        if not self.vertical_datum_verified:
            raise ValueError(f"{self.control_id}: a control needs a verified vertical datum")
        interval_only = self.confidence == ElevationConfidence.BOUNDED_ESTIMATE
        if interval_only != (self.method == "bounded_estimate"):
            raise ValueError(f"{self.control_id}: bounded estimates need the bounded_estimate method")
        if interval_only and (self.elevation_m is not None or self.range_m is None):
            raise ValueError(f"{self.control_id}: a bounded estimate carries a range and no point height")
        if not interval_only and self.elevation_m is None:
            raise ValueError(f"{self.control_id}: a point control needs an elevation")
        if self.range_m is not None:
            low, high = self.range_m
            if low > high or (self.elevation_m is not None and not low <= self.elevation_m <= high):
                raise ValueError(f"{self.control_id}: range must be ordered and contain the elevation")
        return self

    @property
    def osm_way_id(self) -> str:
        return self.surface_identity.osm_way_id

    @property
    def way_station_m(self) -> float:
        return self.position.way_station_m


class UnsupportedInterval(AssetModel):
    interval_id: NonEmptyString
    site: SiteId
    surface_identity: SurfaceIdentity
    from_station_m: Distance
    to_station_m: Distance
    reason: Literal["covered_passage", "no_qualified_lidar_return", "ambiguous_deck_bands", "tier4_unsupported_span"]
    interpolation: Literal["forbidden", "bracketing_same_surface"]
    bracketing_control_ids: tuple[NonEmptyString | None, NonEmptyString | None]
    elevation_m: None = None
    confidence: Literal["unknown"] = "unknown"
    note: NonEmptyString | None = None

    @model_validator(mode="after")
    def validate_interval(self) -> Self:
        if self.to_station_m < self.from_station_m:
            raise ValueError(f"{self.interval_id}: interval stations must be ordered")
        if self.reason == "tier4_unsupported_span" and self.interpolation != "forbidden":
            raise ValueError(f"{self.interval_id}: a Tier 4 span must forbid interpolation")
        if self.interpolation == "bracketing_same_surface" and None in self.bracketing_control_ids:
            raise ValueError(f"{self.interval_id}: bracketing interpolation needs a control on both sides")
        return self

    @property
    def osm_way_id(self) -> str:
        return self.surface_identity.osm_way_id


class StructuralAnchorAsset(AssetModel):
    schema_version: Literal["1.0"]
    model_version: NonEmptyString
    generated_at_utc: AwareDatetime
    units: Literal["meters"]
    vertical_datum: NonEmptyString
    station_spacing_m: Annotated[float, Field(strict=True, gt=0)]
    search_radius_m: Annotated[float, Field(strict=True, gt=0)]
    max_bracketing_gap_m: Annotated[float, Field(strict=True, gt=0)]
    bridge_triage: Mapping[str, str | tuple[str, ...]]
    site_bindings: Annotated[
        Mapping[SiteId, SiteBinding], AfterValidator(MappingProxyType),
        PlainSerializer(dict, return_type=dict[SiteId, SiteBinding]),
    ]
    sources: Annotated[tuple[StructuralSource, ...], Field(min_length=1)]
    controls: tuple[StructuralControl, ...]
    unsupported_intervals: tuple[UnsupportedInterval, ...] = ()
    limitations: tuple[NonEmptyString, ...] = ()

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        sources = {source.source_ref: source for source in self.sources}
        if len(sources) != len(self.sources):
            raise ValueError("source references must be unique")
        if len({c.control_id for c in self.controls}) != len(self.controls):
            raise ValueError("control IDs must be unique")
        for source in self.sources:
            if source.vertical_datum != self.vertical_datum:
                raise ValueError(f"source {source.source_ref} uses {source.vertical_datum}, not {self.vertical_datum}")
        for control in self.controls:
            if control.vertical_datum != self.vertical_datum:
                raise ValueError(f"{control.control_id} uses {control.vertical_datum}, not {self.vertical_datum}")
            if control.source_ref not in sources:
                raise ValueError(f"{control.control_id} cites unknown source {control.source_ref}")
            if not sources[control.source_ref].vertical_datum_verified:
                raise ValueError(f"{control.control_id} cites a source with an unverified datum")
            if control.version != self.model_version:
                raise ValueError(f"{control.control_id} has version {control.version}, not {self.model_version}")
        ids = {c.control_id for c in self.controls}
        for interval in self.unsupported_intervals:
            if any(i is not None and i not in ids for i in interval.bracketing_control_ids):
                raise ValueError(f"{interval.interval_id} cites an unknown bracketing control")
        for record in (*self.controls, *self.unsupported_intervals):
            if record.site not in self.site_bindings:
                raise ValueError(f"{record.site} has no graph binding")
        return self


def edge_segment_index(edge_id: str) -> tuple[int, str] | None:
    """(source segment index, direction) of a way edge ID `site:way:index:f|r`, or None for other edges."""
    stem, _, direction = edge_id.rpartition(":")
    index = stem.rpartition(":")[2]
    return (int(index), direction) if direction in {"f", "r"} and index.isdecimal() else None


def segment_offsets(graph, way_id: str) -> dict[int, tuple[float, float]]:
    """{segment index: (station at its OSM start, length)} using the same order as way_pieces."""
    segments = {}
    for edge in graph.get_way_edges(way_id):
        parsed = edge_segment_index(edge.edge_id)
        if parsed is not None:
            positions = edge.geometry_lonlat if parsed[1] == "f" else edge.geometry_lonlat[::-1]
            segments[parsed[0]] = (project(positions[0]), project(positions[-1]))
    offsets, station = {}, 0.0
    for index in sorted(segments):
        length = dist(*segments[index])
        offsets[index] = (station, length)
        station += length
    return offsets


def way_pieces(graph, way_id: str) -> tuple[tuple[float, tuple[float, float], tuple[float, float]], ...]:
    """Source segments of one way in OSM node order, with cumulative stations in the shared local plane."""
    segments = {}
    for edge in graph.get_way_edges(way_id):
        parsed = edge_segment_index(edge.edge_id)
        if parsed is None:
            continue
        positions = edge.geometry_lonlat if parsed[1] == "f" else edge.geometry_lonlat[::-1]
        segments[parsed[0]] = (project(positions[0]), project(positions[-1]))
    pieces, station = [], 0.0
    for index in sorted(segments):
        start, end = segments[index]
        pieces.append((station, start, end))
        station += dist(start, end)
    return tuple(pieces)


def way_length(graph, way_id: str) -> float:
    pieces = way_pieces(graph, way_id)
    return pieces[-1][0] + dist(pieces[-1][1], pieces[-1][2]) if pieces else 0.0


def station_coordinate(graph, way_id: str, station: float):
    """Coordinate at a station. Stations up to STATION_TOLERANCE_M past either end clamp to that end."""
    pieces = way_pieces(graph, way_id)
    total = pieces[-1][0] + dist(pieces[-1][1], pieces[-1][2]) if pieces else 0.0
    if -STATION_TOLERANCE_M <= station < 0.0 or total < station <= total + STATION_TOLERANCE_M:
        station = min(max(station, 0.0), total)
    for offset, start, end in pieces:
        length = dist(start, end)
        if offset <= station <= offset + length + 1e-9:
            t = 0.0 if length == 0 else (station - offset) / length
            return unproject(start[0] + t * (end[0] - start[0]), start[1] + t * (end[1] - start[1]))
    raise ValueError(f"station {station} is outside way {way_id}")


def project_to_way(graph, way_id: str, position) -> tuple[float, float]:
    """Return (station, horizontal offset in metres) of the nearest point on the way."""
    x, y = project(position)
    best = None
    for offset, (ax, ay), (bx, by) in way_pieces(graph, way_id):
        dx, dy = bx - ax, by - ay
        length_sq = dx * dx + dy * dy
        t = 0.0 if not length_sq else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / length_sq))
        candidate = (dist((x, y), (ax + t * dx, ay + t * dy)), offset + t * length_sq ** 0.5)
        best = candidate if best is None or candidate < best else best
    if best is None:
        raise ValueError(f"way {way_id} has no edges in this graph")
    return best[1], best[0]


def surface_problem(graph, identity: SurfaceIdentity) -> str | None:
    """Why a record cannot bind to this graph way, or None when the surface identity matches."""
    annotation = graph.way_annotations.get(identity.osm_way_id)
    if annotation is None or not graph.get_way_edges(identity.osm_way_id):
        return f"{identity.osm_way_id}: way is not in the {graph.metadata.site} graph"
    if annotation.surface_kind != SurfaceKind.ELEVATED or annotation.segment_class not in STRUCTURAL_CLASSES:
        return f"{identity.osm_way_id}: {annotation.segment_class} is not an elevated walking surface"
    if identity.segment_class != annotation.segment_class.value or identity.corridor_id != annotation.surface_id:
        return f"{identity.osm_way_id}: surface identity disagrees with the graph"
    return None


@dataclass(frozen=True, slots=True)
class StructuralAnchorStore:
    asset: StructuralAnchorAsset
    artifact_sha256: str
    _by_way: Mapping[tuple[SiteId, str], tuple[StructuralControl, ...]]

    @classmethod
    def load(cls, path: Path | str) -> Self:
        path = Path(path)
        try:
            source = path.read_bytes()
            asset = StructuralAnchorAsset.model_validate(json.loads(source, parse_constant=reject_nonfinite_json_value))
        except (OSError, ValueError, TypeError) as exc:
            raise StructuralAnchorError(f"Invalid structural anchors {path}: {exc}") from exc
        grouped = defaultdict(list)
        for control in asset.controls:
            grouped[control.site, control.osm_way_id].append(control)
        by_way = {}
        for key, controls in grouped.items():
            ordered = tuple(sorted(controls, key=lambda c: c.way_station_m))
            stations = [c.way_station_m for c in ordered]
            if any(isclose(a, b, abs_tol=1e-9) for a, b in zip(stations, stations[1:])):
                raise StructuralAnchorError(f"Invalid structural anchors {path}: duplicate station on way {key[1]}")
            by_way[key] = ordered
        return cls(asset, sha256(source).hexdigest(), MappingProxyType(by_way))

    @property
    def controls(self) -> tuple[StructuralControl, ...]:
        return self.asset.controls

    def controls_for_site(self, site: SiteId | str) -> tuple[StructuralControl, ...]:
        site = SiteId(site)
        return tuple(c for c in self.asset.controls if c.site == site)

    def control(self, control_id: str) -> StructuralControl:
        return next(c for c in self.asset.controls if c.control_id == control_id)

    def controls_for_way(self, site: SiteId | str, way_id: str) -> tuple[StructuralControl, ...]:
        return self._by_way.get((SiteId(site), way_id), ())

    def unsupported_for_way(self, site: SiteId | str, way_id: str) -> tuple[UnsupportedInterval, ...]:
        site = SiteId(site)
        return tuple(i for i in self.asset.unsupported_intervals if i.site == site and i.osm_way_id == way_id)

    def interval_at(self, site: SiteId | str, way_id: str, station: float) -> UnsupportedInterval | None:
        """The unsupported interval strictly containing a station, if any. Control stations bound intervals."""
        return next((i for i in self.unsupported_for_way(site, way_id)
                     if i.from_station_m < station < i.to_station_m), None)

    def binding_matches(self, graph) -> bool:
        binding = self.asset.site_bindings.get(graph.metadata.site)
        return binding is not None and (binding.graph_version, binding.osm_snapshot_sha256) == (
            graph.graph_version, graph.metadata.snapshot.sha256,
        )

    def validate_against_graph(self, graph) -> list[str]:
        """List contract violations. A stale binding is reported once and nothing else is checked."""
        site = graph.metadata.site
        if not self.binding_matches(graph):
            return [f"{site}: asset is bound to a different graph version or OSM snapshot"]
        problems, lengths = [], {}
        records = (
            *self.controls_for_site(site),
            *(i for i in self.asset.unsupported_intervals if i.site == site),
        )
        for record in records:
            problem = surface_problem(graph, record.surface_identity)
            if problem:
                problems.append(problem)
                continue
            way = record.osm_way_id
            length = lengths.setdefault(way, way_length(graph, way))
            if isinstance(record, StructuralControl):
                if record.way_station_m > length + STATION_TOLERANCE_M:
                    problems.append(f"{record.control_id}: station is beyond the way length {length:.2f}")
                    continue
                expected = station_coordinate(graph, way, min(record.way_station_m, length))
                if dist(project(record.position.as_lon_lat()), project(expected.as_lon_lat())) > POSITION_TOLERANCE_M:
                    problems.append(f"{record.control_id}: position does not match its station")
            elif record.to_station_m > length + STATION_TOLERANCE_M:
                problems.append(f"{record.interval_id}: interval extends beyond the way")
        return problems

    def walking_elevation_on_way(self, site: SiteId | str, way_id: str, station: float) -> tuple[float | None, tuple[str, ...]]:
        """Point deck height at a station of one way, from an exact control or two bracketing controls.

        Bracketing is allowed when the controls are at most max_bracketing_gap_m apart and no Tier 4
        span lies between them, or when the gap is an unsupported interval that explicitly permits
        same-surface bracketing. Returns (None, ()) everywhere else.
        """
        site = SiteId(site)
        controls = self.controls_for_way(site, way_id)
        stations = [c.way_station_m for c in controls]
        index = bisect_left(stations, station - STATION_TOLERANCE_M)
        if index < len(controls) and abs(stations[index] - station) <= STATION_TOLERANCE_M:
            control = controls[index]
            return control.elevation_m, (control.control_id,)
        index = bisect_right(stations, station)
        if index == 0 or index == len(controls):
            return None, ()
        low, high = controls[index - 1], controls[index]
        if low.elevation_m is None or high.elevation_m is None:
            return None, ()
        gap = high.way_station_m - low.way_station_m
        between = [i for i in self.unsupported_for_way(site, way_id)
                   if i.from_station_m < high.way_station_m and i.to_station_m > low.way_station_m]
        if any(i.reason == "tier4_unsupported_span" for i in between):
            return None, ()
        bracketed = any(i.interpolation == "bracketing_same_surface" for i in between)
        if gap > self.asset.max_bracketing_gap_m and not bracketed:
            return None, ()
        t = (station - low.way_station_m) / gap
        return low.elevation_m + t * (high.elevation_m - low.elevation_m), (low.control_id, high.control_id)


def load_structural_anchors(path: Path | str) -> StructuralAnchorStore:
    return StructuralAnchorStore.load(path)
