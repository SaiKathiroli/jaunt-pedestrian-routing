"""M5-V09 and M5-V10: the real DUMBO continuity defect before and after its fix, negative controls, the
10-case data-quality matrix and a read-only NOAA bench-mark cross-check. Nothing on disk is changed:
every "before" graph is an in-memory build with the production rule switched off through its public flag."""

import ast
from dataclasses import replace
import json
import math
from pathlib import Path
from types import MappingProxyType

from fastapi.testclient import TestClient
import pytest

from app.api.main import create_app
from app.api.state import assemble_state
from app.graph import build_graph_from_dataset, compute_sha256
from app.models import OSMNode, OSMWay, SiteId
from app.routing import Router

ROOT = Path(__file__).resolve().parents[1]
BB, HL = SiteId.BROOKLYN_BRIDGE, SiteId.HIGH_LINE
# Untagged promenade ways that production continuity promotes from two tagged deck neighbours.
PROMOTED = {"1127851319", "40534362", "432550260", "808611019", "808611028", "808611040", "808611045"}
S3_PROMOTED = ["40534362", "432550260", "808611019", "808611040", "808611045"]
DUMBO = "brooklyn-bridge:stairs:39513382"
DUMBO_STAIRS = {"39513382", "1256165016", "1256165018"}
BASELINE_SHA = {"data/brooklyn-bridge.osm": "c999da61c25c", "data/structural-anchors.json": "25cad0152890",
                "data/high-line.osm": "ce826cad926f"}


@pytest.fixture(scope="module")
def naive_bb(datasets, corridor_evidence):
    return build_graph_from_dataset(datasets[BB], evidence=corridor_evidence[BB], enable_continuity_recovery=False)


def _router(graphs, brooklyn):
    return Router({HL: graphs[HL], BB: brooklyn})


def _promoted(graph):
    return {w for w, a in graph.way_annotations.items() if a.layer_evidence.kind == "propagated"}


# ------------------------------------------------------------------ primary case: real untagged promenade ways

def test_before_fix_the_dumbo_and_tillary_routes_have_no_path(graphs, naive_bb, scenario_cases):
    assert naive_bb.metadata.builder_rules_version.endswith("continuity=0")
    for way in PROMOTED:
        annotation = naive_bb.way_annotations[way]
        assert annotation.surface_kind.value == "ground" and annotation.segment_class.value == "street", way
    router = _router(graphs, naive_bb)
    s3 = router.compare(scenario_cases["S3"].request)
    for arm, route in s3.routes.items():
        assert route.status == "no_path", arm
        assert route.diagnostics.failure_reason == "no_legal_path_between_snaps"
        assert route.edges == () or not route.edges
    assert router.route(scenario_cases["S6"].request).status == "no_path"


def test_after_fix_the_dumbo_route_is_continuous_and_legal(graphs, router, scenario_cases):
    assert _promoted(graphs[BB]) == PROMOTED and _promoted(graphs[HL]) == set()
    s3 = router.compare(scenario_cases["S3"].request)
    for arm, route in s3.routes.items():
        assert route.status == "ok" and round(route.physical_distance_m, 2) == 1857.95, arm
        ways = [e.osm_way_id for e in route.edges]
        assert [w for w in S3_PROMOTED if w in ways] == S3_PROMOTED
        assert DUMBO in {e.connector_id for e in route.edges}
        assert DUMBO_STAIRS <= set(route.diagnostics.stair_osm_way_ids)
        assert route.diagnostics.illegal_transfer_count == 0
    s6 = router.route(scenario_cases["S6"].request)
    assert s6.status == "ok" and round(s6.physical_distance_m, 2) == 2372.93


def test_fix_adds_no_junction_node_or_edge(graphs, naive_bb):
    fixed = graphs[BB]
    assert naive_bb.nodes.keys() == fixed.nodes.keys() and naive_bb.edges.keys() == fixed.edges.keys()
    assert all((naive_bb.edges[i].from_node, naive_bb.edges[i].to_node) == (fixed.edges[i].from_node, fixed.edges[i].to_node)
               for i in fixed.edges)
    assert naive_bb.outgoing == fixed.outgoing and naive_bb.incoming == fixed.incoming
    assert naive_bb.graph_version != fixed.graph_version
    assert fixed.graph_version.startswith("4628016f")


