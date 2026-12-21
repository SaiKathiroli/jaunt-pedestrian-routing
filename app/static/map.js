/* Route maps on local Leaflet with offline OSM context. No tile server is used.
 *
 * Coordinate orders never mix: `geometry` features are GeoJSON [lon, lat] and go straight to
 * L.geoJSON; `snapping_diagnostics.*.snapped_latlon` is [lat, lon] and goes straight to markers.
 */
(function () {
  "use strict";

  var Jaunt = window.Jaunt;
  if (!Jaunt || !window.L) { return; }
  var L = window.L;

  var MAP_OPTIONS = { minZoom: 12, maxZoom: 19, zoomSnap: 0.25, attributionControl: true };
  var FIT = { padding: [32, 32], maxZoom: 18 };
  var ATTRIBUTION = "© OpenStreetMap contributors (pinned offline extracts) · Elevation: USGS 3DEP 1 m DEM " +
    "(NY_CMPG_2013) and NOAA 2017 NYC lidar (class 17)";
  var Core = window.JauntCore;
  var CONTEXT_STYLE = {
    road_major: { color: "#9aa5b1", weight: 2.5, opacity: 0.9 },
    road_minor: { color: "#c4ccd4", weight: 1.5, opacity: 0.9 },
    rail: { color: "#a3a3a3", weight: 1.5, opacity: 0.8, dashArray: "4 4" },
    structure_footprint: { color: "#86b8a6", weight: 6, opacity: 0.45 }
  };

  var contextCache = {};
  var maps = {};
  var panes = {};
  var state = { scenario: null, payload: null, overlay: false, segmentLayers: {}, highlight: null, probe: null };
  var syncing = false;

  function $(id) { return document.getElementById(id); }

  function getMap(key) {
    if (maps[key]) { return maps[key]; }
    var map = L.map("map-" + key, MAP_OPTIONS);
    map.attributionControl.setPrefix("Leaflet 1.9.4 (local)");
    map.attributionControl.addAttribution(ATTRIBUTION);
    map.setView([40.73, -74.0], 14);
    maps[key] = map;
    panes[key] = { context: null, contextSite: null, route: L.layerGroup().addTo(map), extras: L.layerGroup().addTo(map) };
    if (key === "arm-1" || key === "arm-2") {
      map.on("moveend", function () { syncFrom(key); });
    }
    return map;
  }

  function syncFrom(key) {
    if (syncing || state.overlay) { return; }
    var other = key === "arm-1" ? "arm-2" : "arm-1";
    if (!maps[other]) { return; }
    syncing = true;
    maps[other].setView(maps[key].getCenter(), maps[key].getZoom(), { animate: false });
    syncing = false;
  }

  // ---------------------------------------------------------------- context backdrop

  function loadContext(site) {
    if (!contextCache[site]) {
      contextCache[site] = Jaunt.fetchJson("/static/map-context/" + site + "-context.geojson", {}, 15000)
        .then(function (result) {
          if (result.status !== 200 || !result.body || result.body.type !== "FeatureCollection") { throw new Error("context"); }
          return result.body;
        });
      contextCache[site].catch(function () { delete contextCache[site]; });
    }
    return contextCache[site];
  }

  function contextLayer(collection) {
    return L.geoJSON(collection, {
      interactive: false,
      style: function (feature) { return CONTEXT_STYLE[feature.properties.context_kind] || CONTEXT_STYLE.road_minor; },
      pointToLayer: function (feature, latlng) {
        return L.marker(latlng, {
          interactive: false, keyboard: false,
          icon: L.divIcon({ className: "context-label", html: escapeHtml(feature.properties.name || ""), iconSize: null })
        });
      }
    });
  }

  function graticule(bounds) {
    var group = L.layerGroup();
    var step = 0.005;
    var south = Math.floor(bounds.getSouth() / step) * step, north = Math.ceil(bounds.getNorth() / step) * step;
    var west = Math.floor(bounds.getWest() / step) * step, east = Math.ceil(bounds.getEast() / step) * step;
    var style = { color: "#cbd2d9", weight: 1, interactive: false };
    for (var lat = south; lat <= north + 1e-9; lat += step) { group.addLayer(L.polyline([[lat, west], [lat, east]], style)); }
    for (var lon = west; lon <= east + 1e-9; lon += step) { group.addLayer(L.polyline([[south, lon], [north, lon]], style)); }
    return group;
  }

  function showContext(key, site, bounds) {
    var pane = panes[key];
    if (pane.contextSite === site && pane.context) { return; }
    if (pane.context) { maps[key].removeLayer(pane.context); }
    pane.context = null;
    pane.contextSite = site;
    loadContext(site).then(function (collection) {
      if (pane.contextSite !== site) { return; }
      pane.context = contextLayer(collection).addTo(maps[key]);
      pane.context.bringToBack();
    }).catch(function () {
      if (pane.contextSite !== site || !bounds.isValid()) { return; }
      pane.context = graticule(bounds.pad(0.5)).addTo(maps[key]);
      setNote("Offline map context could not be loaded, so a coordinate grid is shown behind the route.");
    });
  }

  // ---------------------------------------------------------------- route layers

  function escapeHtml(text) {
    return String(text).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c];
    });
  }

  function value(v, unit, missing) { return v === null || v === undefined ? missing : v + unit; }

  function segmentPopup(props, armLabel) {
    var rows = [
      ["Segment", props.segment_index],
      ["Class", props.segment_class],
      ["Name", props.name || "Unnamed segment"],
      ["Length", value(props.length_m, " m", "—")],
      ["Effective layer", value(props.effective_layer, "", "Unknown")],
      ["Start height", value(props.elevation_start_m, " m", "Unknown")],
      ["End height", value(props.elevation_end_m, " m", "Unknown")],
      ["Grade", props.segment_class === "elevator" && props.length_m === 0 ? "N/A (zero horizontal run)" : value(props.grade_pct, " %", "N/A")],
      ["OSM ways", props.osm_way_ids && props.osm_way_ids.length ? props.osm_way_ids.join(", ") : "none (point lift)"]
    ];
    return "<strong>" + escapeHtml(armLabel) + "</strong><table class=\"popup-table\">" + rows.map(function (r) {
      return "<tr><th scope=\"row\">" + escapeHtml(r[0]) + "</th><td>" + escapeHtml(r[1]) + "</td></tr>";
    }).join("") + "</table>";
  }

  function styleFor(props, model, variant) {
    var base = Core.segmentStyle(props.segment_class, model);
    if (variant === "casing") { return { color: base.color, weight: 11, opacity: 0.35, dashArray: null, lineCap: "round" }; }
    if (variant === "inner") { return { color: "#111827", weight: 3, opacity: 0.95, dashArray: "8 6" }; }
    return { color: base.color, weight: base.weight, opacity: 0.9, dashArray: base.dash, lineCap: "round" };
  }

  function liftIcon() {
    // Anchored below-left of the badge: the badge sits up and to the right of the lift point, clear of a start or end
    // marker snapped beside the lift (S5's origin is 2.24 m away). A small dot marks the exact point.
    return L.divIcon({ className: "lift-marker", html: "<span aria-hidden=\"true\">⇅</span><span class=\"lift-text\">Lift</span>",
      iconSize: [46, 24], iconAnchor: [-8, 32] });
  }

  function endpointIcon(letter, label) {
    return L.divIcon({ className: "endpoint-marker endpoint-" + letter.toLowerCase(),
      html: "<span>" + letter + "</span><span class=\"visually-hidden\">" + label + "</span>", iconSize: [26, 26], iconAnchor: [13, 13] });
  }

  function drawArm(key, armKey, armLabel, route, request, variant) {
    var pane = panes[key];
    var model = route.summary && route.summary.classification_model;
    var registry = state.segmentLayers[armKey] = state.segmentLayers[armKey] || {};
    var layer = L.geoJSON(route.geometry, {
      style: function (feature) { return styleFor(feature.properties, model, variant); },
      pointToLayer: function (feature, latlng) {
        if (variant !== "casing") {
          L.marker(latlng, { icon: L.divIcon({ className: "lift-dot", iconSize: [10, 10], iconAnchor: [5, 5] }), interactive: false,
            keyboard: false, zIndexOffset: 2500 }).addTo(pane.extras);
        }
        return L.marker(latlng, { icon: liftIcon(), zIndexOffset: 3000, title: "Point lift, segment " + feature.properties.segment_index,
          alt: "Point lift" });
      },
      onEachFeature: function (feature, featureLayer) {
        featureLayer.bindPopup(segmentPopup(feature.properties, armLabel));
        if (variant !== "casing") { registry[feature.properties.segment_index] = featureLayer; }
        featureLayer.on("click", function () {
          if (Jaunt.selectSegment) { Jaunt.selectSegment(armKey, feature.properties.segment_index, { source: "map" }); }
        });
      }
    });
    pane.route.addLayer(layer);
    drawEndpoints(pane, route, request, armLabel);
    return layer.getBounds();
  }

  function snapPopup(endpoint, snap) {
    var rows = [["Requested level", snap.requested_level], ["Snap distance", snap.snap_distance_m + " m"],
      ["Surface", snap.surface_kind], ["Effective layer", value(snap.effective_layer, "", "Unknown")],
      ["Nearest ground", value(snap.nearest_ground_m, " m", "none")], ["Nearest elevated", value(snap.nearest_elevated_m, " m", "none")],
      ["Vertical ambiguity", snap.vertical_ambiguity_detected ? "yes" : "no"], ["Edge", snap.selected_edge_id]];
    return "<strong>" + endpoint + "</strong><table class=\"popup-table\">" + rows.map(function (r) {
      return "<tr><th scope=\"row\">" + escapeHtml(r[0]) + "</th><td>" + escapeHtml(r[1]) + "</td></tr>";
    }).join("") + "</table>";
  }

  function drawEndpoints(pane, route, request, armLabel) {
    var snaps = route.snapping_diagnostics || {};
    [["origin", "A", "Origin"], ["destination", "B", "Destination"]].forEach(function (spec) {
      var snap = snaps[spec[0]];
      if (!snap || !snap.snapped_latlon) { return; }
      var latlng = L.latLng(snap.snapped_latlon[0], snap.snapped_latlon[1]);
      L.marker(latlng, { icon: endpointIcon(spec[1], spec[2]), zIndexOffset: 2000, title: spec[2] + " (" + armLabel + ")", alt: spec[2] })
        .bindPopup(snapPopup(spec[2] + " · " + armLabel, snap)).addTo(pane.extras);
      var asked = request && request[spec[0]];
      if (asked && snap.snap_distance_m > 1.0) {
        L.polyline([[asked.lat, asked.lon], latlng], { color: "#111827", weight: 1.5, dashArray: "1 5", interactive: false })
          .addTo(pane.extras);
        L.circleMarker([asked.lat, asked.lon], { radius: 3, color: "#111827", weight: 1, fillOpacity: 0.2, interactive: false })
          .addTo(pane.extras);
      }
    });
  }

  function snapBounds(route) {
    var points = [];
    var snaps = route.snapping_diagnostics || {};
    ["origin", "destination"].forEach(function (k) { if (snaps[k] && snaps[k].snapped_latlon) { points.push(snaps[k].snapped_latlon); } });
    return points;
  }

  // ---------------------------------------------------------------- layout

  function setNote(text) {
    var note = $("map-note");
    note.textContent = text || "";
    note.hidden = !text;
  }

  function clearAll() {
    Object.keys(panes).forEach(function (key) { panes[key].route.clearLayers(); panes[key].extras.clearLayers(); });
    state.segmentLayers = {};
    state.highlight = null;
    state.probe = null;
    ["arm-1", "arm-2"].forEach(function (k) { $("unavailable-" + k).hidden = true; $("badge-" + k).textContent = ""; });
    $("badge-single").textContent = "";
  }

  function showLayout(mode) {
    $("map-waiting").hidden = mode !== "waiting";
    $("map-single-wrap").hidden = mode !== "single";
    $("map-dual").hidden = mode !== "dual";
  }

  function armBadge(label, route) {
    if (!route) { return label; }
    var s = route.summary || {};
    var parts = [label, (s.distance_m != null ? s.distance_m.toFixed(2) + " m" : "—"), s.elevation_model, s.classification_model];
    if (route.mode === "elevation_aware" && route.preference) { parts.push(route.preference + " preference"); }
    if (route.step_free) { parts.push("step-free"); }
    return parts.join(" · ");
  }

  function armLabels(comparisonType) {
    return comparisonType === "elevated_vs_street"
      ? { first: "Elevated (preference: elevated)", second: "Street (preference: street)" }
      : { first: "Baseline (standard_2d)", second: "Elevation-aware (elevation_aware)" };
  }

  function edgeSequence(route) {
    if (!route) { return null; }
    var edges = [];
    route.segments.forEach(function (s) { edges.push.apply(edges, s.edge_ids); });
    return edges.join(",");
  }

  function fitAll(keys, bounds) {
    keys.forEach(function (key) {
      maps[key].invalidateSize();
      if (bounds && bounds.isValid()) { maps[key].fitBounds(bounds, FIT); }
    });
  }

  function renderSingle(scenario, route) {
    showLayout("single");
    var map = getMap("single");
    $("badge-single").textContent = armBadge("Route", route);
    var bounds = drawArm("single", "route", "Route", route, scenario.request, "normal");
    snapBounds(route).forEach(function (p) { bounds.extend(p); });
    showContext("single", route.site || scenario.site, bounds);
    requestAnimationFrame(function () { fitAll(["single"], bounds); });
    return map;
  }

  function renderCompare(scenario, payload) {
    var names = Object.keys(payload.routes);
    var labels = armLabels(payload.comparison_type);
    var first = payload.routes[names[0]], second = payload.routes[names[1]];
    var bounds = L.latLngBounds([]);
    var identical = first.route && second.route && edgeSequence(first.route) === edgeSequence(second.route);
    if (state.overlay) {
      showLayout("single");
      getMap("single");
      $("badge-single").textContent = "Overlay: " + labels.first + " (wide translucent casing) and " + labels.second + " (dark dashed line)";
      [[first, names[0], labels.first, "casing"], [second, names[1], labels.second, "inner"]].forEach(function (arm) {
        if (arm[0].route) {
          bounds.extend(drawArm("single", arm[1], arm[2], arm[0].route, scenario.request, arm[3]));
          snapBounds(arm[0].route).forEach(function (p) { bounds.extend(p); });
        }
      });
      showContext("single", payload.site || scenario.site, bounds);
      requestAnimationFrame(function () { fitAll(["single"], bounds); });
    } else {
      showLayout("dual");
      [["arm-1", first, names[0], labels.first], ["arm-2", second, names[1], labels.second]].forEach(function (arm) {
        getMap(arm[0]);
        $("badge-" + arm[0]).textContent = armBadge(arm[3], arm[1].route);
        if (arm[1].route) {
          bounds.extend(drawArm(arm[0], arm[2], arm[3], arm[1].route, scenario.request, "normal"));
          snapBounds(arm[1].route).forEach(function (p) { bounds.extend(p); });
        } else {
          var code = arm[1].error && arm[1].error.code ? arm[1].error.code : "error";
          var box = $("unavailable-" + arm[0]);
          box.textContent = "Arm unavailable (" + code + ")" + (arm[1].error && arm[1].error.message ? ": " + arm[1].error.message : "");
          box.hidden = false;
        }
      });
      ["arm-1", "arm-2"].forEach(function (key) { showContext(key, payload.site || scenario.site, bounds); });
      requestAnimationFrame(function () { syncing = true; fitAll(["arm-1", "arm-2"], bounds); syncing = false; });
    }
    if (identical) {
      setNote("Identical horizontal geometry. Compare elevation models, segment classes and navigation cues below.");
    } else if (payload.diff && payload.diff.distance_delta_m === 0) {
      setNote("Different paths of equal length.");
    } else if (!first.route || !second.route) {
      setNote("One arm did not return a route; its error is shown on its map.");
    } else {
      setNote("");
    }
    $("overlay-toggle").disabled = false;
  }

  function render(scenario, payload) {
    clearAll();
    state.scenario = scenario;
    state.payload = payload;
    if (payload.routes) {
      renderCompare(scenario, payload);
    } else {
      $("overlay-toggle").disabled = true;
      setNote("");
      renderSingle(scenario, payload);
    }
  }

  // ---------------------------------------------------------------- hooks for later tasks

  function highlightSegment(armKey, segmentIndex, options) {
    clearSegmentHighlight();
    var layer = state.segmentLayers[armKey] && state.segmentLayers[armKey][segmentIndex];
    if (!layer) { return false; }
    if (layer.setStyle) {
      state.highlight = { layer: layer, style: Object.assign({}, layer.options) };
      layer.setStyle({ weight: 9, opacity: 1 });
      if (layer.bringToFront) { layer.bringToFront(); }
    } else {
      state.highlight = { layer: layer, style: null };
    }
    if (!options || options.popup !== false) { layer.openPopup(); }
    return true;
  }

  function clearSegmentHighlight() {
    if (state.highlight && state.highlight.style && state.highlight.layer.setStyle) {
      state.highlight.layer.setStyle({ weight: state.highlight.style.weight, opacity: state.highlight.style.opacity });
    }
    if (state.highlight) { state.highlight.layer.closePopup(); }
    state.highlight = null;
  }

  function highlightDistanceMarker(armKey, lat, lon) {
    var key = state.payload && state.payload.routes && !state.overlay
      ? (Object.keys(state.payload.routes)[0] === armKey ? "arm-1" : "arm-2") : "single";
    if (!maps[key]) { return; }
    if (state.probe) { state.probe.remove(); }
    state.probe = L.circleMarker([lat, lon], { radius: 6, color: "#111827", weight: 2, fillColor: "#fde047", fillOpacity: 1,
      interactive: false }).addTo(panes[key].extras);
  }

  function onRunStart(scenario) {
    clearAll();
    showLayout("waiting");
    $("map-waiting").textContent = "Computing route for " + scenario.id + "…";
    setNote("");
  }

  function onRunFailed(scenario, error) {
    clearAll();
    showLayout("waiting");
    $("map-waiting").textContent = scenario.id + " returned no route" + (error && error.code ? " (" + error.code + ")" : "") + ".";
  }

  Jaunt.hooks.onClear.push(clearAll);
  Jaunt.hooks.onRunStart.push(onRunStart);
  Jaunt.hooks.onRunFailed.push(onRunFailed);
  Jaunt.hooks.onScenarioResult.push(render);
  $("overlay-toggle").addEventListener("change", function (event) {
    state.overlay = event.target.checked;
    if (state.scenario && state.payload) { render(state.scenario, state.payload); }
  });

  Jaunt.map = {
    highlightSegment: highlightSegment,
    clearSegmentHighlight: clearSegmentHighlight,
    highlightDistanceMarker: highlightDistanceMarker,
    segmentLayers: function () { return state.segmentLayers; },
    maps: maps
  };
  Jaunt.onScenarioResult = function (fn) { Jaunt.hooks.onScenarioResult.push(fn); };
})();
