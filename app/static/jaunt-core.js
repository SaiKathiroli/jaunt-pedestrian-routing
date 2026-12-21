/* Pure helpers shared by the interface and the Node tests. No DOM, no Leaflet, no Chart.js.
 *
 * Every function reads API payloads as delivered: it never recomputes heights, grades or
 * completeness, never sorts or de-duplicates profile samples, and never turns null into 0.
 */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.JauntCore = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var MINUS = "\u2212";

  var SEMANTIC = {
    "elevated-path": { color: "#7c3aed", dash: null, weight: 6, label: "Elevated path (includes covered Chelsea Market deck)", symbol: "━" },
    "bridge": { color: "#0369a1", dash: null, weight: 6, label: "Pedestrian bridge", symbol: "━" },
    "stairs": { color: "#d97706", dash: "3 6", weight: 5, label: "Stairs (vertical connector)", symbol: "┅" },
    "ramp": { color: "#0f766e", dash: "12 5", weight: 5, label: "Ramp (sloped connector)", symbol: "╍" },
    "elevator": { color: "#15803d", dash: null, weight: 5, label: "Elevator (zero-run point transfer)", symbol: "⇅" },
    "underpass": { color: "#b91c1c", dash: "1 6", weight: 5, label: "Underpass (verified structure overhead)", symbol: "┈" },
    "street": { color: "#475569", dash: null, weight: 4, label: "Street or ground walkway", symbol: "─" }
  };
  var RAW = {
    "steps": { color: "#b45309", dash: "3 6", weight: 4, symbol: "┅" },
    "elevator": { color: "#15803d", dash: null, weight: 4, symbol: "⇅" }
  };
  var RAW_DEFAULT = { color: "#64748b", dash: null, weight: 4, symbol: "─" };

  function isNum(value) {
    return value !== null && value !== undefined && typeof value === "number" && isFinite(value);
  }

  function segmentStyle(segmentClass, model) {
    if (model === "semantic") {
      var semantic = SEMANTIC[segmentClass];
      if (semantic) { return semantic; }
    }
    var raw = RAW[segmentClass] || RAW_DEFAULT;
    return { color: raw.color, dash: raw.dash, weight: raw.weight, symbol: raw.symbol, label: "Raw OSM: " + segmentClass };
  }

  // ---------------------------------------------------------------- profile series

  function profileSeries(profile, key) {
    return (profile || []).map(function (sample) {
      return { x: sample.distance_m, y: isNum(sample[key]) ? sample[key] : null, sample: sample };
    });
  }

  function hasKnown(profile, key) {
    return (profile || []).some(function (sample) { return isNum(sample[key || "elevation_m"]); });
  }

  function unknownIntervals(profile) {
    var out = [];
    var samples = profile || [];
    var i = 0;
    while (i < samples.length) {
      if (isNum(samples[i].elevation_m) || isBounded(samples[i])) { i += 1; continue; }
      var j = i;
      while (j + 1 < samples.length && !isNum(samples[j + 1].elevation_m) && !isBounded(samples[j + 1])) { j += 1; }
      var start = i > 0 ? samples[i - 1].distance_m : samples[i].distance_m;
      var end = j + 1 < samples.length ? samples[j + 1].distance_m : samples[j].distance_m;
      if (end > start) { out.push({ start: start, end: end, firstIndex: i, lastIndex: j }); }
      i = j + 1;
    }
    return out;
  }

  function isBounded(sample) {
    return sample.confidence === "bounded_estimate" && Array.isArray(sample.range_m) && sample.range_m.length === 2 &&
      isNum(sample.range_m[0]) && isNum(sample.range_m[1]);
  }

  function boundedBands(profile) {
    var lower = [], upper = [], any = false;
    (profile || []).forEach(function (sample) {
      var bounded = isBounded(sample);
      any = any || bounded;
      lower.push({ x: sample.distance_m, y: bounded ? sample.range_m[0] : null, sample: sample });
      upper.push({ x: sample.distance_m, y: bounded ? sample.range_m[1] : null, sample: sample });
    });
    return { lower: lower, upper: upper, present: any };
  }

  function zeroRuns(profile, segments) {
    var out = [];
    var samples = profile || [];
    for (var i = 0; i + 1 < samples.length; i += 1) {
      if (samples[i].distance_m === samples[i + 1].distance_m) {
        var segment = (segments || [])[samples[i + 1].segment_index];
        var lift = segment && segment.segment_class === "elevator";
        out.push({ x: samples[i].distance_m, index: i, label: lift ? "Elevator" : "Zero-run transfer",
          known: isNum(samples[i].elevation_m) && isNum(samples[i + 1].elevation_m) });
      }
    }
    return out;
  }

  function isolatedPoints(series) {
    var marks = [];
    for (var i = 0; i < series.length; i += 1) {
      var here = series[i];
      if (!isNum(here.y)) { marks.push(false); continue; }
      var before = i > 0 ? series[i - 1] : null, after = i + 1 < series.length ? series[i + 1] : null;
      var leftGap = !before || !isNum(before.y) || before.x === here.x;
      var rightGap = !after || !isNum(after.y) || after.x === here.x;
      marks.push(leftGap && rightGap);
    }
    return marks;
  }

  function valueRange(profiles) {
    var min = null, max = null;
    (profiles || []).forEach(function (profile) {
      (profile || []).forEach(function (sample) {
        [sample.elevation_m, sample.ground_dtm_m].concat(isBounded(sample) ? sample.range_m : []).forEach(function (v) {
          if (isNum(v)) { min = min === null ? v : Math.min(min, v); max = max === null ? v : Math.max(max, v); }
        });
      });
    });
    if (min === null) { return null; }
    var pad = Math.max(1, (max - min) * 0.08);
    return { min: Math.floor(min - pad), max: Math.ceil(max + pad), crossesZero: min - pad < 0 && max + pad > 0 };
  }

  function nearestSample(profile, distance, tolerance) {
    var best = null;
    (profile || []).forEach(function (sample) {
      var gap = Math.abs(sample.distance_m - distance);
      if (gap <= tolerance && (!best || gap < best.gap)) { best = { gap: gap, sample: sample }; }
    });
    return best ? best.sample : null;
  }

  // ---------------------------------------------------------------- comparison helpers

  function flatEdges(route) {
    if (!route) { return null; }
    var edges = [];
    route.segments.forEach(function (segment) { edges.push.apply(edges, segment.edge_ids); });
    return edges;
  }

  function identicalGeometry(a, b) {
    var x = flatEdges(a), y = flatEdges(b);
    return !!x && !!y && x.length === y.length && x.every(function (edge, i) { return edge === y[i]; });
  }

  function armNames(comparisonType) {
    return comparisonType === "elevated_vs_street"
      ? { firstKey: "elevated", secondKey: "street", first: "Elevated route", second: "Street route",
          firstTitle: "Elevated (High Line)", secondTitle: "Street" }
      : { firstKey: "baseline", secondKey: "elevation_aware", first: "Baseline route", second: "Elevation-aware route",
          firstTitle: "Baseline (standard 2D)", secondTitle: "Elevation-aware" };
  }

  // ---------------------------------------------------------------- formatting

  function signed(value, digits) {
    var text = Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    return (value < 0 ? MINUS : value > 0 ? "+" : "") + text;
  }

  function meters(value, digits) {
    if (!isNum(value)) { return null; }
    var d = digits === undefined ? 2 : digits;
    var text = Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
    return (value < 0 ? MINUS : "") + text + " m";
  }

  function coverage(summary) {
    var distance = summary.distance_m, covered = summary.profile_covered_distance_m;
    var pct = distance > 0 ? (covered / distance) * 100 : (summary.profile_complete ? 100 : 0);
    return { pct: pct, text: pct.toFixed(1) + "% (" + meters(covered) + " of " + meters(distance) + ")" };
  }

  function summaryRows(route) {
    var s = route.summary;
    var partial = s.profile_complete === false;
    var breakdown = Object.keys(s.segment_class_breakdown_m || {}).map(function (key) {
      var length = s.segment_class_breakdown_m[key];
      var share = s.distance_m > 0 ? (length / s.distance_m) * 100 : 0;
      return { segment_class: key, distance_m: length, share_pct: share,
        text: key + " " + meters(length) + " (" + share.toFixed(1) + "%)" };
    });
    return [
      { key: "distance_m", label: "Walked distance", value: meters(s.distance_m) },
      { key: "cost_equiv_m", label: "Routing cost (weighted)", value: isNum(s.cost_equiv_m) ? s.cost_equiv_m.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " m-eq" : "Unavailable",
        note: "Optimization objective, not walked distance" },
      { key: "estimated_duration_s", label: "Estimated duration", value: isNum(s.estimated_duration_s) ? Math.round(s.estimated_duration_s) + " s" : "Unavailable" },
      { key: "profile_complete", label: "Elevation profile", value: s.profile_complete ? "Complete elevation" : "Partial elevation",
        flag: s.profile_complete ? "ok" : "warn" },
      { key: "profile_covered_distance_m", label: "Profile coverage", value: coverage(s).text },
      { key: "total_ascent_m", label: "Total ascent", value: isNum(s.total_ascent_m) ? meters(s.total_ascent_m) : "Incomplete",
        flag: isNum(s.total_ascent_m) ? null : "warn" },
      { key: "total_descent_m", label: "Total descent", value: isNum(s.total_descent_m) ? meters(s.total_descent_m) : "Incomplete",
        flag: isNum(s.total_descent_m) ? null : "warn" },
      { key: "min_elevation_m", label: partial ? "Min (known samples)" : "Min elevation", value: meters(s.min_elevation_m) || "Unavailable" },
      { key: "max_elevation_m", label: partial ? "Max (known samples)" : "Max elevation", value: meters(s.max_elevation_m) || "Unavailable" },
      { key: "vertical_transitions_count", label: "Vertical transfers", value: String(s.vertical_transitions_count) },
      { key: "unknown_vertical_transitions_count", label: "Transfers with unknown height", value: String(s.unknown_vertical_transitions_count),
        flag: s.unknown_vertical_transitions_count > 0 ? "warn" : null },
      { key: "segment_class_breakdown_m", label: "Segment classes", value: breakdown.map(function (b) { return b.text; }).join(" · "),
        breakdown: breakdown }
    ];
  }

  function modelStrip(route) {
    var s = route.summary;
    var items = ["Elevation model: " + s.elevation_model, "Classes: " + s.classification_model,
      "Datum: " + (s.elevation_datum || "none (no known heights)"),
      "Elevated structure: " + (s.uses_elevated_structure ? "used" : "not used")];
    if (route.ignored_fields && route.ignored_fields.length) { items.push("Ignored by this mode: " + route.ignored_fields.join(", ")); }
    return items;
  }

  function diffFindings(payload) {
    var names = armNames(payload.comparison_type);
    var first = payload.routes[names.firstKey], second = payload.routes[names.secondKey];
    if (!payload.diff) {
      var failed = [names.firstKey, names.secondKey].filter(function (k) { return payload.routes[k] && payload.routes[k].error; });
      var label = function (k) { return (k === names.firstKey ? names.first : names.second) + " failed (" + payload.routes[k].error.code + ")"; };
      return { available: false, names: names,
        headline: failed.length === 2 ? "Comparison metrics unavailable because both arms failed: " + label(failed[0]) + ", " + label(failed[1]) + "."
          : failed.length === 1 ? "Comparison metrics unavailable because " + label(failed[0]) + ". The successful arm remains fully inspectable below."
          : "Comparison metrics unavailable.",
        failed: failed.map(function (k) { return { arm: k, code: payload.routes[k].error.code }; }) };
    }
    var diff = payload.diff;
    var d = diff.distance_delta_m;
    var headline;
    if (d < 0) { headline = names.second + " is " + Math.abs(d).toFixed(2) + " m shorter than " + names.first + " (" + signed(d, 2) + " m)"; }
    else if (d > 0) { headline = names.second + " is " + d.toFixed(2) + " m longer than " + names.first + " (" + signed(d, 2) + " m)"; }
    else { headline = "Equal physical distance (0.00 m delta)"; }
    function layer(value) { return value === null || value === undefined ? "Unknown" : value ? "Changed" : "Unchanged"; }
    var versions = [first.route && first.route.graph_version, second.route && second.route.graph_version];
    return {
      available: true, names: names, headline: headline,
      chips: [
        { key: "distance_delta_m", label: "Distance (" + names.second + " " + MINUS + " " + names.first + ")", value: signed(d, 2) + " m" },
        { key: "ascent_delta_m", label: "Ascent difference", value: isNum(diff.ascent_delta_m) ? signed(diff.ascent_delta_m, 2) + " m" : "Unavailable (incomplete elevation profile)" },
        { key: "max_elevation_delta_m", label: "Max elevation difference", value: isNum(diff.max_elevation_delta_m) ? signed(diff.max_elevation_delta_m, 2) + " m" : "Unavailable" },
        { key: "origin_layer", label: "Origin snap layer", value: layer(diff.snapping_layer_changed && diff.snapping_layer_changed.origin) },
        { key: "destination_layer", label: "Destination snap layer", value: layer(diff.snapping_layer_changed && diff.snapping_layer_changed.destination) },
        { key: "graph_version", label: "Graph version", value: versions[0] && versions[0] === versions[1] ? "Identical on both arms" : "Differs" }
      ],
      connectors: [names.firstKey, names.secondKey].map(function (key) {
        var used = (diff.valid_access_connectors_used || {})[key] || [];
        return { arm: key, title: key === names.firstKey ? names.firstTitle : names.secondTitle, ids: used,
          text: used.length ? used.join(", ") : "None" };
      }),
      keyDifferences: (diff.key_differences || []).slice()
    };
  }

  // ---------------------------------------------------------------- segments and legend

  function segmentRows(route) {
    var features = (route.geometry && route.geometry.features) || [];
    var model = route.summary.classification_model;
    return route.segments.map(function (segment) {
      var props = (features[segment.segment_index] || {}).properties || {};
      var lift = segment.segment_class === "elevator" && segment.distance_m === 0;
      return {
        segment_index: segment.segment_index, segment_class: segment.segment_class,
        style: segmentStyle(segment.segment_class, model),
        name: segment.name || "Unnamed segment",
        length: lift ? "0 m (point lift)" : meters(segment.distance_m),
        layer: segment.effective_layer === null || segment.effective_layer === undefined ? "Unknown" : String(segment.effective_layer),
        elevation: (meters(props.elevation_start_m) || "Unknown") + " → " + (meters(props.elevation_end_m) || "Unknown"),
        grade: isNum(segment.avg_grade_pct) ? signed(segment.avg_grade_pct, 2) + "%" : "N/A",
        sources: (props.osm_way_ids && props.osm_way_ids.length ? props.osm_way_ids.join(", ") : "—") +
          (segment.connector_id ? " · " + segment.connector_id : ""),
        start_m: null, end_m: null
      };
    });
  }

  function segmentExtents(route) {
    var extents = {}, travelled = 0;
    route.segments.forEach(function (segment) {
      extents[segment.segment_index] = { start: travelled, end: travelled + segment.distance_m };
      travelled += segment.distance_m;
    });
    return extents;
  }

  function legendEntries(routes) {
    var entries = {}, models = {};
    (routes || []).forEach(function (route) {
      if (!route) { return; }
      var model = route.summary.classification_model;
      models[model] = true;
      var breakdown = (route.summary && route.summary.segment_class_breakdown_m) || {};
      var seen = {};
      route.segments.forEach(function (segment) {
        var key = model + ":" + segment.segment_class;
        if (!entries[key]) {
          var style = segmentStyle(segment.segment_class, model);
          entries[key] = { model: model, segment_class: segment.segment_class, label: style.label, color: style.color,
            dash: style.dash, symbol: style.symbol, distance_m: 0, count: 0 };
        }
        // The class total comes from the API breakdown (rounded once), not from summing rounded segment lengths.
        if (!seen[key]) {
          seen[key] = true;
          entries[key].distance_m += isNum(breakdown[segment.segment_class]) ? breakdown[segment.segment_class] : 0;
        }
        if (!isNum(breakdown[segment.segment_class])) { entries[key].distance_m += segment.distance_m; }
        entries[key].count += 1;
      });
    });
    var order = Object.keys(SEMANTIC);
    return {
      models: Object.keys(models).sort(),
      entries: Object.keys(entries).map(function (k) { return entries[k]; }).sort(function (a, b) {
        if (a.model !== b.model) { return a.model < b.model ? -1 : 1; }
        var ia = order.indexOf(a.segment_class), ib = order.indexOf(b.segment_class);
        if (ia !== ib) { return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib); }
        return a.segment_class < b.segment_class ? -1 : 1;
      })
    };
  }


  // ---------------------------------------------------------------- navigation cues

  var CUE_META = {
    "start": { label: "Start", symbol: "●", tone: "neutral" },
    "turn": { label: "Turn", symbol: "↱", tone: "neutral" },
    "arrival": { label: "Arrival", symbol: "◎", tone: "neutral" },
    "vertical_entry": { label: "Vertical entry", symbol: "↑", tone: "vertical" },
    "vertical_exit": { label: "Vertical exit", symbol: "↓", tone: "vertical" },
    "vertical_transfer": { label: "Vertical transfer", symbol: "↕", tone: "vertical" },
    "pass_under": { label: "Pass under", symbol: "⤓", tone: "context" },
    "sustained_grade": { label: "Sustained grade", symbol: "↗", tone: "context" }
  };
  var VERTICAL_CUES = { vertical_entry: true, vertical_exit: true, vertical_transfer: true };
  var DISCLOSURE = /closure|closed|reconstruction|unknown|not available|does not establish|not a check|availability/i;

  function cueMeta(cue) {
    return CUE_META[cue.cue_type] || { label: "Cue (" + cue.cue_type + ")", symbol: "•", tone: "neutral" };
  }

  function formatCueElevationChange(cue) {
    if (isNum(cue.elevation_change_m)) { return "Height change: " + signed(cue.elevation_change_m, 1) + " m"; }
    return VERTICAL_CUES[cue.cue_type] ? "Height change: Unknown" : null;
  }

  function deriveVerticalEntryAction(cues) {
    var first = (cues || []).filter(function (cue) { return cue.cue_type === "vertical_entry"; })[0];
    return first ? first.segment_class : null;
  }

  function buildCueRows(route) {
    var model = route.summary.classification_model;
    return (route.navigation_cues || []).map(function (cue) {
      var meta = cueMeta(cue);
      return {
        cue_index: cue.cue_index, step: cue.cue_index + 1, cue_type: cue.cue_type, label: meta.label, symbol: meta.symbol,
        tone: meta.tone, segment_class: cue.segment_class,
        segment_label: cue.segment_class ? segmentStyle(cue.segment_class, model).label : "No segment",
        distance_m: cue.distance_from_start_m,
        distance_text: cue.distance_from_start_m === 0 ? "At route start" : meters(cue.distance_from_start_m, 1) + " from route start",
        elevation_text: formatCueElevationChange(cue), elevation_change_m: cue.elevation_change_m,
        instruction: cue.instruction, hasDisclosure: DISCLOSURE.test(cue.instruction)
      };
    });
  }

  function cueSegmentIndex(route, cue) {
    var extents = segmentExtents(route), best = null;
    var d = cue.distance_from_start_m;
    route.segments.forEach(function (segment) {
      var extent = extents[segment.segment_index];
      if (segment.segment_class === cue.segment_class && extent.start - 0.05 <= d && d <= extent.end + 0.05) {
        var score = Math.abs(extent.start - d);
        if (!best || score < best.score) { best = { score: score, index: segment.segment_index }; }
      }
    });
    if (best) { return best.index; }
    var sample = nearestSample(route.elevation_profile, d, Infinity);
    return sample && sample.segment_index !== null && sample.segment_index !== undefined ? sample.segment_index : null;
  }

  // ---------------------------------------------------------------- warnings and provenance

  var WARNING_MAP = {
    partial_elevation_profile: { title: "Partial elevation profile", symbol: "◐",
      text: "Some spans lack qualified walking-surface heights. Unknown intervals are left uninterpolated, so total ascent and descent are incomplete." },
    unknown_connector_cost: { title: "Unknown connector elevation/cost", symbol: "?",
      text: "The height change or effort of a traversed connector cannot be estimated from the available data." },
    auto_level_ambiguity: { title: "Endpoint level ambiguity", symbol: "≋",
      text: "An auto-level origin or destination lies near both ground and elevated surfaces." },
    step_free_data_limited: { title: "Step-free data limited", symbol: "♿",
      text: "Mapped lifts and ramps are static connectivity. They do not confirm live elevator operation, temporary closures or wheelchair compliance." }
  };

  function warningBadges(warnings) {
    return (warnings || []).map(function (code) {
      var known = WARNING_MAP[code];
      return known ? { code: code, title: known.title, symbol: known.symbol, text: known.text, known: true }
        : { code: code, title: "Route notice (" + code + ")", symbol: "•", text: "The backend reported a notice this interface does not describe.", known: false };
    });
  }

  var MODEL_LABELS = {
    structural_fusion_v1: "Structural walking-surface model (structural_fusion_v1)",
    terrain_dtm_v1: "Bare-earth terrain model (terrain_dtm_v1)",
    semantic: "Seven-class semantic model (semantic)",
    osm_raw: "Raw OSM highway tags (osm_raw)"
  };
  var CONFIDENCE_ORDER = ["terrain", "structural_anchor", "osm_ele", "connector_inferred", "bounded_estimate", "unknown"];

  function provenanceSummary(route, health) {
    var s = route.summary;
    var samples = route.elevation_profile || [];
    var counts = {};
    CONFIDENCE_ORDER.forEach(function (key) { counts[key] = 0; });
    var sources = [];
    samples.forEach(function (sample) {
      if (!(sample.confidence in counts)) { counts[sample.confidence] = 0; }
      counts[sample.confidence] += 1;
      if (sample.source_ref && sources.indexOf(sample.source_ref) < 0) { sources.push(sample.source_ref); }
    });
    var loaded = health && health.sites && health.sites[route.site] ? health.sites[route.site].graph_version : null;
    return {
      site: route.site, mode: route.mode,
      elevation_model: MODEL_LABELS[s.elevation_model] || s.elevation_model,
      classification_model: MODEL_LABELS[s.classification_model] || s.classification_model,
      elevation_datum: s.elevation_datum || "Unknown",
      graph_version: route.graph_version,
      graph_parity: loaded === null ? "Loaded site graph not reported" : loaded === route.graph_version ? "Matches loaded site graph" : "Differs from loaded site graph",
      ignored_fields: route.ignored_fields || [],
      sample_count: samples.length,
      confidence: Object.keys(counts).filter(function (k) { return counts[k] > 0; }).map(function (key) {
        return { confidence: key, count: counts[key], pct: samples.length ? (counts[key] / samples.length) * 100 : 0 };
      }),
      sources: sources
    };
  }

  function snapRows(route) {
    var snaps = route.snapping_diagnostics || {};
    return ["origin", "destination"].map(function (endpoint) {
      var snap = snaps[endpoint];
      if (!snap) { return { endpoint: endpoint, missing: true }; }
      return {
        endpoint: endpoint, missing: false, requested_level: snap.requested_level,
        snapped_latlon: "[" + snap.snapped_latlon[0] + ", " + snap.snapped_latlon[1] + "] (lat, lon)",
        snap_distance: meters(snap.snap_distance_m), selected_edge_id: snap.selected_edge_id, surface_kind: snap.surface_kind,
        effective_layer: snap.effective_layer === null || snap.effective_layer === undefined ? "Unknown" : String(snap.effective_layer),
        nearest_ground: meters(snap.nearest_ground_m) || "none", nearest_elevated: meters(snap.nearest_elevated_m) || "none",
        ambiguity: snap.vertical_ambiguity_detected ? "yes" : "no"
      };
    });
  }

  // ---------------------------------------------------------------- errors

  var ERROR_TITLES = {
    invalid_request: ["Invalid route request", "Fix the inputs or choose a preset."],
    outside_coverage: ["Outside the supported study areas", "Choose a preset inside the High Line or Brooklyn Bridge area."],
    no_snap: ["An endpoint could not snap to the network", "Choose another preset or retry."],
    no_path: ["No valid pedestrian path found", "Choose another preset or retry."],
    graph_unavailable: ["Routing service unavailable", "Retry once the graphs have loaded."],
    not_found: ["Endpoint not available", "Choose a preset from the list."],
    method_not_allowed: ["Endpoint not available", "Choose a preset from the list."],
    internal_error: ["Internal server error", "Retry the request."],
    network_error: ["Backend connection error", "Check that the local server is running, then retry."],
    timeout: ["Request timed out", "Retry the request."],
    invalid_response: ["Unexpected backend response", "Retry the request."]
  };

  function snapSummary(label, snap) {
    if (!snap) { return [label, "not snapped"]; }
    return [label, snap.surface_kind + ", layer " + (snap.effective_layer === null ? "unknown" : snap.effective_layer) +
      ", " + meters(snap.snap_distance_m) + " from the request, edge " + snap.selected_edge_id];
  }

  function formatErrorEnvelope(status, body, transport) {
    var error = null, code;
    if (transport) {
      code = transport === "timeout" ? "timeout" : "network_error";
    } else if (body && body.error && typeof body.error === "object") {
      error = body.error;
    } else if (body && typeof body.code === "string") {
      error = body;
    }
    if (!transport) { code = error && error.code ? error.code : "invalid_response"; }
    var details = (error && error.details && typeof error.details === "object") ? error.details : {};
    var lines = [];
    if (code === "invalid_request") {
      if (details.fields && details.fields.length) { lines.push(["Fields", details.fields.join(", ")]); }
      (details.errors || []).forEach(function (e) { lines.push([e.field, e.message]); });
      if (details.reason) { lines.push(["Reason", details.reason]); }
    } else if (code === "outside_coverage") {
      lines.push(["Requested site", details.requested_site || "none (chosen from the endpoints)"]);
      if (details.reason) { lines.push(["Reason", details.reason]); }
      lines.push(["Note", "Endpoints are never snapped across sites."]);
    } else if (code === "no_snap") {
      lines.push(["Unsnapped endpoints", (details.unsnapped_endpoints || []).join(", ") || "—"]);
      lines.push(["Requested levels", (details.unsnapped_level_hints || []).join(", ") || "—"]);
      if (isNum(details.snap_final_radius_m)) { lines.push(["Final search radius", meters(details.snap_final_radius_m)]); }
      var snaps = details.snapping_diagnostics || {};
      ["origin", "destination"].forEach(function (k) { if (snaps[k]) { lines.push(snapSummary("Snapped " + k, snaps[k])); } });
    } else if (code === "no_path") {
      if (details.reason) { lines.push(["Reason", details.reason]); }
      var both = details.snapping_diagnostics || {};
      lines.push(snapSummary("Origin", both.origin));
      lines.push(snapSummary("Destination", both.destination));
    } else if (code === "graph_unavailable") {
      lines.push(["Manifest status", details.manifest_status || "unknown"]);
      lines.push(["Loaded sites", (details.loaded_sites || []).join(", ") || "none"]);
      if (details.reason) { lines.push(["Reason", details.reason]); }
    } else if (code === "network_error") {
      lines.push(["Cause", "No response from the local backend."]);
    } else if (code === "timeout") {
      lines.push(["Cause", "The backend did not answer in time."]);
    } else if (code === "invalid_response") {
      lines.push(["Cause", "The response was not the expected JSON structure."]);
    } else if (code !== "internal_error") {
      Object.keys(details).forEach(function (key) {
        var value = details[key];
        lines.push([key, typeof value === "object" ? JSON.stringify(value) : String(value)]);
      });
    }
    var titles = ERROR_TITLES[code] || ["Request failed (" + code + ")", "Retry the request."];
    return {
      code: code, status: status || null, title: titles[0], recovery: titles[1],
      message: error && error.message ? error.message : titles[0], details: lines,
      retry: code === "graph_unavailable" ? "health" : "request"
    };
  }

  function routeShapeProblem(route) {
    if (!route || typeof route !== "object") { return "route is missing"; }
    var needed = ["summary", "geometry", "elevation_profile", "segments", "navigation_cues", "warnings", "snapping_diagnostics"];
    for (var i = 0; i < needed.length; i += 1) { if (!(needed[i] in route)) { return "route has no " + needed[i]; } }
    if (!route.geometry || !Array.isArray(route.geometry.features)) { return "route geometry has no features"; }
    var arrays = ["elevation_profile", "segments", "navigation_cues", "warnings"];
    for (var j = 0; j < arrays.length; j += 1) { if (!Array.isArray(route[arrays[j]])) { return arrays[j] + " is not a list"; } }
    return null;
  }

  function validateScenarioPayload(endpoint, payload) {
    if (!payload || typeof payload !== "object") { return "response body is not an object"; }
    if (endpoint === "/api/compare") {
      if (!payload.routes || typeof payload.routes !== "object") { return "comparison has no routes"; }
      var keys = Object.keys(payload.routes);
      if (keys.length !== 2) { return "comparison does not have two arms"; }
      for (var i = 0; i < keys.length; i += 1) {
        var arm = payload.routes[keys[i]];
        if (!arm || typeof arm !== "object" || !("route" in arm) || !("error" in arm)) { return "arm " + keys[i] + " is malformed"; }
        if (arm.route === null && (!arm.error || typeof arm.error.code !== "string")) { return "arm " + keys[i] + " has neither route nor error"; }
        if (arm.route !== null) { var problem = routeShapeProblem(arm.route); if (problem) { return keys[i] + ": " + problem; } }
      }
      if (!("diff" in payload)) { return "comparison has no diff"; }
      return null;
    }
    return routeShapeProblem(payload);
  }

  return {
    MINUS: MINUS, SEMANTIC: SEMANTIC, isNum: isNum, segmentStyle: segmentStyle,
    profileSeries: profileSeries, hasKnown: hasKnown, unknownIntervals: unknownIntervals, isBounded: isBounded,
    boundedBands: boundedBands, zeroRuns: zeroRuns, isolatedPoints: isolatedPoints, valueRange: valueRange,
    nearestSample: nearestSample, flatEdges: flatEdges, identicalGeometry: identicalGeometry, armNames: armNames,
    signed: signed, meters: meters, coverage: coverage, summaryRows: summaryRows, modelStrip: modelStrip,
    diffFindings: diffFindings, segmentRows: segmentRows, segmentExtents: segmentExtents, legendEntries: legendEntries,
    CUE_META: CUE_META, cueMeta: cueMeta, formatCueElevationChange: formatCueElevationChange,
    deriveVerticalEntryAction: deriveVerticalEntryAction, buildCueRows: buildCueRows, cueSegmentIndex: cueSegmentIndex,
    WARNING_MAP: WARNING_MAP, warningBadges: warningBadges, provenanceSummary: provenanceSummary, snapRows: snapRows,
    formatErrorEnvelope: formatErrorEnvelope, validateScenarioPayload: validateScenarioPayload
  };
});