def test_promotion_is_local_and_bracketed_by_one_deck_surface(datasets, graphs):
    graph, raw = graphs[BB], datasets[BB]
    for way in PROMOTED:
        tags = raw.ways[way].tags
        assert not {"bridge", "layer", "level"} & set(tags), way
        witnesses = graph.way_annotations[way].layer_evidence.source_ref.split(",")
        assert witnesses and all(graph.way_annotations[w.split("/")[1]].surface_kind.value == "elevated" for w in witnesses)
        assert len({graph.way_annotations[w.split("/")[1]].surface_id for w in witnesses}) == 1
    tagged_ground = [w for w, a in graph.way_annotations.items()
                     if raw.ways[w].tags.get("layer") == "0" and a.surface_kind.value == "elevated"]
    assert tagged_ground == []


def test_promenade_chain_needs_the_fixed_point_pass(graphs):
    # 40534362 is bracketed by 432550260, which is itself untagged and inferred. A single pass could only
    # resolve it if 432550260 happened to be visited first; M2-T04 repeats until no bracket changes.
    annotations = graphs[BB].way_annotations
    witnesses = {w.split("/")[1] for w in annotations["40534362"].layer_evidence.source_ref.split(",")}
    assert "432550260" in witnesses and annotations["432550260"].layer_evidence.kind == "propagated"


def test_s4b_ground_route_never_touches_a_promoted_way(router, scenario_cases):
    for arm, route in router.compare(scenario_cases["S4B"].request).routes.items():
        assert route.status == "ok" and round(route.physical_distance_m, 2) == 266.41
        assert not PROMOTED & {e.osm_way_id for e in route.edges}
        assert all(e.surface_kind.value == "ground" for e in route.edges), arm
        assert route.diagnostics.transfer_event_count == 0


def test_dead_end_spur_and_ground_join_stay_ground(datasets, corridor_evidence, graphs):
    raw = datasets[BB]
    deck = raw.ways["808611024"]
    assert deck.tags.get("bridge") == "yes"
    anchor = raw.nodes[deck.node_ids[1]]
    ground_node = raw.ways["1153282558"].node_ids[-1]
    tip = OSMNode(osm_id="9900000000001", lat=anchor.lat + 0.0002, lon=anchor.lon + 0.0002)
    spur = OSMWay(osm_id="9900000000002", node_ids=(deck.node_ids[1], tip.osm_id), tags={"highway": "footway"})
    join = OSMWay(osm_id="9900000000003", node_ids=(deck.node_ids[1], ground_node), tags={"highway": "footway"})
    copy = replace(raw, nodes=MappingProxyType({**raw.nodes, tip.osm_id: tip}),
                   ways=MappingProxyType({**raw.ways, spur.osm_id: spur, join.osm_id: join}))
    variant = build_graph_from_dataset(copy, evidence=corridor_evidence[BB])
    for way in (spur.osm_id, join.osm_id):
        assert variant.way_annotations[way].surface_kind.value != "elevated", way
        assert variant.way_annotations[way].layer_evidence.kind != "propagated", way
    assert _promoted(variant) == PROMOTED
    assert compute_sha256(ROOT / "data" / "brooklyn-bridge.osm") == raw.metadata.sha256


# ------------------------------------------------------------------ the 10 data-quality cases

