"""M2-V04 checks for original junctions and read-only geometry queries."""

import json

import networkx as nx
import pytest

from app.graph import build_graph_from_dataset
from app.models import Coordinate, SegmentClass, SiteId, StepFreeStatus, SurfaceKind


@pytest.mark.parametrize("site", list(SiteId))
def test_source_segment_provenance_and_immutable_graph(datasets, graphs, site):
    dataset, graph = datasets[site], graphs[site]
    source_pairs = {i: set(zip(w.node_ids, w.node_ids[1:])) for i, w in dataset.ways.items()}
    for edge in graph.edges.values():
        assert edge.edge_id in graph.outgoing[edge.from_node]
        assert edge.edge_id in graph.incoming[edge.to_node]
        assert graph.nodes[edge.from_node].osm_node_id == edge.osm_node_ids[0]
        assert graph.nodes[edge.to_node].osm_node_id == edge.osm_node_ids[-1]
        if edge.segment_class != SegmentClass.ELEVATOR:
            a, b = edge.osm_node_ids
            assert (a, b) in source_pairs[edge.osm_way_id] or (b, a) in source_pairs[edge.osm_way_id]
            assert edge.geometry_lonlat == (dataset.nodes[a].as_lon_lat(), dataset.nodes[b].as_lon_lat())
            assert edge.original_tags == dataset.ways[edge.osm_way_id].tags

    edge = next(iter(graph.edges.values()))
    topology = graph.nx_graph
    assert topology.has_edge(edge.from_node, edge.to_node, edge.edge_id)
    assert topology.number_of_edges() == graph.metadata.directed_edge_count
    with pytest.raises(nx.NetworkXError):
        topology.add_edge("invented", "node")
    topology[edge.from_node][edge.to_node][edge.edge_id]["length_m"] = -1
    assert graph.nx_graph[edge.from_node][edge.to_node][edge.edge_id]["length_m"] == edge.length_m
    with pytest.raises(TypeError):
        graph.edges[edge.edge_id] = edge
    with pytest.raises(TypeError):
        graph.outgoing[edge.from_node] = ()
    with pytest.raises(TypeError):
        graph.metadata.excluded_way_counts["invented"] = 0


@pytest.mark.parametrize(("site", "expected_count"), [(SiteId.HIGH_LINE, 30), (SiteId.BROOKLYN_BRIDGE, 12)])
def test_all_audited_projected_crossings_remain_disjoint(datasets, graphs, site, expected_count):
    graph, raw = graphs[site], datasets[site].ways
    assert len(graph.disconnected_projected_crossings) == expected_count
    for crossing in graph.disconnected_projected_crossings:
        deck_id, street_id = crossing.elevated_way_id, crossing.ground_way_id
        assert set(raw[deck_id].node_ids).isdisjoint(raw[street_id].node_ids)
        deck, street = graph.get_way_edges(deck_id), graph.get_way_edges(street_id)
        deck_endpoints = {n for edge in deck for n in (edge.from_node, edge.to_node)}
        street_endpoints = {n for edge in street for n in (edge.from_node, edge.to_node)}
        assert deck_endpoints.isdisjoint(street_endpoints)


def test_west_19th_query_returns_distinct_ground_and_deck_hits(graphs):
    graph = graphs[SiteId.HIGH_LINE]
    crossing = next(x for x in graph.disconnected_projected_crossings if x.ground_name == "West 19th Street")
    original_topology = tuple(graph.edges), tuple(graph.nodes), graph.graph_version
    hits = graph.spatial_index.query_nearby(crossing.coordinate, 10)
    assert hits == graph.spatial_index.query_nearby(crossing.coordinate, 10)
    assert graph.spatial_index.indexed_edge_count == sum(e.length_m > 0 for e in graph.edges.values())
    assert {h.edge.surface_kind for h in hits if h.edge.osm_way_id == "22914182"} == {SurfaceKind.GROUND}
    assert {h.edge.surface_kind for h in hits if h.edge.osm_way_id == "350563861"} == {SurfaceKind.ELEVATED}
    assert any(h.edge.osm_way_id == "22914182" and h.edge.segment_class == SegmentClass.UNDERPASS for h in hits)
    assert (tuple(graph.edges), tuple(graph.nodes), graph.graph_version) == original_topology


