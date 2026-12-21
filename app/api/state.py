"""Load graphs, elevation assets and presets once at startup into a read-only application state.

The OSM manifest and both topology graphs are required: if any fails, the service is `not_ready`
and route requests return 503. Terrain caches and structural anchors are optional per site
(Gap G3): a missing, invalid or stale asset only lowers that site's `elevation_status`.
"""

from dataclasses import dataclass, field
import json
from pathlib import Path
from types import MappingProxyType
from typing import Literal

from app.elevation import ElevationContext, load_elevation_contexts
from app.graph.builder import PedestrianGraph, load_site_graph
from app.models import SiteId, load_scenario_fixtures
from app.routing import Router

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"


@dataclass(frozen=True, slots=True)
class AppState:
    data_dir: Path
    manifest_status: Literal["verified", "unchecked", "failed"]
    graphs: MappingProxyType
    contexts: MappingProxyType
    router: Router | None
    scenarios: tuple[dict, ...]
    failure: str | None = None
    notes: tuple[str, ...] = field(default=())

    @property
    def ready(self) -> bool:
        return self.manifest_status == "verified" and self.router is not None and set(self.graphs) == set(SiteId)

    def graph(self, site: SiteId) -> PedestrianGraph:
        return self.graphs[site]

    def context(self, site: SiteId) -> ElevationContext:
        return self.contexts[site]


def unloaded_state(data_dir: Path | str = DEFAULT_DATA_DIR) -> AppState:
    """State before startup finishes: nothing is served yet."""
    return AppState(Path(data_dir), "unchecked", MappingProxyType({}), MappingProxyType({}), None, ())


def load_app_state(data_dir: Path | str = DEFAULT_DATA_DIR) -> AppState:
    """Verify the manifest by loading both graphs, then attach elevation assets and presets."""
    directory = Path(data_dir)
    graphs: dict[SiteId, PedestrianGraph] = {}
    try:
        for site in SiteId:
            graphs[site] = load_site_graph(site, directory)
    except (OSError, ValueError, KeyError) as exc:
        return AppState(directory, "failed", MappingProxyType(graphs), MappingProxyType({}), None, (),
                        failure=f"{type(exc).__name__}: {exc}")
    return assemble_state(directory, graphs)


def assemble_state(directory: Path, graphs: dict[SiteId, PedestrianGraph],
                   contexts: dict[SiteId, ElevationContext] | None = None) -> AppState:
    """Ready state from verified graphs. Elevation assets degrade per site; presets are optional."""
    contexts = contexts if contexts is not None else load_elevation_contexts(graphs, directory)
    scenarios, notes = (), []
    try:
        path = directory / "scenarios-fixtures.json"
        bundle = load_scenario_fixtures(path)
        raw = {row["id"]: row for row in json.loads(path.read_text(encoding="utf-8"))["scenarios"]}
        scenarios = tuple({
            "id": case.id, "title": case.title, "description": case.description, "site": case.site.value,
            "graph_version": graphs[case.site].graph_version, "endpoint": case.endpoint,
            "request": raw[case.id]["request"],
        } for case in bundle.scenarios)
    except (OSError, ValueError, KeyError) as exc:
        notes.append(f"Scenario presets unavailable: {exc}")
    for context in contexts.values():
        notes.extend(context.asset_notes)
    return AppState(directory, "verified", MappingProxyType(dict(graphs)), MappingProxyType(dict(contexts)),
                    Router(graphs), scenarios, notes=tuple(dict.fromkeys(notes)))
