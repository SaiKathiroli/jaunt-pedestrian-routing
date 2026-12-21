# M5 end-to-end validation and UI audit (M5-T03)

Recorded 2026-12-21. The audit first ran on runtime commit `8d2be24` (Docker tree digest `0312e3d7…`). The five findings it raised were then fixed under `app/static/` in a separate commit, and the full audit and a live Docker check were rerun on the fixed build (digest `3c9608bb…`). The executable evidence is in `tests/test_m5_e2e_validation.py`.

**How it runs.** `tests/m5_ui_audit.py` starts one uvicorn on a free ephemeral port (never 8000) and one headless Chrome. It replays the HTTP requests against that live server, then drives `tests/js/ui_audit_m5.mjs` over the DevTools protocol in three phases. Between phases it stops the server and restarts it on the same port. Both processes stop in a `finally` block.

| Gate | Rating | Basis |
| --- | --- | --- |
| M5-V04, routing parity | **PASS** | 35 of 35 M2 assertions, 140 of 140 invariants, graph regressions |
| M5-V05, elevation | **PASS** | 5 of 5 pinned M3 assertions. M3-V03 stays CONDITIONAL (Brooklyn Bridge Tier 4). |
| M5-V06, navigation | **PASS** | M4-C01 to M4-C05 on API and rendered DOM |
| M5-V07, end-to-end scenarios | **PASS** | 8 presets (14 arms, 8 invariants each), 4 non-preset requests on both sites, 4 negative codes |
| M5-V08, reviewer comparison | **PASS** | S1 and S2B showcase |
| M5-V11, UI checks | **PASS** | All 12 checks PASS automatically after the D1, D2 and H1 to H3 fixes, and the human sign-off below is complete |

## 1. Regression and skip audit (M5-R03, M5-D06)

The plain `python -m pytest -q` passes **387 tests with 0 skipped** (368 before this task, 18 added by the audit, and 1 more with the fixes) and writes no file. All six M2, M3 and M4 reports still match the SHA-256 values in [the release baseline](m5-release-baseline.md).

**The single skip.** It exists only under `python -m pytest -q --write-m4-validation`. That run recorded `{"passed": 357, "skipped": 1}` in `data/m4-validation-results.json`. The skipped test is `test_m4_integration.py::test_committed_validation_report`, which checks the committed M4 report file. It skips only because the writer regenerates that file at the end of the same session; the writer then applies the same checks itself. A plain run executes it. No routing, elevation, cue, browser or Docker check is ever skipped.

**Every skip site in the suite** (`test_skip_sites_are_known_and_none_hides_a_capability` fails if a new one appears):
- three Node-dependent modules, which skip when Node.js is not installed;
- the two live-audit fixtures, which skip when Chrome or Node is missing;
- the writer-only skip above.

This machine has Node 24 and Chrome, so none of them fire.

| Stage | Result |
| --- | --- |
| M2 routing | 35 of 35 staged assertions; 140 of 140 invariants over 14 arms; independent graph and continuity regressions on `88b520b2…` and `4628016f…` |
| M3 elevation | 5 of 5: 11.309, 1.715, −1.620, null, null |
| M4 cues | 5 of 5, M4-C01 to M4-C05 |

## 2. Eight scenarios over live HTTP (M5-R04)

Each preset came from `GET /api/scenarios` and was POSTed verbatim. Every arm passed all eight invariants in `test_eight_presets_meet_targets_and_all_invariants`:

1. no illegal transfer;
2. no ground-to-elevated change without a connector;
3. no forbidden or excluded way;
4. every connector resolved and backed by OSM ways;
5. geometry features join end to end;
6. the profile ends at the walked distance;
7. cue indices run 0 to N−1 with distances that never decrease;
8. models, completeness and warnings stay visible.

Invariants 1 to 3 come from the internal route trace for the same request; 4 to 8 come from the HTTP body.

