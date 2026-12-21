/* Ordered navigation cues, rendered verbatim (textContent, never truncated) in backend order. */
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
    var box = $("cue-columns");
    box.textContent = "";
    box.appendChild(el("p", "placeholder", "Ordered instructions appear here after a scenario runs."));
  }

  function column(armKey, title, outcome) {
    var wrap = el("div", "cue-column");
    wrap.appendChild(el("h3", null, title));
    if (!outcome.route) {
      var error = outcome.error || {};
      wrap.appendChild(el("p", "arm-failed", "No navigation cues — arm failed (" + (error.code || "error") + ")."));
      if (error.message) { wrap.appendChild(el("p", "small", error.message)); }
      Core.formatErrorEnvelope(200, error, null).details.forEach(function (line) {
        wrap.appendChild(el("p", "small", line[0] + ": " + line[1]));
      });
      return wrap;
    }
    var route = outcome.route;
    var baseline = route.mode === "standard_2d";
    wrap.appendChild(el("p", "chart-subtitle", (baseline ? "Standard 2D cues (start / turn / arrival only)"
      : "Elevation-aware cues (vertical and surface context)") + " · " + route.navigation_cues.length + " navigation cues"));
    var list = el("ol", "cue-list");
    list.dataset.armKey = armKey;
    list.dataset.verticalEntryAction = Core.deriveVerticalEntryAction(route.navigation_cues) || "";
    Core.buildCueRows(route).forEach(function (row, i) {
      var cue = route.navigation_cues[i];
      var item = el("li", "cue cue-" + row.tone + (row.hasDisclosure ? " cue-disclosure" : ""));
      item.dataset.cueIndex = String(row.cue_index);
      item.dataset.cueType = row.cue_type;
      item.dataset.segmentClass = row.segment_class || "";
      item.dataset.distanceM = String(row.distance_m);
      item.tabIndex = 0;
      var header = el("div", "cue-header");
      header.appendChild(el("span", "cue-step", String(row.step)));
      header.appendChild(el("span", "cue-type", row.symbol + " " + row.label));
      if (row.segment_class) {
        var chip = el("span", "cue-chip");
        chip.style.borderColor = Core.segmentStyle(row.segment_class, route.summary.classification_model).color;
        chip.textContent = row.segment_label;
        header.appendChild(chip);
      }
      header.appendChild(el("span", "cue-chip", row.distance_text));
      if (row.elevation_text) {
        header.appendChild(el("span", "cue-chip" + (Core.isNum(row.elevation_change_m) ? "" : " flag-warn"), row.elevation_text));
      }
      item.appendChild(header);
      item.appendChild(el("p", "cue-instruction", row.instruction));
      function pick() {
        var index = Core.cueSegmentIndex(route, cue);
        if (index !== null && Jaunt.selectSegment) { Jaunt.selectSegment(armKey, index, { source: "cue" }); }
      }
      item.addEventListener("click", pick);
      item.addEventListener("keydown", function (event) { if (event.key === "Enter") { pick(); } });
      list.appendChild(item);
    });
    wrap.appendChild(list);
    return wrap;
  }

  function render(scenario, payload) {
    var box = $("cue-columns");
    box.textContent = "";
    if (payload.routes) {
      var names = Core.armNames(payload.comparison_type);
      box.appendChild(column(names.firstKey, names.firstTitle, payload.routes[names.firstKey]));
      box.appendChild(column(names.secondKey, names.secondTitle, payload.routes[names.secondKey]));
    } else {
      box.appendChild(column("route", "Route", { route: payload, error: null }));
    }
  }

  Jaunt.hooks.onClear.push(clear);
  Jaunt.hooks.onScenarioResult.push(render);
})();
