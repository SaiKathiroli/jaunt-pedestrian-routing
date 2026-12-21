# Failure analysis and data-quality verification (M5-D03)

## Summary

- **Primary case (M5-V09):** a real OSM defect that broke the Brooklyn Bridge DUMBO route.
- **Separate exercise:** a controlled fault-injection test, which is not a real defect.
- **Ledger:** five further defects fixed in M3 and M4.
- **Data quality (M5-V10):** ten data-quality cases, each with its tests.
- **Cross-check:** a read-only check of the Brooklyn approach against two NOAA bench marks.

Every "before" result comes from an in-memory build or route. No file under `app/` or `data/` was changed, and the Docker tree digest stays `0312e3d7…`. The executable proof is `tests/test_m5_failure_analysis.py`.

| Gate | Rating |
| --- | --- |
| M5-V09, meaningful failure analysis | **PASS** |
| M5-V10, data-quality handling | **PASS** |

## Primary case: untagged Brooklyn Bridge promenade ways

### 1. Problem

The audited route from the Manhattan side over the bridge to the DUMBO stairs (S3), and the step-free route to Tillary Street (S6), both failed. Several promenade ways carry no structural tags, so the level audit placed them on the ground. That split the elevated deck into components a legal route cannot join.

### 2. Reproduction

- **Snapshot:** `data/brooklyn-bridge.osm`, SHA-256 `c999da61c25c…` (manifest match).
- **Graphs:** production `4628016f…`, built with rules `m2-t04-v1:continuity=1`. The "before" graph is built in memory with `build_graph_from_dataset(…, enable_continuity_recovery=False)`, which is the production builder's own public flag. Its rules read `continuity=0` and its version is `77848414…`.
- **Request:** the S3 preset, `baseline_vs_elevation_aware`.
  - Origin: 40.7125241, −74.0049079 (ground).
  - Destination: 40.7006828, −73.9898262 (ground).
- **Affected ways:** seven untagged ways the "before" graph leaves as ground `street`:
  - six concrete "Brooklyn Bridge Promenade" ways with `embankment=yes` and no `bridge`, `layer` or `level`: `40534362`, `432550260`, `808611019`, `808611028`, `808611040`, `808611045`;
  - one wooden footway, `1127851319`.
- **Before:** both S3 arms return `no_path`, `failure_reason: no_legal_path_between_snaps`, with no edges. S6 also returns `no_path`.

### 3. Expected result

- **S3:** a continuous 1,857.95 m route over the promenade and main span, leaving by the audited DUMBO stair connector `brooklyn-bridge:stairs:39513382` (stair ways `39513382`, `1256165016`, `1256165018`), with no illegal transfer.
- **S6:** a continuous 2,372.93 m step-free route.

### 4. Root cause

- **Tagging:** OSM maps the promenade ends near the portals as `embankment=yes` with no level evidence.
- **The naive rule:** an untagged path defaults to ground, `layer=0`.
- **The vertical-separation audit:** it correctly refuses to join ground and deck where no verified connector exists.

Together these left deck pieces stranded between ground-classified links.

A further detail: `40534362` is bracketed by `432550260`, which is itself untagged. Its evidence therefore exists only after `432550260` has been resolved.

### 5. Fix

Bracketed continuity inference in `app/graph/annotations.py`, `annotate_walkable_ways`. It was introduced in `db8d419` (M2-T02) and made order-independent in `0627878` (M2-T04).

**Which ways can be promoted.** An untagged interior path way qualifies only if all of these hold:
- no `layer`, `level` or `bridge` tag;
- not a street, sidewalk or crossing;
- not listed as an unresolved deck way;
- no barrier or elevator node at its ends.

**What earns promotion.** The way becomes `elevated` only when every neighbour at **both** ends is already elevated, and all those neighbours share **one** surface. Any neighbour that is a stair, ramp, elevator, street, sidewalk or `layer=0` way blocks it.

**Fixed point.** The pass repeats until nothing changes, so a chain such as `432550260` then `40534362` resolves whatever the iteration order.

Each promoted way records `layer_evidence.kind = "propagated"` and its witness ways.

### 6. Safety constraints

- **Annotations only:** the rule changes only how a way is classified. It never adds a node, an edge or a connector.
- **Witnesses:** both ends need elevated neighbours on a single surface.
- **Dead ends:** a single-sided or dead-end way never qualifies, because one end has no neighbour.
- **Pinned data:** pinned files are never rewritten.

