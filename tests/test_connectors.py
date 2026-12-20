"""M2-V05 and M2-V06 checks for mapped transfers and structure recovery."""

from dataclasses import replace
from types import MappingProxyType

import pytest

from app.graph import build_graph_from_dataset, compute_sha256
from app.models import ConnectorStatus, OSMWay, SegmentClass, SiteId, StepFreeStatus, SurfaceKind


def test_west_14th_lift_has_two_states_and_no_bypass(graphs):
    graph = graphs[SiteId.HIGH_LINE]
    source = "2823300832"
    lift = graph.connectors[f"high-line:elevator:{source}"]
    assert lift.status == ConnectorStatus.RESOLVED
    assert lift.step_free_status == StepFreeStatus.ELIGIBLE
    (lower,), (upper,) = lift.lower_state_node_ids, lift.upper_state_node_ids
    assert (lower, upper) == (f"{source}:ground", f"{source}:elevated")
    location = graph.nodes[lower]
    assert location.as_lon_lat() == graph.nodes[upper].as_lon_lat()
    assert location.osm_node_id == graph.nodes[upper].osm_node_id == source
    assert lower in graph.nodes and upper in graph.nodes and source not in graph.nodes

    for way_id, expected in (("1184565792", lower), ("277885775", upper)):
        edges = [e for e in graph.get_way_edges(way_id) if source in e.osm_node_ids]
        assert edges
        assert all(expected in (e.from_node, e.to_node) for e in edges)

    transfers = [e for e in graph.edges.values() if e.connector_id == lift.connector_id]
    assert {(e.from_node, e.to_node) for e in transfers} == {(lower, upper), (upper, lower)}
    assert all(e.segment_class == SegmentClass.ELEVATOR and e.osm_node_ids == (source,) for e in transfers)
    assert all(e.length_m == 0 and e.grade_pct is None and e.vertical_delta_m is None for e in transfers)
    assert all(e.osm_way_id is None and e.step_free_status == StepFreeStatus.ELIGIBLE for e in transfers)
    assert all(
        {e.from_node, e.to_node} != {lower, upper}
        for e in graph.edges.values() if e.connector_id != lift.connector_id
    )
    assert all(hit.edge.connector_id != lift.connector_id for hit in graph.spatial_index.query_nearby(location, 15))


def test_isolated_west_23rd_lift_and_unresolved_spur(datasets, graphs):
    graph, raw = graphs[SiteId.HIGH_LINE], datasets[SiteId.HIGH_LINE]
    source = "5208498560"
    lift = graph.connectors[f"high-line:elevator:{source}"]
    assert raw.nodes[source].tags["highway"] == "elevator"
    assert not any(source in way.node_ids for way in raw.ways.values())
    assert lift.status == ConnectorStatus.UNRESOLVED
    assert not lift.lower_state_node_ids and not lift.upper_state_node_ids
    assert not any(e.connector_id == lift.connector_id for e in graph.edges.values())
    spur = graph.get_way_edges("1021760834")
    assert spur
    assert all(e.surface_kind == SurfaceKind.UNKNOWN and e.raw_layer is None and e.connector_id is None for e in spur)
    assert not any(e.segment_class == SegmentClass.ELEVATOR and "1021760834" == e.osm_way_id for e in graph.edges.values())


def test_gansevoort_area_lift_uses_audited_portals(graphs):
    graph = graphs[SiteId.HIGH_LINE]
    area = "1275409962"
    connector = graph.connectors[f"high-line:elevator:{area}"]
    assert connector.status == ConnectorStatus.RESOLVED
    assert connector.step_free_status == StepFreeStatus.ELIGIBLE
    edges = graph.get_way_edges(area)
    assert len(edges) == 2
    assert {(e.from_node, e.to_node) for e in edges} == {
        ("11842373511", "11842373510"), ("11842373510", "11842373511"),
    }
    assert all(e.connector_id == connector.connector_id and e.segment_class == SegmentClass.ELEVATOR for e in edges)


def test_dumbo_stairs_group_flights_and_tillary_ramp_stays_step_free(graphs):
    graph = graphs[SiteId.BROOKLYN_BRIDGE]
    flights = {"39513382", "1256165018", "1256165016"}
    edges = [e for identifier in flights for e in graph.get_way_edges(identifier)]
    assert {e.osm_way_id for e in edges} == flights
    (stair_id,) = {e.connector_id for e in edges}
    assert graph.connectors[stair_id].status == ConnectorStatus.RESOLVED
    assert flights <= set(graph.connectors[stair_id].source_osm_ids)
    assert all(e.segment_class == SegmentClass.STAIRS and e.step_free_status == StepFreeStatus.BLOCKED for e in edges)
    ramp = graph.get_way_edges("46177118")
    assert ramp
    (ramp_id,) = {e.connector_id for e in ramp}
    assert graph.connectors[ramp_id].status == ConnectorStatus.RESOLVED
    assert all(e.segment_class == SegmentClass.RAMP and e.step_free_status == StepFreeStatus.ELIGIBLE for e in ramp)


