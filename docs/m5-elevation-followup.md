# Brooklyn Bridge elevation follow-up (M5-D04, M5-V02)

**Question.** Can a qualified walking-surface height source close the Tier 4 gap on the main span, OSM way `375157261`?

**Starting state.**

| Item | Value |
| --- | --- |
| S3 profile coverage | 72.8% |
| S6 profile coverage | 78.7% |
| Unknown interval | About 455 m over the river span |
| Bare-earth terrain at midspan | −1.62 m |
| Qualified walking height at midspan | Unknown |

**Rule.** A source enters `structural-anchors.json` only if it passes all seven criteria:

1. surface identity;
2. position on way `375157261`;
3. NAVD88, or a documented conversion to it;
4. provenance;
5. enough controls to model the climb and descent;
6. tagged uncertainty;
7. offline reproducibility.

**Decision:** Branch B, no qualified evidence. The null interval, `partial_elevation_profile` and the *Incomplete* totals on S3 and S6 stay as they are, and **M3-V03 stays CONDITIONAL**.

**M5-V02: CONDITIONAL.** Every reachable source was searched and judged against the seven criteria. Two archival sources could not be reached by automated fetch, and are logged below as NOT VERIFIED rather than as absent.

## Sources checked in M3 (not repeated)

| Source | Reason it failed |
| --- | --- |
| NOAA 2017 NYC topobathy lidar, class 17 (Digital Coast 9306; the same collection as the city's NYC 2017 LiDAR) | Tiles hold no class 17 returns along most of the span |
| USGS 3DEP EPT `NY_NewYorkCity` | No declared vertical datum; unclassified returns mix promenade and girders |
| 135 ft and 127 ft clearances above mean high water | Underside clearances, not the walking surface |
| 18 ft roadway-to-promenade offset | Relative only |

## Sources checked on 2026-12-21

### 1. NYC DOT, "Brooklyn Bridge Promenade", August 2016 (39 pages)

- **Source:** `nyc.gov/html/dot/downloads/pdf/brooklyn-bridge-promenade.pdf`, read in full with `pdftotext`.
- **Contents:** Relative geometry only. The cross-section page says "the majority of the wood deck is 4' below girders except at the towers and tower ramps". Tower ramps rise "up to girder height", marked "Height Varies".
- **Criteria:**
  1. Surface identity: pass (promenade).
  2. Position: fail (no stationing or coordinates).
  3. Datum: fail (none).
  4. Provenance: pass.
  5. Crest and approaches: fail (no absolute heights).
  6. Uncertainty: fail.
  7. Reproducibility: fail.
- **Verdict:** Rejected.

### 2. NOAA CO-OPS bench mark sheet, station 8517847 "Brooklyn Bridge, East River" (published 2005-05-04)

- **Source:** `tidesandcurrents.noaa.gov/benchmarks/8517847.html`.
- **Marks on the promenade:** Two marks are set "in concrete pavement along the pedestrian promenade":

  | Mark | Location | Height above MLLW | NAVD88 |
  | --- | --- | ---: | ---: |
  | `851 7847 BBBR 1` | 61 m NW of the Cadman Plaza East steps | 24.327 m | ≈ 23.437 m |
  | `851 7847 BBBR 2` | 90 m SE of the same steps | 24.776 m | ≈ 23.886 m |

  The sheet states NAVD88 = 0.890 m above MLLW. Tidal epoch 1983–2001, from a two-month series. The sheet notes that its NAVD88 relationship may differ slightly from NGS values.
- **Criteria:**
  1. Surface identity: pass.
  2. Position: **fail for way `375157261`**. Both marks are on the Brooklyn land approach near Cadman Plaza East, not over the river, and positions are text offsets from the steps.
  3. Datum: pass (published conversion).
  4. Provenance: pass.
  5. Crest and approaches: **fail**. Two approach points, none on the span.
  6. Uncertainty: partial (bench-mark precision, but a short-series tidal relation).
  7. Reproducibility: pass.
- **Verdict:** Cannot close the Tier 4 gap.
- **New lead:** These are independent NAVD88 walking-surface points on the Brooklyn approach. They are a cross-check for the existing approach controls, assigned to M5-T02 data-quality verification. Locating them needs the Cadman Plaza East stair position on the pinned graph. No control is added from them in M5-T01.

### 3. Newer NYC lidar (after 2017)

- **Searched:** USGS 3DEP project listings, NOAA Digital Coast listings, and New York State GIS lidar listings.
- **Found:** Only the 2017 NYC topobathymetric collection, which is the one already rejected. NOAA hosts newer New York State collections for other regions (Lake Ontario, Hudson River, Long Island Sound) in NAVD88 GEOID18, and none covers the East River.
- **Not reached:** The state directory `gisdata.ny.gov/elevation/LIDAR/` returned HTTP 403 to automated fetch.
- **Verdict:** No qualifying collection found. **NOT VERIFIED** for a post-2017 NYC collection on the state server; needs a manual browser check.

### 4. HAER NY-18, Library of Congress (survey `ny1234`)

- **Found:** Search results show the survey photographs of the promenade. A third-party source register lists one measured drawing (plan, elevation and a detail at the Manhattan tower).
- **Not reached:** `loc.gov` returned HTTP 403 to automated fetch, so the sheet and its datum could not be read.
- **Verdict:** **NOT VERIFIED**; needs a manual browser check. A general elevation drawing would still need stationed numeric promenade grades and a stated datum to pass criteria 2, 3 and 5.

### 5. NYC DOT bridge condition reports and contract history

- **Found:** Search results show the promenade rehabilitation contracts (1983 Contract 2, 1988 Contract 3, 2001 Manhattan end) and the current Contract 7 tower and arch work. Neither the result snippets nor DOT's Brooklyn Bridge page show a profile or datum.
- **Not reached:** The contract drawings are held offline at NYC DOT and the NYC Municipal Archives.
- **Verdict:** **NOT VERIFIED** offline archive. Request the Contract 2 and 3 promenade drawings if M5 or M6 time allows.

## What stays true

- **Interface:** Way `375157261` keeps null walking heights. The interface draws the amber uninterpolated interval and labels totals *Incomplete*.
- **Other partial profiles:** Closing the bridge gap would not make every profile complete. S2B elevated stays at 85.6% (an unknown West 26th landing and High Line deck gaps), and S5 stays at 93.8% (the unknown West 14th lift landing).
- **Branch A procedure (for any later qualifying source):** a new versioned anchor asset bound to graph `4628016f…`; the existing gap logic kept; S3 and S6 expectations changed under change control against the 45-assertion baseline; the plain suite rerun; and a new live Docker check, since `data/` changes the Docker tree digest.
