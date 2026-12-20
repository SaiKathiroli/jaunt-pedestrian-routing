"""Milestone 2 acceptance from the unchanged M1 scenario and regression records."""

from dataclasses import replace
import json
import socket
from urllib.request import OpenerDirector

import pytest

from app.elevation import load_terrain_input
from app.graph import DataIntegrityError, compute_sha256
from app.models import RouteStatus, SiteId, load_scenario_fixtures
from app.models.fixtures import AssertionOperator, CoveredPassageRegression, FixtureAssertion
from app.routing import Router
from m2_acceptance import evaluate, evaluate_regression, evaluate_scenario, validate_graph_identity


@pytest.fixture(scope="session")
def acceptance_inputs(data_dir, datasets, corridor_evidence, graphs, m2_evidence):
    fixture_path = data_dir / "scenarios-fixtures.json"
    bundle = load_scenario_fixtures(fixture_path)
    assert set(bundle.osm_snapshots) == set(graphs) == set(SiteId)
    assert tuple(case.id for case in bundle.scenarios) == ("S1", "S2A", "S2B", "S3", "S4A", "S4B", "S5", "S6")
    assert len(bundle.graph_regressions) == 5
    for site, graph in graphs.items():
        validate_graph_identity(graph, datasets[site], corridor_evidence[site], bundle.osm_snapshots[site])
    forbidden = bundle.bridge_forbidden_way_inventory
    inventory = json.loads((data_dir.parent / forbidden.file).read_bytes())["corridors"]
    audited = {str(row["id"]) for key in forbidden.corridor_keys for row in inventory[key]}
    assert audited == graphs[SiteId.BROOKLYN_BRIDGE].forbidden_bridge_way_ids
    m2_evidence["inputs"] = {
        name: compute_sha256(data_dir / name) for name in ("scenarios-fixtures.json", "manifest.json", "elevation-samples.json")
    }
    m2_evidence["sites"] = {
        site.value: {
            "sha256": graph.metadata.snapshot.sha256, "osm_base_timestamp": graph.metadata.snapshot.osm_base_timestamp.isoformat(),
            "graph_version": graph.graph_version, "builder_rules_version": graph.metadata.builder_rules_version,
            "audit_sha256": corridor_evidence[site].checksum, "nodes": len(graph.nodes), "directed_edges": len(graph.edges),
            "disjoint_projected_crossings": len(graph.disconnected_projected_crossings),
            "forbidden_bridge_ways": len(graph.forbidden_bridge_way_ids),
        }
        for site, graph in graphs.items()
    }
    return bundle


@pytest.fixture(scope="session")
def graph_regressions(acceptance_inputs, data_dir, datasets, corridor_evidence, graphs, m2_evidence):
    evidence = [
        evaluate_regression(regression, graphs[regression.site], datasets[regression.site],
                            corridor_evidence[regression.site], data_dir)
        for regression in acceptance_inputs.graph_regressions
    ]
    m2_evidence["independent_graph_regressions"] = evidence
    return evidence


def test_independent_graph_regressions(graph_regressions):
    failures = [result for result in graph_regressions if result["status"] != "pass"]
    assert not failures, failures


def _west_28th_observation(graph, dataset, audit, scenarios):
    trace = next(trace for trace in audit.access_traces if trace.name == "West 28th Street")
    connector = next(c for c in graph.connectors.values() if c.near_street == trace.name)
    lower = trace.street_node_id
    raw_centerlines = {
        i for i, way in dataset.ways.items() if lower in way.node_ids
        and i in graph.excluded_way_ids_by_reason["use_mapped_sidewalk"]
    }
    raw_sidewalks = [i for i, way in dataset.ways.items() if lower in way.node_ids and way.tags.get("footway") == "sidewalk"]
    elevated = next(s for s in scenarios if s["id"] == "S2B")["arms"]["elevated"]
    used = elevated["verified_connector_ids"]
    return {
        "connector_id": connector.connector_id, "status": connector.status.value,
        "raw_lower_node": lower, "verified_upper_node": trace.deck_node_id,
        "excluded_centerlines_at_lower_node": sorted(raw_centerlines), "shared_mapped_sidewalk_ways": raw_sidewalks,
        "lower_state_node_ids": list(connector.lower_state_node_ids), "s2b_uses_this_connector": connector.connector_id in used,
        "s2b_elevated_connectors": [
            {"connector_id": i, "name": graph.connectors[i].near_street, "evidence_note": graph.connectors[i].evidence_note}
            for i in used
        ],
    }


