# Milestone 2 validation results

Technical exit **PASS**. Run recorded at `2026-12-20T21:35:20+00:00`.

Python 3.11.9, pytest 8.3.4, Shapely 2.0.6, NetworkX 3.4.2, Pydantic 2.9.2. Platform `Windows-10-10.0.26300-SP0`.

**114 tests recorded.** 35 M2 assertions passed, 0 failed. 5 M3 and 5 M4 assertions remain deferred. See the [machine-readable evidence](../data/m2-validation-results.json).

## Run provenance

Reproduce from the repository root with `python -m pytest -q --write-m2-validation`. The full suite regenerates both reports and returns a failing exit code if any required check fails.

| Site | OSM SHA-256 | Graph version | Nodes | Directed edges | Disjoint projected crossings |
| --- | --- | --- | ---: | ---: | ---: |
| high-line | `ce826cad926fce179cfcf8b17df8ff31b72fff966e10248432ff11f92a3cd6cd` | `88b520b2ebd0c36962321d1361de55a19a6a1bc25788d95c351063996fe48aee` | 6,737 | 15,885 | 30 |
| brooklyn-bridge | `c999da61c25c2831f8e8ffbe607fde2f21e9d516257c150db3f28efe7f07e015` | `4628016fc082137d14d16ceddf6bac15c583f9097f241923db17c5a5c31b5f8d` | 15,920 | 35,447 | 12 |

Builder rules `m2-t04-v1:continuity=1`. Fixture SHA-256 `14d41b4b0f4e73409c8f47c3a24aa89b92d66c61731c922c5c2fe0405ff3ae69`. The fixture pins each OSM hash and base timestamp. The suite also derives the expected graph version using the builder rules and pinned audit hash. Git preserves LF line endings for data JSON across checkouts.

## Measured routes

| Fixture | Arm | Status | Distance (m) | Cost (m equivalent) | Deck share | Transfers | Stair ways |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| S1 | baseline | ok | 1021.66 | 1021.66 | 100.0% | 0 | 0 |
| S1 | elevation_aware | ok | 1021.66 | 868.41 | 100.0% | 0 | 0 |
| S2A | baseline | ok | 784.19 | 784.19 | 46.8% | 1 | 2 |
| S2A | elevation_aware | ok | 784.19 | 742.49 | 46.8% | 1 | 2 |
| S2B | elevated | ok | 1021.34 | 800.04 | 65.2% | 2 | 4 |
| S2B | street | ok | 738.57 | 738.57 | 0.0% | 0 | 0 |
| S3 | baseline | ok | 1857.95 | 1857.95 | 93.3% | 2 | 3 |
| S3 | elevation_aware | ok | 1857.95 | 1877.31 | 93.3% | 2 | 3 |
| S4A | baseline | ok | 59.96 | 59.96 | 0.0% | 0 | 0 |
| S4A | elevation_aware | ok | 59.96 | 59.96 | 0.0% | 0 | 0 |
| S4B | baseline | ok | 266.41 | 266.41 | 0.0% | 0 | 0 |
| S4B | elevation_aware | ok | 266.41 | 266.41 | 0.0% | 0 | 0 |
| S5 | route | ok | 198.22 | 213.82 | 98.9% | 1 | 0 |
| S6 | route | ok | 2372.93 | 2406.60 | 74.8% | 2 | 0 |

## Fixture assertions

