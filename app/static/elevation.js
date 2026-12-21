/* Elevation profile charts on local Chart.js 4.4.9.
 *
 * Points are {x: distance_m, y: height} on a linear axis, in API order. Null heights stay null with
 * spanGaps off, so unknown spans are breaks, never lines. Bounded estimates draw only their band.
 */
(function () {
  "use strict";

  var Jaunt = window.Jaunt, Core = window.JauntCore, Chart = window.Chart;
  if (!Jaunt || !Core || !Chart) { return; }

  var WALK = "#7c5cc4", TERRAIN = "#3b82b6", OTHER = "#b45309";
  var charts = [];
  var bands = {};

  function $(id) { return document.getElementById(id); }

  var overlayPlugin = {
    id: "jauntOverlay",
    // An opaque background keeps the chart legible even when a browser or extension darkens the page.
    beforeDraw: function (chart) {
      var ctx = chart.ctx;
      ctx.save();
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, chart.width, chart.height);
      ctx.restore();
    },
    beforeDatasetsDraw: function (chart, args, options) {
      var ctx = chart.ctx, area = chart.chartArea, x = chart.scales.x, y = chart.scales.y;
      ctx.save();
      (options.intervals || []).forEach(function (interval) {
        var left = Math.max(x.getPixelForValue(interval.start), area.left);
        var right = Math.min(x.getPixelForValue(interval.end), area.right);
        if (right <= left) { return; }
        ctx.fillStyle = "rgba(223, 154, 61, 0.14)";
        ctx.fillRect(left, area.top, right - left, area.bottom - area.top);
        if (right - left > 120) {
          var label = "Unknown interval (not interpolated)";
          ctx.font = "600 12px system-ui, sans-serif";
          var width = ctx.measureText(label).width;
          ctx.fillStyle = "rgba(255, 255, 255, 0.92)";
          ctx.fillRect(left + 3, area.top + 2, Math.min(width + 8, right - left - 6), 17);
          ctx.fillStyle = "#7c2d12";
          ctx.fillText(label, left + 7, area.top + 15, right - left - 14);
        }
      });
      var band = options.band;
      if (band) {
        var bl = Math.max(x.getPixelForValue(band.start), area.left), br = Math.min(x.getPixelForValue(band.end), area.right);
        ctx.fillStyle = "rgba(29, 78, 216, 0.12)";
        ctx.fillRect(Math.min(bl, br - 2), area.top, Math.max(br - bl, 2), area.bottom - area.top);
      }
      if (options.crossesZero) {
        var zero = y.getPixelForValue(0);
        ctx.strokeStyle = "#9ca3af";
        ctx.setLineDash([2, 3]);
        ctx.beginPath(); ctx.moveTo(area.left, zero); ctx.lineTo(area.right, zero); ctx.stroke();
        ctx.fillStyle = "#6b7280"; ctx.font = "11px system-ui, sans-serif"; ctx.fillText("0 m", area.left + 4, zero - 4);
      }
      (options.zeroRuns || []).forEach(function (run) {
        var px = x.getPixelForValue(run.x);
        ctx.strokeStyle = "#15803d";
        ctx.setLineDash([4, 3]);
        ctx.beginPath(); ctx.moveTo(px, area.top); ctx.lineTo(px, area.bottom); ctx.stroke();
        ctx.fillStyle = "#166534"; ctx.font = "bold 11px system-ui, sans-serif";
        ctx.fillText(run.label + (run.known ? "" : " (height unknown)"), Math.min(px + 4, area.right - 140), area.bottom - 6);
      });
      ctx.restore();
    }
  };
  Chart.register(overlayPlugin);

  function destroyAll() {
    charts.forEach(function (entry) { entry.chart.destroy(); });
    charts = [];
    bands = {};
    $("profile-charts").textContent = "";
    setNote("");
  }

  function setNote(text) {
    var note = $("profile-note");
    note.textContent = text || "";
    note.hidden = !text;
  }

  function card(title, subtitle) {
    var wrap = document.createElement("div");
    wrap.className = "chart-card";
    var heading = document.createElement("h3");
    heading.textContent = title;
    wrap.appendChild(heading);
    if (subtitle) {
      var sub = document.createElement("p");
      sub.className = "chart-subtitle";
      sub.textContent = subtitle;
      wrap.appendChild(sub);
    }
    $("profile-charts").appendChild(wrap);
    return wrap;
  }

  function message(wrap, text) {
    var p = document.createElement("p");
    p.className = "placeholder chart-message";
    p.textContent = text;
    wrap.appendChild(p);
  }

  function dataset(label, series, color, dash, armKey, extra) {
    var isolated = Core.isolatedPoints(series);
    return Object.assign({
      label: label, data: series, armKey: armKey, borderColor: color, backgroundColor: color, borderWidth: dash ? 2 : 2.5,
      borderDash: dash || [], spanGaps: false, tension: 0, fill: false, pointHoverRadius: 5,
      pointRadius: function (context) { return isolated[context.dataIndex] ? 4 : 0; }
    }, extra || {});
  }

  function fmt(value) { return Core.meters(value, 3) || "Unknown"; }

  function tooltipLines(sample, route) {
    var segment = route && route.segments[sample.segment_index];
    var terrainModel = route && route.summary && route.summary.elevation_model === "terrain_dtm_v1";
    var height = Core.isNum(sample.elevation_m) ? fmt(sample.elevation_m) : "Unknown (gap)";
    // A terrain-model arm has no walking-surface model: its route elevation is the bare-earth terrain.
    var lines = terrainModel ? [
      "Distance: " + Core.meters(sample.distance_m, 2),
      "Route elevation (terrain model): " + height
    ] : [
      "Distance: " + Core.meters(sample.distance_m, 2),
      "Walking surface: " + height,
      "Bare-earth terrain: " + fmt(sample.ground_dtm_m),
      "Grade: " + (Core.isNum(sample.grade_pct) ? Core.signed(sample.grade_pct, 2) + "%" : "N/A"),
      "Confidence: " + sample.confidence
    ];
    if (!terrainModel && Core.isNum(sample.elevation_m) && Core.isNum(sample.ground_dtm_m) && sample.elevation_m !== sample.ground_dtm_m) {
      lines.splice(3, 0, "Surface minus terrain: " + Core.signed(sample.elevation_m - sample.ground_dtm_m, 3) + " m");
    }
    if (sample.source_ref) { lines.push("Source: " + sample.source_ref); }
    if (sample.range_m) { lines.push("Range: " + fmt(sample.range_m[0]) + " to " + fmt(sample.range_m[1])); }
    if (segment) { lines.push("Segment " + segment.segment_index + ": " + segment.segment_class + (segment.name ? " · " + segment.name : "")); }
    return lines;
  }

  function makeChart(wrap, spec) {
    var frame = document.createElement("div");
    frame.className = "chart-frame";
    var canvas = document.createElement("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", spec.aria);
    frame.appendChild(canvas);
    wrap.appendChild(frame);
    var chart = new Chart(canvas, {
      type: "line",
      data: { datasets: spec.datasets },
      options: {
        animation: false, responsive: true, maintainAspectRatio: false, normalized: false,
        interaction: { mode: "nearest", axis: "x", intersect: false },
        scales: {
          x: { type: "linear", min: 0, max: spec.xMax, title: { display: true, text: "Distance along route (m)" } },
          y: { type: "linear", beginAtZero: false, min: spec.range ? spec.range.min : undefined,
               max: spec.range ? spec.range.max : undefined,
               title: { display: true, text: spec.datum ? "Elevation (m, " + spec.datum + ")" : "Elevation (m)" } }
        },
        plugins: {
          legend: { display: true, labels: { usePointStyle: false, color: "#1f2933" } },
          jauntOverlay: { intervals: spec.intervals, zeroRuns: spec.zeroRuns, crossesZero: spec.range && spec.range.crossesZero,
                          band: null },
          tooltip: {
            callbacks: {
              title: function (items) { return items.length ? items[0].dataset.label : ""; },
              label: function (item) { return tooltipLines(item.raw.sample, spec.routes[item.dataset.armKey]); },
              footer: function (items) {
                if (!items.length || !spec.counterpart) { return ""; }
                var item = items[0];
                var other = spec.counterpart(item.dataset.armKey, item.raw.sample.distance_m);
                if (!other || !Core.isNum(other.elevation_m) || !Core.isNum(item.raw.sample.elevation_m)) { return ""; }
                return "Other arm at " + Core.meters(other.distance_m, 2) + ": " + fmt(other.elevation_m) +
                  " (difference " + Core.signed(item.raw.sample.elevation_m - other.elevation_m, 3) + " m)";
              }
            }
          }
        },
        onHover: function (event, elements) {
          if (!elements.length || !Jaunt.selectSegment) { return; }
          var element = elements[0];
          var ds = chart.data.datasets[element.datasetIndex];
          var sample = ds.data[element.index].sample;
          if (sample.segment_index !== null && sample.segment_index !== undefined) {
            Jaunt.selectSegment(ds.armKey, sample.segment_index, { source: "chart" });
          }
        }
      }
    });
    canvas.addEventListener("mouseleave", function () { if (Jaunt.clearSegmentSelection) { Jaunt.clearSegmentSelection(); } });
    charts.push({ chart: chart, armKeys: spec.armKeys });
    return chart;
  }

  function routeDatasets(route, armKey, labelPrefix) {
    var profile = route.elevation_profile;
    var fusion = route.summary.elevation_model === "structural_fusion_v1";
    var sets = [];
    if (fusion) {
      sets.push(dataset((labelPrefix || "") + "Walking surface (structural fusion)", Core.profileSeries(profile, "elevation_m"), WALK, null, armKey));
      sets.push(dataset((labelPrefix || "") + "Bare-earth terrain (DTM)", Core.profileSeries(profile, "ground_dtm_m"), TERRAIN, [6, 4], armKey));
    } else {
      sets.push(dataset((labelPrefix || "") + "Bare-earth terrain (DTM)", Core.profileSeries(profile, "elevation_m"), TERRAIN, [6, 4], armKey));
    }
    var bandsData = Core.boundedBands(profile);
    if (bandsData.present) {
      sets.push(dataset("Bounded estimate (low)", bandsData.lower, "rgba(124, 92, 196, 0.5)", [2, 2], armKey, { pointRadius: 0 }));
      sets.push(dataset("Bounded estimate (high)", bandsData.upper, "rgba(124, 92, 196, 0.5)", [2, 2], armKey,
        { pointRadius: 0, fill: "-1", backgroundColor: "rgba(124, 92, 196, 0.15)" }));
    }
    return sets;
  }

  function anyKnown(route) {
    return Core.hasKnown(route.elevation_profile, "elevation_m") || Core.hasKnown(route.elevation_profile, "ground_dtm_m");
  }

  function renderRoute(wrap, route, armKey, range) {
    if (!anyKnown(route)) { message(wrap, "No supported elevation samples available for this route."); return; }
    var routes = {}; routes[armKey] = route;
    makeChart(wrap, {
      aria: "Elevation profile along the route", datasets: routeDatasets(route, armKey), xMax: route.summary.distance_m,
      range: range || Core.valueRange([route.elevation_profile]), datum: route.summary.elevation_datum,
      intervals: route.summary.elevation_model === "structural_fusion_v1" ? Core.unknownIntervals(route.elevation_profile) : [],
      zeroRuns: Core.zeroRuns(route.elevation_profile, route.segments), routes: routes, armKeys: [armKey]
    });
  }

  function renderSingle(route) {
    var wrap = card("Elevation profile", route.summary.profile_complete ? "Complete elevation profile" :
      "Partial elevation profile: shaded spans are unknown heights, shown as breaks");
    renderRoute(wrap, route, "route");
  }

  function renderCompare(payload) {
    var names = Core.armNames(payload.comparison_type);
    var a = payload.routes[names.firstKey], b = payload.routes[names.secondKey];
    if (a.route && b.route && Core.identicalGeometry(a.route, b.route)) {
      var wrap = card("Held-geometry comparison",
        "Identical horizontal path; the contrast isolates elevation-model differences.");
      if (!anyKnown(a.route) && !anyKnown(b.route)) { message(wrap, "No supported elevation samples available for this route."); return; }
      var routes = {}; routes[names.firstKey] = a.route; routes[names.secondKey] = b.route;
      var fusionA = a.route.summary.elevation_model === "structural_fusion_v1";
      var fusionB = b.route.summary.elevation_model === "structural_fusion_v1";
      var sets;
      if (fusionA !== fusionB) {
        var fused = fusionA ? a : b, plain = fusionA ? b : a;
        var fusedKey = fusionA ? names.firstKey : names.secondKey, plainKey = fusionA ? names.secondKey : names.firstKey;
        sets = [dataset("Walking surface (" + (fusionA ? names.firstTitle : names.secondTitle) + ")",
                        Core.profileSeries(fused.route.elevation_profile, "elevation_m"), WALK, null, fusedKey),
                dataset("Bare-earth terrain (" + (fusionA ? names.secondTitle : names.firstTitle) + ")",
                        Core.profileSeries(plain.route.elevation_profile, "elevation_m"), TERRAIN, [6, 4], plainKey)];
      } else {
        sets = [dataset(names.firstTitle, Core.profileSeries(a.route.elevation_profile, "elevation_m"), WALK, null, names.firstKey),
                dataset(names.secondTitle, Core.profileSeries(b.route.elevation_profile, "elevation_m"), OTHER, [6, 4], names.secondKey)];
      }
      var walking = fusionB && !fusionA ? b : a;
      if (fusionA && !fusionB) { walking = a; }
      makeChart(wrap, {
        aria: "Held-geometry elevation comparison", datasets: sets, xMax: a.route.summary.distance_m,
        range: Core.valueRange([a.route.elevation_profile, b.route.elevation_profile]),
        datum: a.route.summary.elevation_datum || b.route.summary.elevation_datum,
        intervals: walking.route.summary.elevation_model === "structural_fusion_v1" ? Core.unknownIntervals(walking.route.elevation_profile) : [],
        zeroRuns: Core.zeroRuns(walking.route.elevation_profile, walking.route.segments), routes: routes,
        armKeys: [names.firstKey, names.secondKey],
        counterpart: function (armKey, distance) {
          var target = routes[armKey === names.firstKey ? names.secondKey : names.firstKey];
          return target ? Core.nearestSample(target.elevation_profile, distance, 2.5) : null;
        }
      });
      return;
    }
    setNote("Different route geometries: equal distance along each arm does not represent the same geographic point.");
    var shared = Core.valueRange([a.route && a.route.elevation_profile, b.route && b.route.elevation_profile].filter(Boolean));
    [[a, names.firstKey, names.firstTitle], [b, names.secondKey, names.secondTitle]].forEach(function (arm) {
      var wrapArm = card(arm[2], arm[0].route ? Core.meters(arm[0].route.summary.distance_m) + " along this arm" : null);
      wrapArm.classList.add("chart-card-half");
      if (!arm[0].route) {
        message(wrapArm, "Profile unavailable (" + (arm[0].error && arm[0].error.code ? arm[0].error.code : "error") + ").");
      } else {
        renderRoute(wrapArm, arm[0].route, arm[1], shared);
      }
    });
  }

  function highlightBand(armKey, extent) {
    charts.forEach(function (entry) {
      var options = entry.chart.options.plugins.jauntOverlay;
      options.band = entry.armKeys.indexOf(armKey) >= 0 && extent ? extent : null;
      entry.chart.update("none");
    });
  }

  function clearBand() {
    charts.forEach(function (entry) { entry.chart.options.plugins.jauntOverlay.band = null; entry.chart.update("none"); });
  }

  Jaunt.hooks.onRunStart.push(function () {
    destroyAll();
    $("profile-gaps").hidden = false;
  });
  Jaunt.hooks.onRunFailed.push(function () { destroyAll(); });
  Jaunt.hooks.onClear.push(destroyAll);
  Jaunt.hooks.onScenarioResult.push(function (scenario, payload) {
    destroyAll();
    $("profile-gaps").hidden = true;
    if (payload.routes) { renderCompare(payload); } else { renderSingle(payload); }
  });

  Jaunt.elevation = { highlightBand: highlightBand, clearBand: clearBand, charts: function () { return charts; } };
})();
