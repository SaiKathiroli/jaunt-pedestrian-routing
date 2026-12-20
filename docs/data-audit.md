# Real-world OpenStreetMap data audit

## Part A · The High Line, Manhattan

The pinned High Line extract contains **30 projected street crossings where the deck and street share no OSM node**. West 19th Street is the clearest street-versus-deck comparison. At West 18th Street, the crossing also has no shared node, and a separate staircase provides access nearby.

| Evidence | Reproduce or inspect |
| --- | --- |
| OSM snapshot | `data/high-line.osm`, Overpass `osm_base` 2026-12-19 21:20:56 UTC. [Source and SHA-256](../data/manifest.json) |
| Audit command | `python scripts/inspect_data.py --site high-line` from the repository root. Uses Python 3.10+ and the local extract. |
| Results | [Annotated offline map](maps/high-line-audit.html), [full shared-node evidence](data-audit-high-line-evidence.md), [machine-readable audit](../data/audit-high-line.json) |

### A.1 · Corridor and surrounding streets

The 55 selected named walking ways form one shared-node component. Their horizontal lengths sum to about 3.17 km, including branches and the Moynihan Connector. Of those ways, 48 have `layer=2`, six have `layer=1`, and one has no `layer`. No High Line grouping relation was returned for these ways by the pinned extract. The audit selects named High Line, Spur, Coach Passage, and Moynihan Connector centerlines, with separate access traces for the approaches. [OSM way inventory](../data/audit-high-line.json)

