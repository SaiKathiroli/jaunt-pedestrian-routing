# Milestone 6 validation results

Milestone 6 verdict: **NOT READY**. Only one mandatory deliverable is missing: the demo recording (M6-T03). Every other mandatory check has run. The verdict is computed in section 12 and will be recomputed when the recording link is added.

## 1. Submission revision and validation date

The submission revision is the commit that adds this report. Its own hash is not written here, because a file cannot contain the hash of the commit that adds it. Every hash cited below exists before that commit.

| Item | Value |
| --- | --- |
| Validation date | 2026-12-21 |
| Verified runtime commit | `6dd9144fc0805ceb5ed93cee9942918570778709` |
| Cold Docker evidence commit | `0352abc` |
| M5 close | `9cfae3d` |
| Clean-checkout audit (M6-T04) | `f366b32` (`f366b3220e7f17c0b114f33eef51794ede2b3eea`) |
| Public-access recheck recorded | `c5c20c3` |
| Demo link commit (M6-T03) | Not made yet |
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

Two failures were found along the way. Both are fixed, and neither touched runtime code.
- **Line endings:** the first clean-clone run (of `94e6718`) gave 406 passed and 1 failed. That was the line-ending defect fixed in `f366b32`.
- **Start-up test:** one full run during M6-T05, on a loaded machine, gave 410 passed and 1 failed: `test_startup_renders_initializing_then_ready`. The interface correctly showed its second start-up state, "Loading scenario presets…" (`LOADING_PRESETS` in `app/static/app.js`, same `pill-initializing` style), long enough to be sampled. The test accepted only "Initializing". It now accepts both documented start-up states and checks their style; the test alone passed 3 of 3 runs before the change.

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
| `README.md` | 10 sections. Every command run as written from a clean clone, in three shells. Anonymous clone works. Demo slot still marked pending | Complete except the demo link |
| `docs/engineering-writeup.pdf` | 2 pages (PDF page tree); 6 repository links return 200 anonymously; the raw download matches the committed file. The BBBR 1 and BBBR 2 results are both stated | PASS |
| Demo recording | Not recorded yet | **NOT VERIFIED** |

## 7. Assignment coverage

[Requirement traceability](requirements-traceability.md) maps all 20 items of the original email:

| Status | Count | Rows |
| --- | ---: | --- |
| PASS | 17 | — |
| CONDITIONAL | 1 | Row 7, elevation profiles (M3-V03) |
| FAIL | 0 | — |
| PENDING M6 | 2 | Rows 18 (README) and 19 (demo) |

Rows 18 and 19 both wait only for the demo link.

## 8. M6 gates

| Gate | Status | Evidence |
| --- | --- | --- |
| M6-V01 Requirements mapped | **PASS** | All 20 items mapped with evidence (section 7) |
| M6-V02 Source checks dispositioned | **CONDITIONAL** | Both archival sources NOT VERIFIED; Branch B (section 3) |
| M6-V03 Release candidate preserved | **PASS** | No runtime diff; digest unchanged; historical reports intact (section 2) |
| M6-V04 Repository complete and accessible | **CONDITIONAL** | Contents, hygiene and anonymous access pass. Item 15, the demo link, is missing |
| M6-V05 Starts with `docker compose up` | **PASS** | Clean clone (section 5) |
| M6-V06 API reproducible | **PASS** | Three shells, clean clone (section 5) |
| M6-V07 Regression integrity | **PASS** | 407/0 in a clean clone; 411/0 on the submission revision (section 4) |
| M6-V08 README independently usable | **NOT VERIFIED** | Every step works as written; the demo link is missing |
| M6-V09 Engineering write-up | **PASS** | Section 6 |
| M6-V10 Demo recording | **NOT VERIFIED** | Not recorded |
| M6-V11 Claims accurately represented | **CONDITIONAL** | The four written surfaces pass the 10-rule audit (section 9). The demo narration, captions and email cannot be audited until they exist in final form |
| M6-V12 Submission package complete | **NOT VERIFIED** | The demo URL is missing. The email is drafted outside the repository and not sent |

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

Anonymous checks on 2026-12-21 returned 200 for the first three:

| Deliverable | Location |
| --- | --- |
| Repository | https://github.com/SaiKathiroli/jaunt-pedestrian-routing |
| README | https://github.com/SaiKathiroli/jaunt-pedestrian-routing#readme |
| Engineering write-up | https://github.com/SaiKathiroli/jaunt-pedestrian-routing/blob/main/docs/engineering-writeup.pdf |
| Demo recording | Not yet available (M6-T03) |

## 11. Personal viva readiness

**M6-P01: NOT VERIFIED.** It is assessed separately in M6-T06, by the author, and it does not raise or lower any technical gate.

## 12. Verdict

The rules:
- **READY FOR SUBMISSION:** every mandatory check passes, with no conditional technical gate.
- **READY WITH DOCUMENTED LIMITATIONS:** every mandatory deliverable is verified and no mandatory gate is FAIL or NOT VERIFIED. Only the known structural-elevation limitation (M6-V02) stays CONDITIONAL.
- **NOT READY:** a mandatory deliverable is missing, reproducibility fails, or an essential check is FAIL or NOT VERIFIED.

**Verdict: NOT READY.** The demo recording, a mandatory deliverable, does not exist yet. So M6-V08, M6-V10 and M6-V12 are NOT VERIFIED, and M6-V04 and M6-V11 are CONDITIONAL on it.

**What changes it.** Once the recording is made and checked in a logged-out browser:
1. add its link to README section 10;
2. close traceability rows 18 and 19;
3. audit the narration and the email against the same ten claims;
4. recompute these gates and the verdict.

No other open item blocks submission.
