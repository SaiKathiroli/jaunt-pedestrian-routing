# M4 handoff to Milestone 5

Milestone 4 delivers the offline reviewer interface, Docker packaging, and integrated API, browser and container verification. The M4 verdict and every number below come from [the M4 validation results](m4-validation-results.md), which `python -m pytest -q --write-m4-validation` regenerates from one live session.

Across the project, **M3-V03 stays CONDITIONAL**: the Brooklyn Bridge main span has no qualified walking-surface height (section 9).

## 1. Working integrated application

- **Backend:** FastAPI in `app/api/`. The served `app` loads the graphs and elevation assets on a background thread, so `/api/health` answers 503 `unchecked` and then 200 `ready`.
- **Interface:** same-origin, at `GET /`, with `/static/*` and `/api/*`. `app/static/` holds:
  - `jaunt-core.js`: pure helpers, also tested under Node;
  - `app.js`: the readiness state machine, `runRequest` and the clear hook;
  - the view modules: `map.js`, `elevation.js`, `segments.js`, `summaries.js`, `cues.js`, `provenance.js` and `errors.js`.
- **Libraries:** Leaflet 1.9.4 and Chart.js 4.4.9, vendored with their licenses and hashes, plus offline OSM map context.

| Task | Commit | Content |
| --- | --- | --- |
| M4-T01 | `9d64101` | Shell and readiness |
| M4-T02 | `bcb35dd` | Maps and presets |
| M4-T03 | `4b5320f` | Profiles, segments and summaries |
| M4-T04 | `efd7123` | Cues, provenance and failure handling |
| M4-T05 | `4c716d4` | Docker |
| M4-T06 | — | Integrated verification, this handoff |

## 2. Docker deployment evidence

[The deployment record](m4-deployment.md) holds the live results for DEP-01 to DEP-08, first at `4c716d4` and again after the M4-T06 stylesheet fix.

| Check | Result |
| --- | --- |
| Image | 433 MB, `python:3.11.9-slim-bookworm`, non-root `jaunt`, read-only root filesystem |
| Readiness | 503 at about 4 s, 200 at about 8–10 s, Docker `healthy` at 12 s |
| API | All 8 presets JSON-identical to in-process responses |
| Browser | 144 requests, all to `localhost:8000` |
| Offline | A `--network none` container answers all 8 presets |
| Restart | `stop`/`start` and `down`/`up --no-build` come back healthy |

The Docker tree digest binds that evidence to the exact build inputs, and a test fails if they change without a new live run.

## 3. Eight scenarios, API and interface

Observed live, over HTTP and in headless Chrome against the same server:

| Scenario | Result |
| --- | --- |
| S1 | Both arms 1,021.66 m, delta 0.00 m, identical-geometry note. At 674.37 m the held-geometry chart shows deck 11.309 m against terrain 1.715 m (9.594 m). |
| S2A | Both arms 784.19 m. Stairs `vertical_entry` at West 23rd Street, +8.2 m. |
| S2B | Elevated 1,021.34 m: 85.6% covered, *Incomplete* totals, 2 transfers (West 18th entry +8.7 m, West 26th exit with an unknown height and the closure note). Street 738.57 m: 100.0% covered, 8.21 m ascent and 5.63 m descent, 0 transfers. Headline "Street route is 282.77 m shorter than Elevated route (−282.77 m)". |
| S3 | Both arms 1,857.95 m. Terrain −1.62 m at 971.18 m. The walking line breaks over the Tier 4 span, `ascent_delta_m` is null and shown as unavailable, and the DUMBO stairs exit is −1.6 m. |
| S4A | Both arms 59.96 m, ground only, no transfers. |
| S4B | Both arms 266.41 m, ground only, no transfers. |
| S5 | 198.22 m. The West 14th Street lift is a `Point` with `grade_pct` null, one lift marker, and the elevator `vertical_entry` with "Height change: Unknown". Three warnings. |
| S6 | 2,372.93 m, step-free, no stairs. Tillary ramp exit −5.4 m. The Tier 4 span is a null gap. |

