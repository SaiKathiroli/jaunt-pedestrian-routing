# Milestone 4 validation results

Milestone 4 verdict **PASS**. Project carry-forward: **M3-V03 CONDITIONAL**. Brooklyn Bridge main span 375157261 has no qualified walking-surface height (Tier 4); the UI shows it as an uninterpolated gap.

Recorded `2026-12-21T06:45:36+00:00` on commit `4c716d4` with 9 uncommitted paths (the change set that ships with this report). See the [machine-readable evidence](../data/m4-validation-results.json).

## 1. Run metadata and provenance

Reproduce from the repository root with `python -m pytest -q --write-m4-validation`. A plain `pytest -q` writes no report and no screenshot. This flag writes only `data/m4-validation-results.json`, this file and `docs/screenshots/*.png`. The M2 and M3 reports are read, never written.

- **Toolchain:** Python 3.11.9, pytest 8.3.4, FastAPI 0.115.6, Starlette 0.41.3, Pydantic 2.9.2, uvicorn 0.32.1, Node v24.14.0, chrome.exe (headless). Platform `Windows-10-10.0.26300-SP0`.
- **Frontend libraries:** leaflet 1.9.4, chart.js 4.4.9, vendored.
- **Tests:** 358 recorded (357 passed, 1 skipped).
- **Docker tree digest:** `0312e3d7444148303df49cb6b46b21d171b9221a0a9b5283d885666cbf51b624`, equal to the digest of the last live Docker run in [the deployment record](m4-deployment.md).

| Site | Graph version | Nodes | Directed edges |
| --- | --- | ---: | ---: |
| high-line | `88b520b2ebd0c36962321d1361de55a19a6a1bc25788d95c351063996fe48aee` | 6,737 | 15,885 |
| brooklyn-bridge | `4628016fc082137d14d16ceddf6bac15c583f9097f241923db17c5a5c31b5f8d` | 15,920 | 35,447 |

| Input | SHA-256 |
| --- | --- |
| `scenarios-fixtures.json` | `14d41b4b0f4e73409c8f47c3a24aa89b92d66c61731c922c5c2fe0405ff3ae69` |
| `manifest.json` | `8d1ac1e2c54d40442e4f88d419f6b6b1ca0d8229384c681a6f6e4e2dfb644b5c` |
| `elevation-samples.json` | `8e27d49dcdc035c274ff127ed40515be9ddb80c7bb7672bded942ef196a537dc` |

| Protected report | Untouched |
| --- | --- |
| `data/m2-validation-results.json` | True |
| `docs/m2-validation-results.md` | True |
| `data/m3-validation-results.json` | True |
| `docs/m3-validation-results.md` | True |

## 2. Deferred cue assertions closed (M4-C01 to M4-C05)

Each check runs on two layers from one live server: the HTTP response, and the cue list rendered in headless Chrome. The rendered list must also equal the API list in order, type, class, distance and exact text.

| Check | Fixture / arm | Metric | Expected | API result | UI result | UI equals API | Final status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M4-C01 | S2A / `elevation_aware` | `cue_types` | contains_all ["vertical_entry"] | ["start", "pass_under", "turn", "pass_under", "turn", "vertical_entry", "arrival"] | ["start", "pass_under", "turn", "pass_under", "turn", "vertical_entry", "arrival"] | True | **PASS** |
| M4-C02 | S2B / `elevated` | `cue_types` | contains_all ["vertical_entry", "vertical_exit"] | ["start", "pass_under", "turn", "turn", "vertical_entry", "vertical_exit", "pass_under", "turn", "arrival"] | ["start", "pass_under", "turn", "turn", "vertical_entry", "vertical_exit", "pass_under", "turn", "arrival"] | True | **PASS** |
| M4-C03 | S3 / `elevation_aware` | `cue_types` | contains_all ["vertical_exit"] | ["start", "vertical_entry", "sustained_grade", "sustained_grade", "vertical_exit", "pass_under", "arrival"] | ["start", "vertical_entry", "sustained_grade", "sustained_grade", "vertical_exit", "pass_under", "arrival"] | True | **PASS** |
| M4-C04 | S5 / `route` | `cue_types` | contains_all ["vertical_entry"] | ["start", "vertical_entry", "turn", "arrival"] | ["start", "vertical_entry", "turn", "arrival"] | True | **PASS** |
| M4-C05 | S5 / `route` | `vertical_entry_action` | equals "elevator" | "elevator" | "elevator" | True | **PASS** |

## 3. Eight scenarios, integrated

