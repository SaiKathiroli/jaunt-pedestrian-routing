from pathlib import Path
from types import MappingProxyType

import pytest

from app.graph import build_graph_from_dataset, import_osm_extract
from app.graph.evidence import load_corridor_evidence
from app.models import SiteId, load_scenario_fixtures
from m2_reporting import EVIDENCE, ValidationReporter
from m3_reporting import M3_EVIDENCE, M3ValidationReporter
from m4_reporting import M4_EVIDENCE, M4ValidationReporter
from m5_reporting import M5_EVIDENCE, M5ValidationReporter

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def pytest_addoption(parser):
    parser.addoption("--write-m2-validation", action="store_true", help="Regenerate the M2 JSON and Markdown reports")
    parser.addoption("--write-m3-validation", action="store_true", help="Write the M3 JSON and Markdown reports")
    parser.addoption("--write-m4-validation", action="store_true",
                     help="Write the M4 JSON and Markdown reports and the docs/screenshots captures")
    parser.addoption("--write-m5-validation", action="store_true", help="Write the M5 JSON and Markdown reports")


def pytest_configure(config):
    config.stash[EVIDENCE] = {}
    config.stash[M3_EVIDENCE] = {}
    config.stash[M4_EVIDENCE] = {}
    config.stash[M5_EVIDENCE] = {}
    if config.getoption("--write-m2-validation"):
        config.pluginmanager.register(ValidationReporter(config), "m2-validation-reporter")
    if config.getoption("--write-m3-validation"):
        config.pluginmanager.register(M3ValidationReporter(config), "m3-validation-reporter")
    if config.getoption("--write-m4-validation"):
        config.pluginmanager.register(M4ValidationReporter(config), "m4-validation-reporter")
    if config.getoption("--write-m5-validation"):
        config.pluginmanager.register(M5ValidationReporter(config), "m5-validation-reporter")


@pytest.fixture(scope="session")
def m2_evidence(pytestconfig):
    return pytestconfig.stash[EVIDENCE]


@pytest.fixture(scope="session")
def m4_evidence(pytestconfig):
    return pytestconfig.stash[M4_EVIDENCE]


@pytest.fixture(scope="session")
def m5_evidence(pytestconfig):
    return pytestconfig.stash[M5_EVIDENCE]


@pytest.fixture(scope="session")
def browser_audit(pytestconfig, m4_evidence):
    """One live server plus headless Chrome for the whole session (M4-T06). Screenshots only with the writer flag."""
    from m4_browser import BrowserUnavailable, run_browser_audit

    shots = DATA_DIR.parent / "docs" / "screenshots" if pytestconfig.getoption("--write-m4-validation") else None
    try:
        audit = run_browser_audit(shots)
    except BrowserUnavailable as exc:
        m4_evidence["browser_unavailable"] = str(exc)
        pytest.skip(f"live browser audit unavailable: {exc}")
    m4_evidence["browser"] = {"chrome": audit["chrome"], "server_port": audit["server_port"],
                              "request_count": audit["request_count"], "hosts": audit["hosts"],
                              "screenshots": audit["screenshots"], "startup": audit["startup"]}
    return audit


@pytest.fixture(scope="session")
def data_dir():
    return DATA_DIR


@pytest.fixture(scope="session")
def datasets(data_dir):
    return MappingProxyType({site: import_osm_extract(site, data_dir / f"{site}.osm") for site in SiteId})


@pytest.fixture(scope="session")
def corridor_evidence(datasets, data_dir):
    return MappingProxyType({
        site: load_corridor_evidence(dataset, data_dir / f"audit-{site}.json")
        for site, dataset in datasets.items()
    })


@pytest.fixture(scope="session")
def graphs(datasets, corridor_evidence):
    return MappingProxyType({
        site: build_graph_from_dataset(dataset, evidence=corridor_evidence[site])
        for site, dataset in datasets.items()
    })


@pytest.fixture(scope="session")
def scenario_cases(data_dir):
    bundle = load_scenario_fixtures(data_dir / "scenarios-fixtures.json")
    return MappingProxyType({case.id: case for case in bundle.scenarios})


@pytest.fixture(scope="session")
def router(graphs):
    from app.routing import Router

    return Router(graphs)


@pytest.fixture
def import_fixture(tmp_path):
    def load(body: str, *, strict_node_refs: bool = True):
        extract = tmp_path / "fixture.osm"
        extract.write_text(f"<osm version='0.6'>{body}</osm>", encoding="utf-8")
        return import_osm_extract("high-line", extract, verify_manifest=False, strict_node_refs=strict_node_refs)

    return load


@pytest.fixture(scope="session")
def enriched_arms(router, scenario_cases, graphs, data_dir):
    """Every fixture arm with its profile, statistics, segments and cues (M3-T04)."""
    from app.classification import segment_route
    from app.elevation import build_elevation_profile, compute_statistics, load_elevation_contexts
    from app.models import RouteRequest
    from app.navigation.cues import build_cues

    contexts = load_elevation_contexts(graphs, data_dir)
    arms = {}
    for case_id, case in scenario_cases.items():
        routes = ({"route": router.route(case.request)} if isinstance(case.request, RouteRequest)
                  else dict(router.compare(case.request).routes))
        for arm, route in routes.items():
            profile = build_elevation_profile(route, contexts[route.site])
            statistics = compute_statistics(profile)
            routed = segment_route(route, graphs[route.site], profile)
            arms[case_id, arm] = (route, statistics, routed, build_cues(route, graphs[route.site], routed, statistics))
    return MappingProxyType(arms)