def test_high_line_main_deck_remains_continuous(graphs):
    high_line = graphs[SiteId.HIGH_LINE]
    deck = nx.DiGraph()
    deck.add_edges_from(
        (e.from_node, e.to_node) for e in high_line.edges.values()
        if e.surface_kind == SurfaceKind.ELEVATED and e.surface_id == "high-line:deck"
    )
    # These are the documented upper landings at Gansevoort and West 28th.
    assert nx.has_path(deck, "2823299564", "2823833569")
    assert nx.has_path(deck, "2823833569", "2823299564")


def test_segment_projection_and_true_stacking(import_fixture):
    graph = build_graph_from_dataset(import_fixture("""
        <node id="1" lat="40.7400" lon="-74.0030"/>
        <node id="2" lat="40.7400" lon="-74.0010"/>
        <node id="3" lat="40.7399" lon="-74.0020"/>
        <node id="4" lat="40.7401" lon="-74.0020"/>
        <node id="5" lat="40.7402" lon="-74.0030"/>
        <node id="6" lat="40.7402" lon="-74.0010"/>
        <way id="10"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
        <way id="11"><nd ref="3"/><nd ref="4"/><tag k="highway" v="footway"/><tag k="bridge" v="yes"/></way>
        <way id="12"><nd ref="5"/><nd ref="6"/><tag k="highway" v="footway"/></way>
    """))
    assert all(e.segment_class == SegmentClass.UNDERPASS and e.under_structure_id for e in graph.get_way_edges("10"))
    assert all(e.segment_class == SegmentClass.STREET and e.under_structure_id is None for e in graph.get_way_edges("12"))
    query = Coordinate(lat=40.74001, lon=-74.0025)
    hits = graph.spatial_index.query_nearby(query, 1.2)
    assert [hit.edge.osm_way_id for hit in hits] == ["10", "10"]
    assert sorted(h.edge_fraction for h in hits) == pytest.approx([0.25, 0.75])
    assert hits[0].projected_coord.as_lon_lat() == pytest.approx((-74.0025, 40.74))
    assert hits[0].horizontal_distance_m == pytest.approx(1.11195)
    assert not graph.spatial_index.query_nearby(query, 1.0)
    assert len(graph.spatial_index.query_nearby(Coordinate(lat=40.74, lon=-74.003), 0)) == 2
    for radius in (-1, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="search radius"):
            graph.spatial_index.query_nearby(query, radius)


def test_duplicate_zero_run_vertices_do_not_invent_connectivity(import_fixture):
    graph = build_graph_from_dataset(import_fixture("""
        <node id="1" lat="40.7410" lon="-74.0040"/>
        <node id="2" lat="40.7411" lon="-74.0039"/>
        <node id="3" lat="40.7411" lon="-74.0039"/>
        <node id="4" lat="40.7412" lon="-74.0038"/>
        <way id="10"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><tag k="highway" v="footway"/></way>
    """))
    assert graph.duplicate_zero_segments_skipped == 1
    assert len(graph.edges) == 4
    assert not nx.has_path(graph.nx_graph, "1", "4")


def test_brooklyn_bridge_preserves_both_audited_crossing_traces(data_dir, graphs):
    graph = graphs[SiteId.BROOKLYN_BRIDGE]
    report = json.loads((data_dir / "audit-brooklyn-bridge.json").read_bytes())
    traces = {trace["profile"]: trace for trace in report["end_to_end_feasibility_tests"]}
    for profile, destination in [("stairs", "9368823924"), ("step_free", "9368823921")]:
        trace = traces[profile]
        assert str(trace["start_node"]) == "9368823898"
        assert str(trace["end_node"]) == destination
        assert trace["uses_main_span"]
        for segment in trace["segments"]:
            way, start, end = (str(segment[key]) for key in ("way_id", "from_node", "to_node"))
            edges = [e for e in graph.get_way_edges(way) if (e.from_node, e.to_node) == (start, end)]
            assert edges
            if profile == "step_free":
                assert all(e.step_free_status == StepFreeStatus.ELIGIBLE for e in edges)
    assert traces["stairs"]["steps_way_ids"]
    assert not traces["step_free"]["steps_way_ids"]