### 7. After verification

On production graph `4628016f…`:

- **S3:** both arms are 1,857.95 m. They cross five of the promoted ways (`40534362`, `432550260`, `808611019`, `808611040`, `808611045`), use the DUMBO connector `39513382`, and make no illegal transfer.
- **S6:** 2,372.93 m, `ok`.
- **Each promoted way:** bracketed by tagged deck neighbours (`bridge=yes`, `layer` 1 to 4) on one surface.
- **High Line:** production promotes nothing on the High Line graph.

### 8. Regression and negative controls

All of these are in `tests/test_m5_failure_analysis.py`:

| Test | Proves |
| --- | --- |
| `test_before_fix_the_dumbo_and_tillary_routes_have_no_path` | The defect reproduces in memory: seven ways on ground, S3 and S6 `no_path`. |
| `test_after_fix_the_dumbo_route_is_continuous_and_legal` | The fix: S3 and S6 continuous, DUMBO stairs used, no illegal transfer. |
| `test_fix_adds_no_junction_node_or_edge` | The before and after graphs have identical node IDs, edge IDs, edge endpoints and adjacency. Only annotations and the version differ. |
| `test_promotion_is_local_and_bracketed_by_one_deck_surface` | Every promoted way is untagged and bracketed by one elevated surface. No `layer=0` way is elevated. |
| `test_promenade_chain_needs_the_fixed_point_pass` | `40534362`'s witness `432550260` is itself inferred, which is why the pass repeats. |
| `test_s4b_ground_route_never_touches_a_promoted_way` | S4B (266.41 m) stays all-ground, with no transfer and no promoted way. |
| `test_dead_end_spur_and_ground_join_stay_ground` | Two synthetic in-memory additions stay off the deck: a dead-end spur off deck way `808611024`, and a link from that deck to ground way `1153282558`. The promoted set is unchanged. |

These sit alongside the existing M2 DUMBO route regression and the plain suite.

### 9. Residual limitations

The rule resolves only ways bracketed on both ends by one deck surface. It does not resolve these, which stay unresolved rather than guessed:

- ambiguous multi-surface brackets;
- dead-end spurs;
- covered passages without audit evidence;
- disconnected ground joins such as the West 28th Street stair landing.

The promoted ways have no structural height of their own unless an anchor control covers them.

## Controlled Fault-Injection Test (Not an Independent Real OSM Defect)

This is a test-only perturbation, kept apart from the real defect above. It is fixture regression `S5-controlled-tag-omission` in `data/scenarios-fixtures.json`, run by `tests/m2_acceptance.py` and `tests/test_connectors.py::test_controlled_layer_tag_omission_preserves_topology`.

| Step | Result |
| --- | --- |
| Perturbation | High Line deck way `1077054295` loses `layer` and `bridge` on an in-memory copy. `data/high-line.osm` is untouched, and its SHA-256 is asserted. |
| Naive rule | With recovery off, the way's edges are `layer=0` ground. |
| Production rule | It recovers `elevated-path` at layer 1 from the witnesses `277945777` and `277945775`. |
| Topology | Node IDs and outgoing and incoming adjacency equal the pinned graph's. Only the graph version differs. |

## Supplementary defects fixed in M3 and M4

| Issue | Milestone | Root cause | Fix and regression guard |
| --- | --- | --- | --- |
| Densification reordered profile samples | M3 (`d6399a9`) | Merging densified points broke traversal order at repeated chainage | Samples are emitted in traversal order. Guards: `test_profiles.py::test_every_arm_profile_follows_its_route`, `test_point_lift_has_two_samples_at_one_distance_and_null_grade` |
| A connector landing ignored its node's below-ground surface | M3 (`d6399a9`) | The landing took the approach surface, not the node's own `layer=-1` evidence (West 14th lift) | The landing respects its own surface and stays null. Guard: `test_profiles.py::test_unknown_connector_landing_stays_null` |
| Turns at connector joints split segments | M3 (`aeda481`) | Turn detection split one physical connector into several semantic segments | Turns inside a connector are suppressed. Guards: `test_classification.py::test_segments_split_on_name_and_turn_but_not_per_edge`, `test_connector_edges_inherit_the_connector_class` |
| S3's identical routes shown as different | M4 (`bcb35dd`) | Edges were compared by per-model segment groupings (`osm_raw` against `semantic`) | Held geometry is detected on the flat ordered edge list. Guard: `test_m4_elevation_and_summaries.py::test_held_geometry_detection_uses_the_full_edge_sequence` |
| Hidden loading box and empty map panes stayed on screen | M4 (`f893b8a`) | `display` rules on `.map-waiting` and `.map-dual` beat the `hidden` attribute, which only real screenshots revealed | A global `[hidden]` rule, plus the audit's `hidden_but_rendered` check on every preset. Guard: `test_m4_integration.py::test_offline_requests_and_clean_console` |