| Scenario | Arm | Distance (m) | Coverage | Ascent / descent (m) | Transfers | Cues | Warnings |
| --- | --- | ---: | ---: | --- | ---: | ---: | --- |
| S1 | baseline | 1,021.66 | 100.0% | 9.42 / 10.44 | 0 | 4 | — |
| S1 | elevation_aware | 1,021.66 | 91.2% | null / null | 0 | 4 | partial_elevation_profile |
| S2A | baseline | 784.19 | 100.0% | 10.09 / 7.63 | 1 | 4 | — |
| S2A | elevation_aware | 784.19 | 85.6% | null / null | 1 | 7 | partial_elevation_profile |
| S2B | elevated | 1,021.34 | 85.6% | null / null | 2 | 9 | partial_elevation_profile, unknown_connector_cost |
| S2B | street | 738.57 | 100.0% | 8.21 / 5.63 | 0 | 4 | — |
| S3 | baseline | 1,857.95 | 100.0% | 28.05 / 23.17 | 2 | 2 | — |
| S3 | elevation_aware | 1,857.95 | 72.8% | null / null | 2 | 7 | partial_elevation_profile |
| S4A | baseline | 59.96 | 100.0% | 0.00 / 0.31 | 0 | 2 | — |
| S4A | elevation_aware | 59.96 | 100.0% | 0.00 / 0.31 | 0 | 2 | — |
| S4B | baseline | 266.41 | 100.0% | 0.00 / 5.46 | 0 | 4 | — |
| S4B | elevation_aware | 266.41 | 100.0% | 0.00 / 5.46 | 0 | 4 | — |
| S5 | route | 198.22 | 93.8% | null / null | 1 | 4 | partial_elevation_profile, unknown_connector_cost, step_free_data_limited |
| S6 | route | 2,372.93 | 78.7% | null / null | 2 | 6 | partial_elevation_profile, step_free_data_limited |

| Scenario | distance_delta_m | ascent_delta_m | Rendered headline or map note | Charts |
| --- | ---: | ---: | --- | ---: |
| S1 | 0.00 | null | Equal physical distance (0.00 m delta) | 1 |
| S2A | 0.00 | null | Equal physical distance (0.00 m delta) | 1 |
| S2B | -282.77 | null | Street route is 282.77 m shorter than Elevated route (−282.77 m) | 2 |
| S3 | 0.00 | null | Equal physical distance (0.00 m delta) | 1 |
| S4A | 0.00 | 0.00 | Equal physical distance (0.00 m delta) | 1 |
| S4B | 0.00 | 0.00 | Equal physical distance (0.00 m delta) | 1 |
| S5 | null | null | Single route | 1 |
| S6 | null | null | Single route | 1 |

- **Startup in the browser:** ◌ Initializing… → ◌ Initializing pedestrian routing graphs and offline elevation caches… → ✓ Ready, ready after 6463 ms, with Run disabled until then.
- **Mixed-arm 200:** "Comparison metrics unavailable because Elevation-aware route failed (no_snap). The successful arm remains fully inspectable below."
- **Whole-request failure:** a 422 after S2B cleared every route view and showed "Invalid route request (HTTP 422, invalid_request)"; choosing S1 recovered.
- **Rapid switching:** S3 → S2B → S6 → S4A sent 4 requests and settled on S4A.
- **Network:** 207 browser requests, all to the local server.

## 4. M2 and M3 regression parity

35 of 35 M2 assertions passed (0 failed). 14 arms, 140 invariant checks passed and 0 failed. 5 of 5 pinned M3 profile assertions passed (11.309, 1.715, −1.620, null, null). The four M2 and M3 reports are byte-identical before and after the run, and equal to `HEAD`.

## 5. Browser, Docker and screenshots

### Browser and UI checks (§9.2)