CASES = {
    1: ("Missing structural tag", ("test_m5_failure_analysis.py::test_before_fix_the_dumbo_and_tillary_routes_have_no_path",
                                   "test_m5_failure_analysis.py::test_dead_end_spur_and_ground_join_stay_ground",
                                   "test_connectors.py::test_controlled_layer_tag_omission_preserves_topology")),
    2: ("Unresolved West 23rd Street elevator", ("test_connectors.py::test_isolated_west_23rd_lift_and_unresolved_spur",
                                                "test_scenarios.py::test_independent_graph_regressions")),
    3: ("Unresolved West 28th Street sidewalk join", ("test_connectors.py::test_west_28th_stairs_stop_at_the_unjoined_mapped_landing",
                                                     "test_navigation.py::test_s2b_names_the_traversed_stairs_never_west_28th")),
    4: ("West 34th Street spur", ("test_connectors.py::test_isolated_west_23rd_lift_and_unresolved_spur",
                                 "test_scenarios.py::test_independent_graph_regressions")),
    5: ("West 14th Street unknown landing height", ("test_profiles.py::test_unknown_connector_landing_stays_null",
                                                   "test_profiles.py::test_point_lift_has_two_samples_at_one_distance_and_null_grade",
                                                   "test_m4_integration.py::test_s5_point_lift_repeated_distance_and_linked_row")),
    6: ("Brooklyn Bridge unsupported span height", ("test_profiles.py::test_all_five_pinned_m3_assertions_pass",
                                                   "test_m4_elevation_and_summaries.py::test_tier4_span_stays_a_null_gap",
                                                   "test_m4_integration.py::test_s3_and_s6_keep_the_tier4_gap_and_negative_terrain")),
    7: ("Negative terrain", ("test_terrain_caches.py::test_midspan_terrain_stays_a_negative_number_at_the_witness_node",
                             "test_m4_elevation_and_summaries.py::test_negative_zero_and_isolated_points_survive")),
    8: ("Invalid elevation datum", ("test_structural_assets.py::test_incompatible_or_unverified_datum_is_rejected",
                                    "test_terrain_input.py::test_requires_datum_and_explicit_unknown_elevation")),
    9: ("Missing required data asset", ("test_api.py::test_failed_manifest_is_not_ready",
                                        "test_api.py::test_missing_elevation_assets_degrade_without_503",
                                        "test_structural_elevation.py::test_missing_assets_degrade_to_nulls_without_raising")),
    10: ("Snapshot mismatch", ("test_import.py::test_tamper_check_runs_before_xml_parse",
                               "test_terrain_caches.py::test_stale_graph_binding_is_reported_not_raised",
                               "test_api.py::test_stale_anchors_make_a_site_partial",
                               "test_structural_elevation.py::test_stale_assets_are_ignored_for_that_site")),
}