## Ten data-quality cases (M5-R06)

Every case below passed in this run.

| # | Case | Input or trigger | Required behaviour | Observed | Tests |
| ---: | --- | --- | --- | --- | --- |
| 1 | Missing structural tag | Untagged promenade ways; test-only tag omission | Infer from bracketed deck neighbours only, with no new junction | Seven ways promoted; topology identical; spur and ground join stay ground | `test_before_fix_the_dumbo_and_tillary_routes_have_no_path`, `test_dead_end_spur_and_ground_join_stay_ground`, `test_controlled_layer_tag_omission_preserves_topology` |
| 2 | Unresolved West 23rd Street elevator | Node `5208498560` has no incident ways | No vertical transfer | 0 transfer edges | `test_isolated_west_23rd_lift_and_unresolved_spur`, `test_independent_graph_regressions` |
| 3 | Unresolved West 28th Street sidewalk join | The stair landing is not joined to a sidewalk | Stays unresolved; no invented exit | No lower landing state; S2B never names West 28th; without West 26th the elevated arm falls back to the 738.57 m street route | `test_west_28th_stairs_stop_at_the_unjoined_mapped_landing`, `test_s2b_names_the_traversed_stairs_never_west_28th` |
| 4 | West 34th Street spur | Spur `1021760834` with no raw layer | No verified transfer or confirmed deck from propagation alone | Spur stays unresolved | `test_isolated_west_23rd_lift_and_unresolved_spur`, `test_independent_graph_regressions` |
| 5 | West 14th Street unknown landing height | The lift's lower landing is `layer=-1` | Keep the path; height null; grade null | S5 `ok` through `2823300832`; `Point`; `elevation_change_m` null | `test_unknown_connector_landing_stays_null`, `test_point_lift_has_two_samples_at_one_distance_and_null_grade`, `test_s5_point_lift_repeated_distance_and_linked_row` |
| 6 | Brooklyn Bridge unsupported span height | Tier 4 way `375157261` | Null heights, partial profile, *Incomplete* totals | S3 and S6 cross the span; midspan walking height null; line breaks in the chart | `test_all_five_pinned_m3_assertions_pass`, `test_tier4_span_stays_a_null_gap`, `test_s3_and_s6_keep_the_tier4_gap_and_negative_terrain` |
| 7 | Negative terrain | Bare-earth −1.620 m at 971.18 m on S3 | Keep it negative, never clamp to zero | −1.62 m in the API and in the rendered chart | `test_midspan_terrain_stays_a_negative_number_at_the_witness_node`, `test_negative_zero_and_isolated_points_survive` |
| 8 | Invalid elevation datum | Anchors or terrain with an incompatible or unverified datum | Reject them at load | Rejected | `test_incompatible_or_unverified_datum_is_rejected`, `test_requires_datum_and_explicit_unknown_elevation` |
| 9 | Missing required data asset | Missing graph data; missing elevation assets | Graph data: 503 `graph_unavailable`, `manifest_status: failed`, error class only. Elevation assets: the site degrades to null heights without a 503 (gap G3). | As required | `test_failed_manifest_is_not_ready`, `test_missing_elevation_assets_degrade_without_503`, `test_missing_assets_degrade_to_nulls_without_raising` |
| 10 | Snapshot mismatch | A tampered OSM extract; caches or anchors bound to another `graph_version` | Fail closed on the extract; never bind mismatched heights | Integrity error before parsing; stale assets ignored and reported | `test_tamper_check_runs_before_xml_parse`, `test_stale_graph_binding_is_reported_not_raised`, `test_stale_anchors_make_a_site_partial`, `test_stale_assets_are_ignored_for_that_site` |

