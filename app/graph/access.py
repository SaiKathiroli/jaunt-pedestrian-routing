"""Conservative access policy for the two pinned pedestrian extracts."""

from collections.abc import Mapping, Set
from dataclasses import dataclass

from app.models import OSMWay, SiteId, StepFreeStatus

STREETS = frozenset({
    "residential", "living_street", "service", "unclassified", "tertiary", "secondary", "primary",
    "tertiary_link", "secondary_link", "primary_link",
})
FOOT_PATHS = frozenset({"footway", "pedestrian", "path", "steps"})
ALLOW_FOOT = frozenset({"yes", "designated", "permissive", "official"})
DENY = frozenset({"no", "private", "use_sidepath", "restricted", "destination", "customers", "permit", "emergency"})
MAJOR_ROADS = frozenset({"motorway", "motorway_link", "trunk", "trunk_link"})


@dataclass(frozen=True, slots=True)
class AccessDecision:
    allowed: bool
    reason: str
    allow_forward: bool = False
    allow_backward: bool = False
    is_forbidden_bridge_corridor: bool = False


def access_restriction(tags: Mapping[str, str]) -> str | None:
    foot, access = tags.get("foot"), tags.get("access")
    if foot in DENY:
        return f"foot_{foot}"
    if access in DENY and foot not in ALLOW_FOOT:
        return f"access_{access}"
    if tags.get("foot:conditional") or (tags.get("access:conditional") and foot not in ALLOW_FOOT):
        return "unresolved_conditional_access"
    return None


def pedestrian_directions(tags: Mapping[str, str]) -> tuple[bool, bool]:
    direction = tags.get("oneway:foot")
    if direction is None and tags.get("highway") in FOOT_PATHS | {"elevator"}:
        direction = tags.get("conveying") or tags.get("oneway")
    forward = direction not in {"-1", "backward"} and tags.get("foot:forward") not in DENY
    backward = direction not in {"yes", "1", "true", "forward"} and tags.get("foot:backward") not in DENY
    forward = forward and not tags.get("foot:forward:conditional")
    backward = backward and not tags.get("foot:backward:conditional")
    return bool(forward), bool(backward)


def evaluate_pedestrian_access(
    way: OSMWay, site: SiteId, *, forbidden_way_ids: Set[str] = frozenset(),
) -> AccessDecision:
    tags = way.tags
    highway = tags.get("highway")
    if way.osm_id in forbidden_way_ids or (
        site == SiteId.BROOKLYN_BRIDGE and highway in STREETS | MAJOR_ROADS
        and tags.get("name") in {"Brooklyn Bridge", "Brooklyn Bridge Boulevard"}
    ):
        return AccessDecision(False, "audited_bridge_motor_or_bicycle_corridor", is_forbidden_bridge_corridor=True)
    if highway not in FOOT_PATHS | STREETS | {"cycleway", "elevator"}:
        return AccessDecision(False, f"non_pedestrian_highway:{highway or 'none'}")
    restriction = access_restriction(tags)
    if restriction:
        return AccessDecision(False, restriction)
    if tags.get("area") == "yes" or (highway == "elevator" and way.node_ids[0] == way.node_ids[-1]):
        return AccessDecision(False, "area_perimeter")
    if highway == "cycleway" and tags.get("foot") not in ALLOW_FOOT:
        return AccessDecision(False, "bicycle_only_cycleway")
    if highway == "path" and tags.get("bicycle") == "designated" and tags.get("foot") not in ALLOW_FOOT:
        return AccessDecision(False, "bicycle_designated_path")
    if tags.get("footway") == "crossing" and tags.get("crossing") == "no":
        return AccessDecision(False, "crossing_prohibited")
    if highway in STREETS:
        sidewalks = {tags.get(key) for key in ("sidewalk", "sidewalk:both", "sidewalk:left", "sidewalk:right")}
        if "separate" in sidewalks and not (sidewalks & {"yes", "both", "left", "right"}):
            return AccessDecision(False, "use_mapped_sidewalk")
    forward, backward = pedestrian_directions(tags)
    return AccessDecision(forward or backward, "walkable" if forward or backward else "no_walking_direction",
                          forward, backward)


def step_free_status(*tag_sets: Mapping[str, str]) -> StepFreeStatus:
    if any(
        tags.get("highway") == "steps" or tags.get("wheelchair") == "no"
        or tags.get("kerb") in {"raised", "rolled"} or tags.get("barrier") in {"stile", "turnstile"}
        for tags in tag_sets
    ):
        return StepFreeStatus.BLOCKED
    if any(tags.get("wheelchair") == "limited" for tags in tag_sets):
        return StepFreeStatus.UNKNOWN
    return StepFreeStatus.ELIGIBLE
