"""Turn routed traces into T08 `RouteResponse` and comparison bodies (architecture §4.2–4.3).

Routing runs once on the read-only graph. Each successful route then gets its M3 profile,
statistics, segments, cues and warnings. Failures map to the §4.4 error codes: whole-request
failures raise `ApiError`, while comparison arms carry their own snap or path errors.
"""

from collections.abc import Iterable

from app.api.errors import ApiError
from app.api.state import AppState
from app.classification import segment_route
from app.elevation import build_elevation_profile, compute_statistics
from app.models import (
    CompareRequest, LevelHint, RoutePreference, RouteRequest, RouteResult, RouteStatus, RoutingMode, SnapResult,
)
from app.models.routing import comparison_arm_names
from app.navigation.cues import build_cues, route_warnings

_WHOLE_REQUEST = {RouteStatus.INVALID_REQUEST, RouteStatus.OUTSIDE_COVERAGE, RouteStatus.GRAPH_UNAVAILABLE}
_STATUS = {
    RouteStatus.INVALID_REQUEST: (422, "invalid_request", "The site cannot be selected from the endpoints."),
    RouteStatus.OUTSIDE_COVERAGE: (404, "outside_coverage", "No site covers both endpoints."),
    RouteStatus.GRAPH_UNAVAILABLE: (503, "graph_unavailable", "The site graph is not loaded."),
    RouteStatus.NO_SNAP: (404, "no_snap", "An endpoint has no compatible walkable edge within the search radius."),
    RouteStatus.NO_PATH: (404, "no_path", "No legal path connects the snapped endpoints."),
}
_DEFAULTS = {"origin_level": LevelHint.AUTO, "destination_level": LevelHint.AUTO, "preference": RoutePreference.AUTO}


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def require_ready(state: AppState) -> None:
    if not state.ready:
        raise ApiError(503, "graph_unavailable", "The routing graphs are not loaded.", {
            "manifest_status": state.manifest_status,
            "loaded_sites": sorted(site.value for site in state.graphs),
            "reason": state.failure.split(":", 1)[0] if state.failure else None,
        })


def ignored_fields(mode: RoutingMode, supplied: dict) -> list[str]:
    """Explicitly supplied non-default fields that the baseline does not use (architecture §4.1)."""
    if mode != RoutingMode.STANDARD_2D:
        return []
    return [name for name in ("origin_level", "destination_level", "preference")
            if name in supplied and supplied[name] != _DEFAULTS[name]]


def snap_diagnostics(snap: SnapResult | None) -> dict | None:
    if snap is None:
        return None
    return {
        "requested_level": snap.requested_level.value,
        "snapped_latlon": [snap.snapped_coord.lat, snap.snapped_coord.lon],
        "snap_distance_m": round(snap.horizontal_snap_distance_m, 2),
        "selected_edge_id": snap.selected_edge_id,
        "surface_kind": snap.selected_surface_kind.value,
        "effective_layer": snap.selected_effective_layer,
        "nearest_ground_m": _round(snap.nearest_ground_m),
        "nearest_elevated_m": _round(snap.nearest_elevated_m),
        "vertical_ambiguity_detected": snap.ambiguity_detected,
    }


def failure_object(route: RouteResult) -> ApiError:
    status, code, message = _STATUS[route.status]
    diagnostics = route.diagnostics
    details: dict = {"reason": diagnostics.failure_reason}
    if route.status == RouteStatus.INVALID_REQUEST:
        details["fields"] = ["site"]
    elif route.status == RouteStatus.OUTSIDE_COVERAGE:
        details["requested_site"] = route.site.value if route.site else None
    elif route.status == RouteStatus.NO_SNAP:
        details.update({
            "unsnapped_endpoints": list(diagnostics.unsnapped_endpoints),
            "unsnapped_level_hints": [level.value for level in diagnostics.unsnapped_level_hints],
            "snap_final_radius_m": diagnostics.snap_final_radius_m,
            "snapping_diagnostics": {"origin": snap_diagnostics(diagnostics.origin_snap),
                                     "destination": snap_diagnostics(diagnostics.destination_snap)},
        })
    elif route.status == RouteStatus.NO_PATH:
        details["snapping_diagnostics"] = {"origin": snap_diagnostics(diagnostics.origin_snap),
                                           "destination": snap_diagnostics(diagnostics.destination_snap)}
    return ApiError(status, code, message, details)


def route_response(state: AppState, route: RouteResult, supplied: dict) -> dict:
    """The full T08 `RouteResponse` for one successful route."""
    graph, context = state.graph(route.site), state.context(route.site)
    profile = build_elevation_profile(route, context)
    statistics = compute_statistics(profile)
    routed = segment_route(route, graph, profile)
    cues = build_cues(route, graph, routed, statistics)
    diagnostics = route.diagnostics
    summary = {
        "distance_m": round(route.physical_distance_m, 2),
        "cost_equiv_m": round(route.generalized_cost, 2),
        "estimated_duration_s": None,
        **statistics.to_summary_fields(),
        "classification_model": routed.classification_model,
        "vertical_transitions_count": routed.vertical_transitions_count,
        "uses_elevated_structure": routed.uses_elevated_structure,
        "segment_class_breakdown_m": {k: round(v, 2) for k, v in routed.segment_class_breakdown_m.items()},
    }
    return {
        "site": route.site.value,
        "graph_version": route.graph_version,
        "mode": route.mode.value,
        "preference": route.preference.value if route.preference is not None else None,
        "step_free": route.step_free,
        "ignored_fields": ignored_fields(route.mode, supplied),
        "summary": summary,
        "snapping_diagnostics": {"origin": snap_diagnostics(diagnostics.origin_snap),
                                 "destination": snap_diagnostics(diagnostics.destination_snap)},
        "geometry": routed.to_feature_collection(),
        "elevation_profile": routed.profile.to_public(),
        "segments": [s.to_public() for s in routed.segments],
        "navigation_cues": [c.to_public() for c in cues],
        "warnings": list(route_warnings(route, statistics)),
    }


