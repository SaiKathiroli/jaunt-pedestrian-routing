/* Route summary cards and comparison findings, read verbatim from each route's summary and the diff. */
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

  function reset() {
    var summaries = $("summaries-body");
    summaries.className = "placeholder";
    summaries.textContent = "Run a scenario to see distance, cost, profile coverage and transitions.";
    var findings = $("findings-body");
    findings.className = "placeholder";
    findings.textContent = "Differences between the two arms appear here.";
  }

  function summaryCard(title, route, error) {
    var cardNode = el("article", "summary-card");
    cardNode.appendChild(el("h3", null, title));
    if (!route) {
      cardNode.appendChild(el("p", "arm-failed", "Arm failed (" + (error && error.code ? error.code : "error") + ")" +
        (error && error.message ? ": " + error.message : "")));
      if (error) {
        Core.formatErrorEnvelope(200, error, null).details.forEach(function (line) {
          cardNode.appendChild(el("p", "small", line[0] + ": " + line[1]));
        });
      }
      return cardNode;
    }
    var list = el("dl", "summary-list");
    Core.summaryRows(route).forEach(function (row) {
      var dt = el("dt", null, row.label);
      var dd = el("dd", row.flag ? "flag-" + row.flag : null);
      if (row.breakdown) {
        var bar = el("div", "breakdown-bar");
        bar.setAttribute("role", "img");
        bar.setAttribute("aria-label", row.value);
        row.breakdown.forEach(function (part) {
          var piece = el("span", "breakdown-part");
          var style = Core.segmentStyle(part.segment_class, route.summary.classification_model);
          piece.style.width = Math.max(part.share_pct, 0.5) + "%";
          piece.style.background = style.color;
          piece.title = part.text;
          bar.appendChild(piece);
        });
        dd.appendChild(bar);
        dd.appendChild(el("span", "small", row.value));
      } else {
        dd.textContent = row.value;
      }
      if (row.note) { dd.appendChild(el("span", "row-note", row.note)); }
      list.appendChild(dt);
      list.appendChild(dd);
    });
    cardNode.appendChild(list);
    var strip = el("ul", "model-strip");
    Core.modelStrip(route).forEach(function (item) { strip.appendChild(el("li", null, item)); });
    cardNode.appendChild(strip);
    return cardNode;
  }

  function renderSummaries(payload) {
    var box = $("summaries-body");
    box.className = "summary-grid";
    box.textContent = "";
    if (payload.routes) {
      var names = Core.armNames(payload.comparison_type);
      [[names.firstKey, names.firstTitle], [names.secondKey, names.secondTitle]].forEach(function (arm) {
        var outcome = payload.routes[arm[0]];
        box.appendChild(summaryCard(arm[1], outcome.route, outcome.error));
      });
    } else {
      box.appendChild(summaryCard("Route", payload, null));
    }
  }

  function renderFindings(payload) {
    var box = $("findings-body");
    box.className = "";
    box.textContent = "";
    var findings = Core.diffFindings(payload);
    box.appendChild(el("p", "findings-headline", findings.headline));
    if (!findings.available) {
      findings.failed.forEach(function (f) { box.appendChild(el("p", "arm-failed", f.arm + ": " + f.code)); });
      return;
    }
    var chips = el("ul", "chip-list");
    findings.chips.forEach(function (chip) {
      var item = el("li", "chip");
      item.appendChild(el("span", "chip-label", chip.label));
      item.appendChild(el("span", "chip-value", chip.value));
      chips.appendChild(item);
    });
    box.appendChild(chips);
    var connectors = el("dl", "connector-list");
    findings.connectors.forEach(function (c) {
      connectors.appendChild(el("dt", null, "Access connectors used (" + c.title + ")"));
      connectors.appendChild(el("dd", "mono small", c.text));
    });
    box.appendChild(connectors);
    if (findings.keyDifferences.length) {
      box.appendChild(el("h3", null, "Key differences"));
      var list = el("ul", "key-differences");
      findings.keyDifferences.forEach(function (text) { list.appendChild(el("li", null, text)); });
      box.appendChild(list);
    }
  }

  Jaunt.hooks.onRunStart.push(reset);
  Jaunt.hooks.onRunFailed.push(reset);
  Jaunt.hooks.onClear.push(reset);
  Jaunt.hooks.onScenarioResult.push(function (scenario, payload) {
    renderSummaries(payload);
    if (payload.routes) { renderFindings(payload); }
  });
})();
