# Research & Investigation

## 1. Domain & Vertical Pedestrian Routing Problem Analysis

### 1.1 Position, level, connectivity, and elevation

The High Line near West 19th Street and the Brooklyn Bridge promenade expose the same problem at different scales. At a street crossing beneath the High Line, a sidewalk and the park deck can occupy the same projected position. The promenade crosses the East River on an elevated structure and connects to the street network through its approaches. In both cases, a walker’s position on the map leaves their walking surface ambiguous. [Friends of the High Line visitor map](https://files.thehighline.org/pdf/High_Line_Pocket_Guide_Web.pdf#page=6), [NYC DOT Brooklyn Bridge overview](https://www.nyc.gov/html/dot/html/infrastructure/brooklyn-bridge.shtml)

| Concept | What it describes | High Line example |
| --- | --- | --- |
| Horizontal position | Latitude and longitude, used to locate nearby path geometry | The sidewalk under the viaduct and the deck above it overlap in plan view. |
| Relative vertical level | Local stacking order of paths at an overlap | The park deck is above the street. That ordering supplies no height in metres. |
| Physical connectivity | Where a walker can transfer between paths, subject to pedestrian access | A mapped stairway or other usable access link connects the street to the deck. At a grade-separated crossing the two paths continue independently. |
| Absolute walking-surface elevation | Height of the traversed surface relative to a stated vertical datum | Street and deck have separate elevations. Their difference describes the height gained on an access link. |

Even a centimetre-accurate height model leaves the transfer decision unresolved. Two surfaces at different heights might be linked by a ramp somewhere along the route. Two paths at the same height might be separated by a fence. Routing needs a continuous chain of usable pedestrian connections from the selected origin surface to the selected destination surface. OpenStreetMap reflects this distinction by using shared nodes for physical junctions and separate nodes at disconnected crossings. [OpenStreetMap node guidance](https://wiki.openstreetmap.org/wiki/Nodes#Usage)

Phone altitude can be supporting evidence for surface selection, with uncertainty. In dense streets, buildings can block GNSS signals or reflect them along multiple paths. A position report alone may leave both the street and the deck plausible. [GPS.gov accuracy guidance](https://www.gps.gov/gps-accuracy)

### 1.2 Graph construction and endpoint snapping

1. **Graph construction.** A builder that connects every projected intersection can create a false junction under the High Line. A route can then switch from deck to street halfway through a trip without traversing a connector. Preserve the grade separation at crossings and connect surfaces where pedestrians can physically transfer.
2. **Endpoint snapping.** Snapping assigns an input coordinate to a position on a walkable path. Even with a correct graph, a nearest-edge lookup in two dimensions can attach a street-level origin to the deck if the deck is horizontally closer. The same error can occur at the destination. Evaluate candidates using the intended walking surface when it is known. If it remains ambiguous, expose the choice or make any fallback assumption visible.

```mermaid
flowchart LR
    A["High Line deck"] -->|"False junction inserted at crossing"| B["Street below"]
    C["Origin on street"] -->|"Nearest edge in 2D"| D["Wrong starting surface on deck"]
    E["Origin on street"] -->|"Snap to street path"| F["Walk to verified access"]
    F -->|"Traverse the connector"| G["High Line deck"]
```

For the High Line comparison, use street and deck endpoints in the same corridor with explicit surface intent. Separately, give both routing modes the same intended trip to show where their behavior differs. Similar map traces can represent different routes, so compare the selected surfaces, access links, and profile as well as the line on the map.

### 1.3 Terrain, top surface, and walking surface

| Elevation representation | What it describes | What a route sample can show |
| --- | --- | --- |
| Bare-earth terrain (DTM) | Ground and, where modeled, the water surface. USGS bare-earth products remove bridge decks. | Under the High Line it can follow the terrain below the deck. On the Brooklyn Bridge main span it can return the East River surface below the walker. |
| Digital surface model (DSM) from first returns | A derived raster whose cells can represent exposed upper surfaces. Raw LiDAR returns are points used to build such a raster. | A High Line tree canopy or a Brooklyn Bridge tower or cable can contribute returns above the walking surface and create false peaks. |
| Walking-surface elevation | Height along the actual sidewalk, deck, stair, ramp, or elevator path | A deck profile follows the promenade and bridge approaches. A High Line access profile captures the height change between street and park. |

The distinction above describes what each surface can represent. A route profile needs evidence tied to the path being walked and a consistent vertical datum. Report measured and estimated heights as such, and keep unknown heights visible so profile gaps do not become fictitious ascents or descents. The place examples here are qualitative and supply no survey heights. [USGS bare-earth DEM surface treatments](https://www.usgs.gov/ngp-standards-and-specifications/lidar-base-specification-digital-elevation-model-surface), [USGS first-return raster specification](https://www.usgs.gov/ngp-standards-and-specifications/lidar-base-specification-appendix-7-common-data-upgrades)

```mermaid
flowchart TB
    U["Upper surfaces: tower or cable returns"]
    P["Walking surface: Brooklyn Bridge promenade"]
    W["Bare-earth product: water surface below the span"]
    U --- P
    P --- W
```

### 1.4 What the prototype must demonstrate

| Output | Failure it addresses | Observable result |
| --- | --- | --- |
| Walking route geometry | A false junction or wrong snap puts the walker on an unreachable surface. | Street and High Line deck trips can be distinguished. A route switches between them only via a usable access link. |
| Elevation profile | Terrain samples hide deck height and can invent a descent to the river. | Plot walking-surface height by distance. Show ascent and descent where estimates support them, including the sustained grade of bridge approaches. |
| Segment classifications | Generic path labels hide how the trip changes surface or level. | Identify `street`, `stairs`, `ramp`, `elevator`, `elevated-path`, `bridge`, and `underpass` where supported by the route data. This gives the router and cue generator evidence about the kind of transition involved. |
| Natural-language navigation cues | A geometry-only turn omits what to do at a level change. | Announce the action before the decision point, with a recognizable location when available. Examples include “Take the stairs up to the High Line at Gansevoort Street” and “Continue along the Brooklyn Bridge promenade. The path climbs gradually ahead.” |

An audio cue depends on the route selecting the correct walking surface and access link. The route determines where the action occurs, the segment classification determines what action to say, and the elevation profile helps determine direction and whether a grade is worth announcing.

## 2. OpenStreetMap Multi-Level Pedestrian Data Model

### 2.1 Elements and pedestrian connectivity

OpenStreetMap (OSM) stores node positions as latitude and longitude. It represents vertical context through tags on elements and through the connections between them. [OSM Elements](https://wiki.openstreetmap.org/wiki/Elements)

| Element | Structure | Routing use |
| --- | --- | --- |
| Node | Identified coordinate with optional tags | A way vertex, a junction shared by ways, or a tagged feature such as an elevator, crossing, or gate. |
| Way | Ordered sequence of nodes with optional tags | A sidewalk, staircase, bridge segment, or other linear feature. A closed way can also describe an area, such as a pedestrian plaza, when its tags indicate area semantics. Node order defines the forward direction. |
| Relation | Ordered list of node, way, or relation members with optional roles | Groups features such as a walking route or a multipolygon. A restriction relation can constrain a maneuver. Group membership alone creates no pedestrian junction. |

For two mapped linear ways, a shared node ID is the normal evidence of a junction. Access tags, barriers, directional restrictions, and the semantics of elevators can still constrain traversal there. At a grade-separated crossing without a shared node, keep the ways disconnected even if their lines intersect in plan view. A missing shared node at an apparent same-level junction can also be a mapping gap. A visual crossing alone cannot distinguish those cases. [OSM Node guidance](https://wiki.openstreetmap.org/wiki/Nodes#Usage), [Guidelines for pedestrian navigation](https://wiki.openstreetmap.org/wiki/Guidelines_for_pedestrian_navigation)

```mermaid
flowchart LR
    A["Sidewalk A"] --- J(("Shared junction node")) --- B["Sidewalk B"]
    D["Elevated path"] -.- X["2D crossing with separate node IDs"] -.- S["Street below"]
    L["Lower landing"] --- E["Elevator transition"] --- U["Upper landing"]
```

### 2.2 Layer, level, and elevation

| Key | What it records | How to use it |
| --- | --- | --- |
| `layer` | Local stacking order where features overlap, commonly expressed with integers from `-5` to `5` | `layer=1` places a feature above a nearby feature on layer `0` at an overlap. A value carries no distance in metres. Preserve the distinction between an explicit value and a missing tag when checking an elevated segment. |
| `level` | A floor index scoped to a building, station, or similarly mapped structure | By convention, `0` is the ground floor and `-1` is below it. A list such as `level=0;1` can describe floors served by a connector. The floor label a visitor sees may use a different numbering scheme. |
| `ele` | Elevation in metres above the EGM96 geoid by OSM convention | Confirm the tagged feature and datum before using the value. For ground-standing structures, the OSM guidance calls for the surrounding ground elevation. A structure-level value alone cannot establish the walking-deck profile. |

[OSM layer](https://wiki.openstreetmap.org/wiki/Key:layer), [OSM level](https://wiki.openstreetmap.org/wiki/Key:level), [OSM elevation](https://wiki.openstreetmap.org/wiki/Key:ele)

### 2.3 Structures and vertical connectors

| Tag | Routing interpretation and limits | OSM guidance |
| --- | --- | --- |
| `bridge=*` | Indicates the way is carried on a bridge or viaduct. A span may join its approach at a valid shared node even when their tags differ. Check adjoining ways before labeling an untagged continuation as ground. | [Bridge](https://wiki.openstreetmap.org/wiki/Key:bridge) |
| `tunnel=*`, `covered=*` | A tunnel and a passage through a building describe different kinds of enclosure. `tunnel=building_passage` or `covered=yes` can occur above ground. Classifying an underpass requires evidence about which structure the path passes beneath. | [Tunnel](https://wiki.openstreetmap.org/wiki/Key:tunnel), [Building passage](https://wiki.openstreetmap.org/wiki/Tag:tunnel%3Dbuilding_passage), [Covered](https://wiki.openstreetmap.org/wiki/Key:covered) |
| `highway=steps` | A stair way connects its mapped landings. `step_count` records count when present. `conveying` can indicate an escalator and constrain travel direction. | [Steps](https://wiki.openstreetmap.org/wiki/Tag:highway%3Dsteps) |
| `incline=*` | `up`, `down`, signed percentages, and degrees follow the way's node order. `incline=up` describes descent when traversed in reverse. A numerical tag can describe the steepest part of a section, so using it as the average grade can distort a height profile. | [Incline](https://wiki.openstreetmap.org/wiki/Key:incline) |
| `ramp=*` | On steps, this describes a ramp associated with the staircase. `ramp:bicycle=yes` can indicate a channel for pushing a bike. A separately mapped step-free ramp can be a `highway=footway` with `incline=*`. Identify its function from path and connector context. Grade alone also applies to ordinary sloping sidewalks. | [Ramp](https://wiki.openstreetmap.org/wiki/Key:ramp) |
| `highway=elevator` | Can be mapped as a node, an area with doors, or an open way for an inclined elevator. For a point elevator, keep distinct landing states when their served levels and connections are supported. Near-zero horizontal distance can still mean a transfer with waiting and travel time. | [Elevator](https://wiki.openstreetmap.org/wiki/Tag:highway%3Delevator) |

### 2.4 Pedestrian access and ambiguity checks

- **Mode access.** Use applicable pedestrian defaults for the way class, with general `access` and more specific `foot` restrictions or permissions. For example, `access=no` with `foot=yes` permits walking, while `foot=no` excludes the way from ordinary pedestrian routes. A bridge label supplies structural context. The roadway, promenade, and cycleway each need their own access check. [Access](https://wiki.openstreetmap.org/wiki/Key:access), [Foot](https://wiki.openstreetmap.org/wiki/Key:foot)
- **Sidewalk geometry.** A street can carry `sidewalk=both` or other side-specific tags. Sidewalks can also be separate `highway=footway` ways with `footway=sidewalk`, joined by features such as `footway=crossing`. Prefer mapped pedestrian geometry where available and connected. Treat the carriageway tag and separate way as two representations of the same sidewalk when the data supports that match. [Sidewalk](https://wiki.openstreetmap.org/wiki/Key:sidewalk), [Guidelines for pedestrian navigation](https://wiki.openstreetmap.org/wiki/Guidelines_for_pedestrian_navigation)
- **Level continuity.** Inspect a High Line segment with a missing `layer` or `bridge` tag alongside its connected deck segments. An enclosed passage can carry the same walking surface through a building. A routing transition needs evidence at the connector or approach, even if an attribute changes.
- **Connector integrity.** Confirm that a stair or ramp has usable links at both ends. A visible gap may be a missing sidewalk junction. When an incline tag is missing or conflicts with the landings, use independently supported direction where available and keep unresolved direction unknown.
- **Availability and accessibility.** Check mapped `opening_hours`, conditional access, barriers, `wheelchair`, and surface information where present. A connected elevator or walkway can be closed in practice. A ramp tag alone cannot establish step-free access through the whole route. [Opening hours](https://wiki.openstreetmap.org/wiki/Key:opening_hours), [Wheelchair](https://wiki.openstreetmap.org/wiki/Key:wheelchair)

The High Line and Brooklyn Bridge audits should record OSM element IDs, the observed tag values, shared-node evidence at access points, and gaps between the mapped network and published access information.
