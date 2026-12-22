# Milestone 6 validation results

Milestone 6 verdict: **READY WITH DOCUMENTED LIMITATIONS**. All four mandatory deliverables are verified. The only conditional gate is the known Brooklyn Bridge elevation limitation (M6-V02). The verdict is computed in section 12.

## 1. Submission revision and validation date

The submission revision is the commit that adds this report. Its own hash is not written here, because a file cannot contain the hash of the commit that adds it. Every hash cited below exists before that commit.

| Item | Value |
| --- | --- |
| Validation dates | 2026-12-21; demo checks 2026-12-22 |
| Verified runtime commit | `6dd9144fc0805ceb5ed93cee9942918570778709` |
| Cold Docker evidence commit | `0352abc` |
| M5 close | `9cfae3d` |
| Clean-checkout audit (M6-T04) | `f366b32` (`f366b3220e7f17c0b114f33eef51794ede2b3eea`) |
| Public-access recheck recorded | `c5c20c3` |
| Demo link (M6-T03) | Added by the submission revision |
| Docker build-tree digest | `7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c`, unchanged since `6dd9144` |

## 2. Entry baseline and changes during M6

**Entry state.** M5 closed as **CONDITIONAL PASS** ([M5 results](m5-validation-results.md)):
- 14 gates PASS, 1 CONDITIONAL (M5-V02), 0 FAIL;
- 45 of 45 staged assertions and 140 of 140 route invariants;
- 16 of 16 container responses identical to the in-process service.

**What M6 changed.** No runtime, data or Docker input. `git diff 6dd9144` over `app`, `data`, `Dockerfile`, `docker-compose.yml`, `constraints.txt`, `.dockerignore` and `pyproject.toml` lists only `data/m5-validation-results.json`, the M5 report, which the digest excludes. The M6 commits changed:
- the README;
- the documents under `docs/`;
- the tests;
- `.gitattributes`. In `f366b32` it pins LF for `docs/m*-validation-results.md`, because a default Git for Windows clone checked those reports out with CRLF and broke their hashes. It is not a digest input.

**Historical evidence.** Unchanged:
- the M2–M4 reports, which still match the SHA-256 values in [the M5 baseline](m5-release-baseline.md);
- the M5 report, last changed in `9cfae3d`;
- the M4 screenshots, last changed in `f893b8a`;
- the M5 screenshots, last changed in `0352abc`.

## 3. Outstanding source checks 

Recorded in [the bridge follow-up](m5-elevation-followup.md) and [remaining limitations](remaining-limitations.md):

| Source | 2026-12-21 result | Status |
| --- | --- | --- |
| LOC HAER NY-18, record `ny1234` | The catalogue lists one sheet ("Plan, elevation, detail at Manhattan tower"); the drawing page stopped at a human-verification page, which was not bypassed | **NOT VERIFIED**, Branch B |
| NYS lidar directory, `gisdata.ny.gov/elevation/LIDAR/` | 403 in a real browser. The state catalogue lists the 2017 NYC collection and a 2025 NYCDEP Watershed collection in progress; the 2024 Long Island collection covers Nassau and Suffolk only | **NOT VERIFIED**, Branch B |
| High Line operator page, `thehighline.org/visit/` | West 18th and West 26th Street stairs without a closure note; 16th Street closed; winter hours 7am–8pm | Recorded as a dated check. The prototype uses a pinned snapshot and is not a live closure service |

Branch B stands: Brooklyn Bridge way `375157261` (about 455 m) keeps `null` walking heights. M6-V02 is **CONDITIONAL**.

## 4. Test results

Each count belongs to one run. They are not interchangeable.

| Run | Revision | Result |
| --- | --- | --- |
| Plain `python -m pytest -q` in a fresh clone, new Python 3.11.9 venv | `f366b32` | **407 passed, 0 skipped**; no files written |
| Plain `python -m pytest -q`, working copy with this report and its guards | Submission revision | **411 passed, 0 skipped**; no files written |
| M5 report-writer mode, `--write-m5-validation` (historical) | `9cfae3d` | 401 passed, 1 skipped: the writer skips the check of the report it regenerates |

