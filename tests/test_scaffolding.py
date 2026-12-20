"""M2-T01 acceptance checks against the pinned M1 contracts."""

import importlib
import json
from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.models import (
    AssertionOperator,
    BoundingBox,
    CompareRequest,
    Coordinate,
    CostPolicyConfig,
    DatasetSnapshotMetadata,
    DirectedEdge,
    ElevationObservation,
    FixtureAssertion,
    FixtureValidationError,
    GraphMetadata,
    GraphNode,
    OSMNode,
    OSMRelation,
    OSMWay,
    PhysicalConnector,
    RouteRequest,
    RouteResult,
    ScenarioFixtureBundle,
    SnapCandidate,
    SnapResult,
    TraversalDiagnostics,
    TraversedEdge,
    load_scenario_fixtures,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "data" / "scenarios-fixtures.json"
WEST_14TH = (-74.0079248, 40.7419164)


def test_core_modules_import_cleanly():
    for module in (
        "app.models.common", "app.models.osm", "app.models.graph", "app.models.routing",
        "app.models.fixtures", "app.graph", "app.snapping", "app.routing", "app.elevation",
        "networkx", "shapely", "fastapi", "uvicorn",
    ):
        importlib.import_module(module)


def test_bounding_box_and_coordinates():
    bounds = BoundingBox(south=40.73, west=-74.02, north=40.76, east=-73.99)
    coord = Coordinate(lat=40.745, lon=-74.006)
    assert bounds.contains(coord)
    assert not bounds.contains(Coordinate(lat=40.71, lon=-74.006))
    assert coord.as_lon_lat() == (-74.006, 40.745)
    for lat in (91, True, "40.745", float("nan")):
        with pytest.raises(ValidationError):
            Coordinate(lat=lat, lon=-74.006)
    with pytest.raises(ValidationError, match="west must be below east"):
        BoundingBox(south=40.73, west=-73.99, north=40.76, east=-74.02)


def test_graph_models_preserve_provenance_and_unknown_elevation():
    source = OSMNode(osm_id="2823300832", lon=WEST_14TH[0], lat=WEST_14TH[1], tags={"highway": "elevator"})
    assert OSMNode.model_validate_json(source.model_dump_json()) == source
    with pytest.raises(TypeError):
        source.tags["highway"] = "steps"
    way = OSMWay(osm_id="1184565792", node_ids=("2823300832", "11002480618"), tags={"layer": "-1"})
    relation = OSMRelation(osm_id="14075750", members=[{"member_type": "way", "ref": "375157261"}])
    assert way.tags["layer"] == "-1"
    assert relation.members[0].ref == "375157261"

    lower = GraphNode(
        node_id="2823300832:lower", osm_node_id=source.osm_id, lat=source.lat, lon=source.lon,
        site="high-line", surface_kind="below_ground", effective_layer=-1, raw_layer="-1",
    )
    upper = GraphNode(
        node_id="2823300832:elevated", osm_node_id=source.osm_id, lat=source.lat, lon=source.lon,
        site="high-line", surface_kind="elevated", effective_layer=1, raw_layer="2",
    )
    assert lower.osm_node_id == upper.osm_node_id and lower.node_id != upper.node_id
    assert lower.walking_z is None and upper.ground_z is None
    interval = ElevationObservation(
        elevation_m=None, datum="NAVD88", method="bounded_estimate", source_ref="deck witness",
        range_m=(11.28, 11.43),
    )
    assert interval.elevation_m is None
    with pytest.raises(ValidationError, match="must be ordered"):
        ElevationObservation.model_validate(interval.model_dump() | {"range_m": (11.43, 11.28)})
    connector = PhysicalConnector(
        connector_id="west-14-lift", site="high-line", connector_type="elevator", status="resolved",
        source_osm_type="node", source_osm_ids=(source.osm_id,), lower_state_node_ids=(lower.node_id,),
        upper_state_node_ids=(upper.node_id,), evidence_note="Both approaches appear in the High Line audit.",
    )
    assert connector.step_free_status == "unknown"
    lift_data = {
        "edge_id": "lift:2823300832:up", "from_node": lower.node_id, "to_node": upper.node_id,
        "site": "high-line", "osm_node_ids": (source.osm_id,), "geometry_lonlat": (WEST_14TH,),
        "length_m": 0, "segment_class": "elevator", "connector_id": connector.connector_id,
        "access": True, "original_tags": source.tags,
    }
    lift = DirectedEdge.model_validate(lift_data)
    assert lift.osm_way_id is None and lift.grade_pct is None and lift.vertical_delta_m is None
    assert DirectedEdge.model_validate_json(lift.model_dump_json()) == lift
    for change in ({"segment_class": "street"}, {"grade_pct": 0}, {"to_node": lower.node_id}):
        with pytest.raises(ValidationError, match="zero length requires a point elevator"):
            DirectedEdge.model_validate(lift_data | change)
    with pytest.raises(ValidationError, match="distinct lower and upper"):
        PhysicalConnector.model_validate(connector.model_dump() | {"upper_state_node_ids": ()})


def test_graph_version_changes_with_build_inputs():
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))["datasets"]["high-line"]
    south, west, north, east = manifest["target_bbox_swne"]
    snapshot = DatasetSnapshotMetadata(
        site="high-line", file_path=manifest["file"], sha256=manifest["sha256"],
        osm_base_timestamp=manifest["osm_base_timestamp"], bounds=BoundingBox(
            south=south, west=west, north=north, east=east,
        ), node_count=manifest["counts"]["nodes"], way_count=manifest["counts"]["ways"],
    )
    hashes = {
        path: sha256((ROOT / path).read_bytes()).hexdigest()
        for path in ("data/audit-high-line.json", "data/elevation-samples.json")
    }
    version = GraphMetadata.derive_version(snapshot, "m2-v1", hashes)
    assert version == GraphMetadata.derive_version(snapshot, "m2-v1", dict(reversed(hashes.items())))
    assert version != GraphMetadata.derive_version(snapshot, "m2-v2", hashes)
    assert version != GraphMetadata.derive_version(snapshot, "m2-v1", {})
    metadata = GraphMetadata(
        site=snapshot.site, graph_version=version, builder_rules_version="m2-v1", snapshot=snapshot,
        bounds=snapshot.bounds, node_count=0, directed_edge_count=0,
    )
    assert GraphMetadata.model_validate_json(metadata.model_dump_json()) == metadata


