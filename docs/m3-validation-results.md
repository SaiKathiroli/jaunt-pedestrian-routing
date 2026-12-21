# Milestone 3 validation results

Milestone verdict **CONDITIONAL PASS**. Recorded `2026-12-21T00:27:07+00:00` on commit `84b1e89` with 1 uncommitted paths (the change set that ships with this report). See the [machine-readable evidence](../data/m3-validation-results.json).

Python 3.11.9, pytest 8.3.4, FastAPI 0.115.6, httpx 0.28.1, Shapely 2.0.6, NetworkX 3.4.2, Pydantic 2.9.2. Platform `Windows-10-10.0.26300-SP0`.

**275 tests recorded** (275 passed). Conditional gates: M3-V03.

## 1. Run metadata and provenance lock

Reproduce from the repository root with `python -m pytest -q --write-m3-validation`. A plain `pytest -q` writes no report. This flag writes only `data/m3-validation-results.json` and this file. The committed M2 reports are read, never written.

| Site | Graph version | Nodes | Directed edges | Builder rules |
| --- | --- | ---: | ---: | --- |
| high-line | `88b520b2ebd0c36962321d1361de55a19a6a1bc25788d95c351063996fe48aee` | 6,737 | 15,885 | `m2-t04-v1:continuity=1` |
| brooklyn-bridge | `4628016fc082137d14d16ceddf6bac15c583f9097f241923db17c5a5c31b5f8d` | 15,920 | 35,447 | `m2-t04-v1:continuity=1` |

| Input | SHA-256 |
| --- | --- |
| `scenarios-fixtures.json` | `14d41b4b0f4e73409c8f47c3a24aa89b92d66c61731c922c5c2fe0405ff3ae69` |
| `manifest.json` | `8d1ac1e2c54d40442e4f88d419f6b6b1ca0d8229384c681a6f6e4e2dfb644b5c` |
| `elevation-samples.json` | `8e27d49dcdc035c274ff127ed40515be9ddb80c7bb7672bded942ef196a537dc` |
| `data/m2-validation-results.json` (untouched: True) | `467d050dbb1ae5655bfcf12c93d8754bd12632f51eb1016d37cb0a69442dc0f7` |
| `docs/m2-validation-results.md` (untouched: True) | `f0ec0f67b0ee693453a9a89399f8f189d88d754d89a3f67345d51056ce1beb0f` |

| Terrain cache | SHA-256 | Native | Lattice | Method | Posts | Covered | Max / mean EPQS residual (m) |
| --- | --- | ---: | ---: | --- | ---: | --- | --- |
| `terrain-cache-brooklyn-bridge.json` | `c34208b791a5…` | 1 m | 15 m | `native_crs_median_9x9_then_bilinear_lookup` | 265 × 212 | True | 0.492 / 0.175 |
| `terrain-cache-high-line.json` | `e2de6e41b4d1…` | 1 m | 15 m | `native_crs_median_9x9_then_bilinear_lookup` | 405 × 315 | True | 0.470 / 0.158 |

Structural anchors `structural-anchors-v1.0` (`25cad0152890…`) from 2017 USACE NCMP topobathy lidar, New York City (NOAA Digital Coast dataset 9306): 410 High Line and 262 Brooklyn Bridge controls, 172 unsupported intervals. Bridge triage Tier 4, so M3-A04 stays `null`.

## 2. Expected against actual

### M2 regression parity

35 of 35 M2 assertions passed (0 failed). 14 arms, 140 invariant checks passed and 0 failed. The audit observed 0 illegal transfers, 0 forbidden way uses and 0 unsupported crossing transitions.

### Pinned M3 assertions (live HTTP replay)

| Fixture | Arm | Metric | Expected | Observed | Chainage (m) | Outcome |
| --- | --- | --- | --- | --- | ---: | --- |
| S1 | elevation_aware | `w19_elevation_m` | between_inclusive [10.8, 11.8] | 11.309 | 674.37 | Pass |
| S1 | baseline | `w19_terrain_elevation_m` | between_inclusive [1.7, 2.7] | 1.715 | 674.37 | Pass |
| S3 | baseline | `brooklyn_midspan_terrain_elevation_m` | between_inclusive [-2.12, -1.12] | -1.620 | 971.18 | Pass |
| S3 | elevation_aware | `brooklyn_midspan_walking_elevation_m` | equals null | null | 971.18 | Pass |
| S5 | route | `elevator_grade_pct` | equals null | null | — | Pass |

