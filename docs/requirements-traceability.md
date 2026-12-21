# Requirement traceability (M5-D02, M5-V14)

**Summary: 16 PASS, 1 CONDITIONAL (row 8, elevation profiles: M3-V03), 0 FAIL, 1 PENDING M6 (row 18, the demo recording and write-up).**

Every row is bound to the verified release candidate: runtime commit `6dd9144` and Docker tree digest `7c1d6a9a…`. A row is **implemented** when code and tests deliver it, and **documented design** when a research or design document is the deliverable. The assignment outcomes are also mapped in [architecture §6](architecture.md#6-assignment-coverage-and-implementation-evidence).

The allowed statuses are PASS, CONDITIONAL, FAIL and PENDING M6.

| # | Requirement | Scope | Evidence | Status |
| ---: | --- | --- | --- | --- |
| 1 | OSM concepts and access investigation | Documented design, plus audited corridor rules used in code | `docs/research.md` §2; `docs/data-audit.md`; `data/audit-high-line.json`; `data/audit-brooklyn-bridge.json` | PASS |
| 2 | Routing engine investigation | Documented design | `docs/research.md` §3 (four candidates, ten dimensions); `docs/decisions/ADR-01.md` (hybrid decision, Valhalla as production trial) | PASS |
| 3 | Elevation source investigation | Documented design, plus the implemented datum and cache pipeline | `docs/elevation-methodology.md`; `docs/decisions/ADR-03.md`; `docs/m5-elevation-followup.md`. That last record lists LOC HAER NY-18 and the NYS lidar directory as NOT VERIFIED, open for M6. | PASS |
| 4 | Real High Line and Brooklyn Bridge data | Implemented | `data/high-line.osm`; `data/brooklyn-bridge.osm`; `data/manifest.json` (SHA-256 per extract); `docs/m5-release-baseline.md` | PASS |
| 5 | Multi-elevation path representation | Implemented | `app/graph/builder.py`; `app/graph/annotations.py`; graphs `88b520b2…` and `4628016f…` | PASS |
| 6 | Correct vertical connectivity | Implemented | 35 of 35 M2 assertions; 140 of 140 invariants (`tests/test_scenarios.py`); continuity fix and negative controls (`tests/test_m5_failure_analysis.py`) | PASS |
| 7 | Valid entry and exit points | Implemented | Audited connectors used: West 18th, 23rd and 26th stairs, the West 14th lift `2823300832`, the DUMBO stairs `39513382`, the Tillary ramp. Unresolved West 20th, the West 23rd lift, West 28th and the West 34th spur stay blocked (`docs/remaining-limitations.md`). | PASS |
| 8 | Elevation profiles | Implemented | `app/elevation/profile.py` and `app/static/elevation.js`; 5 of 5 pinned M3 checks (`tests/test_profiles.py`). BBBR 1 corroborates the Brooklyn approach to −0.03 m. **Gap:** way `375157261` (about 455 m) stays null (M3-V03); LOC HAER NY-18 and the NYS lidar directory are NOT VERIFIED, open for M6. | **CONDITIONAL** |
| 9 | Segment classification | Implemented | `app/classification/segments.py` (`osm_raw` and `semantic`); `app/static/segments.js`; the legend breakdown fix (`ae866ee`) | PASS |
| 10 | Navigation cues | Implemented | `app/navigation/cues.py`; `app/static/cues.js`; M4-C01 to M4-C05 closed on the API and the rendered DOM (`tests/test_m4_cues.py`) | PASS |
| 11 | Integration strategy for an existing engine | Documented design: a hybrid pipeline with a production-adapter plan, not a live engine plug-in | `docs/research.md` §3.3; `docs/decisions/ADR-01.md`; `docs/architecture.md` | PASS |
| 12 | Working HTTP API | Implemented | `app/api/main.py` (`/api/health`, `/api/scenarios`, `/api/route`, `/api/compare`). Against the container, 16 of 16 are identical to the in-process service: 8 presets, 4 non-preset requests and 4 negative codes. Error envelopes are sanitized (`tests/test_m5_hardening.py`). | PASS |
| 13 | Visual comparison | Implemented | Offline Leaflet 1.9.4 and Chart.js 4.4.9. 12 automated UI checks and the human sign-off (SaiKathiroli, 2026-12-21) in `docs/m5-e2e-and-ui-audit.md`; `docs/screenshots/m5` | PASS |
| 14 | High Line against the road | Implemented | S1: 1,021.66 m, 11.309 m deck against 1.715 m terrain. S2B: 1,021.34 m against 738.57 m, −282.77 m, framed as a static snapshot (`tests/test_m5_e2e_validation.py`) | PASS |
| 15 | Docker Compose deployment | Implemented | `Dockerfile`; `docker-compose.yml`. Cold clean-checkout run of `6dd9144` (evidence `0352abc`), digest `7c1d6a9a…`: 29 s build, `healthy` at 12 s, `--network none`, read-only, uid 10001 (`docs/m5-hardening-and-deployment.md`) | PASS |
| 16 | Required validation scenarios | Implemented | 45 of 45 staged assertions in `data/scenarios-fixtures.json`; 8 scenarios over 14 arms with 8 invariants each; non-preset and negative requests (`tests/test_m5_e2e_validation.py`) | PASS |
| 17 | Meaningful failure and fix | Implemented | `docs/failure-analysis.md`; `tests/test_m5_failure_analysis.py`. The seven-way DUMBO continuity defect reproduced before and after the fix, with negative controls, labelled fault injection and five M3–M4 defects | PASS |
| 18 | Final submission artifacts | The repository and the verified `README.md` are complete. The demo recording and the one- to two-page write-up are M6 work. | `README.md` (four `curl` examples return 200; data and licences) | **PENDING M6** |

No row claims more than its evidence shows. The project is not complete: row 8 stays CONDITIONAL until qualified bridge controls exist, and row 18 waits for M6.
