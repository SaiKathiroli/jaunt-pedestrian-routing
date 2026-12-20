from pathlib import Path
from types import MappingProxyType

import pytest

from app.graph import build_graph_from_dataset, import_osm_extract
from app.graph.evidence import load_corridor_evidence
from app.models import SiteId, load_scenario_fixtures
from m2_reporting import EVIDENCE, ValidationReporter

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def pytest_addoption(parser):
    parser.addoption("--write-m2-validation", action="store_true", help="Regenerate the M2 JSON and Markdown reports")


def pytest_configure(config):
    config.stash[EVIDENCE] = {}
    if config.getoption("--write-m2-validation"):
        config.pluginmanager.register(ValidationReporter(config), "m2-validation-reporter")


@pytest.fixture(scope="session")
def m2_evidence(pytestconfig):
    return pytestconfig.stash[EVIDENCE]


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