### Deferred M4 cue assertions

These stay **Deferred to M4** until the M4 API and UI checks close them. The M3 cue engine already produces the expected values, which is shown separately and does not count as a pass.

| Fixture | Arm | Metric | Expected | Observed in M3 | Status |
| --- | --- | --- | --- | --- | --- |
| S2A | elevation_aware | `cue_types` | contains_all ["vertical_entry"] | ["start", "pass_under", "turn", "pass_under", "turn", "vertical_entry", "arrival"] (unit-verified: True) | Deferred to M4 |
| S2B | elevated | `cue_types` | contains_all ["vertical_entry", "vertical_exit"] | ["start", "pass_under", "turn", "turn", "vertical_entry", "vertical_exit", "pass_under", "turn", "arrival"] (unit-verified: True) | Deferred to M4 |
| S3 | elevation_aware | `cue_types` | contains_all ["vertical_exit"] | ["start", "vertical_entry", "sustained_grade", "sustained_grade", "vertical_exit", "pass_under", "arrival"] (unit-verified: True) | Deferred to M4 |
| S5 | route | `cue_types` | contains_all ["vertical_entry"] | ["start", "vertical_entry", "turn", "arrival"] (unit-verified: True) | Deferred to M4 |
| S5 | route | `vertical_entry_action` | equals "elevator" | "elevator" (unit-verified: True) | Deferred to M4 |

### Enriched fixture outputs

| Fixture | Arm | Distance (m) | Cost (m eq.) | Complete | Covered (m) | Ascent / descent | Min / max (m) | Segments | Cues | Vertical cues | Warnings |
| --- | --- | ---: | ---: | --- | ---: | --- | --- | ---: | ---: | --- | --- |
| S1 | baseline | 1021.66 | 1021.66 | True | 1021.66 | 9.42 / 10.44 | -2.11 / 3.68 | 3 | 4 | — | — |
| S1 | elevation_aware | 1021.66 | 868.41 | False | 931.66 | null / null | 10.91 / 11.64 | 3 | 4 | — | partial_elevation_profile |
| S2A | baseline | 784.19 | 784.19 | True | 784.19 | 10.09 / 7.63 | -0.38 / 4.57 | 7 | 4 | — | — |
| S2A | elevation_aware | 784.19 | 742.49 | False | 671.51 | null / null | -0.38 / 13.40 | 5 | 7 | vertical_entry stairs 8.2 | partial_elevation_profile |
| S2B | elevated | 1021.34 | 800.04 | False | 874.17 | null / null | 1.54 / 13.40 | 9 | 9 | vertical_entry stairs 8.7; vertical_exit stairs null | partial_elevation_profile, unknown_connector_cost |
| S2B | street | 738.57 | 738.57 | True | 738.57 | 8.21 / 5.63 | -0.38 / 4.36 | 2 | 4 | — | — |
| S3 | baseline | 1857.95 | 1857.95 | True | 1857.95 | 28.05 / 23.17 | -1.62 / 21.32 | 9 | 2 | — | — |
| S3 | elevation_aware | 1857.95 | 1877.31 | False | 1352.37 | null / null | 11.96 / 41.88 | 8 | 7 | vertical_entry ramp 1.2; vertical_exit stairs -1.6 | partial_elevation_profile |
| S4A | baseline | 59.96 | 59.96 | True | 59.96 | 0.00 / 0.31 | 2.72 / 3.10 | 1 | 2 | — | — |
| S4A | elevation_aware | 59.96 | 59.96 | True | 59.96 | 0.00 / 0.31 | 2.72 / 3.10 | 1 | 2 | — | — |
| S4B | baseline | 266.41 | 266.41 | True | 266.41 | 0.00 / 5.46 | 1.73 / 7.20 | 3 | 4 | — | — |
| S4B | elevation_aware | 266.41 | 266.41 | True | 266.41 | 0.00 / 5.46 | 1.73 / 7.20 | 3 | 4 | — | — |
| S5 | route | 198.22 | 213.82 | False | 185.98 | null / null | 11.02 / 11.54 | 4 | 4 | vertical_entry elevator null | partial_elevation_profile, unknown_connector_cost, step_free_data_limited |
| S6 | route | 2372.93 | 2406.60 | False | 1867.35 | null / null | 11.96 / 41.88 | 6 | 6 | vertical_entry ramp 1.2; vertical_exit ramp -5.4 | partial_elevation_profile, step_free_data_limited |