def test_west_28th_stairs_stop_at_the_unjoined_mapped_landing(datasets, graphs):
    graph, raw = graphs[SiteId.HIGH_LINE], datasets[SiteId.HIGH_LINE]
    connector = next(c for c in graph.connectors.values() if c.near_street == "West 28th Street")
    lower, upper, sidewalk_node = "2823833578", "2823833569", "8262308983"
    assert connector.status == ConnectorStatus.UNRESOLVED
    assert not connector.lower_state_node_ids
    assert connector.upper_state_node_ids == (upper,)
    assert "lower link=False" in connector.evidence_note
    assert lower in raw.ways["1549124940"].node_ids and lower in raw.ways["1523228635"].node_ids
    assert {"1549124940", "1523228635"} <= graph.excluded_way_ids_by_reason["use_mapped_sidewalk"]
    assert all(lower not in way.node_ids for way in raw.ways.values() if way.tags.get("footway") == "sidewalk")
    assert graph.get_outgoing_edges(sidewalk_node)
    assert graph.get_outgoing_edges(lower)
    assert all(e.connector_id == connector.connector_id for e in graph.get_outgoing_edges(lower))
    assert any(e.surface_kind == SurfaceKind.ELEVATED for e in graph.get_outgoing_edges(upper))
    assert all(e.to_node != sidewalk_node for e in graph.get_outgoing_edges(lower))


def test_chelsea_market_covered_passages_are_elevated(graphs):
    graph = graphs[SiteId.HIGH_LINE]
    for identifier in ("277885765", "277945776", "277951750"):
        edges = graph.get_way_edges(identifier)
        assert edges
        assert all(e.original_tags.get("covered") == "building_passage" for e in edges)
        assert all(e.segment_class == SegmentClass.ELEVATED_PATH and e.effective_layer == 1 for e in edges)


def test_controlled_layer_tag_omission_preserves_topology(data_dir, datasets, corridor_evidence, graphs):
    site, identifier = SiteId.HIGH_LINE, "1077054295"
    raw, evidence, baseline = datasets[site], corridor_evidence[site], graphs[site]
    way = raw.ways[identifier]
    omitted = OSMWay(
        osm_id=identifier, node_ids=way.node_ids,
        tags={key: value for key, value in way.tags.items() if key not in {"bridge", "layer"}},
    )
    changed = replace(raw, ways=MappingProxyType({**raw.ways, identifier: omitted}))
    naive = build_graph_from_dataset(changed, evidence=evidence, enable_continuity_recovery=False)
    recovered = build_graph_from_dataset(changed, evidence=evidence)
    assert naive.get_way_edges(identifier)
    assert all(e.effective_layer == 0 for e in naive.get_way_edges(identifier))
    annotation = recovered.way_annotations[identifier]
    assert annotation.layer_inferred and annotation.segment_class == SegmentClass.ELEVATED_PATH
    assert {"way/277945777", "way/277945775"} <= set(annotation.layer_evidence.source_ref.split(","))
    assert all(e.effective_layer == 1 for e in recovered.get_way_edges(identifier))
    assert naive.nodes.keys() == recovered.nodes.keys() == baseline.nodes.keys()
    assert naive.outgoing == recovered.outgoing == baseline.outgoing
    assert naive.incoming == recovered.incoming == baseline.incoming
    assert naive.graph_version != recovered.graph_version
    assert compute_sha256(data_dir / "high-line.osm") == raw.metadata.sha256


@pytest.mark.parametrize(("upper_longitude", "ground_branch", "status"), [
    ("-74.0029", "", ConnectorStatus.RESOLVED),
    ("-74.0029", '<way id="14"><nd ref="3"/><nd ref="5"/><tag k="highway" v="residential"/></way>',
     ConnectorStatus.UNRESOLVED),
    ("-74.0021", "", ConnectorStatus.UNRESOLVED),
])
def test_only_a_short_unambiguous_stub_resolves_the_upper_landing(import_fixture, upper_longitude, ground_branch, status):
    data = import_fixture(f"""
        <node id="1" lat="40.7400" lon="-74.0030"><tag k="highway" v="elevator"/></node>
        <node id="2" lat="40.7399" lon="-74.0031"/>
        <node id="3" lat="40.7400" lon="{upper_longitude}"/>
        <node id="4" lat="40.7401" lon="-74.0019"/>
        <node id="5" lat="40.7399" lon="-74.0028"/>
        <way id="11"><nd ref="2"/><nd ref="1"/><tag k="highway" v="footway"/><tag k="footway" v="sidewalk"/></way>
        <way id="12"><nd ref="1"/><nd ref="3"/><tag k="highway" v="footway"/></way>
        <way id="13"><nd ref="3"/><nd ref="4"/><tag k="highway" v="footway"/><tag k="layer" v="1"/></way>
        {ground_branch}
    """)
    graph = build_graph_from_dataset(data)
    assert graph.connectors["high-line:elevator:1"].status == status
    if status == ConnectorStatus.RESOLVED:
        assert graph.nodes["1:elevated"].surface_kind == SurfaceKind.ELEVATED
        assert all(e.effective_layer == 1 for e in graph.get_way_edges("12"))
        assert len([e for e in graph.edges.values() if e.segment_class == SegmentClass.ELEVATOR]) == 2
    else:
        assert not any(e.segment_class == SegmentClass.ELEVATOR for e in graph.edges.values())
