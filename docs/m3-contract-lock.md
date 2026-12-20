# M3 contract lock and Brooklyn Bridge risk triage

M3-T01 freezes the verified M2 foundation and the T08 public contract before any M3 asset or module exists. This covers M3-R01 and its gate, M3-V01. This task changes no graph, routing, fixture or M2 report. [M2 handoff](m2-handoff.md) · [HTTP contract](architecture.md#4-http-api-contract) · [Elevation methodology](elevation-methodology.md)

## 1. Baseline

| Item | Locked value |
| --- | --- |
| Commit | `c018f10` on `main`. The tree was clean when this lock was taken. |
| Test suite | 114 passed with Python 3.11.9, pytest 8.3.4, Shapely 2.0.6, NetworkX 3.4.2, Pydantic 2.9.2. 114 is the recorded M2 count, not a ceiling. M3 adds tests and keeps every M2 test green. |
| M2 evidence | 35 of 35 M2 assertions pass. 10 are deferred (5 M3 and 5 M4). 14 arms and 140 of 140 invariants pass. The run recorded 0 illegal transfers, 0 forbidden way uses and 0 unsupported crossing transitions. |
| `high-line` | OSM `ce826cad…a3cd6cd` (base `2026-12-19T21:20:56Z`). Graph `88b520b2ebd0c36962321d1361de55a19a6a1bc25788d95c351063996fe48aee`. 6,737 nodes, 15,885 directed edges, 30 disjoint projected crossings. |
| `brooklyn-bridge` | OSM `c999da61…f07e015` (base `2026-12-20T13:47:58Z`). Graph `4628016fc082137d14d16ceddf6bac15c583f9097f241923db17c5a5c31b5f8d`. 15,920 nodes, 35,447 directed edges, 12 crossings, 63 forbidden bridge ways. |
| Builder rules | `m2-t04-v1:continuity=1`. Terrain and structural assets are not graph inputs. They bind to a graph version, so adding them cannot change the graph version. |
| Input hashes | `scenarios-fixtures.json` `14d41b4b…3ae69`, `manifest.json` `8d1ac1e2…44b5c`, `elevation-samples.json` `8e27d49d…537dc`. |
| Graph bounds | Each graph's bounds are the extent of its parsed nodes (`GraphMetadata.bounds`), which includes complete ways beyond the query rectangle. Terrain coverage is checked against these bounds, not the manifest rectangle. |
| Terrain evidence | 12 EPQS records (5 High Line, 7 Brooklyn Bridge). Every `walking_surface_elevation_m` is null. EPQS returned no per-response datum, so the store reports NAVD88 with `vertical_datum_verified: false`. |

### Evidence protection

`python -m pytest -q --write-m2-validation` rewrites `data/m2-validation-results.json` and `docs/m2-validation-results.md`. M3 work never passes that flag. A plain `pytest -q` writes no report. M3 adds its own opt-in flag, `--write-m3-validation`, which writes only `data/m3-validation-results.json` and `docs/m3-validation-results.md`. The committed M2 report stays the regression baseline. The M3-V01 test checks that its recorded graph versions still match the live build.

## 2. M2 interfaces M3 consumes read-only

| Interface | M3 use | Guardrail |
| --- | --- | --- |
| `load_site_graph(site, data_dir)` → `PedestrianGraph` | Load each site once at startup. The manifest SHA-256 is verified on import. | Never rebuild per request. No node or edge is added or removed during enrichment. Graph mappings are read-only. |
| `PedestrianGraph` (`edges`, `nodes`, `connectors`, `way_annotations`, `metadata.graph_version`) | Look up parent edges, connector landings, surface identity and structure IDs. | Profile and class logic read these records. They do not rewrite `DirectedEdge.vertical_delta_m` or `grade_pct` on the shared graph. |
| `Router.route(RouteRequest)` → `RouteResult` | Ordered `TraversedEdge` trace for one route. | Enrichment happens after routing. It never re-runs the search or changes snaps, preference or edge order. |
| `Router.compare(CompareRequest)` → `CompareResult` | Two arms on one graph version. `elevated_vs_street` shares one snap pair. | The internal `ComparisonDiff` is first minus second (see §3.4). |
| `TraversedEdge` | `start_fraction`, `end_fraction`, sliced `geometry_lonlat`, `physical_length_m`, `connector_id`, provenance. | Profile chainage is the cumulative `physical_length_m` along this exact trace. A point lift adds two samples at one distance. |
| `SnapResult` | Snapped coordinates, surface kind, layer, ambiguity, nearest distances. | The first and last profile samples sit at the snapped coordinates. |
| `TraversalDiagnostics` | `verified_connector_ids_used`, `transfer_event_count`, `stair_osm_way_ids`, `unresolved_notes`, `ignored_fields`. | Cues come from the traversed connector IDs and landing states, not from destination or street names. |
| `load_terrain_input(path)` → `OfflineTerrainStore` | `lookup_ground_terrain`, `validate_graph_coverage`, `get_provenance_metadata`, `get_sample_evidence`. | It already supports `regular_grid` bilinear lookup, explicit no-data (≤ −999 or ≥ 9000 becomes null), valid zero and negative values, and graph and snapshot binding. M3 uses it unchanged. |

## 3. T08 public contract (verbatim from architecture §4)

### 3.1 Endpoints

| Method and path | Locked behaviour |
| --- | --- |
| `POST /api/route` | One route. 200 returns `RouteResponse`. A failure returns `{"error": ErrorObject}`. |
| `POST /api/compare` | Two named arms on one graph snapshot, plus `diff`. |
| `GET /api/scenarios` | `{"scenarios": [...]}`. Each row has `id`, `title`, `description`, `site`, `graph_version`, `endpoint` and `request`. The list is empty before presets load. |
| `GET /api/health` | `status` (`ready` or `not_ready`), `manifest_status` (`verified`, `unchecked` or `failed`) and `sites`. Each site has `graph_version`, `node_count`, `directed_edge_count` and `elevation_status` (`available`, `partial` or `unavailable`). 200 when ready, 503 while loading or on an invalid required asset. |
| `GET /` | Same-origin offline UI (M4). |

### 3.2 Request and response keys

- **Request:** `site` (optional), `origin {lat, lon}`, `destination {lat, lon}`, `mode`, `origin_level`, `destination_level`, `preference`, `step_free`. Compare replaces `mode` and `preference` with `comparison_type`. These match `RouteRequest` and `CompareRequest`. Extra fields are rejected.
- **Route top level:** `site`, `graph_version`, `mode`, `preference` (null in the baseline), `step_free`, `ignored_fields`, `summary`, `snapping_diagnostics`, `geometry`, `elevation_profile`, `segments`, `navigation_cues`, `warnings`.
- **`summary`:** `distance_m`, `cost_equiv_m`, `estimated_duration_s` (null), `total_ascent_m`, `total_descent_m`, `min_elevation_m`, `max_elevation_m`, `profile_complete`, `profile_covered_distance_m`, `unknown_vertical_transitions_count`, `elevation_datum`, `elevation_model`, `classification_model`, `vertical_transitions_count`, `uses_elevated_structure`, `segment_class_breakdown_m`.
- **`snapping_diagnostics.{origin,destination}`:** `requested_level`, `snapped_latlon` (latitude first), `snap_distance_m`, `selected_edge_id`, `surface_kind`, `effective_layer`, `nearest_ground_m`, `nearest_elevated_m`, `vertical_ambiguity_detected`.
- **Feature properties:** `segment_index`, `segment_class`, `name`, `length_m`, `effective_layer`, `elevation_start_m`, `elevation_end_m`, `grade_pct`, `osm_way_ids`. Geometry is a `LineString`, or a `Point` for a point lift. Positions are longitude first with no third ordinate.
- **`elevation_profile[]`:** `distance_m`, `segment_index`, `elevation_m`, `ground_dtm_m`, `grade_pct`, `confidence`, `source_ref`, `range_m`.
- **`segments[]`:** `segment_index`, `segment_class`, `name`, `distance_m`, `ascent_m`, `descent_m`, `avg_grade_pct`, `effective_layer`, `connector_id`, `edge_ids`.
- **`navigation_cues[]`:** `cue_index`, `distance_from_start_m`, `cue_type`, `segment_class`, `elevation_change_m`, `instruction`.

### 3.3 Enumerations

| Field | Values |
| --- | --- |
| Semantic `segment_class` (first matching rule) | `elevator`, `stairs`, `ramp`, `bridge`, `elevated-path`, `underpass`, `street`. Unknown surface identity is reported separately, never as an eighth class. The baseline returns raw OSM `highway` values. |
| `cue_type` | `start`, `arrival`, `vertical_entry`, `vertical_exit`, `vertical_transfer`, `sustained_grade`, `pass_under`, `turn`. The baseline uses only `start`, `turn` and `arrival`. |
| `confidence` | `terrain`, `structural_anchor`, `osm_ele`, `connector_inferred`, `bounded_estimate`, `unknown`. These equal `ElevationConfidence`. |
| `elevation_model` / `classification_model` | `terrain_dtm_v1` (baseline) or `structural_fusion_v1` (aware) / `osm_raw` or `semantic`. |
| `warnings` | `partial_elevation_profile`, `unknown_connector_cost`, `auto_level_ambiguity`, `step_free_data_limited`. |

Null convention: a missing height, grade or total is JSON `null`, never 0 or NaN. A point-lift grade is always null. An interval-only estimate carries `range_m` with a null `elevation_m`. Overall ascent and descent are null when `profile_complete` is false. Extrema use only known samples.

### 3.4 Comparison arms and sign

| `comparison_type` | `routes` keys, first then second |
| --- | --- |
| `baseline_vs_elevation_aware` | `baseline`, `elevation_aware` |
| `elevated_vs_street` | `elevated`, `street` |

- Each public arm is `{"route": RouteResponse, "error": null}` or `{"route": null, "error": ErrorObject}`.
- `diff` is null when either arm fails. Identical routes stay visible.
- **Internal** `ComparisonDiff.physical_distance_delta_m` is first minus second.
- **Public** `distance_delta_m`, `ascent_delta_m` and `max_elevation_delta_m` are second minus first.
- S2B check: elevated is 1,021.34 m and street is 738.57 m. The internal delta is +282.77 m and the public `distance_delta_m` is −282.77 m. M3-T05 must negate the internal delta, not reuse it.
- Public `diff` also carries `snapping_layer_changed` (origin and destination booleans or null), `valid_access_connectors_used` (connector ID lists keyed by role) and `key_differences` (plain-language strings).

### 3.5 Errors (architecture §4.4)

| HTTP | `code` | Required `details` |
| --- | --- | --- |
| 422 | `invalid_request` | Field names where known. Includes ambiguous site selection. No stack trace. |
| 404 | `outside_coverage` | No shared site for both endpoints. No cross-site snapping. |
| 404 | `no_snap` | Unsnapped endpoints, requested levels and final radius. These are the existing `unsnapped_endpoints`, `unsnapped_level_hints` and `snap_final_radius_m`. |
| 404 | `no_path` | The available origin and destination snap diagnostics. |
| 503 | `graph_unavailable` | Graph or required manifest not loaded. |

The envelope is `{"code", "message", "details"}`. Per-arm snap and path errors stay inside that arm, with 200 for the comparison. Whole-request validation, coverage and graph failures use the normal status.

## 4. Gaps found and resolved in this lock

| ID | Gap | Resolution |
| --- | --- | --- |
| G1 | Fixture metric `vertical_entry_action` (S5) has no field in the T08 cue object. | No new public field. The metric is the `segment_class` of the first `vertical_entry` cue, which T08 already carries (`elevator`, `stairs` or `ramp`). The instruction text names the same action. |
| G2 | The brief named `data/structural-elevation.json`. ADR-03 names `data/elevation-cache.json`. The M2 handoff names `data/terrain-cache-<site>.json`. | The terrain store requires one site per `regular_grid` cache, so the caches are `data/terrain-cache-high-line.json` and `data/terrain-cache-brooklyn-bridge.json`. Structural controls go in `data/structural-anchors.json` (ADR-03). `structural-elevation.json` is not used. |
| G3 | Behaviour on a "snapshot/cache mismatch" was not mapped. | An OSM manifest or graph failure gives `manifest_status: failed`, `not_ready` and 503. A terrain or anchor asset whose `graph_version` or snapshot does not match is ignored for that site: `elevation_status` becomes `unavailable` or `partial`, and routes still return 200 with null heights and `partial_elevation_profile`. Elevation assets are not part of the readiness manifest. |
| G4 | "Unsupported walking elevation" had no status code. | 200 with explicit null samples, `profile_complete: false` and `partial_elevation_profile`. It is never an error. |
| G5 | Where the M3 height witnesses are sampled was undefined. | Use the profile value at the chainage where the witness projects onto the arm's route. Both witnesses lie on the routed geometry (measured below). The baseline arm reads terrain (`elevation_m` = `ground_dtm_m`). The aware arm reads the walking surface. |

| Witness | Fixture and arms | Chainage | Offset | Traversed edge |
| --- | --- | ---: | ---: | --- |
| `hl_w19_crossing` (40.7454371, −74.0064434) | S1 baseline and elevation-aware | 674.37 m | 0.001 m | `high-line:350563861:18:r` (`elevated-path`) |
| `bb_midspan`, node `1390643953` | S3 baseline and elevation-aware | 971.18 m | 0.000 m | `brooklyn-bridge:375157261:1:f` (`bridge`) |

## 5. Fixture staging

| Tier | Count | Rule |
| --- | ---: | --- |
| M2 regression | 35 | Must stay green through M3 and M4. |
| M3 profile | 5 | M3 quantitative gate. |
| M4 cue | 5 | M3 unit-tests the cue engine. These are formally accepted in M4 through the API. |

| ID | Fixture / arm | Metric | Expected | Evidence basis |
| --- | --- | --- | --- | --- |
| M3-A01 | S1 / `elevation_aware` | `w19_elevation_m` | 10.8–11.8 | LiDAR class-17 median 11.31 m at West 19th |
| M3-A02 | S1 / `baseline` | `w19_terrain_elevation_m` | 1.7–2.7 | EPQS 2.18 m |
| M3-A03 | S3 / `baseline` | `brooklyn_midspan_terrain_elevation_m` | −2.12 to −1.12 | EPQS −1.62 m |
| M3-A04 | S3 / `elevation_aware` | `brooklyn_midspan_walking_elevation_m` | `null` | No qualified walking control (see §6) |
| M3-A05 | S5 / `route` | `elevator_grade_pct` | `null` | Zero-run point lift `2823300832` |
| M4-C01 | S2A / `elevation_aware` | `cue_types` ⊇ | `vertical_entry` | Stairs `277945798` |
| M4-C02 | S2B / `elevated` | `cue_types` ⊇ | `vertical_entry`, `vertical_exit` | West 18th and West 26th stairs |
| M4-C03 | S3 / `elevation_aware` | `cue_types` ⊇ | `vertical_exit` | DUMBO stairs `39513382` |
| M4-C04 | S5 / `route` | `cue_types` ⊇ | `vertical_entry` | West 14th lift |
| M4-C05 | S5 / `route` | `vertical_entry_action` | `elevator` | G1 rule |

A deferred check is never reported as passed before its stage evaluates it.

**Disclosures that must reach M3 cues and API warnings:**

- Step-free results describe static mapped connectivity. The West 14th lift and the Tillary ramp do not prove live elevator operation or wheelchair compliance.
- The West 23rd lift and the West 34th spur are unresolved.
- The S2B elevated arm uses the West 18th and West 26th stairs. The West 28th connector stays unresolved, and any closure or access uncertainty at West 26th must be stated.
- The Brooklyn Bridge walking height stays unknown until §6 resolves it.

## 6. Brooklyn Bridge walking-surface triage

**State.** At node `1390643953` the bare-earth terrain is −1.620000005 m and the walking height is null. Two attempts have already failed to supply a walking control:

- The 2017 LiDAR tile `20170504_985195.copc.laz` returned no points within 5 m of midspan.
- The published figures do not describe the walking deck. The 135 ft (41.15 m) NYC DOT clearance and the 127 ft (38.71 m) Coast Pilot clearance above mean high water both measure the underside. The 18 ft (5.49 m) promenade figure is an offset above the roadway.
- Supported controls exist only at the portals and the upper DUMBO candidate (LiDAR 22.32 m).

**Prohibited.**

1. Using the terrain value as a walking height.
2. Using clearance, or clearance plus the promenade offset, as the promenade height.
3. Taking DSM or first-return peaks (towers, cables, girders) as the deck.
4. Interpolating between the portals and claiming a crest that no interior control supports.

**Resolution ladder.** M3-T02 opens with a 30-minute time-box for this ladder, so non-bridge work does not slip.

| Tier | Source | Required to qualify | M3 outcome for the bridge profile |
| --- | --- | --- | --- |
| 1 | Structural drawings or agency walking-deck elevations for approaches, towers and crown | Units and datum converted to NAVD88 metres, tied to promenade stations, uncertainty stated | Pass, after change control |
| 2 | Filtered LiDAR deck returns on the mapped promenade centreline, excluding towers, cables and roadway | Datum verified, filtering documented, interior coverage present | Pass, after change control |
| 3 | Datum-compatible published structural controls with labelled interpolation | Each control sourced and banded. Interior samples use `bounded_estimate` with `range_m`. | Qualified pass, documented approximation |
| 4 | No qualified interior control | Interior samples stay null. Portal and approach samples come from supported anchors. M3-A04 stays null. | Conditional partial. Tracked as unresolved and never presented as a complete bridge profile. |

**Change control.** M3-A04 changes from null only if all seven steps run, in order:

1. Keep `data/elevation-samples.json` and a null-fallback regression test unchanged.
2. Document the source and its promenade interpretation.
3. Verify metres and datum (NAVD88, not mean high water or tidal).
4. Version `data/structural-anchors.json` and bind it to the graph version.
5. Update M3-A04 with written justification and source provenance.
6. Re-run every M2 and M3 assertion with zero regressions.
7. Review the S3 and S6 profiles across the approach, crest and descent independently.

## 7. M3-V01 checklist

- [x] The full suite passes on `c018f10` (114 passed) and the committed M2 reports are untouched.
- [x] The eight M2 interfaces are confirmed read-only inputs. No rerouting or graph mutation is planned.
- [x] T08 keys, enums, §4.4 errors, arm keys and the public second-minus-first sign are confirmed against `architecture.md`. Gaps G1–G5 are resolved above.
- [x] The 35 / 5 / 5 staging and the exact M3 and M4 checks are locked, and both height witnesses are located on the routed geometry.
- [x] The Brooklyn Bridge triage, prohibitions, ladder, time-box and change control are locked for M3-T02.
- [ ] Personal M3-T01 understanding check by the developer.

`tests/test_m3_contract.py` keeps these locks executable.
