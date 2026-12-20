"""Import typed OSM records from the exact bytes verified against the manifest."""

import json
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType

from app.models import BoundingBox, DatasetSnapshotMetadata, OSMNode, OSMRelation, OSMRelationMember, OSMWay, SiteId


class DataIntegrityError(ValueError):
    """The extract or its provenance is malformed or does not match the pinned data."""


@dataclass(frozen=True, slots=True)
class RejectedWay:
    way_id: str
    reason: str
    missing_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ParsedOSMDataset:
    metadata: DatasetSnapshotMetadata
    nodes: Mapping[str, OSMNode]
    ways: Mapping[str, OSMWay]
    relations: Mapping[str, OSMRelation]
    rejected_ways: tuple[RejectedWay, ...]


def compute_sha256(path: Path | str) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()


def load_manifest(manifest_path: Path | str) -> dict:
    path = Path(manifest_path)
    try:
        payload = json.loads(path.read_bytes())
        if not isinstance(payload, dict) or not isinstance(payload.get("datasets"), dict):
            raise ValueError("expected a datasets object")
    except (OSError, ValueError) as exc:
        raise DataIntegrityError(f"Cannot read manifest {path}: {exc}") from exc
    return payload


def verify_snapshot_matches_fixture(snapshot: DatasetSnapshotMetadata, expected_sha256: str) -> None:
    if snapshot.sha256 != expected_sha256:
        raise DataIntegrityError(
            f"Snapshot SHA-256 mismatch for {snapshot.site}: {snapshot.sha256} != {expected_sha256}"
        )


def _tags(element: ET.Element) -> dict[str, str]:
    return {tag.attrib["k"]: tag.attrib["v"] for tag in element.findall("tag")}


def import_osm_extract(
    site: SiteId | str,
    osm_path: Path | str,
    manifest_path: Path | str | None = None,
    *,
    verify_manifest: bool = True,
    strict_node_refs: bool = True,
) -> ParsedOSMDataset:
    """Verify and parse one OSM extract. Relaxed imports log whole rejected ways."""
    site = SiteId(site)
    path = Path(osm_path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DataIntegrityError(f"Cannot read OSM extract {path}: {exc}") from exc
    checksum = sha256(raw).hexdigest()
    entry, manifest = {}, {}
    if verify_manifest:
        manifest = load_manifest(manifest_path or path.with_name("manifest.json"))
        entry = manifest["datasets"].get(site)
        if not isinstance(entry, dict) or entry.get("sha256") != checksum:
            raise DataIntegrityError(f"SHA-256 integrity failure for {site} at {path}")

    try:
        root = ET.fromstring(raw)
        if root.tag != "osm":
            raise ValueError("expected an <osm> root")
        nodes = {}
        for element in root.findall("node"):
            node = OSMNode(
                osm_id=element.attrib["id"], lat=float(element.attrib["lat"]),
                lon=float(element.attrib["lon"]), tags=_tags(element),
            )
            if node.osm_id in nodes:
                raise ValueError(f"duplicate OSM node {node.osm_id}")
            nodes[node.osm_id] = node
        if not nodes:
            raise ValueError("extract has no nodes")

        ways, rejected = {}, []
        seen_ways = set()
        for element in root.findall("way"):
            identifier = element.attrib["id"]
            if identifier in seen_ways:
                raise ValueError(f"duplicate OSM way {identifier}")
            seen_ways.add(identifier)
            refs = tuple(nd.attrib["ref"] for nd in element.findall("nd"))
            missing = tuple(dict.fromkeys(ref for ref in refs if ref not in nodes))
            if missing or len(refs) < 2:
                if strict_node_refs:
                    raise ValueError(
                        f"way {identifier} references missing node IDs {missing}" if missing
                        else f"way {identifier} has fewer than two node references"
                    )
                reason = "missing_node_refs" if missing else "too_few_nodes"
                rejected.append(RejectedWay(identifier, reason, missing))
                continue
            ways[identifier] = OSMWay(osm_id=identifier, node_ids=refs, tags=_tags(element))

        relations = {}
        for element in root.findall("relation"):
            relation = OSMRelation(
                osm_id=element.attrib["id"], tags=_tags(element),
                members=tuple(OSMRelationMember(
                    member_type=m.attrib["type"], ref=m.attrib["ref"], role=m.get("role", ""),
                ) for m in element.findall("member")),
            )
            if relation.osm_id in relations:
                raise ValueError(f"duplicate OSM relation {relation.osm_id}")
            relations[relation.osm_id] = relation

        meta = root.find("meta")
        timestamp = meta.get("osm_base") if meta is not None else None
        counts = {"nodes": len(nodes), "ways": len(ways), "relations": len(relations)}
        if verify_manifest and (
            not timestamp or timestamp != entry.get("osm_base_timestamp") or counts != entry.get("counts")
        ):
            raise ValueError("OSM base timestamp or record counts disagree with the manifest")
        bounds = BoundingBox(
            south=min(n.lat for n in nodes.values()), west=min(n.lon for n in nodes.values()),
            north=max(n.lat for n in nodes.values()), east=max(n.lon for n in nodes.values()),
        )
        metadata = DatasetSnapshotMetadata(
            site=site, file_path=entry.get("file", str(path)), sha256=checksum,
            osm_base_timestamp=timestamp, bounds=bounds, node_count=counts["nodes"],
            way_count=counts["ways"], relation_count=counts["relations"],
            attribution=manifest.get("attribution", "© OpenStreetMap contributors (ODbL 1.0)"),
        )
    except (ET.ParseError, ValueError, KeyError) as exc:
        raise DataIntegrityError(f"Invalid OSM extract {path}: {exc}") from exc
    return ParsedOSMDataset(
        metadata, MappingProxyType(nodes), MappingProxyType(ways), MappingProxyType(relations), tuple(rejected),
    )