Three failures were found along the way. All are fixed, and none touched runtime code.
- **Line endings:** the first clean-clone run (of `94e6718`) gave 406 passed and 1 failed. That was the line-ending defect fixed in `f366b32`.
- **Start-up test:** one full run during M6-T05, on a loaded machine, gave 410 passed and 1 failed: `test_startup_renders_initializing_then_ready`. The interface correctly showed its second start-up state, "Loading scenario presets…" (`LOADING_PRESETS` in `app/static/app.js`, same `pill-initializing` style), long enough to be sampled. The test accepted only "Initializing". It now accepts both documented start-up states and checks their style; the test alone passed 3 of 3 runs before the change.
- **Port-closed probe:** on 2026-12-22, one full run gave 410 passed and 1 failed: `test_ui_9_backend_stop_and_restart`, at `port_closed_after_stop`. Run alone, the test failed 2 of 5 times.
  - Cause: on Windows the venv `python.exe` is a launcher, and the real server is its child process. The child can still hold the socket a moment after the launcher has exited, and the audit probed the port only once, immediately.
  - Fix: `tests/m5_ui_audit.py` now polls the port for up to 5 s. A port still open after that still fails the test. After the change, the test passed 5 of 5 runs alone.

## 5. Clean checkout and Docker

Full record: [release audit](m6-release-audit.md).

- **Clean clone of `f366b32` (Windows):**
  - `pip install -e ".[dev]"` matched all 20 pins in `constraints.txt`.
  - `docker compose config` exited 0.
  - `docker compose up --build` built in about 45 s, and its first healthcheck passed 22 s after container start.
  - The README API examples returned 200 in bash, PowerShell 7 and PowerShell 5.1.
  - All 8 presets computed in a browser: 348 requests, all to `localhost:8000`, with 0 console or HTTP errors.
  - `docker compose down` left port 8000 free.
- **Anonymous HTTPS clone of `25ae973`:**
  - No credentials needed.
  - Runtime inputs and `.gitattributes` identical to `f366b32`.
  - `docker compose config` exited 0, and the six historical report hashes match.
- **Reused M5 evidence** ([deployment](m5-hardening-and-deployment.md)), valid because the digest is unchanged:
  - From a clean Docker state, `docker compose up` built and started in 29 s, returned 200 at 8 s and was Docker `healthy` at 12 s. Only the base image came from the local cache.
  - 16 of 16 responses matched the in-process service.
  - A `--network none` run reached 200 with no network interface other than loopback.

## 6. README, write-up and demo

| Deliverable | Check | Status |
| --- | --- | --- |
| `README.md` | 10 sections. Every command run as written from a clean clone, in three shells. Anonymous clone works. Section 10 links the write-up and the demo | PASS |
| `docs/engineering-writeup.pdf` | 2 pages (PDF page tree); 6 repository links return 200 anonymously; the raw download matches the committed file. The BBBR 1 and BBBR 2 results are both stated | PASS |
| Demo recording | <https://youtu.be/pmOz7Z-sAFY>, unlisted, 8 min 26 s. See below | PASS |

**Demo checks, 2026-12-22.**
- **Access**, checked without cookies: YouTube's oEmbed returns 200, and the watch page reports the video as unlisted (not private), playability `OK`, embeddable, 506 s long.
- **Description:** chapters and two corrections, both confirmed on the public page.
- **Content**, checked from 65 frames (one every 8 s) and a transcript of the audio:
  - the running app, and a live `POST /api/route` with its cues;
  - S1 (held geometry), S2B (the High Line against the street, with the West 18th and West 26th cues), S3 (the defect story and the shaded unknown interval) and S5 (the lift, "Height change: Unknown" and three warnings);
  - a closing summary.
- **Spoken slips:** two, both corrected in the description.
  - S1: the tooltip on screen is at 304.94 m (11.328 m against 3.357 m), while the narration gives the West 19th Street values (11.309 m against 1.715 m).
  - S2B: the narration names West 26th for the stairs up; the cue on screen correctly says West 18th.
- **Length:** 8:26, longer than the planned 4–5 minutes. The assignment asks for a short recording and sets no limit.

## 7. Assignment coverage

[Requirement traceability](requirements-traceability.md) maps all 20 items of the original email:

| Status | Count | Rows |
| --- | ---: | --- |
| PASS | 19 | — |
| CONDITIONAL | 1 | Row 7, elevation profiles (M3-V03) |
| FAIL | 0 | — |
| PENDING M6 | 0 | — |

## 8. M6 gates

