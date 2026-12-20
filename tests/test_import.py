"""M2-V02 and M2-V03 checks for pinned import and pedestrian access."""

import json

import pytest

from app.graph import (
    DataIntegrityError, build_graph_from_dataset, evaluate_pedestrian_access, import_osm_extract,
    load_site_graph, verify_snapshot_matches_fixture,
)
from app.models import OSMWay, SegmentClass, SiteId, load_scenario_fixtures


@pytest.mark.parametrize(("site", "counts"), [
    (SiteId.HIGH_LINE, (12071, 3791, 82)),
    (SiteId.BROOKLYN_BRIDGE, (27022, 8016, 143)),
])
def test_pinned_extracts_and_deterministic_graphs(data_dir, datasets, graphs, site, counts):
    dataset, graph = datasets[site], graphs[site]
    fixtures = load_scenario_fixtures(data_dir / "scenarios-fixtures.json")
    verify_snapshot_matches_fixture(dataset.metadata, fixtures.osm_snapshots[site].sha256)
    assert (len(dataset.nodes), len(dataset.ways), len(dataset.relations)) == counts
    assert dataset.metadata.osm_base_timestamp is not None
    assert not dataset.rejected_ways
    with pytest.raises(TypeError):
        dataset.nodes["1"] = next(iter(dataset.nodes.values()))
    with pytest.raises(DataIntegrityError, match="Snapshot SHA-256 mismatch"):
        verify_snapshot_matches_fixture(dataset.metadata, "0" * 64)

    rebuilt = load_site_graph(site, data_dir)
    assert graph.metadata == rebuilt.metadata
    assert graph.nodes == rebuilt.nodes
    assert graph.edges == rebuilt.edges
    assert graph.connectors == rebuilt.connectors
    assert all(node.ground_z is None and node.walking_z is None for node in graph.nodes.values())


def test_tamper_check_runs_before_xml_parse(data_dir, tmp_path):
    extract = tmp_path / "high-line.osm"
    extract.write_bytes(b"not XML")
    with pytest.raises(DataIntegrityError, match="SHA-256 integrity failure"):
        import_osm_extract(SiteId.HIGH_LINE, extract, data_dir / "manifest.json")
    with pytest.raises(DataIntegrityError, match="Invalid OSM extract"):
        import_osm_extract(SiteId.HIGH_LINE, extract, verify_manifest=False)


def test_pinned_manifest_metadata_must_match(data_dir, tmp_path):
    manifest = json.loads((data_dir / "manifest.json").read_bytes())
    manifest["datasets"]["high-line"]["counts"]["ways"] += 1
    changed = tmp_path / "manifest.json"
    changed.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(DataIntegrityError, match="record counts"):
        import_osm_extract(SiteId.HIGH_LINE, data_dir / "high-line.osm", changed)


def test_missing_refs_reject_whole_way_without_inventing_nodes(import_fixture):
    source = """
        <node id="1" lat="40.7400" lon="-74.0030"/>
        <node id="2" lat="40.7401" lon="-74.0029"/>
        <way id="3"><nd ref="1"/><nd ref="99"/><nd ref="2"/><tag k="highway" v="footway"/></way>
        <way id="4"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
        <relation id="5"><member type="way" ref="4" role=""/></relation>
    """
    with pytest.raises(DataIntegrityError, match="way 3 references missing node IDs"):
        import_fixture(source)
    dataset = import_fixture(source, strict_node_refs=False)
    assert dataset.nodes.keys() == {"1", "2"}
    assert dataset.ways.keys() == {"4"}
    (rejected,) = dataset.rejected_ways
    assert (rejected.way_id, rejected.reason, rejected.missing_refs) == ("3", "missing_node_refs", ("99",))
    assert dataset.relations["5"].members[0].ref == "4"
    assert not build_graph_from_dataset(dataset).get_way_edges("3")


@pytest.mark.parametrize(("tags", "directions"), [
    ({"highway": "footway", "footway": "crossing"}, (True, True)),
    ({"highway": "secondary", "sidewalk:both": "separate"}, (False, False)),
    ({"highway": "residential", "oneway": "yes"}, (True, True)),
    ({"highway": "residential", "oneway:foot": "-1"}, (False, True)),
    ({"highway": "steps", "conveying": "forward"}, (True, False)),
    ({"highway": "footway", "access": "private"}, (False, False)),
    ({"highway": "footway", "access": "private", "foot": "yes"}, (True, True)),
    ({"highway": "footway", "foot:conditional": "no @ (sunset-sunrise)"}, (False, False)),
    ({"highway": "cycleway"}, (False, False)),
    ({"highway": "cycleway", "foot": "designated"}, (True, True)),
])
def test_walking_access_and_directions(tags, directions):
    way = OSMWay(osm_id="1", node_ids=("2", "3"), tags=tags)
    result = evaluate_pedestrian_access(way, SiteId.HIGH_LINE)
    assert result.allowed == any(directions)
    assert (result.allow_forward, result.allow_backward) == directions


def test_bridge_corridor_exclusions_keep_promenade_and_shared_crossings(data_dir, graphs):
    graph = graphs[SiteId.BROOKLYN_BRIDGE]
    report = json.loads((data_dir / "audit-brooklyn-bridge.json").read_bytes())
    corridors = report["corridors"]
    roadway = {str(row["id"]) for row in corridors["roadway"]}
    bicycle = {str(row["id"]) for row in corridors["bike_only"]}
    assert (len(roadway), len(bicycle)) == (46, 17)
    assert roadway | bicycle == graph.forbidden_bridge_way_ids
    assert all(not graph.get_way_edges(identifier) for identifier in roadway | bicycle)
    assert {e.segment_class for e in graph.get_way_edges("375157261")} == {SegmentClass.BRIDGE}
    assert graph.get_way_edges("46177118")
    for identifier in ("766814967", "1578259750", "1563268585"):
        assert graph.get_way_edges(identifier)
    assert {e.original_tags.get("footway") for e in graph.get_way_edges("983374933")} == {"crossing"}