| Scenario | Request | Arm | Distance (m) | Profile coverage | Transfers | Elevation model | Warnings | Target |
| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| S1 | compare, `baseline_vs_elevation_aware` | baseline | 1,021.66 | 100.0% | 0 | `terrain_dtm_v1` | — | 900–1,200 m, 0 transfers |
| | | elevation_aware | 1,021.66 | 91.2% | 0 | `structural_fusion_v1` | partial | Deck share ≥ 95% (observed 100%); delta 0.00 |
| S2A | compare | baseline | 784.19 | 100.0% | 1 | `terrain_dtm_v1` | — | — |
| | | elevation_aware | 784.19 | 85.6% | 1 | `structural_fusion_v1` | partial | West 23rd stairs `277945798`, `vertical_entry` +8.2 m |
| S2B | compare, `elevated_vs_street` | elevated | 1,021.34 | 85.6% | 2 | `structural_fusion_v1` | partial, unknown connector | Deck ≥ 40% (observed 64.1%), West 18th and West 26th |
| | | street | 738.57 | 100.0% | 0 | `structural_fusion_v1` | — | Delta −282.77 |
| S3 | compare | baseline | 1,857.95 | 100.0% | 2 | `terrain_dtm_v1` | — | 1,600–2,200 m, DUMBO stairs `39513382` |
| | | elevation_aware | 1,857.95 | 72.8% | 2 | `structural_fusion_v1` | partial | Tier 4 null, `ascent_delta_m` null |
| S4A | compare | both | 59.96 | 100.0% | 0 | both models | — | 45–200 m, ground only, no vertical cue |
| S4B | compare | both | 266.41 | 100.0% | 0 | both models | — | 180–450 m, ground only, no vertical cue |
| S5 | route | route | 198.22 | 93.8% | 1 | `structural_fusion_v1` | partial, unknown connector, step-free limited | Lift `2823300832` as a `Point`, no stairs |
| S6 | route | route | 2,372.93 | 78.7% | 2 | `structural_fusion_v1` | partial, step-free limited | 2,100–2,700 m, no stairs, Tillary ramp −5.4 m |

**Graph versions:** high-line `88b520b2…` for S1, S2A, S2B, S4A and S5; brooklyn-bridge `4628016f…` for S3, S4B and S6.

**Recorded API behaviour:**
- **S2A:** both snaps report `vertical_ambiguity_detected: true`, but there is no `auto_level_ambiguity` warning. That warning applies only to `auto` level hints, and S2A sends explicit levels.
- **S4B:** no underpass cue.

**Browser evidence:** for every preset, `tests/test_m4_integration.py` and this audit compare the rendered page with these API values.

**Known data limitations:** Brooklyn Bridge Tier 4 on `375157261`, the unknown West 14th lift landing height, the West 26th dated snapshot disclosure, and static step-free data. See [the remaining limitations](remaining-limitations.md).

**Non-preset requests** (none of their coordinates appears in the fixtures). All returned 200, with geometry inside NYC, a profile, segments, ordered cues and all eight invariants:

| Request | Result |
| --- | --- |
| High Line route, ground (40.7404, −74.0066) to elevated (40.7487, −74.0042) | 1,136.31 m, 1 transfer, 8 cues, partial and unknown-connector warnings |
| High Line compare, (40.7431, −74.0062) to (40.7476, −74.0048) | Baseline 673.43 m (1 transfer); elevation-aware 654.28 m (0 transfers) |
| Brooklyn Bridge route, (40.7110, −74.0047) to (40.7097, −74.0008) | 514.66 m, 7 cues |
| Brooklyn Bridge compare, (40.6995, −73.9905) to (40.7010, −73.9870) | 452.57 m on both arms, 7 and 11 cues |

**Negative codes over live HTTP** (`test_four_negative_codes_over_http`). No response held a traceback:

| Case | Request | Result |
| --- | --- | --- |
| `invalid_request` | `mode: "walking"` | 422, `fields: ["mode"]` with the enum error |
| `outside_coverage` | Central Park | 404, reason `endpoints_do_not_share_site_coverage` |
| `no_snap` | Ground street with `origin_level: "elevated"` | 404, `unsnapped_endpoints: ["origin"]`, radius 150 m |
| `no_path` | Disconnected High Line endpoints, `standard_2d` | 404, reason `no_legal_path_between_snaps`, plus both snap diagnostics |

## 3. High Line showcase (M5-R05, M5-V08)

> "I would love to see the difference between a route taken on the High Line versus a route taken on the road at the same location."

**Same geometry, different elevation model (S1).**
- **Distance:** both arms walk the same 1,021.66 m, with `distance_delta_m` 0.00 and no transfers.
- **At West 19th Street (674.37 m):**

  | Model | Height (NAVD88) | Source |
  | --- | ---: | --- |
  | Structural walking surface | 11.309 m | `hl_w19_lidar_c17`, `structural_anchor` |
  | Bare-earth model | 1.715 m | Terrain cache |

  The difference is 9.594 m. Holding the path fixed isolates it.

**Different preferences from identical snaps (S2B).** Both arms share graph `88b520b2…` and identical snapping diagnostics.