| Gate | Status | Evidence |
| --- | --- | --- |
| M6-V01 Requirements mapped | **PASS** | All 20 items mapped with evidence (section 7) |
| M6-V02 Source checks dispositioned | **CONDITIONAL** | Both archival sources NOT VERIFIED; Branch B (section 3) |
| M6-V03 Release candidate preserved | **PASS** | No runtime diff; digest unchanged; historical reports intact (section 2) |
| M6-V04 Repository complete and accessible | **PASS** | Contents, hygiene and anonymous access pass; the demo link is in README section 10 ([release audit](m6-release-audit.md)) |
| M6-V05 Starts with `docker compose up` | **PASS** | Clean clone (section 5) |
| M6-V06 API reproducible | **PASS** | Three shells, clean clone (section 5) |
| M6-V07 Regression integrity | **PASS** | 407/0 in a clean clone; 411/0 on the submission revision (section 4) |
| M6-V08 README independently usable | **PASS** | Every step works as written from a clean clone; section 10 links the write-up and the demo |
| M6-V09 Engineering write-up | **PASS** | Section 6 |
| M6-V10 Demo recording | **PASS** | Unlisted, publicly playable without sign-in; content and narration checked (section 6) |
| M6-V11 Claims accurately represented | **PASS** | The four written surfaces, the demo narration and the email draft pass the 10-rule audit. The demo's two factual slips are corrected in its description (sections 6 and 9) |
| M6-V12 Submission package complete | **PASS** | All four deliverables are public and linked (section 10). The email is drafted outside the repository, for the author to send |

## 9. Claims audit and remaining limitations

**Claims audit (M6-R11), 2026-12-21.** Surfaces checked: `README.md`, `docs/engineering-writeup.html` (the PDF source), `docs/requirements-traceability.md` and `docs/remaining-limitations.md`. They were checked against these ten claims, none of which may be made:
1. all 2D routers fail;
2. ORS produced the baseline;
3. 100% accurate elevation;
4. the bridge profile is fully resolved;
5. real-time access awareness;
6. wheelchair access everywhere;
7. city-wide coverage;
8. production-ready;
9. all gates passed;
10. zero skips in every mode.

No surface makes any of them. The only match is the write-up's correct negation ("not live ORS output"). The key numbers agree on every surface that states them.

On 2026-12-22 the demo narration (from its transcript) and the email draft were checked against the same ten claims: neither makes any of them. The narration's two factual slips are listed in section 6.

Two wording fixes were made:
- the write-up's BBBR 2 clause now says that the 0.26 m gap is outside the simple ±10 m band and inside the combined uncertainty, as the failure analysis states;
- the README now attributes the M6 clean-clone count to its own run.

**Remaining limitations** ([full register](remaining-limitations.md)):
- way `375157261` keeps about 455 m of `null` walking height (S3 coverage 72.8%, S6 78.7%, *Incomplete* totals);
- LOC HAER NY-18 and the NYS lidar directory are NOT VERIFIED;
- the High Line access data is a pinned snapshot, checked against the operator page on 2026-12-21, not a live feed;
- the West 14th Street lift's lower landing height is unknown, and mapped step-free links are not a wheelchair guarantee;
- four connectors are left unresolved;
- BBBR 2 reads 0.26 m above the model on the inferred Tillary ramp, while BBBR 1 agrees within 0.03 m;
- coverage is two corridors;
- timings come from one Windows 11 host.

## 10. Deliverable locations

Anonymous checks returned 200 for the first three on 2026-12-21, and the demo was checked on 2026-12-22 (section 6):

| Deliverable | Location |
| --- | --- |
| Repository | https://github.com/SaiKathiroli/jaunt-pedestrian-routing |
| README | https://github.com/SaiKathiroli/jaunt-pedestrian-routing#readme |
| Engineering write-up | https://github.com/SaiKathiroli/jaunt-pedestrian-routing/blob/main/docs/engineering-writeup.pdf |
| Demo recording | https://youtu.be/pmOz7Z-sAFY |

## 11. Personal viva readiness

**M6-P01: NOT VERIFIED.** It is assessed separately in M6-T06, by the author, and it does not raise or lower any technical gate.

## 12. Verdict

The rules:
- **READY FOR SUBMISSION:** every mandatory check passes, with no conditional technical gate.
- **READY WITH DOCUMENTED LIMITATIONS:** every mandatory deliverable is verified and no mandatory gate is FAIL or NOT VERIFIED. Only the known structural-elevation limitation (M6-V02) stays CONDITIONAL.
- **NOT READY:** a mandatory deliverable is missing, reproducibility fails, or an essential check is FAIL or NOT VERIFIED.

**Verdict: READY WITH DOCUMENTED LIMITATIONS.**
- All four mandatory deliverables are verified: repository, README, demo and write-up.
- Eleven gates PASS, none FAIL, and none is NOT VERIFIED.
- The one CONDITIONAL gate is M6-V02: the Brooklyn Bridge main span keeps unknown walking heights under Branch B, and it is disclosed on every surface.

**Not part of this verdict:**
- sending the submission email, which the author does;
- the personal viva readiness (M6-P01, section 11).