`test_every_data_quality_case_names_existing_tests` keeps this table bound to real test functions.

**The invariant across all ten cases:** unknown height and unknown connectivity are different problems.
- **Missing height never removes a verified path** (cases 5 and 6). S5 still uses the West 14th lift, and S3 still crosses `375157261`.
- **Missing connectivity never becomes a path** (cases 2 to 4). The West 28th and West 20th stairs have no lower landing state, and removing West 26th sends the elevated arm to the street, not to an invented exit.

`test_unknown_height_keeps_paths_and_unknown_connectivity_blocks_them` asserts both halves.

## Read-only cross-check: NOAA bench marks BBBR 1 and BBBR 2

- **Source:** NOAA CO-OPS bench mark sheet for station 8517847, Brooklyn Bridge, East River, published 2005-05-04 (`https://tidesandcurrents.noaa.gov/benchmarks/8517847.html`).
- **The marks:** two survey disks set "in concrete pavement along the pedestrian promenade", described by along-promenade offsets from "the steps from Cadman Plaza East to the promenade":

  | Mark | Offset from the steps | Above MLLW |
  | --- | --- | ---: |
  | BBBR 1 | 61 m NW | 24.327 m |
  | BBBR 2 | 90 m SE | 24.776 m |

  The sheet states NAVD88 = 0.890 m above MLLW.
- **Coordinate precision:** the sheet's scaled positions (40.70000, −73.99000 for both marks) are rounded to 0.1 arc-minute, about ±90 m north–south and ±70 m east–west, so they are not usable for matching. The text offsets are used instead.
- **Method** (`bench_mark_cross_check` in the test file):
  1. **The steps:** the resolved DUMBO stair connector `39513382`. Its upper landing (40.700668, −73.989992) is the only resolved stair between the promenade and Cadman Plaza East or Washington Street; the nearest other stairs are unresolved and over 180 m away.
  2. **Chainage:** walk the live S6 geometry, rescaled to the API's chainage, from that landing (route vertex within 4.27 m of it).
  3. **Model height:** interpolate `elevation_m` between the bracketing known samples at −61 m and +90 m.
  4. **Band:** the grade over ±10 m gives the along-track band.

| Mark | Published NAVD88 (m) | Promenade chainage (m) | Model (m) | Residual, model − NOAA (m) | Local grade | ±10 m band (m) | Source and confidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| BBBR 1 | 23.437 | 1,762.69 | 23.408 | **−0.029** | −2.69% | 0.269 | `structural_anchor`, controls `432550260` at 10.0 and 20.0 m. Nearest control 23.464 m (±0.107), 2.2 m away |
| BBBR 2 | 23.886 | 1,913.69 | 23.627 | **−0.259** | −1.13% | 0.113 | `connector_inferred`, Tillary ramp `46177118` |

**Interpretation.**

- **BBBR 1:** agrees within 3 cm. That is inside the controls' ±0.11 m and the along-track band. This is independent corroboration of the NOAA 2017 class 17 approach controls by a separately surveyed bench mark.
- **BBBR 2:** reads 0.26 m higher than the model. It falls on the Tillary ramp, where heights are linearly connector-inferred between the landings, not observed. The gap is slightly larger than the ±10 m band plus control uncertainty. It stays within the combined uncertainty once three things are counted:
  - the ambiguity in where the sheet's "steps" reference sits: a 14 m stair run at 1.13% is about ±0.16 m;
  - a ramp profile that is not linear: a vertical curve would sit above a straight interpolation;
  - a NAVD88-to-MLLW relation drawn from a two-month tidal series, which the sheet warns may differ slightly from NGS values.
- **Both sources agree that BBBR 2 sits above BBBR 1.**

**Decision.**

- **No change:** BBBR 2 is not a material discrepancy and needs no P1 change control.
- **Bench marks are not anchors:** the marks are not added to `data/structural-anchors.json`, and they say nothing about the river span `375157261`, which stays null.
- **Optional future improvement:** a versioned anchor update could add an observed control on ramp `46177118`.
- **No mutation:** the test asserts that `data/structural-anchors.json`, `data/brooklyn-bridge.osm` and `data/high-line.osm` still match the [M5 baseline](m5-release-baseline.md), and that no anchor cites station 8517847.
