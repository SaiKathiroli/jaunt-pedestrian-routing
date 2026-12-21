# Milestone 5 validation results

Milestone 5 verdict **CONDITIONAL PASS**. Conditional gates: M5-V02. Failed gates: none. Brooklyn Bridge way 375157261 keeps null walking heights, so M3-V03 and M5-V02 stay **CONDITIONAL**. The M6 demo recording and write-up are still to come.

## 1. Release candidate, provenance and verdict

Reproduce with `python -m pytest -q --write-m5-validation`. A plain run writes no file. This flag writes only `data/m5-validation-results.json` and this file; the M2, M3 and M4 reports are read, never written.

| Item | Value |
| --- | --- |
| Verified runtime commit | `6dd9144fc0805ceb5ed93cee9942918570778709` (in repository: True) |
| Cold Docker evidence commit | `0352abc` |
| Docker tree digest, recorded | `7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c` |
| Docker tree digest, current files | `7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c` (match: True) |
| Report generated | `2026-12-21T11:07:27+00:00`; Python 3.11.9, pytest 8.3.4, FastAPI 0.115.6, uvicorn 0.32.1 |

Commit trail: `f893b8a` M4 exit, M5 starting baseline → `f2c5531` M5-T01 baseline and risk investigation → `8d2be24` M5-T02 failure analysis and data quality → `5eaebca` M5-T03 end-to-end and UI audit → `ae866ee` M5-T03 five interface fixes → `ad347ef` M5-T03 human sign-off → `6dd9144` M5-T04 release candidate → `0352abc` M5-T04 clean-checkout evidence.

| Historical report | Untouched |
| --- | --- |
| `data/m2-validation-results.json` | True |
| `docs/m2-validation-results.md` | True |
| `data/m3-validation-results.json` | True |
| `docs/m3-validation-results.md` | True |
| `data/m4-validation-results.json` | True |
| `docs/m4-validation-results.md` | True |

## 2. Regression and skip parity

402 tests recorded (401 passed, 1 skipped).