def test_pinned_scenario_acceptance(
    acceptance_inputs, graph_regressions, router, graphs, datasets, corridor_evidence, m2_evidence,
):
    assert all(result["status"] == "pass" for result in graph_regressions)
    covered = frozenset(
        identifier for regression in acceptance_inputs.graph_regressions if isinstance(regression, CoveredPassageRegression)
        for identifier in regression.reviewed_osm_way_ids
    )
    scenarios = [evaluate_scenario(case, router, graphs[case.site], covered) for case in acceptance_inputs.scenarios]
    m2_evidence["fixture_results"] = scenarios
    west = _west_28th_observation(
        graphs[SiteId.HIGH_LINE], datasets[SiteId.HIGH_LINE], corridor_evidence[SiteId.HIGH_LINE], scenarios,
    )
    m2_evidence["west_28th_street"] = west
    failures = []
    for scenario in scenarios:
        for name, arm in scenario["arms"].items():
            failures.extend(f"{scenario['id']}/{name}: {key}" for key, passed in arm["invariants"].items() if not passed)
        failures.extend(
            f"{scenario['id']}/{check['arm']} {check['metric']}: {check['actual']!r} vs {check['expected']!r}"
            for check in scenario["assertions"] if check["status"] == "fail"
        )
    assert not failures, "\n".join(failures)
    assert west["status"] == "unresolved" and not west["lower_state_node_ids"]
    assert west["excluded_centerlines_at_lower_node"] and not west["shared_mapped_sidewalk_ways"]
    assert not west["s2b_uses_this_connector"] and len(west["s2b_elevated_connectors"]) >= 2


def test_preflight_rejects_snapshot_graph_version_and_timestamp_drift(acceptance_inputs, graphs, datasets, corridor_evidence):
    site = SiteId.HIGH_LINE
    graph, dataset, audit = graphs[site], datasets[site], corridor_evidence[site]
    pinned = acceptance_inputs.osm_snapshots[site]
    with pytest.raises(DataIntegrityError, match="SHA-256 mismatch"):
        validate_graph_identity(graph, dataset, audit, pinned.model_copy(update={"sha256": "0" * 64}))
    different = replace(graph, metadata=graph.metadata.model_copy(update={"graph_version": "0" * 64}))
    with pytest.raises(DataIntegrityError, match="Graph version"):
        validate_graph_identity(different, dataset, audit, pinned)
    with pytest.raises(DataIntegrityError, match="snapshot metadata"):
        validate_graph_identity(graph, dataset, audit, pinned.model_copy(update={
            "osm_base_timestamp": acceptance_inputs.osm_snapshots[SiteId.BROOKLYN_BRIDGE].osm_base_timestamp,
        }))


@pytest.mark.parametrize(("operator", "actual", "expected", "passes"), [
    ("equals", [False], [0], False),
    ("equals", 1.0000009, 1.0, True),
    ("equals", 2.0, 2, False),
    ("gte", 0.4, 0.4, True),
    ("gte", True, 0, False),
    ("between_inclusive", 1200, [900, 1200], True),
    ("between_inclusive", 899.999, [900, 1200], False),
    ("contains_all", [1, 2, 3], [2, 3], True),
    ("contains_all", [1], [True], False),
    ("intersects", [10, 30], [20, 30], True),
    ("intersects", [10, 30], [20, 40], False),
    ("subset_of", ["street"], ["street", "underpass"], True),
    ("subset_of", ["street", "bridge"], ["street", "underpass"], False),
])
def test_assertion_operators_apply_strict_typed_rules(operator, actual, expected, passes):
    check = FixtureAssertion(stage="M2", arm="route", metric="fixture_metric",
                             operator=AssertionOperator(operator), value=expected)
    assert evaluate(check, actual)[0] is passes


def test_full_graph_terrain_and_routing_pipeline_offline(data_dir, monkeypatch, acceptance_inputs):
    def outbound(*args, **kwargs):
        pytest.fail("Unexpected outbound connection in the M2 pipeline")

    monkeypatch.setattr(socket.socket, "connect", outbound)
    monkeypatch.setattr(socket.socket, "connect_ex", outbound)
    monkeypatch.setattr(socket, "getaddrinfo", outbound)
    monkeypatch.setattr(OpenerDirector, "open", outbound)
    router = Router.from_data(data_dir)
    terrain = load_terrain_input(data_dir / "elevation-samples.json")
    for case in (c for c in acceptance_inputs.scenarios if c.endpoint == "/api/route"):
        record = terrain.get_sample_evidence(case.site)[0]
        assert terrain.lookup_ground_terrain(record, record.site).terrain_elevation_m == record.terrain_elevation_m
        assert router.route(case.request).status == RouteStatus.OK


def test_m3_handoff_has_routing_terrain_and_risk_contracts(data_dir):
    handoff = (data_dir.parent / "docs" / "m2-handoff.md").read_text(encoding="utf-8")
    for required in (
        "PedestrianGraph", "RouteResult", "CompareResult", "OfflineTerrainStore",
        "graph_version", "West 28th Street", "West 23rd Street", "-1.620000005", "M2 Exit Viva",
    ):
        assert required in handoff
