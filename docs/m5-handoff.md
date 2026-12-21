# M5 handoff to Milestone 6

Milestone 5 closes as **CONDITIONAL PASS**: 14 of 15 gates PASS, M5-V02 CONDITIONAL, none FAIL. Brooklyn Bridge way `375157261` keeps null walking heights (M3-V03). The final report is [the M5 validation results](m5-validation-results.md), and the requirement map is [the traceability matrix](requirements-traceability.md).

## 1. Verified release candidate

| Item | Value |
| --- | --- |
| Runtime commit | `6dd9144fc0805ceb5ed93cee9942918570778709` |
| Cold Docker evidence commit | `0352abc` |
| Docker tree digest | `7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c` |
| Start | `docker compose up`, then <http://localhost:8000>; stop with `docker compose down` |
| Tests | The plain `python -m pytest -q` passes with 0 skipped and writes no file |
| Size at M5-T04 | 170 tracked files (49.82 MB); image 433 MB |
| Open defects | No P0 or P1 |

## 2. Milestone status

| Milestone | Exit |
| --- | --- |
| M1 | Technical exit: all twelve gates checked ([validation plan](validation-plan.md)) |
| M2 | Technical exit PASS ([report](m2-validation-results.md)) |
| M3 | CONDITIONAL PASS, M3-V03 ([report](m3-validation-results.md)) |
| M4 | PASS ([report](m4-validation-results.md)) |
| M5 | **CONDITIONAL PASS**: 14 of 15 PASS, M5-V02 CONDITIONAL, none FAIL |
| M6 | Ready to start: the demo recording, the one- to two-page write-up and the final personal viva |

## 3. Demo script (M6 recording)

Each step uses outputs verified in M5.

1. **Start-up.** Run `docker compose up` and show *Initializing…* turning into *Ready*. Open *Show diagnostics* for graphs `88b520b2…` and `4628016f…`. Nothing loads from outside the machine.
2. **API.** Run `curl -s http://localhost:8000/api/health`, or the S2B `curl` from the README, and show that the page reports the same numbers.
3. **S1, held geometry.** Both arms are 1,021.66 m. Hover at 674.37 m: deck 11.309 m against "Route elevation (terrain model): 1.715 m", a 9.594 m difference.
4. **S2B, High Line against the street.**
   - Elevated: 1,021.34 m, 2 transfers (West 18th entry +8.7 m, West 26th exit).
   - Street: 738.57 m, 0 transfers. The page reads "Street route is 282.77 m shorter".
   - Show the synced maps and the overlay toggle.
   - Say plainly that S2B is a pinned-snapshot route, and that the operator chart was checked on 2026-12-18.
5. **S3, Brooklyn Bridge.** 1,857.95 m. Point out:
   - the amber Tier 4 gap over `375157261` (no interpolation);
   - the −1.62 m bare-earth terrain;
   - the DUMBO stair exit at −1.6 m, which works because of the seven-way continuity fix.
6. **S5, the lift.**
   - The "⇅ Lift" badge beside the start marker: elevator, 0 m, grade N/A, "Height change: Unknown".
   - Click the elevator row to show the map, table and chart linked.
   - Read the three warnings.

## 4. Write-up source map (M6 document)

