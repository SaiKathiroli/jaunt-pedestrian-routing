# Elevation data sources and walking-surface height methodology

The prototype needs elevations along the surfaces a pedestrian actually traverses. Sample USGS terrain for verified ground paths, use structural evidence for elevated paths, and model height changes on the connectors that join them. The committed twelve-point USGS capture proves that terrain data can be acquired for both NYC corridors. It is a feasibility sample. A route-wide elevation cache and profile generator belong to M3. The M3 terrain caches and structural anchors are described in §6. [Elevation samples](../data/elevation-samples.json)

## 1. Terrain, surface and walking height

| Representation | What it measures | Consequence for routing |
| --- | --- | --- |
| Bare-earth terrain model (DTM) | Ground and the product's treatment of water or underwater terrain. USGS guidance removes bridge decks and models the surface underneath. | Useful for at-grade paths. A sample on the projected bridge alignment can return a water or underwater terrain cell. |
| Digital surface model (DSM) | A gridded upper surface derived from returns off vegetation, structures and other features. A classified point cloud retains individual returns and their classes for further selection. | A High Line canopy or overhead structure and a Brooklyn Bridge tower, cable or girder can mask the walking surface. |
| Walking-surface model | Height of the sidewalk, deck, ramp, stair or lift landing selected by the route, in a stated vertical datum. | Two edges at the same horizontal position can require different heights. Surface identity comes from the audited graph and structural evidence. |

