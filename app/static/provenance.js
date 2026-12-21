/* Route warnings and route-level provenance. The site health diagnostics above stay untouched. */
(function () {
  "use strict";

  var Jaunt = window.Jaunt, Core = window.JauntCore;
  if (!Jaunt || !Core) { return; }

  function $(id) { return document.getElementById(id); }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined && text !== null) { node.textContent = text; }
    return node;
  }

  function clear() {
    $("route-warnings").textContent = "";
    $("route-warnings").hidden = true;
    var box = $("route-provenance");
    box.textContent = "";
    box.appendChild(el("p", "placeholder", "Run a scenario to see where its heights and classes come from."));
  }

  function arms(payload) {
    if (!payload.routes) { return [["route", "Route", { route: payload, error: null }]]; }
    var names = Core.armNames(payload.comparison_type);
    return [[names.firstKey, names.firstTitle, payload.routes[names.firstKey]],
            [names.secondKey, names.secondTitle, payload.routes[names.secondKey]]];
  }

  function renderWarnings(list) {
    var box = $("route-warnings");
    box.textContent = "";
    var any = false;
    list.forEach(function (arm) {
      if (!arm[2].route) { return; }
      var badges = Core.warningBadges(arm[2].route.warnings);
      var row = el("div", "warning-row");
      row.appendChild(el("span", "warning-arm", arm[1] + ":"));
      if (!badges.length) { row.appendChild(el("span", "small", "No route warnings")); }
      badges.forEach(function (badge) {
        any = true;
        var chip = el("span", "warning-chip");
        chip.dataset.warningCode = badge.code;
        chip.appendChild(el("span", "warning-symbol", badge.symbol));
        chip.appendChild(el("strong", null, badge.title));
        chip.appendChild(el("span", "warning-text", badge.text));
        row.appendChild(chip);
      });
      box.appendChild(row);
    });
    box.hidden = !any && !list.some(function (arm) { return arm[2].route; });
  }

  function table(headers, rows) {
    var t = el("table", "site-table");
    var head = t.createTHead().insertRow();
    headers.forEach(function (h) { var th = el("th", null, h); th.scope = "col"; head.appendChild(th); });
    var body = t.createTBody();
    rows.forEach(function (cells) {
      var tr = body.insertRow();
      cells.forEach(function (c) { tr.insertCell().textContent = c; });
    });
    return t;
  }

  function renderProvenance(list) {
    var box = $("route-provenance");
    box.textContent = "";
    var health = Jaunt.state.health;
    list.forEach(function (arm) {
      var card = el("div", "provenance-card");
      card.appendChild(el("h4", null, arm[1]));
      if (!arm[2].route) {
        var error = arm[2].error || {};
        card.appendChild(el("p", "arm-failed", "No route provenance — arm failed (" + (error.code || "error") + ")."));
        box.appendChild(card);
        return;
      }
      var route = arm[2].route;
      var summary = Core.provenanceSummary(route, health);
      var facts = el("dl", "diagnostics-summary");
      [["Elevation model", summary.elevation_model], ["Classification", summary.classification_model],
       ["Datum", summary.elevation_datum], ["Graph version", summary.graph_version + " · " + summary.graph_parity],
       ["Ignored fields", summary.ignored_fields.length ? summary.ignored_fields.join(", ") : "none"],
       ["Warnings", route.warnings.length ? Core.warningBadges(route.warnings).map(function (w) { return w.title + " (" + w.code + ")"; }).join("; ")
         : "none"]].forEach(function (pair) {
        facts.appendChild(el("dt", null, pair[0]));
        facts.appendChild(el("dd", pair[0] === "Graph version" ? "mono small" : null, pair[1]));
      });
      card.appendChild(facts);
      var confidence = table(["Confidence", "Samples", "Share"], summary.confidence.map(function (c) {
        return [c.confidence, String(c.count), c.pct.toFixed(1) + "%"];
      }));
      confidence.createCaption().textContent = "Profile samples by confidence (" + summary.sample_count + " samples)";
      card.appendChild(confidence);
      var sources = el("details", "source-list");
      sources.appendChild(el("summary", null, "Height sources (" + summary.sources.length + ")"));
      var chips = el("ul", "chip-list");
      summary.sources.forEach(function (ref) { chips.appendChild(el("li", "cue-chip mono small", ref)); });
      sources.appendChild(chips);
      card.appendChild(sources);
      var snaps = table(["Endpoint", "Requested level", "Snapped [lat, lon]", "Distance", "Edge", "Surface", "Layer",
                         "Nearest ground", "Nearest elevated", "Ambiguity"],
        Core.snapRows(route).map(function (r) {
          return r.missing ? [r.endpoint, "—", "not snapped", "—", "—", "—", "—", "—", "—", "—"]
            : [r.endpoint, r.requested_level, r.snapped_latlon, r.snap_distance, r.selected_edge_id, r.surface_kind,
               r.effective_layer, r.nearest_ground, r.nearest_elevated, r.ambiguity];
        }));
      snaps.createCaption().textContent = "Snapping diagnostics";
      var scroller = el("div", "table-scroller");
      scroller.appendChild(snaps);
      card.appendChild(scroller);
      box.appendChild(card);
    });
    box.appendChild(el("p", "note", "Heights are modelled from the cited sources, not independent field surveys. Connectors " +
      "reflect the static offline OSM extracts, not live operating status."));
  }

  Jaunt.hooks.onClear.push(clear);
  Jaunt.hooks.onScenarioResult.push(function (scenario, payload) {
    var list = arms(payload);
    renderWarnings(list);
    renderProvenance(list);
  });
})();
