"""Read the pinned corridor inventories, access traces and crossing witnesses."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from app.graph.importer import DataIntegrityError, ParsedOSMDataset
from app.models import ConnectorType, Coordinate, SiteId


@dataclass(frozen=True, slots=True)
class ProjectedCrossing:
    elevated_way_id: str
    ground_way_id: str
    ground_name: str
    coordinate: Coordinate


@dataclass(frozen=True, slots=True)
class AccessTrace:
    name: str
    kind: ConnectorType
    reviewed: bool
    way_ids: tuple[str, ...]
    street_node_id: str
    deck_node_id: str
    note: str


@dataclass(frozen=True, slots=True)
class CorridorEvidence:
    source_ref: str = ""
    checksum: str = ""
    deck_way_ids: frozenset[str] = frozenset()
    unresolved_deck_way_ids: frozenset[str] = frozenset()
    forbidden_bridge_way_ids: frozenset[str] = frozenset()
    crossings: tuple[ProjectedCrossing, ...] = ()
    access_traces: tuple[AccessTrace, ...] = ()


def _high_line_traces(report: dict) -> tuple[AccessTrace, ...]:
    traces = []
    for row in report["access"]:
        junctions = row["junctions"]
        if not junctions or row.get("elevator_node"):
            continue
        # These are the physical links between the audited street and deck ways.
        ways = tuple(map(str, row["street_to_deck_way_ids"][1:-1]))
        if ways:
            traces.append(AccessTrace(
                row["name"], ConnectorType("ramp" if row["kind"] == "step_free" else row["kind"]),
                row["status"] == "mapped_connection", ways, str(junctions[0]["node"]),
                str(junctions[-1]["node"]), row["note"],
            ))
    return tuple(traces)


def _bridge_traces(report: dict) -> tuple[AccessTrace, ...]:
    traces = []
    for portal in report["portals"]:
        if portal["kind"] == "stairs":
            trace = portal["trace"]
            ways = tuple(map(str, trace["way_ids"]))
            # Keep the stair flights and their landings together. The adjacent
            # mapped sidewalk stays a street path and can be snapped independently.
            first_flight = min(ways.index(str(i)) for i in trace["steps_way_ids"])
            first_segment = next(s for s in trace["segments"] if str(s["way_id"]) == ways[first_flight])
            traces.append(AccessTrace(
                portal["name"], ConnectorType.STAIRS, True, ways[first_flight:],
                str(first_segment["from_node"]), str(trace["end_node"]),
                "The audited stair trace preserves every flight and landing.",
            ))
    traces.extend((
        AccessTrace("Centre Street promenade approach", ConnectorType.RAMP, True,
                    ("439842773",), "1272562922", "3785499881",
                    "Step-free Manhattan approach on the audited promenade. Grade is unmeasured."),
        AccessTrace("Tillary and Adams streets", ConnectorType.RAMP, True,
                    ("46177118",), "4019305747", "7561173759",
                    "The audited Tillary ramp joins the promenade and the public crossing landing."),
    ))
    return tuple(traces)


def load_corridor_evidence(dataset: ParsedOSMDataset, audit_path: Path | str) -> CorridorEvidence:
    path = Path(audit_path)
    try:
        raw = path.read_bytes()
        report = json.loads(raw)
        high_line = dataset.metadata.site == SiteId.HIGH_LINE
        checksum = report["source"]["sha256"] if high_line else report["input_sha256"]
        if checksum != dataset.metadata.sha256:
            raise ValueError("audit snapshot SHA-256 does not match the extract")
        deck = report["deck_ways"] if high_line else report["corridors"]["promenade"]
        unresolved = report["data_gaps"]["missing_layer"] if high_line else []
        forbidden = [] if high_line else [
            row["id"] for key in ("roadway", "bike_only") for row in report["corridors"][key]
        ]
        crossings = tuple(
            ProjectedCrossing(
                str(row["deck_way" if high_line else "promenade_way"]), str(row["street_way"]),
                row["street"], Coordinate(lat=row["lat_lon"][0], lon=row["lat_lon"][1]),
            ) for row in report["crossings"] if row["status"] == "GRADE_SEPARATED_DISCONNECTED"
        )
        traces = _high_line_traces(report) if high_line else _bridge_traces(report)
        referenced_ways = (
            {str(row["id"]) for row in deck} | set(map(str, forbidden)) |
            {identifier for x in crossings for identifier in (x.elevated_way_id, x.ground_way_id)} |
            {identifier for trace in traces for identifier in trace.way_ids}
        )
        if not referenced_ways <= dataset.ways.keys():
            raise ValueError("audit references ways missing from the extract")
        return CorridorEvidence(
            path.name, sha256(raw).hexdigest(), frozenset(str(w["id"]) for w in deck),
            frozenset(map(str, unresolved)), frozenset(map(str, forbidden)), crossings, traces,
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise DataIntegrityError(f"Invalid corridor evidence {path}: {exc}") from exc
