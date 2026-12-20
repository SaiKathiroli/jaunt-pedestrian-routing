"""Evaluate bare-earth and walking-surface heights at points on traversed edges.

The baseline model (`terrain_dtm_v1`) reports the bare-earth DEM everywhere. The fusion model
(`structural_fusion_v1`) reports the height of the surface the route is on: terrain on verified
ground, structural controls on audited decks, and null wherever the evidence stops. Nothing here
writes to the shared graph.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from math import dist
from pathlib import Path
from typing import Literal

from app.elevation.structural_anchors import (
    StructuralAnchorError, StructuralAnchorStore, edge_segment_index, load_structural_anchors, segment_offsets,
    station_coordinate,
)
from app.elevation.terrain_input import OfflineTerrainStore, TerrainInputError, load_terrain_input
from app.graph.builder import PedestrianGraph
from app.graph.traversal import landing_surface
from app.models import (
    Coordinate, DirectedEdge, ElevationConfidence, PhysicalConnector, SegmentClass, SiteId, SurfaceKind,
)
from app.snapping.spatial_index import project

TERRAIN_MODEL = "terrain_dtm_v1"
FUSION_MODEL = "structural_fusion_v1"
ELEVATION_DATUM = "NAVD88"
STRUCTURAL_CLASSES = frozenset({SegmentClass.ELEVATED_PATH, SegmentClass.BRIDGE})
CONNECTOR_CLASSES = frozenset({SegmentClass.STAIRS, SegmentClass.RAMP, SegmentClass.ELEVATOR})
LANDING_AGREEMENT_M = 0.5
MAX_COVERED_BRACKET_M = 400.0

GapPolicy = Literal["none", "gap", "covered_bracketing", "forbidden"]


@dataclass(frozen=True, slots=True)
class SurfaceReading:
    """One height reading. `gap_policy` says whether a null deck reading may be bridged along the route."""

    elevation_m: float | None
    confidence: ElevationConfidence
    source_ref: str | None
    range_m: tuple[float, float] | None = None
    uncertainty_m: float | None = None
    corridor_id: str | None = None
    control_ids: tuple[str, ...] = ()
    gap_policy: GapPolicy = "none"
    note: str | None = None

    @property
    def known(self) -> bool:
        return self.elevation_m is not None

    def same_height(self, other: "SurfaceReading", tolerance_m: float = 1e-4) -> bool:
        if self.elevation_m is None or other.elevation_m is None:
            return self.elevation_m is None and other.elevation_m is None
        return abs(self.elevation_m - other.elevation_m) <= tolerance_m


def unknown_reading(note: str, *, source_ref: str | None = None, corridor_id: str | None = None,
                    gap_policy: GapPolicy = "none") -> SurfaceReading:
    return SurfaceReading(None, ElevationConfidence.UNKNOWN, source_ref, corridor_id=corridor_id,
                          gap_policy=gap_policy, note=note)


@dataclass(slots=True)
class ElevationContext:
    """Read-only elevation inputs for one site. Assets bound to another graph are ignored (Gap G3)."""

    graph: PedestrianGraph
    terrain: OfflineTerrainStore | None = None
    anchors: StructuralAnchorStore | None = None
    asset_notes: list[str] = field(default_factory=list)
    _offsets: dict[str, dict[int, tuple[float, float]]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        site = self.graph.metadata.site
        if self.terrain is not None:
            report = self.terrain.validate_graph_coverage(self.graph.metadata)
            if (self.terrain.metadata.storage_mode == "evidence_samples" or not report.graph_version_matches
                    or report.snapshot_matches is False):
                self.asset_notes.append(f"{site}: terrain cache ignored because it is not bound to this graph.")
                self.terrain = None
        if self.anchors is not None and not self.anchors.binding_matches(self.graph):
            self.asset_notes.append(f"{site}: structural anchors ignored because they are not bound to this graph.")
            self.anchors = None

    @property
    def site(self):
        return self.graph.metadata.site

    @property
    def elevation_status(self) -> Literal["available", "partial", "unavailable"]:
        present = (self.terrain is not None) + (self.anchors is not None)
        return ("unavailable", "partial", "available")[present]

    @property
    def terrain_ref(self) -> str | None:
        return None if self.terrain is None else f"terrain-cache-{self.site}@{self.terrain.artifact_sha256[:12]}"

    @property
    def vertical_datum_verified(self) -> bool:
        terrain = self.terrain is None or self.terrain.metadata.vertical_datum_verified
        anchors = self.anchors is None or all(s.vertical_datum_verified for s in self.anchors.asset.sources)
        return terrain and anchors and self.elevation_status != "unavailable"

    # ------------------------------------------------------------------ terrain

    def ground(self, coord: Coordinate) -> SurfaceReading:
        if self.terrain is None:
            return unknown_reading("No terrain cache is bound to this graph.")
        result = self.terrain.lookup_ground_terrain(coord, self.site)
        if result.terrain_elevation_m is None:
            return unknown_reading(result.note or "No terrain value.", source_ref=self.terrain_ref)
        return SurfaceReading(result.terrain_elevation_m, ElevationConfidence.TERRAIN, self.terrain_ref)

    # ------------------------------------------------------------------ stations

    def way_station(self, edge_id: str, directed_fraction: float) -> tuple[str, float] | None:
        """Station on the parent way of a directed way edge at a fraction of that edge."""
        parsed = edge_segment_index(edge_id)
        edge = self.graph.edges.get(edge_id)
        if parsed is None or edge is None or edge.osm_way_id is None:
            return None
        way = edge.osm_way_id
        if way not in self._offsets:
            self._offsets[way] = segment_offsets(self.graph, way)
        offset, length = self._offsets[way][parsed[0]]
        along = directed_fraction if parsed[1] == "f" else 1.0 - directed_fraction
        return way, offset + min(max(along, 0.0), 1.0) * length

    def structural_control_stations(self, way_id: str) -> tuple[float, ...]:
        """Every control station and interval boundary of a way. Profiles sample at these breakpoints."""
        if self.anchors is None:
            return ()
        stations = {c.way_station_m for c in self.anchors.controls_for_way(self.site, way_id)}
        for interval in self.anchors.unsupported_for_way(self.site, way_id):
            stations.update((interval.from_station_m, interval.to_station_m))
        return tuple(sorted(stations))

    # ------------------------------------------------------------------ walking surface

    def structural(self, way_id: str, station: float, corridor_id: str | None) -> SurfaceReading:
        if self.anchors is None:
            return unknown_reading("No structural anchors are bound to this graph.", corridor_id=corridor_id,
                                   gap_policy="forbidden")
        value, ids = self.anchors.walking_elevation_on_way(self.site, way_id, station)
        if ids:
            controls = [self.anchors.control(i) for i in ids]
            if value is None and len(controls) == 1 and controls[0].confidence == ElevationConfidence.BOUNDED_ESTIMATE:
                return SurfaceReading(None, ElevationConfidence.BOUNDED_ESTIMATE, ids[0], range_m=controls[0].range_m,
                                      corridor_id=corridor_id, control_ids=ids, gap_policy="forbidden")
            if value is not None:
                uncertainty = max((c.uncertainty_m for c in controls if c.uncertainty_m is not None), default=None)
                return SurfaceReading(value, ElevationConfidence.STRUCTURAL_ANCHOR, "..".join(ids),
                                      uncertainty_m=uncertainty, corridor_id=corridor_id, control_ids=ids)
        interval = self.anchors.interval_at(self.site, way_id, station)
        if interval is None:
            return unknown_reading("No structural control brackets this station.", corridor_id=corridor_id,
                                   gap_policy="gap")
        if interval.reason == "tier4_unsupported_span" or (
            interval.reason == "covered_passage" and interval.interpolation == "forbidden"
        ):
            policy: GapPolicy = "forbidden"
        elif interval.reason == "covered_passage":
            bracketed = self._covered_passage(interval, way_id, station, corridor_id)
            if bracketed is not None:
                return bracketed
            policy = "covered_bracketing"
        else:
            policy = "gap"
        return unknown_reading(f"Unsupported structural interval: {interval.reason}.", source_ref=interval.interval_id,
                               corridor_id=corridor_id, gap_policy=policy)

    def _covered_passage(self, interval, way_id: str, station: float, corridor_id: str | None) -> SurfaceReading | None:
        """Linear height through a covered passage between its two same-surface bracketing controls.

        A bracket on the passage way sits at its own station. A bracket on a neighbouring way is
        placed beyond the interval end by its horizontal distance from that end.
        """
        if interval.interpolation != "bracketing_same_surface":
            return None
        before, after = (self.anchors.control(i) for i in interval.bracketing_control_ids)
        if before.elevation_m is None or after.elevation_m is None:
            return None

        def placed(control, end_station: float, sign: float) -> float:
            if control.osm_way_id == way_id:
                return control.way_station_m
            end = project(station_coordinate(self.graph, way_id, end_station).as_lon_lat())
            return end_station + sign * dist(end, project(control.position.as_lon_lat()))

        low = placed(before, interval.from_station_m, -1.0)
        high = placed(after, interval.to_station_m, 1.0)
        if not low < station < high or high - low > MAX_COVERED_BRACKET_M:
            return None
        t = (station - low) / (high - low)
        uncertainty = max((u for u in (before.uncertainty_m, after.uncertainty_m) if u is not None), default=None)
        return SurfaceReading(
            before.elevation_m + t * (after.elevation_m - before.elevation_m), ElevationConfidence.STRUCTURAL_ANCHOR,
            f"{before.control_id}..{after.control_id}", uncertainty_m=uncertainty, corridor_id=corridor_id,
            control_ids=(before.control_id, after.control_id), note="Covered passage bracketed by deck controls.",
        )

    def walking(self, edge: DirectedEdge, coord: Coordinate, directed_fraction: float) -> SurfaceReading:
        """Walking-surface height on a non-connector edge in the fusion model."""
        if edge.surface_kind == SurfaceKind.GROUND:
            return self.ground(coord)
        if edge.surface_kind == SurfaceKind.ELEVATED and edge.segment_class in STRUCTURAL_CLASSES:
            located = self.way_station(edge.edge_id, directed_fraction)
            if located is None:
                return unknown_reading("Elevated edge has no way station.", corridor_id=edge.surface_id,
                                       gap_policy="forbidden")
            return self.structural(*located, edge.surface_id)
        if edge.surface_kind == SurfaceKind.BELOW_GROUND:
            return unknown_reading("Below-ground surface has no height evidence; terrain is not its floor.")
        return unknown_reading(f"No walking-surface evidence for a {edge.surface_kind} {edge.segment_class} edge.")

    def evaluate(self, edge: DirectedEdge, coord: Coordinate, directed_fraction: float, *, fusion: bool) -> SurfaceReading:
        return self.walking(edge, coord, directed_fraction) if fusion else self.ground(coord)

    def landing(self, node_id: str, connector: PhysicalConnector | None) -> SurfaceReading:
        """Height of a connector landing when the route itself does not supply the neighbouring surface."""
        node = self.graph.nodes[node_id]
        surface = node.surface_kind
        if surface == SurfaceKind.UNKNOWN and connector is not None:
            surface = landing_surface(connector, node_id) or surface
        if surface == SurfaceKind.GROUND:
            return self.ground(node)
        if surface != SurfaceKind.ELEVATED:
            return unknown_reading(f"Landing surface {surface} has no height evidence.")
        readings = []
        for edge_id in sorted({*self.graph.outgoing.get(node_id, ()), *self.graph.incoming.get(node_id, ())}):
            edge = self.graph.edges[edge_id]
            if edge.segment_class in CONNECTOR_CLASSES or edge.connector_id is not None:
                continue
            if edge.surface_kind == SurfaceKind.ELEVATED and edge.segment_class in STRUCTURAL_CLASSES:
                reading = self.walking(edge, node, 0.0 if edge.from_node == node_id else 1.0)
                if reading.known:
                    readings.append(reading)
        if not readings:
            return unknown_reading("No structural control at the elevated landing.")
        values = [r.elevation_m for r in readings]
        if max(values) - min(values) > LANDING_AGREEMENT_M:
            return unknown_reading("Elevated surfaces at the landing disagree.")
        return readings[0]


def load_elevation_contexts(graphs: Mapping[SiteId, PedestrianGraph], data_dir: Path | str = "data",
                            ) -> dict[SiteId, ElevationContext]:
    """Load the committed terrain caches and structural anchors once. A missing or invalid asset
    degrades that site's elevation status instead of failing (Gap G3)."""
    directory, notes = Path(data_dir), []
    try:
        anchors = load_structural_anchors(directory / "structural-anchors.json")
    except StructuralAnchorError as exc:
        anchors, notes = None, [f"Structural anchors unavailable: {exc}"]
    contexts = {}
    for site, graph in graphs.items():
        site_notes = list(notes)
        try:
            terrain = load_terrain_input(directory / f"terrain-cache-{SiteId(site).value}.json")
        except TerrainInputError as exc:
            terrain = None
            site_notes.append(f"Terrain cache unavailable: {exc}")
        contexts[SiteId(site)] = ElevationContext(graph, terrain, anchors, asset_notes=site_notes)
    return contexts
