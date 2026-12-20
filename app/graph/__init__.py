"""OSM import, graph preparation and connector annotation."""

from app.graph.access import AccessDecision, evaluate_pedestrian_access
from app.graph.builder import BUILDER_RULES_VERSION, PedestrianGraph, build_graph_from_dataset, load_site_graph
from app.graph.importer import (
    DataIntegrityError, ParsedOSMDataset, compute_sha256, import_osm_extract, load_manifest,
    verify_snapshot_matches_fixture,
)

__all__ = [
    "AccessDecision", "BUILDER_RULES_VERSION", "DataIntegrityError", "ParsedOSMDataset", "PedestrianGraph",
    "build_graph_from_dataset", "compute_sha256", "evaluate_pedestrian_access", "import_osm_extract",
    "load_manifest", "load_site_graph", "verify_snapshot_matches_fixture",
]