| # | Check | Status | Live evidence |
| ---: | --- | --- | --- |
| 1 | Initial loading | **PASS** | First pill '◌ Initializing…', Run disabled until ready |
| 2 | Health ready | **PASS** | Ready after 6463 ms with both pinned graph versions listed |
| 3 | Eight scenarios | **PASS** | 8 presets from /api/scenarios computed in the page and returned 200 over HTTP |
| 4 | Same route in both arms | **PASS** | S1, S2A, S3, S4A, S4B: identical-geometry note, 0.00 m delta, both arms rendered |
| 5 | Different routes | **PASS** | S2B: two charts, 1,021.34 m against 738.57 m |
| 6 | Point elevator | **PASS** | S5: one lift marker from the API Point feature |
| 7 | Null profile height | **PASS** | S3 walking line has 110 null samples with spanGaps off; S6 likewise |
| 8 | Repeated distance | **PASS** | S5 chart keeps the lift's two samples at one distance, in API order |
| 9 | Bounded estimate | **PASS** | No live preset carries range_m; covered by the Node synthetic test (band only, no midpoint) |
| 10 | Negative elevation | **PASS** | S3 terrain −1.62 m at 971.18 m, y-axis minimum -6 |
| 11 | Null ascent/descent | **PASS** | 6 partial-profile cards show Incomplete totals |
| 12 | Null duration | **PASS** | Every summary card shows Unavailable for estimated_duration_s |
| 13 | Comparison delta | **PASS** | S2B headline: Street route is 282.77 m shorter than Elevated route (−282.77 m) |
| 14 | One failed comparison arm | **PASS** | Live mixed-arm 200: baseline kept, no_snap arm inline, no delta |
| 15 | All navigation cues | **PASS** | All 14 rendered cue lists equal the API lists in order and text |
| 16 | Rapid scenario switching | **PASS** | S3 → S2B → S6 → S4A at 40 ms intervals settled on S4A, unchanged 3 s later |
| 17 | Offline dependencies | **PASS** | 207 requests, all to the local server |
| 18 | Browser console | **PASS** | No exceptions or console errors; only browser status logs for the expected 503 startup polls and the deliberate 422 |

### Docker checks (§9.3)

Recorded live in [the deployment record](m4-deployment.md), and still bound to the current build files by the Docker tree digest.

| # | Check | Status | Evidence |
| ---: | --- | --- | --- |
| 1 | Clean-checkout build and startup | **PASS** | Built from `git archive` plus the build files: 48.67 MB context, 433 MB image |
| 2 | Container reaches ready state | **PASS** | 503 `not_ready`/`unchecked`, then 200 `ready`/`verified`, then Docker `healthy` |
| 3 | Both pinned graphs available | **PASS** | high-line `88b520b2…` 6,737 / 15,885 and brooklyn-bridge `4628016f…` 15,920 / 35,447 |
| 4 | Local terrain and structural assets loaded | **PASS** | Both sites `elevation_status: available`; read-only root filesystem |
| 5 | UI opens from the exposed port | **PASS** | `GET /` on `localhost:8000` returned 200 |
| 6 | Route and compare requests succeed | **PASS** | All four README `curl` lines returned 200; presets JSON-identical to in-process |
| 7 | All eight presets execute | **PASS** | 8 of 8 returned 200 over HTTP; headless Chrome saw only `localhost:8000` requests, all 200 |
| 8 | Stop and restart work | **PASS** | `stop`/`start` and `down`/`up --no-build` came back healthy, 8 of 8 presets 200 |
| 9 | Runtime network independence | **PASS** | `--network none` container: `lo` only, DNS fails, health 200, 8 of 8 presets and `GET /` 200 |

### Screenshots

Real headless Chrome captures of the running application, 1440 px wide, full page.

**S1: identical geometry, 0.00 m delta, deck against terrain on one chart** (1440 × 3594)

![S1: identical geometry, 0.00 m delta, deck against terrain on one chart](screenshots/s1-high-line-held-geometry.png)

**S2B: High Line against the street, 282.77 m shorter street route, two charts** (1440 × 4038)

![S2B: High Line against the street, 282.77 m shorter street route, two charts](screenshots/s2b-high-line-vs-street.png)

**S3: amber Tier 4 gap over the main span, −1.62 m terrain, DUMBO stair exit** (1440 × 3986)

![S3: amber Tier 4 gap over the main span, −1.62 m terrain, DUMBO stair exit](screenshots/s3-brooklyn-bridge-tier4-gap.png)

**S5: West 14th Street lift marker and popup, three warnings, elevator cue** (1440 × 3078)

![S5: West 14th Street lift marker and popup, three warnings, elevator cue](screenshots/s5-elevator-and-disclosures.png)

**Mixed-arm 200: baseline intact, no_snap arm shown inline, no delta** (1440 × 3180)

![Mixed-arm 200: baseline intact, no_snap arm shown inline, no delta](screenshots/mixed-arm-failure-handling.png)

## 6. Integration issues, decisions and fixes