def handle_route(state: AppState, request: RouteRequest, supplied: dict) -> dict:
    require_ready(state)
    route = state.router.route(request)
    if route.status != RouteStatus.OK:
        raise failure_object(route)
    return route_response(state, route, supplied)


def _delta(first: float | None, second: float | None) -> float | None:
    return None if first is None or second is None else round(second - first, 2)


def _differences(names: tuple[str, str], arms: tuple[dict, dict], routes: tuple[RouteResult, RouteResult]) -> list[str]:
    (a, b), (ra, rb) = arms, routes
    sa, sb = a["summary"], b["summary"]
    out = []
    delta = round(sb["distance_m"] - sa["distance_m"], 2)
    same_path = [e.edge_id for e in ra.edges] == [e.edge_id for e in rb.edges]
    if same_path:
        out.append(f"Both arms follow the same path ({sa['distance_m']:.2f} m).")
    elif delta == 0:
        out.append(f"The arms take different paths of equal length ({sa['distance_m']:.2f} m).")
    else:
        shorter, longer = (names[1], names[0]) if delta < 0 else (names[0], names[1])
        out.append(f"The {shorter} arm is {abs(delta):.2f} m shorter than the {longer} arm.")
    uses = [n for n, s in zip(names, (sa, sb)) if s["uses_elevated_structure"]]
    if len(uses) == 1:
        out.append(f"Only the {uses[0]} arm uses an elevated structure.")
    for name, route in zip(names, routes):
        connectors = list(route.diagnostics.verified_connector_ids_used)
        if connectors:
            out.append(f"The {name} arm uses {len(connectors)} vertical connector(s): {', '.join(connectors)}.")
    if sa["elevation_model"] != sb["elevation_model"]:
        out.append(f"Heights compare the {names[0]} {sa['elevation_model']} profile against the "
                   f"{names[1]} {sb['elevation_model']} profile on the same horizontal positions."
                   if same_path else
                   f"Heights use {sa['elevation_model']} for {names[0]} and {sb['elevation_model']} for {names[1]}.")
    if sa["classification_model"] != sb["classification_model"]:
        out.append(f"Segments use {sa['classification_model']} classes for {names[0]} and "
                   f"{sb['classification_model']} classes for {names[1]}.")
    for name, summary in zip(names, (sa, sb)):
        if not summary["profile_complete"]:
            out.append(f"The {name} elevation profile is partial, so its ascent and descent totals are null.")
    return out


def compare_diff(names: tuple[str, str], arms: tuple[dict, dict], routes: tuple[RouteResult, RouteResult]) -> dict:
    """Public diff, second minus first (contract lock §3.4)."""
    (a, b) = arms
    sa, sb = a["summary"], b["summary"]

    def layer_changed(endpoint: str) -> bool | None:
        x, y = (arm["snapping_diagnostics"][endpoint] for arm in arms)
        if x is None or y is None or x["effective_layer"] is None or y["effective_layer"] is None:
            return None
        return x["effective_layer"] != y["effective_layer"]

    return {
        "distance_delta_m": round(sb["distance_m"] - sa["distance_m"], 2),
        "ascent_delta_m": _delta(sa["total_ascent_m"], sb["total_ascent_m"]),
        "max_elevation_delta_m": _delta(sa["max_elevation_m"], sb["max_elevation_m"]),
        "snapping_layer_changed": {"origin": layer_changed("origin"), "destination": layer_changed("destination")},
        "valid_access_connectors_used": {name: list(route.diagnostics.verified_connector_ids_used)
                                         for name, route in zip(names, routes)},
        "key_differences": _differences(names, arms, routes),
    }


def handle_compare(state: AppState, request: CompareRequest, supplied: dict) -> dict:
    require_ready(state)
    result = state.router.compare(request)
    names = comparison_arm_names(request.comparison_type)
    routes = tuple(result.routes[name] for name in names)
    if routes[0].status in _WHOLE_REQUEST and routes[0].status == routes[1].status:
        raise failure_object(routes[0])
    envelopes, bodies = {}, []
    for name, route in zip(names, routes):
        if route.status == RouteStatus.OK:
            body = route_response(state, route, supplied)
            envelopes[name] = {"route": body, "error": None}
            bodies.append(body)
        else:
            envelopes[name] = {"route": None, "error": failure_object(route).error_object()}
    diff = compare_diff(names, tuple(bodies), routes) if len(bodies) == 2 else None
    return {
        "site": result.site.value if result.site else None, "graph_version": result.graph_version,
        "comparison_type": request.comparison_type.value, "routes": envelopes, "diff": diff,
    }


def supplied_fields(request: RouteRequest | CompareRequest, extra: Iterable[str] = ()) -> dict:
    return {name: getattr(request, name) for name in (*request.model_fields_set, *extra) if hasattr(request, name)}