| Comparison | distance_delta_m | ascent_delta_m | max_elevation_delta_m | Layer changed | Connectors |
| --- | ---: | ---: | ---: | --- | --- |
| S1 | 0.00 | null | 7.96 | origin False, destination False | baseline: none; elevation_aware: none |
| S2A | 0.00 | null | 8.83 | origin False, destination False | baseline: high-line:stairs:277945798; elevation_aware: high-line:stairs:277945798 |
| S2B | -282.77 | null | -9.04 | origin False, destination False | elevated: high-line:stairs:261569305, high-line:stairs:469001908; street: none |
| S3 | 0.00 | null | 20.56 | origin False, destination False | baseline: brooklyn-bridge:ramp:439842773, brooklyn-bridge:stairs:39513382; elevation_aware: brooklyn-bridge:ramp:439842773, brooklyn-bridge:stairs:39513382 |
| S4A | 0.00 | 0.00 | 0.00 | origin False, destination False | baseline: none; elevation_aware: none |
| S4B | 0.00 | 0.00 | 0.00 | origin False, destination False | baseline: none; elevation_aware: none |

## 3. Additional verification checks

| # | Check | Outcome | Evidence |
| ---: | --- | --- | --- |
| 1 | Mismatched cache graph_version | Pass | [test_api.py](../tests/test_api.py), [test_terrain_caches.py](../tests/test_terrain_caches.py) |
| 2 | Unsupported elevation source datum | Pass | [test_structural_assets.py](../tests/test_structural_assets.py) |
| 3 | Valid negative terrain | Pass | [test_terrain_caches.py](../tests/test_terrain_caches.py) |
| 4 | Provider no-data sentinel | Pass | [test_terrain_caches.py](../tests/test_terrain_caches.py) |
| 5 | Valid zero terrain height | Pass | [test_terrain_caches.py](../tests/test_terrain_caches.py) |
| 6 | Interior cache interpolation | Pass | [test_terrain_caches.py](../tests/test_terrain_caches.py) |
| 7 | Interpolation with a missing contributor | Pass | [test_terrain_caches.py](../tests/test_terrain_caches.py) |
| 8 | Structural anchor on a wrong surface | Pass | [test_structural_assets.py](../tests/test_structural_assets.py) |
| 9 | Unknown height between two known points | Pass | [test_profiles.py](../tests/test_profiles.py) |
| 10 | Reversed stair connector | Pass | [test_navigation.py](../tests/test_navigation.py), [test_profiles.py](../tests/test_profiles.py) |
| 11 | Point elevator | Pass | [test_api.py](../tests/test_api.py), [test_classification.py](../tests/test_classification.py), [test_profiles.py](../tests/test_profiles.py) |
| 12 | Profile final distance | Pass | [test_m3_acceptance.py](../tests/test_m3_acceptance.py), [test_profiles.py](../tests/test_profiles.py) |
| 13 | Segmented route length | Pass | [test_api.py](../tests/test_api.py), [test_classification.py](../tests/test_classification.py) |
| 14 | Cue names | Pass | [test_api.py](../tests/test_api.py), [test_navigation.py](../tests/test_navigation.py) |
| 15 | Cue ordering | Pass | [test_navigation.py](../tests/test_navigation.py) |
| 16 | Compare sign | Pass | [test_api.py](../tests/test_api.py) |
| 17 | Mixed comparison failure | Pass | [test_api.py](../tests/test_api.py) |
| 18 | Non-preset API input | Pass | [test_api.py](../tests/test_api.py), [test_structural_elevation.py](../tests/test_structural_elevation.py) |
| 19 | Offline application request | Pass | [test_api.py](../tests/test_api.py), [test_profiles.py](../tests/test_profiles.py), [test_terrain_caches.py](../tests/test_terrain_caches.py) |

