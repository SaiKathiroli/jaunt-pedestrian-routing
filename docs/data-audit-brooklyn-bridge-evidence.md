# Brooklyn Bridge OSM audit evidence

Generated from `data/brooklyn-bridge.osm` with OSM base `2026-12-20T13:47:58Z`.
SHA-256 `c999da61c25c2831f8e8ffbe607fde2f21e9d516257c150db3f28efe7f07e015`.

The [JSON report](../data/audit-brooklyn-bridge.json) retains every inventory way, original tags, route segment, node ID and relation member. [Interactive map](maps/brooklyn-bridge-audit.html).

## Corridor inventory

| Corridor | Ways | Shared promenade nodes |
| --- | ---: | --- |
| Pedestrian promenade | 26 | — |
| Bicycle-only lane and approaches | 17 | None |
| Shared-use Tillary links | 3 | [n4019305747](https://www.openstreetmap.org/node/4019305747) |
| Vehicle carriageways and ramps | 46 | None |

Promenade inventory length 2580.9 m in 1 connected component. Relations [r14075750](https://www.openstreetmap.org/relation/14075750), [r3007378](https://www.openstreetmap.org/relation/3007378).

## Access traces

| Portal, street to promenade | Street node | Promenade node | Ordered ways | Stair flights |
| --- | --- | --- | --- | --- |
| Centre Street, Manhattan | [n9368823898](https://www.openstreetmap.org/node/9368823898) | [n9368522410](https://www.openstreetmap.org/node/9368522410) | [w1015701500](https://www.openstreetmap.org/way/1015701500), [w1015670115](https://www.openstreetmap.org/way/1015670115), [w1015670116](https://www.openstreetmap.org/way/1015670116) | None |
| Park Row, Manhattan | [n11349528537](https://www.openstreetmap.org/node/11349528537) | [n5119807678](https://www.openstreetmap.org/node/5119807678) | [w1228927335](https://www.openstreetmap.org/way/1228927335), [w1228927336](https://www.openstreetmap.org/way/1228927336), [w1015725200](https://www.openstreetmap.org/way/1015725200), [w1015725207](https://www.openstreetmap.org/way/1015725207), [w808611266](https://www.openstreetmap.org/way/808611266), [w1228693965](https://www.openstreetmap.org/way/1228693965), [w526503348](https://www.openstreetmap.org/way/526503348) | [w808611266](https://www.openstreetmap.org/way/808611266), [w1228693965](https://www.openstreetmap.org/way/1228693965) |
| Washington and Prospect streets, Brooklyn (DUMBO) | [n9368823924](https://www.openstreetmap.org/node/9368823924) | [n11678027432](https://www.openstreetmap.org/node/11678027432) | [w1153282558](https://www.openstreetmap.org/way/1153282558), [w1256175368](https://www.openstreetmap.org/way/1256175368), [w1256165022](https://www.openstreetmap.org/way/1256165022), [w1256165020](https://www.openstreetmap.org/way/1256165020), [w39513382](https://www.openstreetmap.org/way/39513382), [w1256165019](https://www.openstreetmap.org/way/1256165019), [w1256165018](https://www.openstreetmap.org/way/1256165018), [w1256165017](https://www.openstreetmap.org/way/1256165017), [w1256165016](https://www.openstreetmap.org/way/1256165016), [w1256165015](https://www.openstreetmap.org/way/1256165015) | [w39513382](https://www.openstreetmap.org/way/39513382), [w1256165018](https://www.openstreetmap.org/way/1256165018), [w1256165016](https://www.openstreetmap.org/way/1256165016) |
| Tillary and Adams streets, Brooklyn | [n9368823921](https://www.openstreetmap.org/node/9368823921) | [n4019305747](https://www.openstreetmap.org/node/4019305747) | [w607096788](https://www.openstreetmap.org/way/607096788), [w1154283454](https://www.openstreetmap.org/way/1154283454) | None |

## End-to-end pedestrian routes

Breadth-first search uses consecutive OSM node IDs on eligible pedestrian and explicitly shared-use ways within the reviewed corridor. Distances are horizontal path lengths. The step-free profile excludes steps, tagged wheelchair restrictions and raised or rolled kerbs.

| Centre Street to | Reachable | Main span | Distance | Stair flights |
| --- | --- | --- | ---: | --- |
| Washington and Prospect streets, Brooklyn (DUMBO) | Yes | [w375157261](https://www.openstreetmap.org/way/375157261) | 1858.0 m | [w1256165016](https://www.openstreetmap.org/way/1256165016), [w1256165018](https://www.openstreetmap.org/way/1256165018), [w39513382](https://www.openstreetmap.org/way/39513382) |
| Tillary and Adams streets, Brooklyn | Yes | [w375157261](https://www.openstreetmap.org/way/375157261) | 2373.0 m | None |

The DUMBO stairs anchor is unreachable in the reviewed step-free graph.

## Projected crossings

A grade-separated record requires a 2D intersection, disjoint way-node sets and structural tags indicating that the promenade is above the road. Way IDs are paired independently.

| Shore | Street | Coordinates | Promenade way | Street way | Shared nodes | Result |
| --- | --- | --- | --- | --- | --- | --- |
| Brooklyn | Brooklyn–Queens Expressway | `40.7016687, -73.9912950` | [w808611044](https://www.openstreetmap.org/way/808611044) | [w1255695324](https://www.openstreetmap.org/way/1255695324) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Brooklyn | Brooklyn–Queens Expressway | `40.7017038, -73.9913376` | [w808611044](https://www.openstreetmap.org/way/808611044) | [w1256342939](https://www.openstreetmap.org/way/1256342939) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Brooklyn | Cadman Plaza East | `40.7004698, -73.9897482` | [w808611029](https://www.openstreetmap.org/way/808611029) | [w1256175364](https://www.openstreetmap.org/way/1256175364) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Brooklyn | Prospect Street | `40.7007529, -73.9901052` | [w808611023](https://www.openstreetmap.org/way/808611023) | [w957048347](https://www.openstreetmap.org/way/957048347) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Brooklyn | Prospect Street | `40.7007547, -73.9901612` | [w808611024](https://www.openstreetmap.org/way/808611024) | [w957048347](https://www.openstreetmap.org/way/957048347) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Brooklyn | Water Street | `40.7033455, -73.9934035` | [w439842769](https://www.openstreetmap.org/way/439842769) | [w1256165052](https://www.openstreetmap.org/way/1256165052) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Manhattan | FDR Drive | `40.7080890, -73.9993707` | [w439842790](https://www.openstreetmap.org/way/439842790) | [w32935108](https://www.openstreetmap.org/way/32935108) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Manhattan | FDR Drive | `40.7081530, -73.9994499` | [w439842790](https://www.openstreetmap.org/way/439842790) | [w1329580351](https://www.openstreetmap.org/way/1329580351) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Manhattan | Park Row | `40.7118510, -74.0040996` | [w808611022](https://www.openstreetmap.org/way/808611022) | [w420888150](https://www.openstreetmap.org/way/420888150) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Manhattan | Park Row | `40.7117637, -74.0039896` | [w808611022](https://www.openstreetmap.org/way/808611022) | [w526503345](https://www.openstreetmap.org/way/526503345) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Manhattan | Pearl Street | `40.7097331, -74.0014490` | [w808611022](https://www.openstreetmap.org/way/808611022) | [w414744944](https://www.openstreetmap.org/way/414744944) | None | `GRADE_SEPARATED_DISCONNECTED` |
| Manhattan | South Street | `40.7082310, -73.9995454` | [w439842790](https://www.openstreetmap.org/way/439842790) | [w1329363281](https://www.openstreetmap.org/way/1329363281) | None | `GRADE_SEPARATED_DISCONNECTED` |

- Manhattan candidates with no projected centreline intersection in this extract include Centre Street, Frankfort Street, Water Street.
- Brooklyn candidates with no projected centreline intersection in this extract include Furman Street, Sands Street, York Street.

## Access and structural tags

| Corridor | Tag | Value counts |
| --- | --- | --- |
| Pedestrian promenade | `foot` | `(missing)` × 19, `yes` × 7 |
| Pedestrian promenade | `bicycle` | `(missing)` × 1, `no` × 25 |
| Pedestrian promenade | `layer` | `(missing)` × 12, `1` × 5, `3` × 2, `4` × 7 |
| Pedestrian promenade | `bridge` | `(missing)` × 12, `yes` × 14 |
| Pedestrian promenade | `incline` | `(missing)` × 26 |
| Pedestrian promenade | `ele` | `(missing)` × 26 |
| Bicycle-only lane and approaches | `foot` | `no` × 17 |
| Bicycle-only lane and approaches | `bicycle` | `(missing)` × 2, `designated` × 1, `yes` × 14 |
| Shared-use Tillary links | `foot` | `designated` × 3 |
| Shared-use Tillary links | `bicycle` | `designated` × 3 |
| Vehicle carriageways and ramps | `foot` | `(missing)` × 4, `no` × 37, `use_sidepath` × 5 |

Promenade ways with no bicycle tag — [w1228693967](https://www.openstreetmap.org/way/1228693967).

Promenade ways with explicit bicycle access — None.

Vehicle ways with no foot tag — [w25562077](https://www.openstreetmap.org/way/25562077), [w379498038](https://www.openstreetmap.org/way/379498038), [w421754059](https://www.openstreetmap.org/way/421754059), [w495315405](https://www.openstreetmap.org/way/495315405).

Promenade nodes with an elevation tag — None.

The Manhattan signalized pedestrian bike crossing joins [w983374933](https://www.openstreetmap.org/way/983374933) and [w983374935](https://www.openstreetmap.org/way/983374935), [w1518758011](https://www.openstreetmap.org/way/1518758011) at [n8866504932](https://www.openstreetmap.org/node/8866504932).

Data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0.
