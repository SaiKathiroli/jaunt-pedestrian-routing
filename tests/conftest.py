from pathlib import Path
from types import MappingProxyType

import pytest

from app.graph import build_graph_from_dataset, import_osm_extract
from app.graph.evidence import load_corridor_evidence
from app.models import SiteId

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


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


@pytest.fixture
def import_fixture(tmp_path):
    def load(body: str, *, strict_node_refs: bool = True):
        extract = tmp_path / "fixture.osm"
        extract.write_text(f"<osm version='0.6'>{body}</osm>", encoding="utf-8")
        return import_osm_extract("high-line", extract, verify_manifest=False, strict_node_refs=strict_node_refs)

    return load
