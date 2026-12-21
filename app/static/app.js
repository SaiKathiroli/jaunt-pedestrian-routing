/* Jaunt reviewer interface: readiness state machine and shared UI controller.
 *
 * States: INITIALIZING -> LOADING_PRESETS -> READY, with FAILED (manifest or graph failure)
 * and UNREACHABLE (no answer from the local backend). Later tasks register hooks on
 * window.Jaunt to render maps, profiles and cues; this file never computes route data.
 */
(function () {
  "use strict";

  var POLL_MS = 1500;
  var REQUEST_TIMEOUT_MS = 5000;
  var ROUTE_TIMEOUT_MS = 60000;
  var UNREACHABLE_AUTO_RETRIES = 3;
  var PRESET_RETRIES = 3;
  var PRESET_RETRY_MS = 1000;

  var ELEVATION_CAPTIONS = {
    available: "Terrain and structural assets bound (completeness evaluated per route)",
    partial: "Partial elevation assets bound (missing layer will return null heights)",
    unavailable: "Elevation assets unavailable (routes return null heights with warnings)"
  };

  var STATES = {
    INITIALIZING: { pill: "pill-initializing", symbol: "◌", text: "Initializing…" },
    LOADING_PRESETS: { pill: "pill-initializing", symbol: "◌", text: "Loading scenario presets…" },
    READY: { pill: "pill-ready", symbol: "✓", text: "Ready" },
    FAILED: { pill: "pill-failed", symbol: "✕", text: "Unavailable" },
    UNREACHABLE: { pill: "pill-unreachable", symbol: "!", text: "Backend unreachable" }
  };

  var appState = {
    readiness: "INITIALIZING",
    health: null,
    scenarios: [],
    activeScenarioId: null,
    activeRequestToken: 0,
    lastResponse: null,
    lastError: null,
    activeController: null,
    startedAt: Date.now(),
    unreachableAttempts: 0,
    pollTimer: null
  };

  var hooks = {
    onScenariosReady: [],
    onScenarioSelected: [],
    onRunStart: [],
    onScenarioResult: [],
    onRunFailed: [],
    onResponse: []
  };

  function emit(name) {
    var args = Array.prototype.slice.call(arguments, 1);
    hooks[name].forEach(function (fn) {
      try { fn.apply(null, args); } catch (error) { if (window.console) { console.error(error); } }
    });
  }

  function $(id) { return document.getElementById(id); }

  function setText(id, text) { var el = $(id); if (el) { el.textContent = text; } }

  function fetchJson(url, options, timeoutMs, outerSignal) {
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, timeoutMs || REQUEST_TIMEOUT_MS);
    if (outerSignal) {
      if (outerSignal.aborted) { controller.abort(); }
      outerSignal.addEventListener("abort", function () { controller.abort(); });
    }
    var settings = Object.assign({ headers: { "Accept": "application/json" } }, options || {}, { signal: controller.signal });
    return fetch(url, settings).then(function (response) {
      return response.json().catch(function () { return null; }).then(function (body) {
        return { status: response.status, body: body };
      });
    }).finally(function () { clearTimeout(timer); });
  }

  function setReadiness(name, detail) {
    var spec = STATES[name];
    appState.readiness = name;
    var pill = $("readiness-pill");
    pill.className = "pill " + spec.pill;
    pill.querySelector(".pill-symbol").textContent = spec.symbol;
    var text = spec.text;
    if (name === "INITIALIZING") {
      text = "Initializing pedestrian routing graphs and offline elevation caches… " +
        Math.round((Date.now() - appState.startedAt) / 1000) + " s";
    }
    setText("readiness-text", detail || text);
    var retryable = name === "FAILED" || name === "UNREACHABLE";
    $("retry-button").hidden = !retryable;
    setControlsEnabled(name === "READY");
    setText("diag-status", spec.text);
  }

  function setControlsEnabled(enabled) {
    $("scenario-select").disabled = !enabled || appState.scenarios.length === 0;
    $("run-button").disabled = !enabled || !appState.activeScenarioId;
  }

  function setGlobalError(code, message, details) {
    appState.lastError = { code: code, message: message, details: details || null };
    setText("error-title", code);
    setText("error-message", message);
    var pre = $("error-details");
    if (details && Object.keys(details).length) {
      pre.textContent = JSON.stringify(details, null, 2);
      pre.hidden = false;
    } else {
      pre.hidden = true;
    }
    $("error-panel").hidden = false;
  }

  function clearGlobalError() {
    appState.lastError = null;
    $("error-panel").hidden = true;
  }

  function renderDiagnostics(health) {
    appState.health = health;
    setText("diag-manifest", health && health.manifest_status ? health.manifest_status : "—");
    setText("diag-checked", new Date().toLocaleTimeString());
    var body = $("diag-sites");
    body.textContent = "";
    var sites = (health && health.sites) || {};
    var names = Object.keys(sites);
    if (!names.length) {
      var row = body.insertRow();
      var cell = row.insertCell();
      cell.colSpan = 5;
      cell.textContent = "No site information yet.";
      return;
    }
    names.forEach(function (name) {
      var site = sites[name];
      var row = body.insertRow();
      row.insertCell().textContent = name;
      var version = row.insertCell();
      version.className = "mono";
      version.textContent = site.graph_version || "not loaded";
      row.insertCell().textContent = site.node_count == null ? "—" : site.node_count.toLocaleString("en-US");
      row.insertCell().textContent = site.directed_edge_count == null ? "—" : site.directed_edge_count.toLocaleString("en-US");
      row.insertCell().textContent = ELEVATION_CAPTIONS[site.elevation_status] || ("Unknown status: " + site.elevation_status);
    });
  }

  function validHealth(body) {
    return body && typeof body === "object" && typeof body.status === "string" &&
      typeof body.manifest_status === "string" && body.sites && typeof body.sites === "object";
  }

  function schedule(fn, delay) {
    clearTimeout(appState.pollTimer);
    appState.pollTimer = setTimeout(fn, delay);
  }

  function checkHealth() {
    return fetchJson("/api/health").then(function (result) {
      appState.unreachableAttempts = 0;
      var body = result.body;
      if (!validHealth(body)) {
        renderDiagnostics(null);
        setReadiness("FAILED");
        setGlobalError("Unexpected health response", "The backend answered /api/health with HTTP " + result.status +
          " but not in the expected format.", null);
        return;
      }
      renderDiagnostics(body);
      if (result.status === 200 && body.status === "ready") {
        clearGlobalError();
        loadScenarios(0);
      } else if (body.manifest_status === "failed") {
        setReadiness("FAILED");
        setGlobalError("Service unavailable", "The pinned OSM manifest or a site graph failed to load, so routes cannot be computed. " +
          "Check the data directory and retry.", { manifest_status: body.manifest_status, sites: body.sites });
      } else {
        setReadiness("INITIALIZING");
        schedule(checkHealth, POLL_MS);
      }
    }).catch(function () {
      appState.unreachableAttempts += 1;
      renderDiagnostics(appState.health);
      if (appState.unreachableAttempts <= UNREACHABLE_AUTO_RETRIES) {
        setReadiness("UNREACHABLE", "Cannot reach the local backend — retrying (" + appState.unreachableAttempts + " of " +
          UNREACHABLE_AUTO_RETRIES + ")…");
        schedule(checkHealth, POLL_MS);
      } else {
        setReadiness("UNREACHABLE", "Cannot reach the local backend service — click Retry when it is running.");
        setGlobalError("Backend unreachable", "No response from /api/health. Start the server with " +
          "uvicorn app.api.main:app and retry.", null);
      }
    });
  }

  function loadScenarios(attempt) {
    setReadiness("LOADING_PRESETS");
    fetchJson("/api/scenarios").then(function (result) {
      var scenarios = result.body && Array.isArray(result.body.scenarios) ? result.body.scenarios : [];
      if (scenarios.length) {
        onScenariosReady(scenarios);
      } else if (attempt < PRESET_RETRIES) {
        schedule(function () { loadScenarios(attempt + 1); }, PRESET_RETRY_MS);
      } else {
        setReadiness("READY", "Ready — no scenario presets were returned");
        setGlobalError("No scenario presets", "The backend is ready but /api/scenarios returned an empty list.", null);
      }
    }).catch(function () {
      appState.unreachableAttempts = 0;
      checkHealth();
    });
  }

  function onScenariosReady(scenarios) {
    appState.scenarios = scenarios;
    var select = $("scenario-select");
    select.textContent = "";
    var prompt = document.createElement("option");
    prompt.value = "";
    prompt.textContent = "Choose a scenario…";
    select.appendChild(prompt);
    [["/api/compare", "Compare two routes"], ["/api/route", "Single route"]].forEach(function (group) {
      var members = scenarios.filter(function (s) { return s.endpoint === group[0]; });
      if (!members.length) { return; }
      var optgroup = document.createElement("optgroup");
      optgroup.label = group[1] + " (" + members.length + ")";
      members.forEach(function (scenario) {
        var option = document.createElement("option");
        option.value = scenario.id;
        option.textContent = scenario.id + " — " + scenario.title;
        optgroup.appendChild(option);
      });
      select.appendChild(optgroup);
    });
    setReadiness("READY");
    emit("onScenariosReady", scenarios);
    var linked = /(?:^#|&)scenario=([^&]+)/.exec(window.location.hash || "");
    if (linked) {
      var wanted = decodeURIComponent(linked[1]);
      if (scenarios.some(function (s) { return s.id === wanted; })) {
        select.value = wanted;
        selectScenario(wanted);
      }
    }
  }

  function selectScenario(id) {
    appState.activeScenarioId = id || null;
    var scenario = appState.scenarios.filter(function (s) { return s.id === id; })[0];
    var body = $("context-body");
    body.textContent = "";
    if (!scenario) {
      body.className = "placeholder";
      body.textContent = "Select a scenario to see what it tests.";
    } else {
      body.className = "";
      var title = document.createElement("h3");
      title.textContent = scenario.id + " — " + scenario.title;
      var description = document.createElement("p");
      description.textContent = scenario.description;
      var facts = document.createElement("p");
      var request = scenario.request || {};
      var kind = scenario.endpoint === "/api/compare"
        ? "Comparison: " + request.comparison_type
        : "Single route: " + request.mode + (request.preference ? " (" + request.preference + " preference)" : "");
      var levels = "Levels: " + (request.origin_level || "auto") + " → " + (request.destination_level || "auto");
      facts.textContent = "Site: " + scenario.site + " · " + kind + " · " + levels + (request.step_free ? " · step-free" : "");
      var version = document.createElement("p");
      version.className = "mono small";
      version.textContent = "Graph " + scenario.graph_version + " · POST " + scenario.endpoint;
      body.appendChild(title);
      body.appendChild(description);
      body.appendChild(facts);
      body.appendChild(version);
    }
    $("comparison-findings").hidden = !scenario || scenario.endpoint !== "/api/compare";
    $("run-button").textContent = scenario ? "Re-run" : "Run";
    setControlsEnabled(appState.readiness === "READY");
    emit("onScenarioSelected", scenario || null);
    if (scenario && appState.readiness === "READY") { runScenario(); }
  }

  function runScenario() {
    var scenario = appState.scenarios.filter(function (s) { return s.id === appState.activeScenarioId; })[0];
    if (!scenario) { return; }
    if (appState.activeController) { appState.activeController.abort(); }
    var controller = new AbortController();
    appState.activeController = controller;
    var token = ++appState.activeRequestToken;
    appState.lastResponse = null;
    clearGlobalError();
    setText("run-status", "Computing route for " + scenario.id + "…");
    emit("onRunStart", scenario);
    fetchJson(scenario.endpoint, {
      method: "POST",
      headers: { "Accept": "application/json", "Content-Type": "application/json" },
      body: JSON.stringify(scenario.request)
    }, ROUTE_TIMEOUT_MS, controller.signal).then(function (result) {
      if (token !== appState.activeRequestToken) { return; }
      appState.lastResponse = { scenario: scenario, status: result.status, body: result.body };
      if (result.status === 200 && result.body) {
        setText("run-status", scenario.id + " computed.");
        emit("onScenarioResult", scenario, result.body);
      } else {
        var error = (result.body && result.body.error) || {};
        setText("run-status", scenario.id + " failed.");
        setGlobalError(error.code || ("HTTP " + result.status), error.message || "The request failed.", error.details);
        emit("onRunFailed", scenario, error);
      }
      emit("onResponse", appState.lastResponse);
    }).catch(function (error) {
      if (token !== appState.activeRequestToken) { return; }
      setText("run-status", scenario.id + " failed.");
      var timedOut = error && error.name === "AbortError";
      setGlobalError(timedOut ? "Request timed out" : "Backend unreachable",
        timedOut ? "The route request took too long and was stopped." : "The request did not complete. Check that the server is running.",
        null);
      emit("onRunFailed", scenario, null);
    }).finally(function () {
      if (token === appState.activeRequestToken) {
        appState.activeController = null;
        setControlsEnabled(appState.readiness === "READY");
      }
    });
  }

  function restart() {
    clearGlobalError();
    appState.unreachableAttempts = 0;
    appState.startedAt = Date.now();
    setReadiness("INITIALIZING");
    checkHealth();
  }

  function toggleDiagnostics() {
    var panel = $("diagnostics");
    var show = panel.hidden;
    panel.hidden = !show;
    var toggle = $("diagnostics-toggle");
    toggle.setAttribute("aria-expanded", String(show));
    toggle.textContent = show ? "Hide diagnostics" : "Show diagnostics";
  }

  function start() {
    if (window.L && window.L.Icon && window.L.Icon.Default) {
      window.L.Icon.Default.imagePath = "/static/vendor/leaflet/images/";
    }
    $("retry-button").addEventListener("click", restart);
    $("error-retry").addEventListener("click", restart);
    $("refresh-health").addEventListener("click", function () {
      fetchJson("/api/health").then(function (result) { renderDiagnostics(result.body); }).catch(function () {
        setText("diag-checked", "Health check failed at " + new Date().toLocaleTimeString());
      });
    });
    $("diagnostics-toggle").addEventListener("click", toggleDiagnostics);
    $("scenario-select").addEventListener("change", function (event) {
      selectScenario(event.target.value);
      if (window.history && window.history.replaceState) {
        window.history.replaceState(null, "", event.target.value ? "#scenario=" + encodeURIComponent(event.target.value) : "#");
      }
    });
    $("run-button").addEventListener("click", runScenario);
    setReadiness("INITIALIZING");
    checkHealth();
  }

  window.Jaunt = {
    state: appState,
    hooks: hooks,
    elevationCaptions: ELEVATION_CAPTIONS,
    renderDiagnostics: renderDiagnostics,
    setGlobalError: setGlobalError,
    clearGlobalError: clearGlobalError,
    selectScenario: selectScenario,
    runScenario: runScenario,
    fetchJson: fetchJson,
    restart: restart
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