| Fixture | Arm | Metric | Operator | Expected | Observed | Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | elevation_aware | `snapped_surface_kinds` | equals | ["elevated", "elevated"] | ["elevated", "elevated"] | Pass |
| S1 | elevation_aware | `distance_m` | between_inclusive | [900, 1200] | 1021.6566120767442 | Pass |
| S1 | elevation_aware | `deck_distance_fraction` | gte | 0.95 | 1.0 | Pass |
| S1 | elevation_aware | `verified_transfer_count` | equals | 0 | 0 | Pass |
| S1 | elevation_aware | `w19_elevation_m` | between_inclusive | [10.8, 11.8] | — | Deferred to M3 |
| S1 | baseline | `w19_terrain_elevation_m` | between_inclusive | [1.7, 2.7] | — | Deferred to M3 |
| S2A | elevation_aware | `snapped_surface_kinds` | equals | ["ground", "elevated"] | ["ground", "elevated"] | Pass |
| S2A | elevation_aware | `origin_vertical_ambiguity` | equals | true | true | Pass |
| S2A | elevation_aware | `verified_transfer_count` | gte | 1 | 1 | Pass |
| S2A | elevation_aware | `cue_types` | contains_all | ["vertical_entry"] | — | Deferred to M4 |
| S2B | comparison | `identical_snaps` | equals | true | true | Pass |
| S2B | comparison | `same_graph_version` | equals | true | true | Pass |
| S2B | elevated | `deck_distance_fraction` | gte | 0.4 | 0.6520944476211658 | Pass |
| S2B | elevated | `verified_transfer_count` | gte | 2 | 2 | Pass |
| S2B | street | `traversed_segment_classes` | subset_of | ["street", "underpass"] | ["street", "underpass"] | Pass |
| S2B | street | `verified_transfer_count` | equals | 0 | 0 | Pass |
| S2B | elevated | `cue_types` | contains_all | ["vertical_entry", "vertical_exit"] | — | Deferred to M4 |
| S3 | elevation_aware | `snapped_surface_kinds` | equals | ["ground", "ground"] | ["ground", "ground"] | Pass |
| S3 | elevation_aware | `traversed_osm_way_ids` | contains_all | [375157261, 1256165016, 1256165018, 39513382] | [1015701500, 1015670115, 1015670116, 32922945, 439842773, 808611022, 808611019, 439842790, 439842783, 375157261, 439842780, 439842769, 808611045, 808611044, 808611040, 808611039, 432550260, 40534362, 808611023, 1256165015, 1256165016, 1256165017, 1256165018, 1256165019, 39513382, 1256165020, 1256165022, 1256175368, 1153282558] | Pass |
| S3 | baseline | `traversed_osm_way_ids` | contains_all | [375157261] | [1015701500, 1015670115, 1015670116, 32922945, 439842773, 808611022, 808611019, 439842790, 439842783, 375157261, 439842780, 439842769, 808611045, 808611044, 808611040, 808611039, 432550260, 40534362, 808611023, 1256165015, 1256165016, 1256165017, 1256165018, 1256165019, 39513382, 1256165020, 1256165022, 1256175368, 1153282558] | Pass |
| S3 | elevation_aware | `distance_m` | between_inclusive | [1600, 2200] | 1857.9531890801647 | Pass |
| S3 | elevation_aware | `distinct_stair_way_count` | equals | 3 | 3 | Pass |
| S3 | baseline | `brooklyn_midspan_terrain_elevation_m` | between_inclusive | [-2.12, -1.12] | — | Deferred to M3 |
| S3 | elevation_aware | `brooklyn_midspan_walking_elevation_m` | equals | null | — | Deferred to M3 |
| S3 | elevation_aware | `cue_types` | contains_all | ["vertical_exit"] | — | Deferred to M4 |
| S4A | elevation_aware | `snapped_surface_kinds` | equals | ["ground", "ground"] | ["ground", "ground"] | Pass |
| S4A | elevation_aware | `traversed_segment_classes` | subset_of | ["street", "underpass"] | ["street"] | Pass |
| S4A | elevation_aware | `verified_transfer_count` | equals | 0 | 0 | Pass |
| S4A | elevation_aware | `distance_m` | between_inclusive | [45, 200] | 59.96432261601353 | Pass |
| S4B | elevation_aware | `snapped_surface_kinds` | equals | ["ground", "ground"] | ["ground", "ground"] | Pass |
| S4B | elevation_aware | `traversed_segment_classes` | subset_of | ["street", "underpass"] | ["street"] | Pass |
| S4B | elevation_aware | `verified_transfer_count` | equals | 0 | 0 | Pass |
| S4B | elevation_aware | `distance_m` | between_inclusive | [180, 450] | 266.4100685153336 | Pass |
| S5 | route | `snapped_surface_kinds` | equals | ["ground", "elevated"] | ["ground", "elevated"] | Pass |
| S5 | route | `traversed_source_elevator_node_ids` | contains_all | [2823300832] | [2823300832] | Pass |
| S5 | route | `distinct_stair_way_count` | equals | 0 | 0 | Pass |
| S5 | route | `traversed_osm_way_ids` | intersects | [277885765, 277951750] | [1184565792, 277885775, 277951749, 277951750] | Pass |
| S5 | route | `covered_passage_class` | equals | "elevated-path" | "elevated-path" | Pass |
| S5 | route | `elevator_grade_pct` | equals | null | — | Deferred to M3 |
| S5 | route | `cue_types` | contains_all | ["vertical_entry"] | — | Deferred to M4 |
| S5 | route | `vertical_entry_action` | equals | "elevator" | — | Deferred to M4 |
| S6 | route | `snapped_surface_kinds` | equals | ["ground", "ground"] | ["ground", "ground"] | Pass |
| S6 | route | `traversed_osm_way_ids` | contains_all | [375157261, 607096788, 1154283454] | [1015701500, 1015670115, 1015670116, 32922945, 439842773, 808611022, 808611019, 439842790, 439842783, 375157261, 439842780, 439842769, 808611045, 808611044, 808611040, 808611039, 432550260, 808611024, 808611028, 808611029, 46177118, 1154283454, 607096788] | Pass |
| S6 | route | `distance_m` | between_inclusive | [2100, 2700] | 2372.9328216551135 | Pass |
| S6 | route | `distinct_stair_way_count` | equals | 0 | 0 | Pass |