- **M4-T01:** Uvicorn finishes the lifespan hook before accepting connections, so the 503 loading state was never visible. The served app now loads on a background thread; tests keep synchronous loading.
- **M4-T02:** The extracts are `.osm` XML and contain no water features, so the map context has no water layer.
- **M4-T02:** S3 showed 'different paths of equal length' because per-segment edge groupings differ between models. Held geometry is now detected on the flat edge list.
- **M4-T03:** The held-geometry tooltip could read an undefined arm; routes are keyed by the comparison's first and second arm.
- **M4-T04:** Retry used to restart the health check for every failure. It now re-sends the same request, and re-checks health only for `graph_unavailable`.
- **M4-T04:** Cue distances and summed segment extents are each rounded to 0.01 m, so the cue-to-segment lookup allows 0.05 m (S2B pass-under at 830.93 m against an extent starting at 830.94 m).
- **M4-T04:** Provenance tier counting used `|| 0`, which the chart guard forbids; it now initialises tiers explicitly.
- **M4-T05:** The architecture names `docker-compose.yml`; the root filesystem is read-only with a tmpfs `/tmp`, which proves the service writes nothing. `uvloop` 0.24.0 is Linux-only and outside `constraints.txt`.
- **M4-T06:** The first screenshots showed the 'Computing route…' box and empty dual-map panes still on screen: `.map-waiting` and `.map-dual` display rules beat the `hidden` attribute. A global `[hidden]` rule fixes it, and the browser audit now fails if any hidden element still renders. Docker was re-verified afterwards.

Where the brief and the repository differ:

- The repository docs do not define M4-V01 to M4-V15, the §9.2 and §9.3 check lists or the M4 risk register. They follow the M4 brief. The register below lists the risks actually carried and observed, not a 13-item list.
- S2A shows no endpoint-ambiguity warning: the API returns only `partial_elevation_profile` for it.
- S4B has no underpass cue: the API returns start, turn and arrival only, so none is rendered.
- No live preset returns a bounded estimate (`range_m`). Check 9 rests on the Node test of the real chart helpers.
- Chrome logs a 'Failed to load resource' line for each expected 503 health poll during startup and for the deliberate 422; these are browser status logs, not page errors. Exceptions and console errors stay at zero.

## 7. Exit gates and open limitations

| Gate | Requirement | Rating |
| --- | --- | --- |
| M4-V01 | Startup readiness | **PASS** |
| M4-V02 | Dynamic presets | **PASS** |
| M4-V03 | Geographic visualization | **PASS** |
| M4-V04 | Route comparisons | **PASS** |
| M4-V05 | Elevation visualization | **PASS** |
| M4-V06 | Segment visualization | **PASS** |
| M4-V07 | Summary accuracy | **PASS** |
| M4-V08 | Navigation cue rendering | **PASS** |
| M4-V09 | Provenance transparency | **PASS** |
| M4-V10 | Failure handling | **PASS** |
| M4-V11 | Offline runtime | **PASS** |
| M4-V12 | Docker deployment | **PASS** |
| M4-V13 | Deferred cue checks | **PASS** |
| M4-V14 | Regression parity | **PASS** |
| M4-V15 | M5 readiness | **PASS** |

| Risk | Severity | Status | Follow-up |
| --- | --- | --- | --- |
| Brooklyn Bridge main span 375157261 has no qualified walking-surface height (Tier 4); M3-V03 stays CONDITIONAL. | High | Open, to M5 | Acquire a NAVD88 promenade survey or a classified, datum-declared lidar profile. |
| West 14th Street lift lower approach is a layer=-1 passage, so its height change is unknown. | Medium | Open, to M5 | Add a surveyed landing height or an indoor floor model. |
| West 26th Street stairs carry an audited temporary reconstruction closure. | Medium | Open, to M5 | Recheck operator access before any demo and refresh the audit. |
| Step-free results are static mapped connectivity, not live elevator or wheelchair status. | Medium | Open, disclosed | Shown in every step-free cue and warning; a live feed would be needed to close it. |
| West 19th Street terrain witness sits 0.0145 m above its 1.7 m floor. | Low | Open, monitored | Keep the witness-independent kernel. |
| A CDN, tile server or remote font could break offline use. | High | Closed in M4 | Vendored libraries and local map context; the audit and the no-network container see only local requests. |
| Stale route views could sit beside a new error. | Medium | Closed in M4 | One clear hook runs before every request and on every failure; verified in the browser. |
| A mixed-arm 200 could crash the page or invent a delta. | Medium | Closed in M4 | Validated payloads, per-arm failure states and a null-diff headline; verified live. |
| Container startup could be reported healthy before the graphs load. | Medium | Closed in M4 | Healthcheck requires 200 from /api/health; observed 503 then 200 then healthy. |
| Hidden UI elements could stay on screen through CSS display rules. | Low | Closed in M4-T06 | Global [hidden] rule plus an audit check over every preset. |

Milestone 4 verdict: **PASS**. Across the project, M3-V03 stays **CONDITIONAL**: way 375157261 keeps null walking heights until qualified controls exist. The technical gates are separate from the personal vivas for M1 to M4, which are all still pending (see the [M5 handoff](m4-handoff.md)).