The live `uvicorn app.api.main:app` and `curl` checks are recorded in [the M3 API notes](m3-api.md#verification).

## 4. Engineering decisions and diagnosed issues

- Terrain lattice: 15 m posts from the 1 m USGS 3DEP NY_CMPG_2013 DEM, each the median of 9 × 9 native cells, chosen by RMSE against 1,500 random graph nodes, not by the witnesses. A 4 m pit near West 19th Street leaves that witness at 1.7145 m (1.715 m in the API), just inside the 1.7 m floor.
- Brooklyn Bridge Tier 4: the USGS EPT centreline arch (about 44.8 m crest) declares no vertical datum and has only unclassified returns, and NOAA 2017 class 17 has a void over the span, so way 375157261 stays unsupported.
- The at-grade promenade tie heuristic was dropped. The six promenade ends are embankment=yes and sit 1.4–26.6 m above the terrain cache, so they carry deck controls.
- The repository contract was followed over the task briefs: 5 m profile spacing and a 0.3 m ground hysteresis (architecture §3.5, methodology §4.1), a null height for the below-ground West 14th lift landing, 40° turns, sustained grades of 80 m at 2.5%, disclosures inside cue text, and ignored_fields only for caller-supplied non-default values.
- Bugs found and fixed before exit: the densify loop reordered samples, a connector landing ignored the node's own below-ground surface, turns at connector joints split segments, and comparison text repeated connector IDs.

## 5. Risks and limitations

| Risk | Severity | Follow-up |
| --- | --- | --- |
| Brooklyn Bridge main span 375157261 walking height is unsupported (Tier 4). | High | Acquire a NAVD88 promenade survey or a classified, datum-declared lidar profile and run the seven-step change control. |
| West 14th Street lift lower approach is a layer=-1 passage, so its height delta is unknown. | Medium | Add a surveyed landing height or indoor floor model. |
| West 26th Street stairs carry an audited temporary reconstruction closure. West 28th, West 23rd lift and West 34th spur stay unresolved. | Medium | Recheck operator access before M4 demos and refresh the audit. |
| Step-free results are static mapped connectivity, not live elevator or wheelchair status. | Medium | Integrate a live accessibility or outage feed if one becomes available. |
| West 19th Street terrain witness sits 0.0145 m above its 1.7 m floor. | Low | Keep the witness-independent kernel. A finer lattice would need a loader that accepts a non-uniform grid. |

## 6. M3 exit gates

| Gate | Requirement | Rating | Note |
| --- | --- | --- | --- |
| M3-V01 | M2 compatibility | **PASS** | — |
| M3-V02 | Terrain-cache readiness | **PASS** | — |
| M3-V03 | Structural elevation | **CONDITIONAL** | Brooklyn Bridge main span 375157261 has no qualified walking control (Tier 4). Heights there are null with partial_elevation_profile, and the bridge profile is not complete. |
| M3-V04 | Connector elevation | **PASS** | — |
| M3-V05 | Profile correctness | **PASS** | — |
| M3-V06 | Elevation statistics | **PASS** | — |
| M3-V07 | Provenance | **PASS** | — |
| M3-V08 | Segment classification | **PASS** | — |
| M3-V09 | Cue engine | **PASS** | — |
| M3-V10 | Route API | **PASS** | — |
| M3-V11 | Comparison API | **PASS** | — |
| M3-V12 | Lifecycle and error handling | **PASS** | — |
| M3-V13 | Fixture acceptance | **PASS** | — |
| M3-V14 | M4 readiness | **PASS** | — |

Milestone verdict: **CONDITIONAL PASS**. Every gate except M3-V03 passed. The conditional gate keeps the Tier 4 Brooklyn Bridge span honestly null, and its follow-up is assigned in the risk register. The developer's personal exit viva is pending (see the [M4 handoff](m3-handoff.md#9-exit-viva)).