- **Staged assertions:** 45 of 45: 35 M2, 5 M3 and 5 M4 cue closures.
- **Route invariants:** 140 passed and 0 failed, over 14 arms.
- **Skip parity:** a plain run skips nothing. In writer mode, the committed-report contract test is the only skip, because this writer regenerates the report it checks (see [the M5 audit](m5-e2e-and-ui-audit.md#1-regression-and-skip-audit-m5-r03-m5-d06)).

## 3. Eight scenarios, non-preset requests and negative codes

| Scenario | Arm | Distance (m) | Coverage | Transfers | Model | Graph | Invariants | Delta (m) |
| --- | --- | ---: | ---: | ---: | --- | --- | ---: | ---: |
| S1 | baseline | 1,021.66 | 100.0% | 0 | `terrain_dtm_v1` | `88b520b2` | 8 of 8 | 0.00 |
| S1 | elevation_aware | 1,021.66 | 91.2% | 0 | `structural_fusion_v1` | `88b520b2` | 8 of 8 | 0.00 |
| S2A | baseline | 784.19 | 100.0% | 1 | `terrain_dtm_v1` | `88b520b2` | 8 of 8 | 0.00 |
| S2A | elevation_aware | 784.19 | 85.6% | 1 | `structural_fusion_v1` | `88b520b2` | 8 of 8 | 0.00 |
| S2B | elevated | 1,021.34 | 85.6% | 2 | `structural_fusion_v1` | `88b520b2` | 8 of 8 | -282.77 |
| S2B | street | 738.57 | 100.0% | 0 | `structural_fusion_v1` | `88b520b2` | 8 of 8 | -282.77 |
| S3 | baseline | 1,857.95 | 100.0% | 2 | `terrain_dtm_v1` | `4628016f` | 8 of 8 | 0.00 |
| S3 | elevation_aware | 1,857.95 | 72.8% | 2 | `structural_fusion_v1` | `4628016f` | 8 of 8 | 0.00 |
| S4A | baseline | 59.96 | 100.0% | 0 | `terrain_dtm_v1` | `88b520b2` | 8 of 8 | 0.00 |
| S4A | elevation_aware | 59.96 | 100.0% | 0 | `structural_fusion_v1` | `88b520b2` | 8 of 8 | 0.00 |
| S4B | baseline | 266.41 | 100.0% | 0 | `terrain_dtm_v1` | `4628016f` | 8 of 8 | 0.00 |
| S4B | elevation_aware | 266.41 | 100.0% | 0 | `structural_fusion_v1` | `4628016f` | 8 of 8 | 0.00 |
| S5 | route | 198.22 | 93.8% | 1 | `structural_fusion_v1` | `88b520b2` | 8 of 8 | null |
| S6 | route | 2,372.93 | 78.7% | 2 | `structural_fusion_v1` | `4628016f` | 8 of 8 | null |

| Non-preset request | Status | Distances (m) |
| --- | --- | --- |
| high-line route | 200 | 1,136.31 |
| high-line compare | 200 | 673.43, 654.28 |
| brooklyn-bridge route | 200 | 514.66 |
| brooklyn-bridge compare | 200 | 452.57, 452.57 |

| Negative case | HTTP status |
| --- | --- |
| `invalid_request` | 422 |
| `outside_coverage` | 404 |
| `no_snap` | 404 |
| `no_path` | 404 |

## 4. High Line showcase

- **S1, same geometry:** both arms walk 1,021.66 m. At West 19th Street (674.37 m) the walking surface is 11.309 m NAVD88 (`hl_w19_lidar_c17`) and the bare-earth terrain is 1.715 m, a difference of 9.594 m.
- **S2B, different preferences from identical snaps:**
  - the elevated route is 1,021.34 m with 2 transfers (West 18th and West 26th) and 85.6% coverage;
  - the street route is 738.57 m with 0 transfers and 100.0% coverage;
  - the page reads "Street route is 282.77 m shorter" (−282.77 m).
- **Availability:** S2B is valid on the pinned snapshot. The West 26th Street note is a dated December 7 observation, and the operator's chart uploaded 2026-12-18 lists the stairs without a closure. See [remaining limitations](remaining-limitations.md).

## 5. Failure analysis, data quality and the geodetic cross-check

**Primary defect** ([failure analysis](failure-analysis.md)). Seven untagged Brooklyn Bridge ways default to ground. With continuity recovery off, S3 and S6 return `no_path`. With the production rule, S3 is 1,857.95 m and S6 is 2,372.93 m, and node and edge topology is identical.

**Also in that record:** the controlled fault injection on `1077054295`, five M3 and M4 defects, and ten data-quality cases.

| Bench mark | NOAA NAVD88 (m) | Model (m) | Residual (m) | Confidence |
| --- | ---: | ---: | ---: | --- |
| BBBR 1 | 23.437 | 23.408 | -0.029 | `structural_anchor` |
| BBBR 2 | 23.886 | 23.627 | -0.259 | `connector_inferred` |

## 6. UI audit, human sign-off and screenshots

| UI check | Outcome |
| --- | --- |
| `test_ui_1_s1_hover_at_the_west_19th_witness` | passed |
| `test_ui_2_s2b_maps_stay_in_sync` | passed |
| `test_ui_3_s2b_overlay_toggle` | passed |
| `test_ui_4_s2b_cues` | passed |
| `test_ui_5_s3_profile_gap` | passed |
| `test_ui_6_s5_lift_details` | passed |
| `test_ui_7_s5_linked_views` | passed |
| `test_ui_8_rapid_switching` | passed |
| `test_ui_9_backend_stop_and_restart` | passed |
| `test_ui_10_narrow_viewport` | passed |
| `test_ui_11_keyboard_only` | passed |
| `test_ui_12_network_and_console` | passed |

Human sign-off: SaiKathiroli, 2026-12-21, recorded in [the audit](m5-e2e-and-ui-audit.md#human-sign-off).

Five interface fixes (D1, D2, H1, H2, H3) were made in `ae866ee`. Post-fix screenshots are in `docs/screenshots/m5/`; the M4 originals in `docs/screenshots/` are unchanged.

## 7. Final Docker and hardening

The cold clean-checkout run of `6dd9144` used `docker compose up` on port 8000 ([the hardening and deployment record](m5-hardening-and-deployment.md)):
- **Build and readiness:** 29 s cold build; `healthy` at 12 s.
- **Parity:** 16 of 16 JSON-identical with the in-process service.
- **README and browser:** all four `curl` lines returned 200; 162 of 162 browser requests stayed local.
- **Restarts and offline:** restarts recovered, and the image ran with `--network none`.
- **Hardening:** all eight hygiene checks pass, and `uvloop==0.24.0` is pinned with a platform marker.

## 8. Gates, open follow-ups and vivas

| Gate | Requirement | Rating | Note |
| --- | --- | --- | --- |
| M5-V01 | Release baseline | **PASS** | — |
| M5-V02 | Brooklyn Bridge structural follow-up | **CONDITIONAL** | Branch B: way 375157261 keeps null heights (M3-V03 CONDITIONAL). LOC HAER NY-18 and the NYS lidar directory are NOT VERIFIED and open as M6 manual follow-ups. |
| M5-V03 | Access limitations | **PASS** | — |
| M5-V04 | Routing regression parity | **PASS** | — |
| M5-V05 | Elevation verification | **PASS** | — |
| M5-V06 | Navigation verification | **PASS** | — |
| M5-V07 | End-to-end scenarios | **PASS** | — |
| M5-V08 | Reviewer comparison | **PASS** | — |
| M5-V09 | Meaningful failure analysis | **PASS** | — |
| M5-V10 | Data-quality handling | **PASS** | — |
| M5-V11 | Manual UI checks | **PASS** | — |
| M5-V12 | Final Docker deployment | **PASS** | — |
| M5-V13 | Repository hardening | **PASS** | — |
| M5-V14 | Requirement traceability | **PASS** | — |
| M5-V15 | M6 readiness | **PASS** | — |

Open manual follow-ups for M6. These are **NOT VERIFIED**; they were not checked:

- Open the Library of Congress HAER NY-18 record in a browser and look for stationed promenade elevations with a datum.
- Open gisdata.ny.gov/elevation/LIDAR/ in a browser and look for a New York City collection newer than 2017.
- Recheck the operator access chart at thehighline.org/visit/ right before recording the demo.

If either archival source yields stationed promenade elevations convertible to NAVD88, that is a separate Branch A change-control task after M5:
1. a new versioned anchor asset;
2. S3 and S6 re-pinned against the 45-assertion baseline;
3. the full suite;
4. a fresh live Docker run.

Personal vivas for M1 to M5 are tracked apart from these technical gates and are all pending personal practice (see [the M5 handoff](m5-handoff.md)).