Tenth Avenue and Washington Street provide parallel ground corridors. The audit also found parallel samples along Dyer Avenue next to the Moynihan Connector and an Eleventh Avenue crossing under the rail-yard section. Manhattan sidewalks can be mapped separately from roadway centerlines, so the map includes nearby sidewalk geometry. Parallel samples describe direction and distance. Connectivity and permission to walk on a carriageway require separate evidence. [Street and parallel-way IDs](data-audit-high-line-evidence.md#parallel-street-samples)

### A.2 · Crossings and the West 19th Street comparison

| Crossing | Projected position | Deck way | Street way | Shared node IDs |
| --- | --- | --- | --- | --- |
| Tenth Avenue near West 17th Street | `40.7438616, -74.0069551` | [1501251547](https://www.openstreetmap.org/way/1501251547) | [194923800](https://www.openstreetmap.org/way/194923800) | None |
| West 18th Street | `40.7448409, -74.0068479` | [1501251547](https://www.openstreetmap.org/way/1501251547) | [194923794](https://www.openstreetmap.org/way/194923794) | None |
| West 19th Street | `40.7454371, -74.0064434` | [350563861](https://www.openstreetmap.org/way/350563861) | [22914182](https://www.openstreetmap.org/way/22914182) | None |
| West 21st Street | `40.7466402, -74.0056593` | [350563861](https://www.openstreetmap.org/way/350563861) | [22914180](https://www.openstreetmap.org/way/22914180) | None |
| West 24th Street | `40.7485934, -74.0042459` | [350563861](https://www.openstreetmap.org/way/350563861) | [22904055](https://www.openstreetmap.org/way/22904055) | None |

The West 19th Street deck way has `bridge=viaduct` and `layer=2`. A direct transfer at the intersection would come from the router creating a planar junction or snapping a street-level endpoint to the deck. At West 18th Street the staircase reaches the street via node [2671667952](https://www.openstreetmap.org/node/2671667952), away from the projected deck crossing. The operator lists West 18th Street stair access. Reporting on the plaza opening records that it replaced the temporary West 17th Street staircase, so the surviving mapped staircase near West 17th remains under review. [Operator entrance list](https://shop.thehighline.org/pages/find-us), [West 18th Street plaza opening](https://www.newyorkyimby.com/2025/09/one-high-lines-public-park-opens-at-500-west-18th-street-in-chelsea-manhattan.html)

### A.3 · Public access and mapped connections

The audit recorded 16 mapped connections, four connected candidates requiring review, and three unresolved elevators. Each trace uses shared node IDs inside a reviewed group of approach and connector ways. The counts describe OSM topology. Temporary closures and elevator outages still require operator information. [All 23 access records and junction IDs](data-audit-high-line-evidence.md#access-traces)

| Access area, south to north | Snapshot evidence and operating uncertainty |
| --- | --- |
| Gansevoort Street at Washington Street | A three-flight stair chain reaches the deck. The elevator is mapped as an area with distinct lower and upper interfaces. [Elevator area 1275409962](https://www.openstreetmap.org/way/1275409962) |
| West 14th Street | Two stair flights connect through a named intermediate landing. The elevator point joins the deck and lower approach at one node. [Landing 277885768](https://www.openstreetmap.org/way/277885768), [elevator 2823300832](https://www.openstreetmap.org/node/2823300832) |
| West 16th Street | The stair connects to the named street. The elevator point has no incident ways in this extract. The operator’s shop page lists both as temporarily closed for repairs. [Stair 350565058](https://www.openstreetmap.org/way/350565058), [elevator 5208498559](https://www.openstreetmap.org/node/5208498559), [operator notice](https://shop.thehighline.org/pages/find-us) |
| West 17th and West 18th streets | A West 17th vicinity candidate has mapped continuity but unresolved public status. The confirmed West 18th Street stairs have a separate shared-node trace to the deck. [West 17th candidate 1234764338](https://www.openstreetmap.org/way/1234764338), [West 18th flight 277945792](https://www.openstreetmap.org/way/277945792) |
| West 20th Street | Connected stair chain. The December 7 check of the operator’s chart reported a reconstruction closure. [Stair 277945790](https://www.openstreetmap.org/way/277945790), [dated access-chart check](https://welcome-in-new-york.com/visiting-the-high-line/#where-are-the-high-line-entrances) |
| West 23rd Street | The stairs connect. The published elevator is present as a point with no incident ways. [Stair 277945798](https://www.openstreetmap.org/way/277945798), [elevator 5208498560](https://www.openstreetmap.org/node/5208498560) |
| West 26th and West 28th streets | Both stair traces connect. The December 7 chart check reported a reconstruction closure at West 26th Street. [West 26th stair 469001908](https://www.openstreetmap.org/way/469001908), [West 28th stair 277945807](https://www.openstreetmap.org/way/277945807), [dated access-chart check](https://welcome-in-new-york.com/visiting-the-high-line/#where-are-the-high-line-entrances) |
| West 30th Street and Hudson Yards | Separate southwest stair and elevator traces connect. Two additional Spur stair traces reach sidewalks on the north and south sides and need confirmation against the operator’s northwest and southeast entrance names. The Hudson Yards plaza reaches the park via a step-free link with no mapped grade. [Southwest lift 2823833584](https://www.openstreetmap.org/node/2823833584), [north-side stair 1021481779](https://www.openstreetmap.org/way/1021481779), [south-side stair 1021481781](https://www.openstreetmap.org/way/1021481781), [plaza link 1203138824](https://www.openstreetmap.org/way/1203138824) |
| West 30th Street and Eleventh Avenue | Switchback stair flights and landings join the street-side crossing to the deck. [Stair 1021760872](https://www.openstreetmap.org/way/1021760872), [street crossing 575622907](https://www.openstreetmap.org/way/575622907) |
| West 31st Street, Dyer Avenue and Manhattan West | A stair trace connects to the bridge approach. The elevator point has one incident approach, with no mapped opposite landing. A separate, continuous pedestrian route reaches Manhattan West plaza. [Stair 1184564588](https://www.openstreetmap.org/way/1184564588), [elevator 11002532986](https://www.openstreetmap.org/node/11002532986), [plaza approach 1184032984](https://www.openstreetmap.org/way/1184032984) |
| West 34th Street between Eleventh and Twelfth avenues | Street-level approach joins the park path at the CSX gate. Its availability depends on the gate and the Rail Yard Preserve’s dusk closing. [Approach 1239156642](https://www.openstreetmap.org/way/1239156642), [gate 9423680756](https://www.openstreetmap.org/node/9423680756), [reopening announcement](https://thecitylife.org/2026/11/15/the-high-line-reopens-34th-street-entrance-unveiling-new-garden-by-renowned-landscape-designer-piet-oudolf/) |

### A.4 · Moynihan Connector and hours

The three named Connector ways, [1185582164](https://www.openstreetmap.org/way/1185582164), [1021481785](https://www.openstreetmap.org/way/1021481785), and [1080012421](https://www.openstreetmap.org/way/1080012421), form a continuous route from the Spur’s shared node [9441264630](https://www.openstreetmap.org/node/9441264630) to Manhattan West at node [9659742202](https://www.openstreetmap.org/node/9659742202). The JSON traces this route back through Coach Passage to the main park alignment. The design and opening records identify the Woodland Bridge along West 30th Street and the Timber Bridge over Dyer Avenue. Train Hall access continues via Manhattan West and Ninth Avenue. [New York State opening announcement](https://www.governor.ny.gov/news/governor-hochul-announces-opening-high-line-moynihan-connector-manhattans-west-side), [SOM project description](https://www.som.com/projects/high-line-moynihan-connector/)

The inspected park and access elements contain **zero `opening_hours` records**. The operator publishes park hours of 07:00–22:00 from April through November and 07:00–20:00 from December through March. The Rail Yard Preserve closes at dusk. OSM topology alone leaves those restrictions and temporary closures unknown. [Friends of the High Line operating hours](https://fhl-website.s3.amazonaws.com/content/uploads/2025/01/22175342/25_0121_CMP_KioskFoodVendors_RFP_Final.pdf#page=20), [Rail Yard reopening announcement](https://thecitylife.org/2026/11/15/the-high-line-reopens-34th-street-entrance-unveiling-new-garden-by-renowned-landscape-designer-piet-oudolf/)

### A.5 · Data limitations for the routing prototype

- **Relative layer and missing elevation.** Adjacent parts of the deck use layers `1` and `2`. The West 34th Street named spur [1021760834](https://www.openstreetmap.org/way/1021760834) lacks `layer` and ends in `noexit=yes`. It is a park link whose exact height is unverified. All 55 deck ways and their nodes lack `ele` in this extract. The prototype needs a separate walking-surface elevation source and cannot infer a vertical cue from a layer-tag change alone.
- **Building passages.** The Chelsea Market corridor includes [277885765](https://www.openstreetmap.org/way/277885765), [277945776](https://www.openstreetmap.org/way/277945776), and [277951750](https://www.openstreetmap.org/way/277951750), using `covered=building_passage`, with positive layers. Classifiers should recognize above-street under-roof context. [Operator’s Chelsea Market Passage description](https://fhl-website.s3.amazonaws.com/content/uploads/2025/01/22175342/25_0121_CMP_KioskFoodVendors_RFP_Final.pdf#page=9)
- **Connector semantics.** Some staircase flights have no `incline` or `step_count`. Gansevoort’s elevator area and the shared elevator nodes at West 14th and West 30th need explicit landing-to-landing treatment. The unresolved points at West 16th, 23rd, and Dyer Avenue supply no basis for step-free transfers in this snapshot. [Tag evidence](data-audit-high-line-evidence.md#missing-tags-and-building-passages)
- **Rail-yard access conflict.** The snapshot retains `access=no` and `check_date=2024-01-12` on [pedestrian area 1239145223](https://www.openstreetmap.org/way/1239145223), while the reopening was reported on November 13, 2026. A neighboring named linear way traverses the corridor and the entry has gates. Preserve this disagreement as audited evidence and distinguish area metadata, path topology, and operating status. [Reopening coverage](https://www.6sqft.com/rail-yard-preserve-reopens-bringing-back-the-high-lines-wild-beauty/)

Data © OpenStreetMap contributors, licensed under ODbL 1.0. [OpenStreetMap attribution](https://www.openstreetmap.org/copyright)

## Part B · Brooklyn Bridge, New York City

The audit uses the pinned `data/brooklyn-bridge.osm` snapshot with OSM base `2026-12-20T13:47:58Z`. Run `python scripts/inspect_data.py --site brooklyn-bridge` to reproduce the node-level evidence, tables and map. [Machine-readable audit](../data/audit-brooklyn-bridge.json), [OSM evidence tables](data-audit-brooklyn-bridge-evidence.md)

### B.1 · Pedestrian, bicycle and vehicle corridors

| Corridor | Pinned OSM evidence |
| --- | --- |
| Pedestrian promenade | The 26 named footways form one connected component with 2,580.9 m of total mapped link length. Seven wooden bridge-span ways have `layer=4`. [Central wooden span 375157261](https://www.openstreetmap.org/way/375157261) |
| Protected two-way bicycle lane | The audit inventories 17 dedicated cycleways and approach links, all with `foot=no`. Since September 2021 the protected lane has occupied a former vehicle lane on the Manhattan-bound roadway deck. The central bike segment has `layer=3`. [Bike span 931223087](https://www.openstreetmap.org/way/931223087), [NYC DOT bridge overview](https://www.nyc.gov/html/dot/html/infrastructure/brooklyn-bridge.shtml) |
| Vehicle carriageways and ramps | The audit inventories 46 motor ways, including seven directly connected ramps. Both central carriageways have `layer=3`. [Carriageway 432550255](https://www.openstreetmap.org/way/432550255), [carriageway 46177152](https://www.openstreetmap.org/way/46177152) |

The promenade shares zero nodes with the protected bike lane and zero with the inventoried carriageways and ramps. Three explicitly shared-use links at Tillary share one promenade node at the foot of the ramp. At Centre Street, a separate signalized pedestrian crosswalk meets the at-grade bike approach. Route membership identifies a corridor without creating a transfer edge. [Bridge relation 14075750](https://www.openstreetmap.org/relation/14075750), [bicycle route relation 3007378](https://www.openstreetmap.org/relation/3007378), [Tillary node 4019305747](https://www.openstreetmap.org/node/4019305747), [Centre Street bike crossing 8866504932](https://www.openstreetmap.org/node/8866504932)

### B.2 · Public portals and crossing feasibility

The four portal traces follow consecutive shared OSM node IDs from a street-side anchor to the promenade. They cover the principal Centre Street entrance, the separate Park Row stair access, the Washington and Prospect streets staircase and the ramp at Tillary and Adams streets. [Brooklyn Bridge Park directions](https://brooklynbridgepark.org/places-to-see/brooklyn-bridge/), [Manhattan Community Board 1 Park Row resolution](https://www.nyc.gov/assets/manhattancb1/downloads/pdf/resolutions/24-12-19.pdf#page=36), [NYC DOT Tillary wayfinding plan](https://www.nyc.gov/html/dot/downloads/pdf/brooklyn-bridge-promenade-sign-proposal-cb2-jan2021.pdf#page=2)

| Portal | Street anchor → promenade anchor | Connector evidence |
| --- | --- | --- |
| Manhattan · Centre Street | [9368823898](https://www.openstreetmap.org/node/9368823898) → [9368522410](https://www.openstreetmap.org/node/9368522410) | Paved sidewalk anchor with a continuous step-free approach. [Sidewalk 779745482](https://www.openstreetmap.org/way/779745482) |
| Manhattan · Park Row | [11349528537](https://www.openstreetmap.org/node/11349528537) → [5119807678](https://www.openstreetmap.org/node/5119807678) | Two stair flights. [808611266](https://www.openstreetmap.org/way/808611266), [1228693965](https://www.openstreetmap.org/way/1228693965) |
| Brooklyn · Washington and Prospect streets | [9368823924](https://www.openstreetmap.org/node/9368823924) → [11678027432](https://www.openstreetmap.org/node/11678027432) | Three flights with `incline=up` in OSM way order. [39513382](https://www.openstreetmap.org/way/39513382), [1256165018](https://www.openstreetmap.org/way/1256165018), [1256165016](https://www.openstreetmap.org/way/1256165016) |
| Brooklyn · Tillary and Adams streets | [9368823921](https://www.openstreetmap.org/node/9368823921) → [4019305747](https://www.openstreetmap.org/node/4019305747) | Flush kerb, marked crosswalk and step-free landing. [Crosswalk 607096788](https://www.openstreetmap.org/way/607096788), [landing 1154283454](https://www.openstreetmap.org/way/1154283454) |

| Centre Street to | Reachable on the pedestrian graph | Uses main wooden span | Horizontal path length | Stair flights on path |
| --- | --- | --- | ---: | ---: |
| DUMBO via Washington and Prospect streets | Yes | Yes | 1,858.0 m | 3 |
| Tillary and Adams streets | Yes, with the step-free profile | Yes | 2,373.0 m | 0 |

Breadth-first search minimizes the number of node-to-node segments within the reviewed promenade and portal network. Both routes use the central wooden span. The independently filtered step-free graph excludes stair ways, ways and nodes tagged `wheelchair=no`, and nodes with raised or rolled kerbs. It cannot reach the DUMBO stair anchor over this corridor. These checks establish mapped continuity and leave measured gradient and accessibility compliance open. [Portal traces and feasibility evidence](data-audit-brooklyn-bridge-evidence.md#access-traces)

### B.3 · Grade-separated intersections under the approaches

Twelve projected intersections have structural tags consistent with the promenade passing above another corridor and zero shared node IDs between the paired ways. The full table retains each carriageway pairing, coordinates and exact OSM IDs. [All projected crossing records](data-audit-brooklyn-bridge-evidence.md#projected-crossings)

| Shore | Projected crossing evidence |
| --- | --- |
| Manhattan | Pearl Street [414744944](https://www.openstreetmap.org/way/414744944), Park Row [420888150](https://www.openstreetmap.org/way/420888150) and [526503345](https://www.openstreetmap.org/way/526503345), South Street [1329363281](https://www.openstreetmap.org/way/1329363281), and FDR Drive [32935108](https://www.openstreetmap.org/way/32935108) and [1329580351](https://www.openstreetmap.org/way/1329580351). |
| Brooklyn | Water Street [1256165052](https://www.openstreetmap.org/way/1256165052), Prospect Street [957048347](https://www.openstreetmap.org/way/957048347), Cadman Plaza East [1256175364](https://www.openstreetmap.org/way/1256175364), and the Brooklyn–Queens Expressway [1255695324](https://www.openstreetmap.org/way/1255695324) and [1256342939](https://www.openstreetmap.org/way/1256342939). |

The tested centrelines yielded no projected intersection at Manhattan’s Centre, Frankfort or Water streets or Brooklyn’s Furman, Sands or York streets. The paired geometries prove no direct connection at the mapped Pearl Street underpass. For an endpoint on the local street network between Pearl and Water, snapping must preserve the ground-side network and allow ascent through a mapped portal. [Pearl Street approach 808611022](https://www.openstreetmap.org/way/808611022), [crossing evidence and unconfirmed candidates](data-audit-brooklyn-bridge-evidence.md#projected-crossings)

### B.4 · Access tags and elevation gaps

- Twenty-five promenade footways carry `bicycle=no`. One concrete approach footway has no `bicycle` tag. The three shared-use Tillary links carry `foot=designated` and `bicycle=designated`. [Approach 1228693967](https://www.openstreetmap.org/way/1228693967), [shared-use tag evidence](data-audit-brooklyn-bridge-evidence.md#access-and-structural-tags)
- Of 46 roadway ways, 37 carry `foot=no`, five carry `foot=use_sidepath`, and four have no `foot` tag. Two of the latter are primary-road links with `sidewalk:left=separate`. The audit excludes the vehicle carriageways by highway class and traces permitted pedestrian connectors separately. [Primary road 421754059](https://www.openstreetmap.org/way/421754059), [primary road 495315405](https://www.openstreetmap.org/way/495315405), [all four ways with no foot tag](data-audit-brooklyn-bridge-evidence.md#access-and-structural-tags)
- Twelve promenade ways omit `layer` and twelve omit `bridge`. The remaining layer values are `1`, `3` and `4`. All 26 promenade ways lack `incline` and `ele`, and their nodes carry no `ele`. Relative stack tags support crossing checks. The walking surface’s height and grade need separate structural evidence. [Structural tag counts](data-audit-brooklyn-bridge-evidence.md#access-and-structural-tags)

### B.5 · Annotated visual evidence

The offline map shows the three bridge corridors, shared-use links, four access portals and every verified underpass. Its layers can be toggled and each feature links to its OSM evidence. [Interactive Brooklyn Bridge audit map](maps/brooklyn-bridge-audit.html)