[USGS lidar surface treatments](https://www.usgs.gov/ngp-standards-and-specifications/lidar-base-specification-digital-elevation-model-surface), [NYC highest-hit DSM metadata](https://github.com/CityOfNewYork/nyc-geo-metadata/blob/main/Metadata/Metadata_HighestHitDigitalSurfaceModel.md), [Corridor topology audits](data-audit.md)

## 2. Source comparison

| Source | Surface and resolution | Coverage | Vertical reference and accuracy | Access and use |
| --- | --- | --- | --- | --- |
| NASA SRTM / CGIAR SRTM | Radar-derived elevations at 1 arc-second (about 30 m) for NASA SRTM and 3 arc-seconds (about 90 m) for the CGIAR product. Returns can reflect buildings or canopy. | The SRTM flown area spans roughly 60° N to 56° S. | EGM96 orthometric metres. The mission specified 16 m absolute vertical error at 90% confidence. This is a mission-wide specification. | Public tiles. Suitable for a coarse comparison. Both grids are too coarse to isolate either walking deck. [USGS SRTM archive](https://www.usgs.gov/centers/eros/science/usgs-eros-archive-digital-elevation-shuttle-radar-topography-mission-srtm), [USGS SRTM datum and accuracy](https://pubs.usgs.gov/of/2011/1127/srtm.html), [CGIAR product description](https://developers.google.com/earth-engine/datasets/catalog/CGIAR_SRTM90_V4) |
| USGS 3DEP bare-earth DEM via EPQS | Best available grid through a point endpoint, including 1 m where available and coarser grids elsewhere. All twelve NYC responses here report 1 m. | U.S. coverage varies by product, with a seamless 1/3 arc-second grid and partial 1 m coverage in the conterminous U.S. | Typically NAVD88 for the U.S. mainland. EPQS reports about 0.53 m aggregate RMSE with location-dependent error. Its point response does not name the vertical datum or provide per-point accuracy. | Public JSON service for small samples and versioned raster downloads for reproducible bulk extraction. Selected for ground evaluation. [USGS EPQS accuracy](https://www.usgs.gov/faqs/how-accurate-are-elevations-generated-elevation-point-query-service-national-map), [USGS DEM datums and coverage](https://www.usgs.gov/faqs/what-projection-horizontal-datum-vertical-datum-and-resolution-a-usgs-digital-elevation-model) |
| NYC 2017 topobathymetric lidar | 1 U.S. survey foot (about 0.305 m) bare-earth and highest-hit rasters, plus classified lidar points. | All five NYC boroughs and a project buffer. The survey ran May–July 2017. | City DEM/DSM products use NAVD88 (Geoid12B) in U.S. survey feet. NOAA distribution and customization can change vertical reference and units. The reported 0.074 m non-vegetated vertical accuracy at 95% describes ground checks, with no deck-specific error bound. | Request only local tiles. Terrain grids omit structures. For elevated paths, filter point returns to the pedestrian surface, excluding vegetation, overhead structures and adjacent vehicle decks. [NYC lidar report](https://gis.ny.gov/system/files/documents/2023/04/new_york_city_2017_topobathymetric_lidar_report_final.pdf#page=6), [NOAA DEM](https://www.fisheries.noaa.gov/inport/item/64732), [NOAA point cloud and accuracy](https://www.fisheries.noaa.gov/inport/item/64728) |
| OSM `ele`, `incline`, `step_count` | Point heights, segment grade and stair counts at mapper-defined locations. | Global, with sparse and uneven coverage. The mapped High Line and Brooklyn Bridge decks in these extracts have no `ele`. | `ele` nominally uses EGM96 in metres. Tag accuracy and the feature measured are often unknown. | Already in the extracts. Treat supported tags as observations with provenance and check reference, direction and plausibility. `layer` is ordinal. [OSM elevation](https://wiki.openstreetmap.org/wiki/Key:ele), [OSM incline](https://wiki.openstreetmap.org/wiki/Key:incline), [Audit findings](data-audit.md#a5--data-limitations-for-the-routing-prototype) |
| Engineering surveys, drawings and published dimensions | Surface-specific spot elevations, longitudinal controls or relative separations where supported. | Site-specific. | Varies by source. A roadway-to-promenade offset, a clearance above mean high water and a NAVD88 walking elevation have different reference surfaces. | Read source labels and match the station, surface and epoch. Select documented or field-checked walking anchors for the structural model. [NYC High Line planning record](https://www.nyc.gov/assets/planning/download/pdf/plans/west-chelsea/wc_chap07_historicresources_feis.pdf#page=9), [NYC DOT bridge facts](https://www.nyc.gov/html/dot/html/infrastructure/brooklyn-bridge.shtml), [NYC DOT clearance survey drawing](https://sandyhookpilots.com/files/chartupdate/files/Bridge%20Information/Brooklyn_Looking%20South.pdf) |

## 3. Structural controls for the NYC sites

### High Line

NYC Planning described the historic West Chelsea viaduct deck as approximately **30 ft (9.1 m) above street level**. The consultant who helped prepare the operations plan for Sections 1 and 2 described **20–30 ft (6.1–9.1 m)** above street level. The latter gives a documented corridor-scale offset range for the older viaduct. It does not provide each crossing's measured rise. At West 19th Street, adding that approximate offset interval to the **2.18 m** underlying terrain sample gives an illustrative **8.3–11.3 m** walking-height range, with further terrain and reference uncertainty. Its roughly 1.5 m half-range reflects the published span of offsets. It is not a confidence interval. [NYC Planning West Chelsea historic resources](https://www.nyc.gov/assets/planning/download/pdf/plans/west-chelsea/wc_chap07_historicresources_feis.pdf#page=9), [Operations plan consultant](https://etmassociatesllc.com/psm/high-line/), [West 19th Street crossing](data-audit.md#a2--crossings-and-the-west-19th-street-comparison)

Near West 34th Street, the environmental study describes the former alignment descending after West 33rd Street. The OSM audit verifies a street-side link at the north gate and EPQS gives its street-side sample as **5.17 m**. Treat this as a local street anchor where the at-grade connection is confirmed. The approach geometry and the evidence for the older viaduct do not support a fixed linear taper beginning at West 30th or the same offset on the Moynihan Connector. [Hudson Yards historic resources and ramp description](https://www.nyc.gov/assets/planning/download/pdf/plans/hudson-yards/hy_chap9_t_fgeis_final.pdf#page=24), [Rail Yard access trace](data-audit-high-line-evidence.md#access-traces)

### Brooklyn Bridge

| Evidence location or feature | Published or observed quantity | Modeling use |
| --- | --- | --- |
| Centre Street and Tillary/Adams street-side anchors | **11.95 m** and **18.91 m** from EPQS. EPQS at the mapped Tillary ramp foot returns **18.68 m**. | Ground controls for the approaches. The street-side kerb and ramp foot are different graph locations. [Portal traces](data-audit-brooklyn-bridge-evidence.md#access-traces) |
| Washington and Prospect streets, DUMBO | **16.45 m** at the street anchor. At the projected upper stair junction EPQS returns **20.74 m**. | Use the street-side value as terrain evidence. The upper junction needs a separate deck elevation. The difference between the two EPQS samples does not measure stair rise. [DUMBO stair trace](data-audit-brooklyn-bridge-evidence.md#access-traces) |
| Promenade cross-section | The City Council and Van Alen solicitation places the promenade **18 ft (5.49 m) above the roadway**. NYC DOT also records changes relative to the girders near the towers and tower ramps. | Relative vertical control for a compatible roadway section. Applying the offset to an absolute walking profile requires a roadway **surface** height at a matching station and known local cross-section. [2020 solicitation, p. 7](https://architexturez.net/system/files/Reimagining-Brooklyn-Bridge-Solicitation.pdf#page=7), [NYC DOT promenade cross-section, p. 26](https://www.nyc.gov/html/dot/downloads/pdf/brooklyn-bridge-promenade.pdf#page=26) |
| Main-span clearance | NYC DOT gives **135 ft (41.15 m)** at center. NOAA's Coast Pilot reports **127 ft (38.71 m)**, referenced to mean high water in the NTSB record. The June 2003 NYC DOT drawing defines its clearances to floorbeam bottoms or light-support brackets under stated load and temperature conditions. | Clearance constrains the underside geometry. The two published values have distinct reference conditions and do not define an uncertainty band for the walking deck. [NYC DOT bridge facts](https://www.nyc.gov/html/dot/html/infrastructure/brooklyn-bridge.shtml), [Coast Pilot, chapter 9](https://nauticalcharts.noaa.gov/publications/coast-pilot/files/cp2/CPB2_WEB.pdf#page=338), [NTSB clearance reference](https://www.ntsb.gov/investigations/Pages/dca25mm039.aspx), [NYC DOT 2003 clearances](https://sandyhookpilots.com/files/chartupdate/files/Bridge%20Information/Brooklyn_Looking%20South.pdf) |

The portal values and published relative dimensions provide structural constraints. The 2017 lidar spot check below gives a candidate height near the upper DUMBO landing. The promenade heights at the towers and crown remain unresolved. Adding the roadway offset to the charted clearance would combine different physical surfaces. A promenade survey or ground-checked lidar profile would supply the missing controls. NYC DOT confirms that the elevated span descends inland to ground on both shores. [NYC DOT bridge profile description](https://www.nyc.gov/html/dot/html/infrastructure/brooklyn-bridge.shtml)

### Classified lidar spot checks

The four site checks used a small subset of the NOAA 2017 point cloud. The sampled COPC headers identify NAD83 (2011) UTM zone 18N (EPSG:6347) horizontally and NAVD88 metres (EPSG:5703) vertically. To reproduce the statistics, query each named tile around the projected witness below and retain points within a **1.25 m horizontal radius** with LAS class 17. Compute the median and observed range of their stored heights. The centres are approximate projections of OSM geometry. The resulting ranges describe return spread, with no claim about absolute survey accuracy or changes since 2017. [NOAA point-cloud metadata](https://www.fisheries.noaa.gov/inport/item/64728), [NOAA NAVD88 tile index](https://noaa-nos-coastal-lidar-pds.s3.amazonaws.com/laz/geoid18/9306/index.html)

| Witness | Projected centre (easting, northing) | NOAA tile | Class 17 points | Median and observed range (m NAVD88) |
| --- | --- | --- | ---: | --- |
| High Line, West 19th Street | 583880.923, 4510973.514 | `20170504_980210.copc.laz` | 137 | **11.31**, 11.28–11.43 |
| High Line, West 23rd Street | 584026.770, 4511250.643 | `20170504_982210.copc.laz` | 105 | **10.92**, 10.89–10.97 |
| Brooklyn Bridge, upper DUMBO stair junction | 585327.047, 4506019.639 | `20170504_985192.copc.laz` | 87 | **22.32**, 22.24–22.36 |
| Brooklyn Bridge, near midspan | 584727.686, 4506627.506 | `20170504_985195.copc.laz` | 0 | Unresolved. The indexed tile returned no points of any class within 5 m. |

At West 19th Street, the class 17 cluster is about **9.1 m above the EPQS terrain sample** and falls within the published height range. The DUMBO cluster is a local deck candidate. At a wider 2.5 m radius it mixes with a second class 17 band at **23.42–23.49 m**, which illustrates why classification alone cannot identify the correct path or certify the stair rise. Keep both observations tied to their locations and confirm the surface assignment before using them in route grades. [West 19th Street OSM evidence](data-audit.md#a2--crossings-and-the-west-19th-street-comparison), [DUMBO approach evidence](data-audit-brooklyn-bridge-evidence.md#access-traces)

## 4. Three-case walking-surface model

1. **Verified ground-level path.** Sample the 3DEP ground raster at the walkable edge, using its documented interpolation. A surface path under a bridge can still use terrain. A tunnel floor or a covered passage on another level needs its own evidence. Index samples by surface-aware edge identity and along-edge position so two stacked edges can keep different elevations. Build the cache offline from pinned raster versions or captured points and serve it from local assets.
2. **Elevated path or bridge.** For a viaduct with compatible local ground and documented relative controls, use `deck_z(s) = local_ground_z(s) + measured_offset(s)`. Where deck controls have absolute elevation, place them along structural chainage `s` in metres and interpolate within the supported interval. For a well-sampled main span, use shape-preserving piecewise interpolation through source-backed approach and interior anchors. Piecewise linear interpolation is a conservative option between sparse compatible anchors. Mark grades or intervals unknown when the profile lacks controls, including a missing interior crest. Sample the same horizontal route positions against raw 3DEP for a terrain-only comparison. The same-position comparison isolates elevation-source effects from route-choice effects.
3. **Vertical connector.** Take lower and upper heights from the verified linked surfaces. For a simple ramp or staircase lacking interior controls, use `z(t) = z_lower + t × (z_upper − z_lower)`, with `t` the fraction of horizontal connector length. Preserve measured intermediate landings when present. The result describes average grade along the connector. For a point lift, keep separate landing states at the same horizontal position, record the signed elevation change, and return null grade. Count a known lift delta in ascent or descent. A missing landing or height leaves the corresponding transfer or delta unresolved.

### 4.1 Units, datum and uncertainty

Use metres for distance, elevation and ascent or descent. Signed grade in travel direction is `100 × Δz / horizontal_distance_m` over a nonzero run. Store NAVD88 as the target height datum for the NYC model, with source datum, units, structure station, surface, source date, method and any bounded interval retained per observation. The requests use longitude and latitude in EPSG:4326. That is a horizontal coordinate reference and does not define a vertical datum. Verify the source tile metadata before fusing the captured terrain with surveyed controls. [USGS datum guidance](https://www.usgs.gov/faqs/what-projection-horizontal-datum-vertical-datum-and-resolution-a-usgs-digital-elevation-model)

Convert EGM96, ellipsoid or local datums through an appropriate published transform before combining them with NAVD88. At NOAA station 8518750, The Battery, MHW is 4.73 ft above MLLW and NAVD88 zero is 2.77 ft above MLLW for the reported epoch. MHW at that station is therefore about **+0.60 m in NAVD88**. The station example gives neither the exact adjustment at the Brooklyn Bridge nor the reference for the historic figures. Use location and epoch-specific control and carry the transformation uncertainty. Do not absorb a systematic reference shift into a guessed ±2–2.5 m deck error. [NOAA station datums](https://www.tidesandcurrents.noaa.gov/datums.html?id=8518750), [NOAA datum reference guidance](https://www.tidesandcurrents.noaa.gov/publications/tech_rpt_57.pdf#page=30)

Carry source accuracy where it applies and a separate term or range for surface identification, relative offsets and interpolation. Leave uncertainty unquantified when evidence cannot bound it. For ascent and descent, start with an adjustable 0.3 m hysteresis on continuous ground segments to suppress small reversals, then check sensitivity on the validation routes. Apply it without moving anchored heights, merging different surfaces, smoothing across a connector, or bridging a missing interval. Compute totals for known profile pieces and mark partial coverage explicitly.

### 4.2 Fallback hierarchy for missing heights

1. **Verified structure survey or filtered lidar.** Use elevations of the correct pedestrian surface with compatible datum and documented spatial support. Corroborate lidar classification with alignment, clear returns and at least one independent check.
2. **Corroborated OSM `ele`.** Use plausible values only where the tagged feature is the intended walking surface and the vertical reference can be reconciled. A ground elevation on a building node supplies no deck anchor.
3. **Connector estimate.** Combine a known landing with a surveyed riser height and a verified riser count, or use horizontal run times a signed numerical grade when the tag describes the section grade. `incline=up` supplies direction only. An assumed riser height is a scenario parameter, with any supported range propagated to the inferred delta.
4. **Local constraint or unknown.** A documented local clearance together with a compatible cross-section can bound a deck height. Expose such a bound as an estimate. When those controls are absent, retain the known relative stack and report absolute height, grade and derived audio quantities as unknown. Multiplying OSM `layer` by a fixed number of metres has no physical basis. [OSM layer semantics](https://wiki.openstreetmap.org/wiki/Key:layer)

## 5. Live USGS acquisition check

Run `python scripts/verify_elevation_sources.py` from the repository root. The script uses the standard library, derives coordinate witnesses from the pinned OSM and site audits, and replaces the sample artifact only after all requests return usable data. Each row records the request URL, full EPQS response, raster identifier, grid resolution and source acquisition date when supplied. The December 20, 2026 capture uses three raster IDs. EPQS reports source acquisition dates in 2014 and 2025. The file can be read offline. Re-running the command captures the live service and can produce updated values. [USGS EPQS](https://apps.nationalmap.gov/epqs/), [Committed capture](../data/elevation-samples.json)

| Sample | EPQS terrain (m) | Grid (m) |
| --- | ---: | ---: |
| High Line, Gansevoort Street stair approach | 3.11 | 1 |
| High Line, West 19th Street under the viaduct | 2.18 | 1 |
| High Line, West 23rd Street under the viaduct | 3.02 | 1 |
| High Line, West 30th Street under the park | 4.26 | 1 |
| High Line, West 34th Street outside the northern gate | 5.17 | 1 |
| Brooklyn Bridge, Centre Street sidewalk | 11.95 | 1 |
| Brooklyn Bridge, Pearl Street under the approach | 7.21 | 1 |
| Brooklyn Bridge, near midspan over the East River | −1.62 | 1 |
| Brooklyn Bridge, DUMBO street anchor | 16.45 | 1 |
| Brooklyn Bridge, projected upper DUMBO stair junction | 20.74 | 1 |
| Brooklyn Bridge, Tillary and Adams street-side kerb | 18.91 | 1 |
| Brooklyn Bridge, Tillary ramp foot | 18.68 | 1 |

At West 19th Street the query samples the terrain at the crossing, and the park is a separate, elevated path. Near bridge midspan the negative result is a DEM cell along the projected alignment. EPQS does not identify the cell's water-surface or bathymetric treatment in its point response. Retain the original value and exclude it from structural crest inference. [USGS EPQS source behavior](https://www.usgs.gov/faqs/how-accurate-are-elevations-generated-elevation-point-query-service-national-map), [Audited West 19th Street topology](data-audit.md#a2--crossings-and-the-west-19th-street-comparison)

## 6. M3 offline elevation assets

M3-T02 builds three committed, offline assets with `scripts/prepare_elevation_data.py`. Raw DEM and lidar files go to a download cache outside the repository (`--cache-dir`, default `../m3-elevation-sources`), and `.gitignore` rejects GeoTIFF, LAZ, NPZ and GeoPackage files. Each asset records its source URLs and SHA-256 hashes and is bound to the M2 graph version and OSM snapshot of its site. Adding these assets leaves both graph versions unchanged. [Terrain caches](../data/terrain-cache-high-line.json), [Coverage report](../data/terrain-cache-report.json), [Structural anchors](../data/structural-anchors.json)

```
pip install -e ".[elevation-prep]"
python scripts/prepare_elevation_data.py terrain
python scripts/prepare_elevation_data.py anchors
```

### 6.1 Bare-earth terrain caches

| Item | Value |
| --- | --- |
| Source tier | USGS 3DEP standard 1 m bare-earth DEM, project `NY_CMPG_2013`. This is the highest-priority source in §2. |
| Tiles | `USGS_one_meter_x58y451_NY_CMPG_2013.tif` (`212a8b14…f1173d1aaa`) and `USGS_one_meter_x58y452_NY_CMPG_2013.tif` (`5d7d24e5…a34950fb8`) |
| Native raster | 1 m cells, float32, EPSG:26918 (NAD83 / UTM 18N). The GeoTIFF carries no vertical CRS. |
| Vertical datum | NAVD88 metres, verified from the USGS product record (ScienceBase `5eacfcc382cefae35a25102c`). The record states that bare-earth values are metres referenced to NAVD88. No unit or datum conversion is applied. |
| Cache lattice | `regular_grid` posts every 15 m: 1.349 × 10⁻⁴ ° of latitude and 1.781 × 10⁻⁴ ° of longitude, at the shared local scale. The lattice starts 50 m outside the graph's south-west corner and runs until it encloses the graph bounds plus 50 m. Every post is an exact 7-decimal value. |
| Post value | Median of the 9 × 9 native cells around the post, sampled in EPSG:26918. A post with fewer than 41 valid cells is null. The loader interpolates bilinearly between posts and returns null when any corner is null. |
| Size | High Line 405 × 315 posts (25.3 MB). Brooklyn Bridge 265 × 212 posts (11.5 MB). |

`nominal_resolution_m` in each cache is the native 1 m DEM resolution. The 15 m post spacing is a separate quantity. It appears in each cache's `limitations` and as `grid_spacing_m` in the report. `OfflineTerrainStore` and its schema are unchanged.

The spacing and kernel were chosen without the witnesses. Against 1,500 random ground nodes per site, sampled at the native cell, 15 m was the coarsest spacing that kept errors low. In the same experiment, the 9 × 9 median had the lowest RMSE at that spacing: 0.65 m on the High Line and 0.47 m on the Brooklyn Bridge. Coarser lattices increase aliasing at kerbs, areaways and ramps. At 30 m the West 19th Street witness fell to 1.35 m, outside M3-A02.

| EPQS sample | EPQS (m) | Cache (m) | Residual (m) |
| --- | ---: | ---: | ---: |
| High Line, Gansevoort Street | 3.107 | 3.166 | +0.059 |
| High Line, West 19th Street | 2.184 | 1.714 | −0.470 |
| High Line, West 23rd Street | 3.020 | 2.864 | −0.156 |
| High Line, West 30th Street | 4.260 | 4.344 | +0.084 |
| High Line, West 34th Street | 5.174 | 5.154 | −0.020 |
| Brooklyn Bridge, Centre Street | 11.950 | 11.982 | +0.032 |
| Brooklyn Bridge, Pearl Street | 7.210 | 7.166 | −0.044 |
| Brooklyn Bridge, near midspan | −1.620 | −1.620 | 0.000 |
| Brooklyn Bridge, DUMBO street anchor | 16.450 | 16.871 | +0.421 |
| Brooklyn Bridge, projected upper DUMBO junction | 20.740 | 20.248 | −0.492 |
| Brooklyn Bridge, Tillary and Adams kerb | 18.910 | 19.117 | +0.207 |
| Brooklyn Bridge, Tillary ramp foot | 18.680 | 18.709 | +0.029 |

All 12 residuals are within ±0.5 m. Both witnesses pass: West 19th Street at **1.714 m** (M3-A02, 1.7–2.7) and the Brooklyn Bridge midspan at **−1.620 m** (M3-A03, −2.12 to −1.12). The West 19th Street margin is small. The DEM there contains a pit about 4 m deep, 7–10 m north-east of the witness, and a 15 m lattice smooths it into the neighbouring posts. Every graph node of both sites has a terrain value. On the High Line, 29,243 posts are null. All of them lie west of longitude −74.016, across the Hudson toward New Jersey and outside the coverage of the New York project. No graph node depends on them.

### 6.2 Structural walking-surface anchors

`data/structural-anchors.json` (`structural-anchors-v1.0`) carries deck heights for elevated ways only. Bare-earth values live only in the terrain caches. The asset holds two record types:

- **Controls.** Point deck heights at 10 m stations along every audited `elevated-path` or `bridge` way, plus the three documented spot checks in §3. Each control records its surface identity (surface kind, class, `surface_id` corridor and OSM way), latitude, longitude and way station, NAVD88 height with the observed return range, uncertainty, source, method and asset version. Stations follow the way's own node order in the shared local plane, so M3-T03 can locate them by edge identity.
- **Unsupported intervals.** Every run of stations without a control. Each interval has a reason (`covered_passage`, `ambiguous_deck_bands`, `no_qualified_lidar_return` or `tier4_unsupported_span`), null height, `unknown` confidence and an explicit interpolation policy.

**Control rule.** Controls use NOAA 2017 topobathy lidar (dataset 9306), whose COPC headers declare NAVD88 metres (EPSG:5703, GEOID18). Only ASPRS class 17 returns within 1.25 m of the station are used, the radius from the M1 spot checks. The sorted heights split into bands wherever consecutive returns differ by more than 0.4 m, and each band needs at least 5 returns. Exactly one band makes a control at the band median. Two or more bands are rejected as ambiguous, which keeps stacked decks and upper girders out. `uncertainty_m` combines a nominal 0.10 m source term with half the 10th–90th percentile spread of the band. The build re-derives the three documented spot checks at their recorded UTM centres: `hl_w19_lidar_c17` **11.31 m** from 137 returns; `hl_w23_lidar_c17` **10.92 m** from 105 returns; `bb_dumbo_upper_lidar` **22.32 m** from 87 returns. These match §3 (11.31, 10.92 and 22.32 m). The West 19th Street control satisfies M3-A01 (10.8–11.8 m).

**Interpolation.** Two controls on one way are bracketed only when they are at most 20 m apart and no Tier 4 span lies between them. Covered building passages are the exception. Lidar sees the roof, so the passage interval names the nearest deck controls on the same `surface_id`, found by walking connected ways of that surface. Its policy is `bracketing_same_surface`. This is how the Chelsea Market passage (ways 277885765, 277945776 and 277951750) stays on the `high-line:deck` corridor instead of dropping to street terrain. Every other interval is `forbidden`.

| Site | Controls | Unsupported intervals |
| --- | ---: | --- |
| High Line | 410 | 92 with no qualified return, 25 with ambiguous bands, 6 covered passages |
| Brooklyn Bridge | 262 | 46 with no qualified return, 2 with ambiguous bands, 1 Tier 4 span |

The controls come from 21 NOAA tiles, each hashed in the asset, and every record passes `validate_against_graph` for its site. The six promenade ends near the portals carry no `bridge` tag, but OSM maps them as `embankment=yes`. Their class 17 returns sit 1.4–26.6 m above the bare-earth cache. The smallest offset is on way 808611028, where the Tillary ramp meets grade. They take deck controls like any other deck way and are not treated as grade. Three covered passages bracket onto `high-line:deck` controls: the Chelsea Market ways 277885765, 277945776 and 277951750, bracketed at 9.7–12.2 m. The Coach Passage (304580881) and two short building passages on single-way surfaces lack a same-surface control on one side, so their intervals stay `forbidden`.

### 6.3 Brooklyn Bridge triage outcome: Tier 4

The 30-minute M3-T02 time-box ended at **Tier 4**. No Tier 1–3 interior control qualified, so M3-A04 stays null and the change control in the [M3 contract lock](m3-contract-lock.md#6-brooklyn-bridge-walking-surface-triage) was not triggered.

| Tier | Evidence examined | Result |
| --- | --- | --- |
| 1 | Agency and structural records already audited in §3 | No NAVD88 promenade profile. The published 135 ft and 127 ft figures are underside clearances above mean high water, and 18 ft is a roadway-to-promenade offset. |
| 2 | NOAA 2017 class 17 along way 375157261 (tiles `20170504_982195`, `20170504_985195`) | Data void over most of the span. Class 17 centreline returns appear only near the Brooklyn tower, at 41.6–43.7 m. The tower zone alone gives no approach–tower–crown–tower–approach coverage. |
| 2 | USGS 3DEP EPT `NY_NewYorkCity` (EPSG:3857) along the same way | Continuous returns form a centreline arch from about 41.4 m near the towers to a crest of about 44.8 m. The EPT declares no vertical datum and its `ept-sources` list is empty, and class 1 (unclassified) returns cannot separate the promenade from girders. The bar for a verified NAVD88 surface is not met, so this is recorded as unqualified candidate evidence. |
| 3 | Published banded controls in NAVD88 | None found |

In the asset, way 375157261 has no controls and one `tier4_unsupported_span` interval over its full length. Interpolation is forbidden, so no profile can cross the river between the portals. The upper DUMBO control (22.32 m) and the side-span and approach controls that pass the class 17 rule are retained. A future Tier 1–2 source would enter only through the seven-step change control.

### 6.4 CRS and unit conversions

| Quantity | Source frame | Conversion |
| --- | --- | --- |
| Graph and cache coordinates | EPSG:4326 longitude and latitude | none |
| DEM sampling | EPSG:26918 metres | pyproj from EPSG:4326 |
| Lidar sampling | EPSG:6347 metres | pyproj from EPSG:4326 |
| Way stations | Shared local plane (`app.snapping.spatial_index.project`) | Same plane as edge lengths |
| Heights | NAVD88 metres in both sources | none. No source in feet is used. A US survey foot source would need `× 1200 / 3937`. |

### 6.5 Runtime elevation engine (M3-T03)

`app/elevation` turns an M2 `RouteResult` into a profile and statistics. It reads the route, the shared graph and the two assets. It never writes to `DirectedEdge.vertical_delta_m` or `grade_pct`. `load_elevation_contexts(graphs, data_dir)` loads the assets once. A missing asset, an invalid asset or one bound to another graph version is ignored for that site, and `elevation_status` drops to `partial` or `unavailable` (Gap G3). [Structural model](../app/elevation/structural_model.py), [Connector model](../app/elevation/connector_model.py), [Profile](../app/elevation/profile.py), [Statistics](../app/elevation/statistics.py)

| Model | Surface | Height rule |
| --- | --- | --- |
| `terrain_dtm_v1` (baseline) | Any | Terrain cache, on decks too, so held-geometry comparison exposes the bare-earth error. |
| `structural_fusion_v1` | Ground (`street`, `underpass`) | Terrain cache. Overhead deck controls are never used. |
| `structural_fusion_v1` | `elevated-path`, `bridge` | Structural anchors at the edge's way station (§6.2). Outside a control or a bridged gap, the height is null. It never falls back to terrain. |
| `structural_fusion_v1` | Below ground | Null. Terrain is not the floor of a passage on another level (§4, case 1). |
| `structural_fusion_v1` | Connector runs | Linear from the entry landing to the exit landing (§4, case 3). |

**Stations.** A way edge `site:way:index:f|r` maps a traversal fraction to a way station with the same segment offsets that built the asset, so a control lands at its own station on any route. Breakpoints come from every control station and interval boundary inside a traversed window. The W19 control is therefore an exact sample at chainage 674.37 m on S1.

**Bridging along the route.** A null deck reading between two known controls of one corridor is bridged linearly by route chainage only when the controls are at most 20 m apart. A covered passage whose interval allows bracketing is the exception, with a limit of 400 m. Covered passages are also bracketed from the asset alone: each bracket is placed by its horizontal distance beyond the passage end, so a route that ends inside a passage (S5) still gets heights. A Tier 4 span, a forbidden passage and a missing-asset reading are never bridged. At a way joint, two deck readings of one corridor that agree within their combined control uncertainty are merged. A larger zero-run jump between non-connector edges is recorded as a discontinuity. It contributes no ascent or descent, and the profile is marked incomplete.

**Connectors.** Consecutive traversed edges with one `connector_id` form one run. That includes the street and landing pieces of a multi-way staircase. Each end takes the reading of the neighbouring non-connector edge on the route. When the route starts or ends on the connector, it uses the landing node's own surface: ground uses terrain, and an elevated landing needs the incident deck controls to agree within 0.5 m. A route that starts or ends partway along a connector has an unknown landing. Unknown landings keep the delta, the grade and every interior height null, and they count in `unknown_vertical_transitions_count`. A point lift emits its exit sample at the same distance as its entry, with a null grade. Reversing a route negates every connector delta and mirrors interior heights.

**Sampling.** Samples sit at edge ends, geometry vertices and structural breakpoints, and are densified to at most **5 m** apart (architecture §3.5). Shared boundaries with equal readings are emitted once. The first and last samples are the snapped endpoints, and chainage is the cumulative `physical_length_m`.

**Statistics.** Grade is `100 × Δz / Δd`, rounded to 0.01. It is null for a zero run or a missing height. Only pairs of known samples add to ascent, descent and `profile_covered_distance_m`. A lift step adds its known delta. Continuous terrain runs use the 0.3 m hysteresis of §4.1, keeping each run's net change. Deck, connector and lift pairs are summed exactly. `total_ascent_m` and `total_descent_m` are null unless every sample, every connector transition and every joint is known. Extrema use known samples only. Warnings are `partial_elevation_profile` for an incomplete profile and, in the fusion model, `unknown_connector_cost` when a connector delta is unknown. `summarize_profile_slice` gives segment and feature values to M3-T04 and M3-T05 from the same rules.

| Check | Fixture and arm | Result |
| --- | --- | --- |
| M3-A01 | S1 `elevation_aware` at 674.37 m | **11.309 m**, `structural_anchor` (`hl_w19_lidar_c17`) |
| M3-A02 | S1 `baseline` at 674.37 m | **1.715 m**, `terrain`. The same position on the fusion arm differs by 9.6 m. |
| M3-A03 | S3 `baseline` at 971.18 m | **−1.620 m**, `terrain` |
| M3-A04 | S3 `elevation_aware` at 971.18 m | **null**, `unknown` (Tier 4 interval) |
| M3-A05 | S5 West 14th lift `2823300832` | Grade **null**. Zero horizontal run, two samples at 2.24 m. |

On the routed fixtures:

- **S2A:** the West 23rd Street stairs (way `277945798`) climb +8.22 m over 17.95 m, from terrain to the 10.91 m deck control.
- **S3:** the DUMBO stairs descend −1.56 m from the 22.32 m deck control.
- **S6:** the Tillary ramp descends −5.43 m over 481 m.
- **S5:** the West 14th lift's lower approach is a `layer=-1` passage, so its delta stays unknown and the profile is partial.
- **S2B:** the West 26th stair landing falls in an ambiguous-band interval, so that transition stays unknown.
- **S4A, S4B and the S2B street arm:** complete terrain profiles.
- **S1, S2A, S3 and S6:** partial profiles. The gaps are disclosed as unknown intervals with their asset reasons.

Three choices differ from the task brief and follow this repository's contract:

- Sample spacing is 5 m, not 25 m (architecture §3.5).
- Ground runs use the documented 0.3 m hysteresis.
- A below-ground landing is null instead of reading terrain.

## 7. Scaling beyond the prototype

For more corridors, pin DEM tiles for batch ground sampling, acquire only the classified lidar tiles covering elevated paths, and review candidate deck points against geometry and independent controls. Bridge-deck classification can include roadway returns. Overhead obstructions and acquisition age can leave gaps even in a high-resolution dataset. Store reviewed longitudinal controls and uncertainty with the graph for offline routing and display. Validate connector continuity, profile gaps, climb direction and repeated runs before exposing numeric grades or elevation-derived cues. [NOAA classified point cloud](https://www.fisheries.noaa.gov/inport/item/64728), [Routing engine integration contract](research.md#33-integration-architecture-and-adr-01-input)