def test_route_result_serialization_and_distance_cost_separation():
    origin = Coordinate(lat=40.7452, lon=-74.0066)
    destination = Coordinate(lat=40.7458, lon=-74.0062)
    candidate = SnapCandidate(
        edge_id="e1", osm_way_id="22914182", surface_kind="ground", effective_layer=0,
        projected_coord=origin, horizontal_distance_m=4.2, edge_fraction=0.25, score=4.2,
    )
    snap = SnapResult(
        input_coord=origin, requested_level="ground", selected_edge_id=candidate.edge_id,
        selected_osm_way_id=candidate.osm_way_id, edge_fraction=candidate.edge_fraction, snapped_coord=origin,
        horizontal_snap_distance_m=4.2, selected_surface_kind="ground", selected_effective_layer=0,
        nearest_ground_m=4.2, nearest_elevated_m=2.0, ambiguity_detected=True,
        selection_reason="explicit ground hint", top_candidates=(candidate,),
    )
    portion = TraversedEdge(
        sequence_index=0, edge_id=candidate.edge_id, from_node="origin", to_node="destination",
        osm_way_id=candidate.osm_way_id, osm_node_ids=("10168486363", "2291418299"),
        surface_kind="ground", segment_class="street", effective_layer=0,
        physical_length_m=75.0, generalized_cost=86.25,
        geometry_lonlat=(origin.as_lon_lat(), destination.as_lon_lat()),
        start_fraction=0.25, end_fraction=0.8, is_partial_edge=True,
    )
    result = RouteResult(
        status="ok", site="high-line", graph_version="test-snapshot-v1", mode="elevation_aware",
        preference="elevated", physical_distance_m=75.0, generalized_cost=86.25,
        edges=(portion,), coordinates=(origin, destination),
        diagnostics=TraversalDiagnostics(origin_snap=snap, traversed_osm_way_ids=("22914182",)),
    )
    assert RouteResult.model_validate_json(result.model_dump_json()) == result
    assert result.physical_distance_m != result.generalized_cost
    assert result.to_geojson_geometry() == {
        "type": "LineString", "coordinates": [[-74.0066, 40.7452], [-74.0062, 40.7458]],
    }
    with pytest.raises(ValidationError, match="is_partial_edge must agree"):
        TraversedEdge.model_validate(portion.model_dump() | {"is_partial_edge": False})
    with pytest.raises(ValidationError, match="cost must sum weighted"):
        RouteResult.model_validate(result.model_dump() | {"generalized_cost": 75.0})
    stationary = RouteResult(
        status="ok", site="high-line", graph_version="test-snapshot-v1", mode="standard_2d", coordinates=(origin,),
    )
    assert stationary.to_geojson_geometry() == {"type": "Point", "coordinates": [-74.0066, 40.7452]}
    assert RouteResult(status="no_snap", mode="standard_2d").to_geojson_geometry() is None