def _test_functions(filename):
    tree = ast.parse((ROOT / "tests" / filename).read_text(encoding="utf-8"))
    return {node.name for node in tree.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")}


def test_every_data_quality_case_names_existing_tests():
    for number, (name, selectors) in CASES.items():
        for selector in selectors:
            filename, function = selector.split("::")
            assert function in _test_functions(filename), (number, name, selector)
    text = (ROOT / "docs" / "failure-analysis.md").read_text(encoding="utf-8")
    for number, (name, selectors) in CASES.items():
        assert f"| {number} | {name} |" in text, name
        for selector in selectors:
            assert selector.split("::")[1] in text, selector


def test_unknown_height_keeps_paths_and_unknown_connectivity_blocks_them(graphs, router, scenario_cases):
    s5 = router.route(scenario_cases["S5"].request)
    assert s5.status == "ok" and "high-line:elevator:2823300832" in {e.connector_id for e in s5.edges}
    s3 = router.compare(scenario_cases["S3"].request).routes["elevation_aware"]
    assert s3.status == "ok" and "375157261" in {e.osm_way_id for e in s3.edges}
    hl = graphs[HL]
    unresolved = {}
    for near in ("West 28th Street", "West 20th Street"):
        connector = next(c for c in hl.connectors.values() if c.near_street == near)
        assert connector.status.value == "unresolved" and not connector.lower_state_node_ids
        unresolved[near] = connector.connector_id
    # M5-T01 experiment, executable: without West 26th the elevated arm must not invent an exit at West 28th or
    # West 20th. It falls back to the street route.
    removed = {i for i, e in hl.edges.items() if e.connector_id == "high-line:stairs:469001908"}
    assert len(removed) == 2
    variant = replace(
        hl, edges=MappingProxyType({k: v for k, v in hl.edges.items() if k not in removed}),
        outgoing=MappingProxyType({n: tuple(i for i in ids if i not in removed) for n, ids in hl.outgoing.items()}),
        incoming=MappingProxyType({n: tuple(i for i in ids if i not in removed) for n, ids in hl.incoming.items()}),
        _by_way=MappingProxyType({w: tuple(i for i in ids if i not in removed) for w, ids in hl._by_way.items()}))
    routes = Router({HL: variant, BB: graphs[BB]}).compare(scenario_cases["S2B"].request).routes
    elevated, street = routes["elevated"], routes["street"]
    assert elevated.status == "ok" and round(elevated.physical_distance_m, 2) == round(street.physical_distance_m, 2) == 738.57
    assert not {e.connector_id for e in elevated.edges if e.connector_id}
    assert not set(unresolved.values()) & {e.connector_id for e in elevated.edges}


# ------------------------------------------------------------------ read-only NOAA bench-mark cross-check

STAIR_TOP = (40.700668, -73.989992)  # upper landing of the DUMBO stair connector in the pinned graph
NAVD88_ABOVE_MLLW = 0.890  # NOAA CO-OPS 8517847 bench mark sheet, published 2005-05-04
MARKS = {"BBBR 1": (-61.0, 24.327), "BBBR 2": (90.0, 24.776)}  # along-promenade offset from the steps, MLLW height


def _xy(lat, lon):
    return lon * 111320 * math.cos(math.radians(40.7)), lat * 111320


def _dist(a, b):
    (ax, ay), (bx, by) = _xy(*a), _xy(*b)
    return math.hypot(ax - bx, ay - by)


def _interpolate(profile, chainage):
    known = [s for s in profile if s["elevation_m"] is not None]
    lo = max((s for s in known if s["distance_m"] <= chainage), key=lambda s: s["distance_m"])
    hi = min((s for s in known if s["distance_m"] >= chainage), key=lambda s: s["distance_m"])
    span = hi["distance_m"] - lo["distance_m"]
    t = 0.0 if span == 0 else (chainage - lo["distance_m"]) / span
    return lo["elevation_m"] + t * (hi["elevation_m"] - lo["elevation_m"]), lo


def bench_mark_cross_check(body):
    coords = []
    for feature in body["geometry"]["features"]:
        geometry = feature["geometry"]
        points = [geometry["coordinates"]] if geometry["type"] == "Point" else geometry["coordinates"]
        for lon, lat in points:
            if not coords or coords[-1] != (lat, lon):
                coords.append((lat, lon))
    cumulative = [0.0]
    for a, b in zip(coords, coords[1:]):
        cumulative.append(cumulative[-1] + _dist(a, b))
    scale = body["summary"]["distance_m"] / cumulative[-1]  # map the local projection onto API chainage
    top = min(range(len(coords)), key=lambda i: _dist(coords[i], STAIR_TOP))
    rows = {}
    for name, (offset, mllw) in MARKS.items():
        chainage = cumulative[top] * scale + offset
        model, sample = _interpolate(body["elevation_profile"], chainage)
        before, _ = _interpolate(body["elevation_profile"], chainage - 10)
        after, _ = _interpolate(body["elevation_profile"], chainage + 10)
        noaa = round(mllw - NAVD88_ABOVE_MLLW, 3)
        grade = (after - before) / 20
        rows[name] = {"chainage_m": round(chainage, 2), "stair_top_offset_m": round(_dist(coords[top], STAIR_TOP), 2),
                      "noaa_navd88_m": noaa, "model_m": round(model, 3), "residual_m": round(model - noaa, 3),
                      "grade_pct": round(grade * 100, 2), "along_track_band_m": round(abs(grade) * 10, 3),
                      "confidence": sample["confidence"], "source_ref": sample["source_ref"]}
    return rows


def test_noaa_bench_marks_cross_check_the_brooklyn_approach(graphs, data_dir, m5_evidence):
    with TestClient(create_app(data_dir, loader=lambda d: assemble_state(d, dict(graphs)))) as client:
        preset = next(p for p in client.get("/api/scenarios").json()["scenarios"] if p["id"] == "S6")
        body = client.post(preset["endpoint"], json=preset["request"]).json()
    rows = bench_mark_cross_check(body)
    m5_evidence["bench_marks"] = rows
    one, two = rows["BBBR 1"], rows["BBBR 2"]
    assert one["stair_top_offset_m"] < 5 and (one["noaa_navd88_m"], two["noaa_navd88_m"]) == (23.437, 23.886)
    # BBBR 1 sits on structural-anchor controls: agreement within the control uncertainty plus the along-track band.
    assert one["confidence"] == "structural_anchor" and abs(one["residual_m"]) <= 0.11 + one["along_track_band_m"]
    # BBBR 2 sits on a connector-inferred ramp interval: recorded, not tuned. Both sources put it above BBBR 1.
    assert two["confidence"] == "connector_inferred" and -0.35 < two["residual_m"] < 0
    assert two["model_m"] > one["model_m"] and two["noaa_navd88_m"] > one["noaa_navd88_m"]
    for path, prefix in BASELINE_SHA.items():
        assert compute_sha256(ROOT / path).startswith(prefix), path
    anchors = json.loads((ROOT / "data" / "structural-anchors.json").read_text(encoding="utf-8"))
    assert not any("8517847" in json.dumps(c) for c in anchors["controls"])
