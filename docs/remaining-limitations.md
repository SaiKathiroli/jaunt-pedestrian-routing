# Remaining limitations: access and connectors (M5-D05, M5-V03)

Reviewed 2026-12-21. Rating: **PASS**. Each connector is described by three separate facts, which must not be merged:

1. **Static topology:** is the connector mapped and routable in the pinned OSM extract?
2. **Elevation completeness:** are qualified NAVD88 walking-surface heights available across it?
3. **Live availability:** is it open and operating today? The pinned extracts cannot answer this.

M5-T01 changes no runtime file. Graphs, cues and the Docker tree digest are unchanged.

## West 26th Street stairs (S2B elevated exit)

| Fact | Status |
| --- | --- |
| Static topology | Resolved connector `high-line:stairs:469001908` in graph `88b520b2…`. S2B's elevated arm enters at West 18th (`261569305`) and leaves here. |
| Elevation completeness | The landing height is unknown, so the exit cue gives no height (`elevation_change_m` null). This contributes to S2B's 85.6% coverage. |
| Live availability | Not confirmed for any given day. See the operator evidence below. |

**Operator evidence, checked 2026-12-21.**

- **The operator's current chart:** Friends of the High Line, Visitor Info (`https://www.thehighline.org/visit/`).
  - **Source:** The "Park access & info" list is an image, `26_1110_Visit_AccessPoints_Phase2.png`, stored under the site's `uploads/2026/12/18` path.
  - **West 26th:** "26th St." with a stairs symbol and **no closure note**. West 20th Street is the same.
  - **Only closure:** "16th St. … Temporarily closed for reconstruction" (restrooms remain open).
  - **Lifts:** "14th St. (elevator access)" and "23rd St. (elevator access)", with no closure note.
- **Elevator status page:** `https://www.thehighline.org/elevator-status/` gives no per-location status. It says only that temporary closures may occur during maintenance.
- **The disclosure in the pinned data:** The audit note in `data/audit-high-line.json` reads "The December 7 access-chart check reported a temporary reconstruction closure." That check used a third-party visitor page (`welcome-in-new-york.com`), not the operator.

**Reading.** The operator's newer chart no longer lists a closure at West 26th Street, so the December 7 disclosure is a dated snapshot that now appears superseded. A chart listing is not a confirmation of live operation on a given day.

**Alternative exits in the pinned graph.** An in-memory experiment removed only the West 26th connector's 2 edges and re-ran S2B. No file changed.

| Connector | Status |
| --- | --- |
| West 23rd Street stairs `277945798` | Resolved |
| West 26th Street stairs `469001908` | Resolved |
| West 30th Street (`277945814`, `888552359`, lift `2823833584`, ramp `1203138824`) | Resolved |
| West 20th Street `261569307` | Unresolved |
| West 28th Street `277945809` | Unresolved: the sidewalk join recorded in M1 and M2 |
| West 30th Street Spur candidates | Unresolved |

Without West 26th, the elevated preference returns the street route (738.57 m, no connectors). The pinned graph has no verified alternative elevated exit for S2B.

**Decision for M5-T01.**

- **Keep:** the pinned graph and the cue text unchanged.
- **Why:** The closure note is part of the corridor audit, and `graph_version` hashes that audit. Rewording the note would change `88b520b2…`, unbind the terrain caches and structural anchors, and break every M2, M3 and M4 pin. That would be a full change-controlled rebuild, not a text fix.
- **In demos and the write-up:** present S2B as a pinned-snapshot route. Its West 26th note is a dated December 7 observation, the operator's chart (uploaded 2026-12-18) lists the stairs without a closure, and the route never claims the stairs are open now.
- **Before any live demo:** recheck the operator chart.
- **For any future update:** use a versioned audit, rebuilt graphs and re-bound assets, re-pinned M2, M3 and M4 expectations, and a new live Docker check.

## West 14th Street elevator (S5 entry)

| Fact | Status |
| --- | --- |
| Static topology | Elevator node `2823300832` joins the lower walkway and the deck at one node. It is the `Point` connector with zero length and `grade_pct` null. |
| Elevation completeness | The lower approach is a `layer=-1` passage. No authoritative height was found for its landing in the time-box (searches of the operator pages and public descriptions give no floor height), so `elevation_change_m` stays null, with `unknown_connector_cost`. No floor height is guessed. |
| Live availability | The operator chart lists "14th St. (elevator access)" with no closure note. The elevator status page gives no per-location status. A mapped lift is not live operation, so `step_free_data_limited` stays verbatim. |

## Release hardening (M5-T04)

These P2 items were reviewed and left unchanged:
- **Bridge data:** the Brooklyn Bridge Tier 4 gap, M3-V03 CONDITIONAL.
- **West 14th lift:** the landing height is unknown.
- **West 26th stairs:** the dated December 7 snapshot note.
- **Unread sources:** the LOC HAER NY-18 drawings and the NYS lidar directory returned 403 to automated fetches and stay NOT VERIFIED.
- **Timings:** startup, readiness and suite durations are measured on one Windows 11 machine with Docker Desktop and will differ elsewhere.