## Common invariants and independent graph regressions

14 arms evaluated. 140 invariant checks passed and 0 failed. The independent audit observed 0 illegal transfers, 0 forbidden way uses, and 0 unsupported projected-crossing transitions.

| Graph regression | Status |
| --- | --- |
| S5-covered | Pass |
| S5-isolated-lift | Pass |
| S5-connected-lift | Pass |
| S5-unresolved-spur | Pass |
| S5-controlled-tag-omission | Pass |

## Engineering robustness checks

| Check | Outcome | Evidence |
| --- | --- | --- |
| Broken dataset checksum | Pass | [test_import.py](../tests/test_import.py), [test_scenarios.py](../tests/test_scenarios.py) |
| Disconnected projected crossings | Pass | [test_topology.py](../tests/test_topology.py) |
| Unresolved West 23rd Street elevator | Pass | [test_connectors.py](../tests/test_connectors.py) |
| West 14th Street point elevator | Pass | [test_connectors.py](../tests/test_connectors.py), [test_costs.py](../tests/test_costs.py) |
| Missing structural tags | Pass | [test_connectors.py](../tests/test_connectors.py) |
| Same-edge partial and coincident endpoints | Pass | [test_routing.py](../tests/test_routing.py) |
| Reverse direction and one-way detours | Pass | [test_routing.py](../tests/test_routing.py) |
| Unknown level or out-of-coverage endpoint | Pass | [test_snapping.py](../tests/test_snapping.py) |
| Unreachable endpoint | Pass | [test_routing.py](../tests/test_routing.py) |
| Order independence and graph immutability | Pass | [test_snapping.py](../tests/test_snapping.py), [test_topology.py](../tests/test_topology.py) |
| Non-preset coordinate pairs | Pass | [test_routing.py](../tests/test_routing.py) |
| Identical snaps with differing preferences | Pass | [test_routing.py](../tests/test_routing.py) |
| Offline graph, terrain and routing | Pass | [test_scenarios.py](../tests/test_scenarios.py) |

## Technical exit gates

| Gate | Verification | Outcome |
| --- | --- | --- |
| M2-V01 | Project scaffolding | Pass |
| M2-V02 | Pinned data integrity | Pass |
| M2-V03 | Legal walking graph | Pass |
| M2-V04 | Vertical topology | Pass |
| M2-V05 | Connector correctness | Pass |
| M2-V06 | Structural continuity | Pass |
| M2-V07 | Endpoint snapping | Pass |
| M2-V08 | Fair standard 2D baseline | Pass |
| M2-V09 | Aware cost and hard constraints | Pass |
| M2-V10 | Reusable route computation | Pass |
| M2-V11 | Terrain input readiness | Pass |
| M2-V12 | Fixture acceptance | Pass |
| M2-V13 | M3 interface and risk handoff | Pass |

## Diagnoses and fixes

- West 28th Street's lower stair endpoint is OSM node `2823833578`. It joins carriageways `1523228635, 1549124940`, which direct pedestrians to separately mapped sidewalks. The audit found 0 sidewalks sharing that endpoint. The connector remains `unresolved`. The S2B elevated route uses West 18th Street and West 26th Street.
- An untagged Brooklyn Bridge promenade segment interrupted the DUMBO route under the level audit. Continuity now resolves the segment from its two adjoining elevated ways. The DUMBO route regression checks the three actual stair ways and original directed path provenance.
- The proposed 45 m unmeasured-stair allowance made both S2B arms choose the street. The router retains the architecture's configured 12 m allowance, prorated over each physical connector. The suite also verifies that an explicitly configured 45 m allowance is charged once across the three DUMBO flights.
- The connector regression covers a short, untagged upper lift approach with an unambiguous elevated neighbor. It also checks that a ground branch or an overlong approach cannot create a verified lift.
- The first report run flagged V13 because its terrain check referenced the wrong test name. The selector was corrected and the complete suite was rerun to capture the test outcome.

## Remaining limitations

- Step-free results describe static mapped connectivity. West 14th Street elevator uptime and temporary closures are outside the captured graph. The West 23rd Street lift and West 34th Street spur remain unresolved.
- The Brooklyn Bridge midspan terrain witness is −1.62 m. Walking-surface height remains unknown in the pinned evidence. Structural profiles, ascent and descent, API integration, cues, and UI work belong to the later milestones.
- The developer's personal exit viva is pending. See the [M3 handoff and viva prompts](m2-handoff.md).