| Write-up section | Sources |
| --- | --- |
| Problem and assumptions | [Research §1](research.md#1-domain--vertical-pedestrian-routing-problem-analysis), [architecture §1](architecture.md#1-system-and-data-flow) |
| Research and trusted sources | [Research §2–3](research.md#2-openstreetmap-multi-level-pedestrian-data-model), [elevation methodology](elevation-methodology.md), [data audit](data-audit.md), [bridge follow-up](m5-elevation-followup.md) |
| Architecture and rejected alternatives | [Architecture](architecture.md), [ADR-01 to ADR-05](decisions/ADR-01.md) |
| High Line comparison evidence | [M5 audit §3](m5-e2e-and-ui-audit.md#3-high-line-showcase-m5-r05-m5-v08), `docs/screenshots/m5/s1-high-line-held-geometry.png`, `docs/screenshots/m5/s2b-high-line-vs-street.png` |
| Failure analysis | [Failure analysis](failure-analysis.md) (seven-way DUMBO defect; BBBR 1 −0.03 m corroboration), `docs/screenshots/m5/s3-brooklyn-bridge-tier4-gap.png` |
| Limitations and next steps | [Remaining limitations](remaining-limitations.md), [M5 report §8](m5-validation-results.md#8-gates-open-follow-ups-and-vivas) |
| Deployment and reproducibility | [Hardening and deployment](m5-hardening-and-deployment.md), [README](../README.md) |

The post-fix screenshots also include `docs/screenshots/m5/s5-elevator-and-disclosures.png` and `docs/screenshots/m5/s2b-narrow-390px.png`.

## 5. Open manual follow-ups (not blocking the write-up)

These are **NOT VERIFIED**. A browser attempt on 2026-12-21 was blocked (Cloudflare human verification on LOC; 403 on the NYS directory). The dated record is in [the bridge follow-up](m5-elevation-followup.md#m6-manual-browser-attempt-m6-t01-2026-12-21):

1. **LOC HAER NY-18:** open the record in a browser and look for stationed promenade elevations with a datum.
2. **NYS lidar directory:** open `gisdata.ny.gov/elevation/LIDAR/` and look for New York City lidar newer than 2017.
3. **Operator chart:** recheck `thehighline.org/visit/` right before recording the demo.

If item 1 or 2 yields promenade controls convertible to NAVD88, that is a separate **Branch A** change-control task after M5:
1. a new versioned anchor asset;
2. S3 and S6 re-pinned against the 45-assertion baseline;
3. the full suite;
4. a fresh live Docker run.

## 6. Personal viva ledger (tracked apart from the technical gates)

| Viva | Status |
| --- | --- |
| M1 | Pending personal practice |
| M2 | Pending personal practice |
| M3 (14 questions, [M3 handoff](m3-handoff.md#9-exit-viva)) | Pending personal practice |
| M4 (12 questions, [M4 handoff](m4-handoff.md#exit-viva)) | Pending personal practice |
| M5 (10 questions, below) | Pending personal practice |

### M5 viva

| # | Question | Key points |
| ---: | --- | --- |
| 1 | What are your strongest demonstrated results? | Offline NYC routing with 45 of 45 staged assertions and 140 of 140 invariants. Audited connectors: West 18th, 23rd and 26th, the West 14th lift, DUMBO, Tillary. S1: 11.309 m against 1.715 m on the same path. S2B: 1,021.34 m against 738.57 m, −282.77 m. |
| 2 | Which limitations of conventional routing did you actually observe? | A terrain-only model is blind to the deck (9.594 m at West 19th Street; −1.62 m under the bridge). Baseline cues are only start, turn and arrival, with no level-aware events. The claim is not that every 2D engine fails every route. |
| 3 | What meaningful defect did you find? | Seven untagged Brooklyn Bridge ways, including the chained `432550260` then `40534362`, defaulted to ground. S3 (DUMBO) and S6 (step-free) both returned `no_path`. |
| 4 | Why did it happen? | Missing OSM level tags met a default-to-ground rule and a strict vertical-separation audit, so the deck split into pieces that no legal route could join. |
| 5 | How did you fix it without unsafe connections? | Local bracketed continuity inference (`db8d419`), iterated to a fixed point (`0627878`). Tests show identical nodes, edges and adjacency; S4B stays all-ground; nothing is promoted on the High Line; a dead-end spur and a ground link stay ground. |
| 6 | Why is the Brooklyn Bridge profile still partial? | No source passes all seven criteria for way `375157261`. NOAA 2017 class 17 has a void there, the USGS points declare no datum, and the NYC DOT 2016 study is relative only. The NOAA bench marks BBBR 1 and 2 sit on the approach, where BBBR 1 corroborates the model to −0.03 m. LOC HAER NY-18 and the NYS lidar directory are NOT VERIFIED. |
| 7 | Why keep the gap null instead of interpolating? | Interpolating about 455 m of suspended deck would invent a height and ascent totals that nobody could defend. A broken line, `partial_elevation_profile` and *Incomplete* totals stay true. |
| 8 | How do you prove it is not hardcoded? | Live graph search over pinned extracts with OSM way and connector provenance. Four fresh non-preset requests. Four live negative codes. Executable in-memory experiments: continuity off, and West 26th removed. |
| 9 | How do you know a reviewer can run it? | A cold `docker compose up` from a clean `git archive` of `6dd9144`, with no cached app image. `healthy` at 12 s on port 8000; 16 of 16 identical to in-process; four README `curl`s and 162 browser requests all local; restarts recovered; `--network none`, read-only, uid 10001. |
| 10 | What would you build next for production? | Qualified bridge-deck controls through Branch A change control; live operator access and closure feeds kept apart from static topology; and a production engine adapter (Valhalla first, per ADR-01) carrying the surface, connector and profile data. |