## Other carried limitations

| Item | Status |
| --- | --- |
| Brooklyn Bridge way `375157261` | Null walking heights, M3-V03 CONDITIONAL. See the [elevation follow-up](m5-elevation-followup.md). |
| West 16th Street stairs and lift | The operator chart marks them "Temporarily closed for reconstruction". The pinned audit already carries the operator's repair-closure notice for both. No preset uses them. |
| Step-free results | Static mapped connectivity, never live elevator or wheelchair status. |
| West 19th Street terrain witness | 0.0145 m above its 1.7 m floor. Monitored. |

## Pre-demo High Line access recheck (M6-T01, 2026-12-21)

**What was read.** The operator's visitor page (`https://www.thehighline.org/visit/`, HTTP 200) and its linked elevator-status page (`https://www.thehighline.org/elevator-status/`).

**Access chart.** The page's "Park access & info" list is the image `26_1110_Visit_AccessPoints_Phase2.png`, uploaded under `2026/12/18`. It is byte-identical to the copy read for M5-T01 (same SHA-256).

| Item | Operator status on 2026-12-21 |
| --- | --- |
| West 18th Street (S2B entry) | "18th St." with a stairs symbol; no closure note |
| West 26th Street (S2B exit) | "26th St." with a stairs symbol; no closure note |
| Restrictions | Only "16th St." is marked "Temporarily closed for reconstruction" (its restrooms remain open). The elevator-status page gives no per-location status, only that temporary closures may occur during maintenance. Winter hours, 1 December to 31 March: 7am to 8pm. |
| S2B for the demo | Appropriate, with the framing below |

**S2B framing for the demo.** S2B demonstrates routing on the pinned OSM snapshot (graph `88b520b2…`), which carries the dated December 7 closure note at West 26th Street. The operator's current chart lists those stairs without a closure. Live operation is a separate fact: the prototype is not a live closure-aware or elevator-status service. Recheck the chart again right before recording.

## Consolidated register at the M5 exit (M5-T05)

These limitations hold for release candidate `6dd9144` (Docker tree digest `7c1d6a9a…`).

| Limitation | Impact | Status |
| --- | --- | --- |
| Brooklyn Bridge main span, way `375157261` | About 455 m of null walking height. S3 coverage 72.8% and S6 78.7%, with *Incomplete* totals. The NYC DOT 2016 study was rejected (relative heights only). | M3-V03 and M5-V02 **CONDITIONAL** |
| West 26th Street stairs (S2B exit) | The pinned snapshot carries the dated December 7 closure note. The operator chart uploaded 2026-12-18 lists the stairs without a closure. Rewording the note would change graph `88b520b2…`, and without West 26th the elevated arm falls back to the 738.57 m street route. | Dated snapshot; recheck before the demo |
| West 14th Street lift `2823300832` | A valid `Point` connector. Its lower landing is `layer=-1`, so `elevation_change_m` and `grade_pct` stay null; the step-free caveats stay. | Disclosed |
| Other partial profiles | S2B's elevated arm is 85.6% covered and S5 93.8%. | Disclosed |
| Unresolved connectors | West 20th Street, the West 23rd Street lift, the West 28th Street sidewalk join and the West 34th Street spur stay blocked rather than guessed. | By design |
| NOAA bench mark BBBR 2 | −0.26 m on the linear Tillary ramp interval. A read-only P2 observation, not an anchor defect. BBBR 1 agrees to −0.03 m. | Recorded |
| Measured timings | 29 s cold build, `healthy` at 12 s, 433 MB image: measured on one Windows 11 machine with Docker Desktop. | Not a guarantee elsewhere |

## Open manual follow-ups for M6

None of these blocks the write-up.

1. **LOC HAER NY-18:** stays **NOT VERIFIED**. A browser attempt on 2026-12-21 reached catalogue record `ny1234` (one sheet, "Plan, elevation, detail at Manhattan tower"). The drawing page stopped at a Cloudflare human-verification check, so the sheet could not be read. See [the dated disposition](m5-elevation-followup.md#m6-manual-browser-attempt-m6-t01-2026-12-21).
2. **NYS lidar directory:** stays **NOT VERIFIED**. `gisdata.ny.gov/elevation/LIDAR/` returned 403 in a browser on 2026-12-21. The state catalogue showed no downloadable post-2017 coverage of the bridge: a 2025 NYCDEP Watershed collection is in progress, and the 2024 Long Island collection covers Nassau and Suffolk only.
3. **Operator chart:** rechecked on 2026-12-21 (above). Recheck it once more right before recording the demo.

If item 1 or 2 yields promenade controls convertible to NAVD88, that is a separate **Branch A** change-control task after M5:
1. a new versioned anchor asset bound to graph `4628016f…`;
2. S3 and S6 expectations re-pinned against the 45-assertion baseline;
3. the full suite;
4. a fresh live Docker run.
