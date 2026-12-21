/* Segment legend, per-arm inspection tables and the segment_index link between map, list and chart. */
(function () {
  "use strict";

  var Jaunt = window.Jaunt, Core = window.JauntCore;
  if (!Jaunt || !Core) { return; }

  var current = { routes: {}, extents: {}, selected: null };

  function $(id) { return document.getElementById(id); }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined && text !== null) { node.textContent = text; }
    return node;
  }

  function swatch(style) {
    var span = el("span", "swatch");
    span.setAttribute("aria-hidden", "true");
    span.style.borderTopColor = style.color;
    span.style.borderTopStyle = style.dash ? "dashed" : "solid";
    span.textContent = style.symbol || "";
    span.style.color = style.color;
    return span;
  }

  function clear() {
    current = { routes: {}, extents: {}, selected: null };
    var legend = $("legend-body");
    legend.className = "placeholder";
    legend.textContent = "Segment classes for the active model appear here.";
    $("segment-lists").textContent = "";
    var placeholder = el("p", "placeholder", "Segments of the computed route appear here.");
    $("segment-lists").appendChild(placeholder);
  }

  function renderLegend(routes) {
    var legend = $("legend-body");
    legend.className = "";
    legend.textContent = "";
    var data = Core.legendEntries(routes);
    data.models.forEach(function (model) {
      var block = el("div", "legend-block");
      block.appendChild(el("p", "model-pill", model === "semantic" ? "Semantic classification" : "Raw OSM highway tags"));
      var list = el("ul", "legend-list");
      data.entries.filter(function (e) { return e.model === model; }).forEach(function (entry) {
        var item = el("li");
        item.appendChild(swatch(entry));
        item.appendChild(el("span", "legend-label", entry.label));
        item.appendChild(el("span", "legend-meta", Core.meters(entry.distance_m) + " · " + entry.count + " segment" + (entry.count === 1 ? "" : "s")));
        list.appendChild(item);
      });
      block.appendChild(list);
      legend.appendChild(block);
    });
  }

  function renderTable(armKey, title, route, error) {
    var box = el("div", "segment-table-wrap");
    box.appendChild(el("h3", null, title));
    if (!route) {
      box.appendChild(el("p", "placeholder", "No segments — arm failed (" + (error && error.code ? error.code : "error") + ")."));
      $("segment-lists").appendChild(box);
      return;
    }
    var table = el("table", "segment-table");
    var head = table.createTHead().insertRow();
    ["#", "Class", "Name", "Length", "Layer", "Elevation start → end", "Avg grade", "Sources"].forEach(function (label) {
      var th = el("th", null, label);
      th.scope = "col";
      head.appendChild(th);
    });
    var body = table.createTBody();
    Core.segmentRows(route).forEach(function (row) {
      var tr = body.insertRow();
      tr.tabIndex = 0;
      tr.dataset.arm = armKey;
      tr.dataset.segment = String(row.segment_index);
      tr.insertCell().textContent = row.segment_index;
      var cls = tr.insertCell();
      var badge = el("span", "class-badge");
      badge.appendChild(swatch(row.style));
      badge.appendChild(document.createTextNode(row.segment_class));
      cls.appendChild(badge);
      tr.insertCell().textContent = row.name;
      tr.insertCell().textContent = row.length;
      tr.insertCell().textContent = row.layer;
      tr.insertCell().textContent = row.elevation;
      tr.insertCell().textContent = row.grade;
      var src = tr.insertCell();
      src.className = "mono small";
      src.textContent = row.sources;
      function pick() { selectSegment(armKey, row.segment_index, { source: "list" }); }
      tr.addEventListener("click", pick);
      tr.addEventListener("focus", pick);
      tr.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); pick(); }
      });
    });
    var scroller = el("div", "segment-scroller");
    scroller.appendChild(table);
    box.appendChild(scroller);
    $("segment-lists").appendChild(box);
  }

  function render(scenario, payload) {
    clear();
    $("segment-lists").textContent = "";
    var arms = [];
    if (payload.routes) {
      var names = Core.armNames(payload.comparison_type);
      arms.push([names.firstKey, names.firstTitle, payload.routes[names.firstKey]]);
      arms.push([names.secondKey, names.secondTitle, payload.routes[names.secondKey]]);
    } else {
      arms.push(["route", "Route", { route: payload, error: null }]);
    }
    arms.forEach(function (arm) {
      if (arm[2].route) {
        current.routes[arm[0]] = arm[2].route;
        current.extents[arm[0]] = Core.segmentExtents(arm[2].route);
      }
      renderTable(arm[0], arm[1], arm[2].route, arm[2].error);
    });
    renderLegend(arms.map(function (arm) { return arm[2].route; }));
  }

  function markRow(armKey, index) {
    var rows = document.querySelectorAll(".segment-table tr.selected");
    Array.prototype.forEach.call(rows, function (row) { row.classList.remove("selected"); });
    if (armKey === null) { return; }
    var row = document.querySelector('.segment-table tr[data-arm="' + armKey + '"][data-segment="' + index + '"]');
    if (row) {
      row.classList.add("selected");
      if (row.scrollIntoView) { row.scrollIntoView({ block: "nearest" }); }
    }
  }

  function selectSegment(armKey, index, options) {
    var source = (options && options.source) || "api";
    var key = armKey + ":" + index;
    if (current.selected === key && source === "chart") { return; }
    current.selected = key;
    markRow(armKey, index);
    if (Jaunt.map && Jaunt.map.highlightSegment) { Jaunt.map.highlightSegment(armKey, index, { popup: source !== "chart" }); }
    var extent = current.extents[armKey] && current.extents[armKey][index];
    if (Jaunt.elevation && extent) { Jaunt.elevation.highlightBand(armKey, extent); }
  }

  function clearSegmentSelection() {
    current.selected = null;
    markRow(null);
    if (Jaunt.map && Jaunt.map.clearSegmentHighlight) { Jaunt.map.clearSegmentHighlight(); }
    if (Jaunt.elevation) { Jaunt.elevation.clearBand(); }
  }

  document.addEventListener("keydown", function (event) { if (event.key === "Escape") { clearSegmentSelection(); } });
  Jaunt.hooks.onRunStart.push(clear);
  Jaunt.hooks.onRunFailed.push(clear);
  Jaunt.hooks.onClear.push(clear);
  Jaunt.hooks.onScenarioResult.push(render);
  Jaunt.selectSegment = selectSegment;
  Jaunt.clearSegmentSelection = clearSegmentSelection;
})();