## 4. Deferred cue assertions

All five are closed, each checked on the HTTP response and on the rendered cue list. The rendered list must also equal the API list in order and exact text.

| Check | Fixture / arm | Result |
| --- | --- | --- |
| M4-C01 | S2A / `elevation_aware` | `vertical_entry` present. **PASS** |
| M4-C02 | S2B / `elevated` | `vertical_entry` then `vertical_exit`, closure text intact, no "28th". **PASS** |
| M4-C03 | S3 / `elevation_aware` | `vertical_exit` (DUMBO stairs). **PASS** |
| M4-C04 | S5 / `route` | `vertical_entry` (West 14th lift). **PASS** |
| M4-C05 | S5 / `route` | `vertical_entry_action` = `elevator`. **PASS** |

M4-C05 uses the G1 rule: the action is the `segment_class` of the first `vertical_entry` cue, never a separate field. The rendered list carries `data-vertical-entry-action="elevator"`.

## 5. Preserved M2 and M3 results

The plain suite passes in full. The session's evidence shows:

- 35 of 35 M2 assertions;
- 14 arms and 140 of 140 invariants;
- 5 of 5 pinned M3 profile assertions: 11.309, 1.715, −1.620, null, null;
- graph versions `88b520b2…` (high-line) and `4628016f…` (brooklyn-bridge).

The four M2 and M3 reports are byte-identical, and a test checks them against `HEAD`. The M4 writer reads them and never writes them.

## 6. Browser screenshots

All screenshots are real headless Chrome captures of the running application, 1440 px wide, full page.

| File | Shows |
| --- | --- |
| `docs/screenshots/s1-high-line-held-geometry.png` | Identical geometry, 0.00 m delta, deck against terrain on one chart |
| `docs/screenshots/s2b-high-line-vs-street.png` | Two maps and two charts, the street-shorter headline, the West 18th and West 26th cues |
| `docs/screenshots/s3-brooklyn-bridge-tier4-gap.png` | The amber unknown interval over the main span, −1.62 m terrain, the DUMBO stair exit |
| `docs/screenshots/s5-elevator-and-disclosures.png` | The lift marker and popup, the elevator row, three warning chips, the elevator cue |
| `docs/screenshots/mixed-arm-failure-handling.png` | Mixed-arm 200: the baseline intact, the `no_snap` arm inline, no delta |

![S1](screenshots/s1-high-line-held-geometry.png)
![S2B](screenshots/s2b-high-line-vs-street.png)
![S3](screenshots/s3-brooklyn-bridge-tier4-gap.png)
![S5](screenshots/s5-elevator-and-disclosures.png)
![Mixed arm](screenshots/mixed-arm-failure-handling.png)

## 7. Integration failures and fixes

| Task | Failure | Fix |
| --- | --- | --- |
| M4-T01 | The 503 loading state was never reachable, because uvicorn finishes the lifespan before it accepts connections. | Background loading in the served app. |
| M4-T02 | S3 was reported as different paths, because edge groupings differ by model. | Held geometry is detected on the flat edge list. |
| M4-T03 | The held-geometry tooltip could read an undefined arm. | Routes are keyed by the first and second arm. |
| M4-T04 | Retry always re-checked health. | It now re-sends the request, except for `graph_unavailable`. |
| M4-T04 | A cue-to-segment rounding gap of 0.01 m. | A 0.05 m tolerance. |
| M4-T04 | A forbidden `\|\| 0`. | Removed. |
| M4-T05 | The Compose file name, line endings, and proving that nothing is written at runtime. | `docker-compose.yml`, LF attributes, and a read-only root with tmpfs. |
| M4-T06 | The first screenshots showed the "Computing route…" box and empty dual-map panes still on screen, because component `display` rules beat the `hidden` attribute. | A global `[hidden]` rule. The audit now checks every preset for hidden elements that still render, and Docker was re-verified. |

## 8. Risk register

The repository has no fixed list of M4 risks. This register carries the M3 risks forward and adds those met in M4.