| Arm | Distance | Deck share | Transfers | Profile coverage | Ascent / descent |
| --- | ---: | ---: | ---: | ---: | --- |
| Elevated | 1,021.34 m | 64.1% | 2 (West 18th entry +8.7 m; West 26th exit, height unknown, dated closure note) | 85.6% | *Incomplete* |
| Street | 738.57 m | 0% | 0 | 100.0% | 8.21 m / 5.63 m |

The page reads "Street route is 282.77 m shorter than Elevated route (−282.77 m)", the second-minus-first sign.

**Availability.** S2B is a valid route on the pinned static snapshot. Its West 26th note is the December 7 observation. The operator's chart uploaded 2026-12-18 lists those stairs without a closure ([limitations](remaining-limitations.md)), and no live status is claimed.

**Screenshots.** The live values equal those in `docs/screenshots/s1-high-line-held-geometry.png` and `s2b-high-line-vs-street.png`. No UI change was made, so they were not recaptured.

## 4. Twelve UI checks, automated over CDP (M5-R07)

The page ran at 1440×900 except for check 10. The server was on ephemeral port 127.0.0.1, with a full startup of about 24–31 s and a restart of about 14–16 s on this machine.

| # | Check | Automated method | Observed | Automated status |
| ---: | --- | --- | --- | --- |
| 1 | S1 hover at West 19th | The x pixel comes from `chart.scales.x.getPixelForValue(674.37)` plus the canvas position; a real CDP `mouseMoved`; then Chart.js's active tooltip is read | Tooltip: 674.37 m, walking surface 11.309 m, terrain 1.715 m, +9.594 m, `hl_w19_lidar_c17`; footer "Other arm at 674.37 m: 1.715 m (difference +9.594 m)"; segment 2 row selected | PASS |
| 2 | S2B synced maps | A real click on the left map's zoom-in, then a real 80×40 px drag on the left map | Markers A and B sit at the same pixels in both maps, within 1 px, before, after zoom and after drag | PASS |
| 3 | S2B overlay | Real clicks on the overlay toggle, on then off | One map shows both routes; the dual view returns; summaries unchanged; no hidden element rendered | PASS |
| 4 | S2B cues | Rendered cue lists | West 18th `vertical_entry` +8.7 m before the West 26th `vertical_exit` "Height change: Unknown"; closure text verbatim; no "28th" | PASS |
| 5 | S3 profile gap | Chart.js config and overlay intervals | `spanGaps` false; 110 null walking samples; unknown intervals [802.6, 1,278.2] and [1,282.3, 1,312.3] m cover the 971.18 m witness; terrain minimum −1.62 m; `beginAtZero` false | PASS |
| 6 | S5 lift details | Real clicks on the Lift badge's centre, its edge, and the elevator cue | All three open "Class elevator, Length 0 m, Grade N/A". `data-vertical-entry-action` is `elevator`; the cue shows "Height change: Unknown". Before the D2 fix, a centre click opened the Origin popup. | PASS |
| 7 | S5 linked views | Real clicks on the elevator row and the covered-deck row, then Escape | The elevator row opens the popup and sets chart band 2.24–2.24 m. The deck row draws the heavy map line and sets band 23.27–198.22 m. Escape clears the row, band, popup and line. | PASS |
| 8 | Rapid switching | S3, S2B, S6, S4A at 40 ms intervals | 4 requests; settled on S4A (59.96 m, `#scenario=S4A`), unchanged 3 s later | PASS |
| 9 | Backend stop and restart | S2B loaded; launcher stops uvicorn; S1 chosen; launcher restarts uvicorn on the same port; real click on Retry | Port closed. Error "Backend connection error (network_error)" with "Retry request"; charts, cues, summaries, segment rows and route markers all 0. After restart, Retry rendered S1 (1,021.66 m), with the error hidden. | PASS |
| 10 | Narrow viewport | 390×844 on S2B and S5 | Page width equals the viewport. Selector, Run, summary cards, charts and cues all fit within 390 px; nothing overflows and no hidden element renders. Before the D1 fix, the page was 397 px wide. | PASS |
| 11 | Keyboard only | Real Tab, ArrowDown, Enter, Space and Escape | Tab order runs skip link, diagnostics, scenario select, Run. ArrowDown switched S1 to S2A and computed it; Enter re-ran it (1 request); Space toggled the overlay on and off; focusing a segment row selected it; Escape cleared it. | PASS |
| 12 | Network and console | Every CDP request, response, console, exception and log event in all three phases | 204 requests in the main phase, all to the local port; no 404; no console error or exception. The only log entries are Chrome's `ERR_CONNECTION_REFUSED` for the request deliberately made while the server was down, repeated once when the next phase attached. | PASS |