def test_default_cost_configuration_matches_architecture():
    config = CostPolicyConfig()
    assert (config.snap_search_radius_m, config.snap_fallback_radius_m) == (60, 150)
    assert (config.snap_ambiguity_radius_m, config.snap_ground_prior_radius_m) == (20, 25)
    assert (config.stairs_fallback_transition_cost_m, config.ramp_fallback_transition_cost_m) == (12, 4)
    assert config.elevator_fixed_cost_m == 45
    assert config.elevated_weight_elevated_pref < config.street_weight_elevated_pref
    with pytest.raises(ValidationError, match="must exceed"):
        CostPolicyConfig(snap_fallback_radius_m=20)


def test_pinned_eight_scenarios_fixture_file_validates():
    bundle = load_scenario_fixtures(FIXTURE_PATH)
    assert [s.id for s in bundle.scenarios] == ["S1", "S2A", "S2B", "S3", "S4A", "S4B", "S5", "S6"]
    assert len(bundle.graph_regressions) == 5
    assert ScenarioFixtureBundle.model_validate_json(bundle.model_dump_json()) == bundle
    source = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    assert bundle.model_dump(mode="json") == source
    for scenario in bundle.scenarios:
        assert isinstance(scenario.request, RouteRequest if scenario.endpoint == "/api/route" else CompareRequest)
        assert bundle.osm_snapshots[scenario.site].sha256 == manifest["datasets"][scenario.site]["sha256"]


def test_assertion_operators_validation():
    for operator, value in {
        AssertionOperator.EQUALS: None,
        AssertionOperator.GTE: 0.95,
        AssertionOperator.BETWEEN_INCLUSIVE: [900, 1200],
        AssertionOperator.CONTAINS_ALL: [375157261],
        AssertionOperator.INTERSECTS: [277885765, 277951750],
        AssertionOperator.SUBSET_OF: ["street", "underpass"],
    }.items():
        assert FixtureAssertion(stage="M2", arm="route", metric="test", operator=operator, value=value).value == value
    for operator, value in (
        ("gte", True), ("gte", "0.95"), ("between_inclusive", [1200, 900]),
        ("between_inclusive", [False, 1]), ("contains_all", "375157261"),
    ):
        with pytest.raises(ValidationError):
            FixtureAssertion(stage="M2", arm="route", metric="test", operator=operator, value=value)


def test_fixture_loader_reports_missing_files_and_invalid_json(tmp_path):
    path = tmp_path / "scenarios.json"
    with pytest.raises(FixtureValidationError, match="not found"):
        load_scenario_fixtures(path)
    for malformed in ("{broken json", '{"value":NaN}'):
        path.write_text(malformed, encoding="utf-8")
        with pytest.raises(FixtureValidationError, match="invalid JSON"):
            load_scenario_fixtures(path)


@pytest.mark.parametrize(
    ("field", "bad_value", "message"),
    [
        ("origin", {"lat": 140.0, "lon": -74}, "latitude|less than"),
        ("endpoint", "/api/route", "endpoint must match"),
        ("operator", "magic_op", "operator"),
        ("arm", "route", "does not exist"),
        ("witnesses", {"lat": 0, "lon": 0}, "witness coordinate"),
        ("duplicate", "S1", "duplicate fixture IDs"),
        ("sha256", "z" * 64, "sha256"),
        ("preference", "elevated", "Extra inputs"),
    ],
)
def test_invalid_fixture_schemas_raise_meaningful_errors(tmp_path, field, bad_value, message):
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    entry = payload["scenarios"][0]
    if field in {"origin", "preference"}:
        entry["request"][field] = bad_value
    elif field in {"arm", "operator"}:
        entry["checks"][0][field] = bad_value
    elif field == "witnesses":
        entry["witnesses"]["origin"].update(bad_value)
    elif field == "duplicate":
        payload["scenarios"][1]["id"] = bad_value
    elif field == "sha256":
        payload["osm_snapshots"]["high-line"]["sha256"] = bad_value
    else:
        entry[field] = bad_value
    path = tmp_path / "bad-scenarios.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(FixtureValidationError, match=message):
        load_scenario_fixtures(path)