| Risk | Status | Next |
| --- | --- | --- |
| Brooklyn Bridge span 375157261 has no qualified walking height (Tier 4) | Open, high | M5 data acquisition and the change-control steps |
| West 14th lift lower landing height unknown (`layer=-1`) | Open, medium | Surveyed landing or indoor floor model |
| West 26th Street stairs temporary closure | Open, medium | Recheck operator access before every demo |
| Step-free results are static, not live | Open, disclosed | A live accessibility feed if one exists |
| West 19th Street witness 0.0145 m above its floor | Open, low | Keep the witness-independent kernel |
| CDN or tile dependency | Closed in M4 | Vendored assets; local-only requests observed |
| Stale views beside an error | Closed in M4 | Unified clear hook, verified in the browser |
| Mixed-arm crash or invented delta | Closed in M4 | Payload validation, null-diff headline |
| Healthy before ready | Closed in M4 | The healthcheck requires a 200 |
| Hidden elements still rendered | Closed in M4-T06 | `[hidden]` rule plus an audit check |

## 9. Brooklyn Bridge status: M3-V03 CONDITIONAL

The main promenade, way `375157261`, has no qualified walking-surface control. The USGS centreline points declare no datum, and the NOAA 2017 class 17 returns leave a void over the span.

The API returns null heights there, `profile_complete` false and `partial_elevation_profile`. The interface draws an amber uninterpolated interval, labels totals *Incomplete* and maxima *Max (known samples)*, and never states a height for the span.

Milestone 4 passes because it shows the gap honestly. The project-wide capability stays **CONDITIONAL** until qualified NAVD88 controls arrive. This is the first M5 data task.

## 10. Startup instructions and M5 scope

```sh
docker compose up --build
```

Open <http://localhost:8000>, and stop it with `docker compose down`. The [README](../README.md) has the four `curl` examples (health, scenarios, S5 route, S2B compare), all verified against the container.

M5 scope:

- end-to-end validation against the assignment;
- failure analysis and hardening;
- requirement traceability;
- the Brooklyn Bridge data follow-up;
- closing the personal vivas for M1 to M4, which are all still pending and are tracked apart from the technical gates.

## Exit viva

The developer's personal M4 viva is pending. Key points:

| # | Question | Key points |
| ---: | --- | --- |
| 1 | Why fetch presets rather than hardcode them? | `/api/scenarios` is the single source, carrying each preset's request and live `graph_version`. The page sends it verbatim. |
| 2 | How do the two comparison types differ? | `baseline_vs_elevation_aware` holds the path and compares models and cues. `elevated_vs_street` compares preferences from identical snaps (S2B). |
| 3 | Why do identical routes still prove value? | With the geometry fixed, only the model changes: 11.309 m deck against 1.715 m terrain, and −1.62 m against an honest null. |
| 4 | How is real network geometry drawn? | API GeoJSON `[lon, lat]` straight into `L.geoJSON`, snaps as `[lat, lon]` markers, and views linked by `segment_index`. |
| 5 | Why is S5 a point feature? | The lift has zero horizontal run: a `Point`, length 0, `grade_pct` null, and two profile samples at one distance. |
| 6 | What happens when elevations are unknown? | Null stays null, `spanGaps` is off, the interval is shaded, totals are *Incomplete*, and maxima are labelled as known samples. |
| 7 | How is a bounded estimate shown? | Only the `range_m` band, never a midpoint. |
| 8 | Why is site health not profile completeness? | `available` means the assets bound to the graph. Completeness is a per-route fact (`profile_complete`). |
| 9 | What if one comparison arm fails? | A 200 with the failed arm inline, `diff: null`, the working arm fully visible, and no delta. |
| 10 | Why package map libraries locally? | No CDN or tile failures, pinned versions, and proved offline with `--network none`. |
| 11 | What makes Docker startup reproducible? | Pinned base and constraints, bundled pinned data, `0.0.0.0:8000`, a read-only root, and a healthcheck that needs a 200. |
| 12 | How is the High Line request answered? | S2B: a real elevated route through audited connectors against the street route below, in maps, charts, summaries and cues. |