The selectors are `test_ui_1_s1_hover_at_the_west_19th_witness` to `test_ui_12_network_and_console`, plus `test_legend_totals_match_the_api_class_breakdown`. They now assert the fixed behaviour:
- **Check 1:** the baseline tooltip says "Route elevation (terrain model)".
- **Check 5:** the page reports `color-scheme: only light`, and the chart's corner pixel is opaque white.
- **Check 6:** a centre click on the Lift badge opens the elevator details.
- **Check 10:** nothing overflows at 390 px.

### Findings and fixes

All five were fixed in one change under `app/static/`, which moved the Docker tree digest to `3c9608bb…`. That digest was re-verified live (see [the deployment record](m4-deployment.md)). The M4 screenshots in `docs/screenshots/` are historical M4 evidence and predate these fixes.

| ID | Source | Finding | Severity | Fix | Proof |
| --- | --- | --- | --- | --- | --- |
| D1 | Automated, check 10 | At 390 px the cue grid's `minmax(360px, 1fr)` column overflowed by 7 px, so the page scrolled sideways | P2 | `minmax(min(360px, 100%), 1fr)` in `styles.css` | Check 10: page width equals the viewport, nothing overflows |
| D2 | Automated, check 6 | On S5 the start marker A (2.24 m from the lift) covered the centre of the Lift badge, so a centre click opened the Origin popup | P2 | In `map.js` the badge is anchored up and to the right of the lift point and stacked above the endpoint markers, with a small dot marking the exact point | Check 6: the centre click lands on the badge and opens the elevator details; marker A stays visible |
| H1 | Human, 2026-12-21, S1 hover | On the baseline (terrain-model) arm the tooltip read "Walking surface: 1.715 m", but that value is terrain | P3 | In `elevation.js`, `terrain_dtm_v1` arms show "Route elevation (terrain model)" and no walking-surface line | Check 1 baseline tooltip |
| H2 | Human, 2026-12-21 | Under a forced dark theme, the "Unknown interval (not interpolated)" label and the legend lost contrast. The page has no dark theme of its own. | P3 | `color-scheme: only light` (CSS and meta tag); an opaque white chart background; a backed, darker interval label; explicit legend colour | Check 5 (`colorScheme`, white corner pixel). Headless Chrome with `WebContentsForceDark` renders the page light and legible. |
| H3 | Human, 2026-12-21, S1 | The legend showed 1,021.65 m by summing rounded segment lengths, while the route distance is 1,021.66 m | P3 | `legendEntries` in `jaunt-core.js` uses the API's `segment_class_breakdown_m`, the same totals as the summary cards | `test_legend_totals_match_the_api_class_breakdown` on all 8 presets |

## Human sign-off

These rows record what only a person can judge. The agent never fills this column.

**Your report from 2026-12-21, on the Docker container at `localhost:8000`:**
- **Check 1 (startup and diagnostics):** observed. Ready, manifest verified, both graph versions shown.
- **Check 2 (S1 hover):** observed with a physical mouse. 11.309 m against 1.715 m, +9.594 m, the correct footer.
- **Findings:** H1 to H3 above came from that pass.

| Item | What needs your eyes or hands | Automated status | Human sign-off |
| --- | --- | --- | --- |
| Visual layout quality (desktop and narrow width) | Spacing, typography, card alignment, chart readability and clipping on S1, S2B, S3, S5 and S6, including the D1 fix at narrow width and the H2 fix in a dark-mode browser | PASS | **PASS** (SaiKathiroli, 2026-12-21) |
| Real mouse hover and tooltip feel (S1 West 19th, S3 gap) | Smooth, legible tracking at 674.37 m, and a clear break over the S3 gap | PASS | **PASS** (SaiKathiroli, 2026-12-21) |
| Map sync, overlay and linked clicks (S2B, S5) | Panning and zooming the dual maps by hand, the overlay toggle, the S5 Lift badge after the D2 fix, and segment rows | PASS | **PASS** (SaiKathiroli, 2026-12-21) |
| Reviewer flow clarity (cues, warnings, recovery) | Whether a reviewer can read S2B's disclosures, S5's warnings and the Retry recovery without help | PASS | **PASS** (SaiKathiroli, 2026-12-21) |
| Final live pass on the Docker container | `docker compose up`, then S1, S2B, S3 and S5 with DevTools Network and Console clean (paired with M5-T04) | Paired with M5-T04 | **PASS** (SaiKathiroli, 2026-12-21) |

Human sign-off completed on 2026-12-21 against a rebuilt container (`docker compose up --build`). M5-V11 is **PASS**.
