// Live browser audit for M4-T06. Drives an already running headless Chrome over the DevTools protocol
// against a live Jaunt server and prints one JSON document of observed DOM, chart, console and network facts.
// Usage: node browser_audit.mjs <base-url> <devtools-port> [screenshot-dir]
import { writeFileSync } from "node:fs";
import { join } from "node:path";

const [BASE, PORT, SHOTS] = process.argv.slice(2);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const tabs = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
const ws = new WebSocket(tabs.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((resolve, reject) => { ws.addEventListener("open", resolve); ws.addEventListener("error", reject); });

let nextId = 0;
const pending = new Map();
const problems = [];
const requests = [];
const responses = [];
let phase = "startup";
ws.addEventListener("message", (event) => {
  const m = JSON.parse(event.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); return; }
  if (m.method === "Runtime.consoleAPICalled" && ["error", "warning", "assert"].includes(m.params.type)) {
    problems.push({ phase, kind: m.params.type, text: m.params.args.map((a) => a.value ?? a.description).join(" ") });
  } else if (m.method === "Runtime.exceptionThrown") {
    const d = m.params.exceptionDetails;
    problems.push({ phase, kind: "exception", text: d.text + " " + (d.exception?.description || "") });
  } else if (m.method === "Log.entryAdded" && m.params.entry.level === "error") {
    problems.push({ phase, kind: "log", text: m.params.entry.text, url: m.params.entry.url || null });
  } else if (m.method === "Network.requestWillBeSent") {
    requests.push({ phase, url: m.params.request.url, method: m.params.request.method });
  } else if (m.method === "Network.responseReceived") {
    responses.push({ phase, url: m.params.response.url, status: m.params.response.status });
  }
});
const send = (method, params = {}) => new Promise((resolve) => {
  const id = ++nextId; pending.set(id, resolve); ws.send(JSON.stringify({ id, method, params }));
});
async function evaluate(expression) {
  const reply = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (reply.result.exceptionDetails) { throw new Error("evaluate failed: " + reply.result.exceptionDetails.text + " :: " + expression.slice(0, 120)); }
  return reply.result.result.value;
}
async function waitFor(expression, ms = 90000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if (await evaluate(expression)) { return true; } } catch { /* page still loading */ }
    await sleep(100);
  }
  return false;
}
const statusIs = (text) => `(document.getElementById("run-status") || {}).textContent === ${JSON.stringify(text)}`;

await send("Runtime.enable");
await send("Log.enable");
await send("Network.enable");
await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });

// ------------------------------------------------------------------ 1. startup: initializing -> ready in the DOM
const startup = { pill_sequence: [], controls_disabled_while_initializing: null, ready_after_ms: null };
const t0 = Date.now();
while (Date.now() - t0 < 60000) {
  try { await fetch(BASE + "static/styles.css"); break; } catch { await sleep(50); }
}
await send("Page.navigate", { url: BASE });
const pillExpr = `(() => { const p = document.getElementById("readiness-pill"); const b = document.getElementById("run-button");
  return p ? { text: p.textContent.replace(/\\s+/g, " ").trim(), cls: p.className, disabled: b ? b.disabled : null,
    sites: document.querySelectorAll("#diag-sites tr").length,
    versions: [...document.querySelectorAll("#diag-sites td")].map((td) => td.textContent).filter((t) => /^[0-9a-f]{64}$/.test(t.trim())) } : null; })()`;
const startNav = Date.now();
while (Date.now() - startNav < 90000) {
  let pill = null;
  try { pill = await evaluate(pillExpr); } catch { /* navigating */ }
  if (pill) {
    const last = startup.pill_sequence[startup.pill_sequence.length - 1];
    if (!last || last.text !== pill.text) { startup.pill_sequence.push({ at_ms: Date.now() - startNav, text: pill.text, cls: pill.cls }); }
    if (pill.text.includes("Initializing") && startup.controls_disabled_while_initializing === null) {
      startup.controls_disabled_while_initializing = pill.disabled === true;
    }
    if (pill.text.includes("Ready")) { startup.ready_after_ms = Date.now() - startNav; startup.ready = pill; break; }
  }
  await sleep(100);
}

// ------------------------------------------------------------------ 2. every preset, from a fresh page load
const scenarioFacts = `(() => {
  const text = (id) => { const n = document.getElementById(id); return n ? n.innerText : null; };
  const charts = [...document.querySelectorAll("#profile-charts canvas")].map((canvas) => {
    const chart = window.Chart && window.Chart.getChart(canvas);
    if (!chart) { return null; }
    return { type: chart.config.type, x_type: chart.options.scales.x.type, begin_at_zero: chart.options.scales.y.beginAtZero,
      y_min: chart.scales.y.min, y_max: chart.scales.y.max,
      datasets: chart.data.datasets.map((d) => ({ label: d.label, span_gaps: d.spanGaps === true, tension: d.tension,
        points: d.data.length, nulls: d.data.filter((p) => p.y === null).length,
        xs: d.data.map((p) => p.x), ys: d.data.map((p) => p.y) })) };
  });
  return {
    status: text("run-status"), error_visible: !document.getElementById("error-panel").hidden,
    readiness: document.getElementById("readiness-pill").textContent.replace(/\\s+/g, " ").trim(),
    context: text("context-body"),
    map: { overlay_paths: document.querySelectorAll(".leaflet-overlay-pane path").length,
      lift_markers: document.querySelectorAll(".lift-marker").length,
      endpoint_markers: document.querySelectorAll(".leaflet-marker-pane .leaflet-marker-icon").length,
      note: document.getElementById("map-note").hidden ? null : text("map-note"),
      single_visible: !document.getElementById("map-single-wrap").hidden, dual_visible: !document.getElementById("map-dual").hidden,
      unavailable: ["arm-1", "arm-2"].filter((k) => !document.getElementById("unavailable-" + k).hidden).map((k) => text("unavailable-" + k)) },
    charts, profile_note: text("profile-note"), profile_gaps: text("profile-gaps"),
    summaries: [...document.querySelectorAll("#summaries-body .summary-card")].map((c) => c.innerText),
    findings: document.getElementById("comparison-findings").hidden ? null : text("findings-body"),
    warnings: [...document.querySelectorAll("#route-warnings .warning-chip")].map((c) => ({ code: c.dataset.warningCode, title: c.querySelector("strong").textContent, text: c.querySelector(".warning-text").textContent })),
    cue_lists: [...document.querySelectorAll("#cue-columns ol.cue-list")].map((ol) => ({
      arm: ol.dataset.armKey, vertical_entry_action: ol.dataset.verticalEntryAction || null,
      cues: [...ol.querySelectorAll("li")].map((li) => ({ cue_index: Number(li.dataset.cueIndex), cue_type: li.dataset.cueType,
        segment_class: li.dataset.segmentClass || null, distance_m: Number(li.dataset.distanceM),
        header: li.querySelector(".cue-header").innerText.replace(/\\s+/g, " ").trim(),
        instruction: li.querySelector(".cue-instruction").textContent })) })),
    cue_failures: [...document.querySelectorAll("#cue-columns .arm-failed")].map((n) => n.textContent),
    segment_rows: [...document.querySelectorAll("#segment-lists tbody tr")].map((tr) => tr.innerText.replace(/\\s+/g, " ").trim()),
    legend: text("legend-body"),
    provenance: [...document.querySelectorAll("#route-provenance .provenance-card")].map((c) => c.innerText),
    site_rows: document.querySelectorAll("#diag-sites tr").length,
    hidden_but_rendered: [...document.querySelectorAll("[hidden]")].filter((n) => getComputedStyle(n).display !== "none").map((n) => n.id || n.className)
  };
})()`;

async function loadScenario(id) {
  await send("Page.navigate", { url: "about:blank" });
  await sleep(150);
  await send("Page.navigate", { url: BASE + "#scenario=" + id });
  const ok = await waitFor(statusIs(id + " computed."));
  await sleep(700);
  return ok;
}
async function screenshot(name) {
  if (!SHOTS) { return null; }
  const metrics = await send("Page.getLayoutMetrics");
  const size = metrics.result.cssContentSize;
  const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true,
    clip: { x: 0, y: 0, width: 1440, height: Math.ceil(size.height), scale: 1 } });
  const file = join(SHOTS, name);
  writeFileSync(file, Buffer.from(shot.result.data, "base64"));
  return { file: name, width: 1440, height: Math.ceil(size.height) };
}

const SCREENSHOTS = { S1: "s1-high-line-held-geometry.png", S2B: "s2b-high-line-vs-street.png",
  S3: "s3-brooklyn-bridge-tier4-gap.png", S5: "s5-elevator-and-disclosures.png" };
const presetList = await (await fetch(BASE + "api/scenarios")).json();
const scenarios = {};
const shots = [];
for (const preset of presetList.scenarios) {
  phase = "scenario:" + preset.id;
  const ok = await loadScenario(preset.id);
  scenarios[preset.id] = { computed: ok, ...(await evaluate(scenarioFacts)) };
  if (preset.id === "S5") {
    scenarios.S5.cue_click = await evaluate(`(() => { document.querySelector('#cue-columns li[data-cue-type="vertical_entry"]').click();
      const row = document.querySelector("#segment-lists tr.selected"); return row ? row.innerText.replace(/\\s+/g, " ").trim() : null; })()`);
  }
  if (SCREENSHOTS[preset.id]) { shots.push(await screenshot(SCREENSHOTS[preset.id])); }
}

// ------------------------------------------------------------------ 3. mixed-arm 200 and a whole-request failure
phase = "mixed";
await loadScenario("S2B");
await evaluate(`window.Jaunt.runRequest("/api/compare", {site: "high-line", origin: {lat: 40.74, lon: -73.996},
  destination: {lat: 40.7408, lon: -73.9955}, origin_level: "elevated", comparison_type: "baseline_vs_elevation_aware"}, {id: "mixed"})`);
const mixedOk = await waitFor(statusIs("mixed computed."));
await sleep(700);
const mixed = { computed: mixedOk, ...(await evaluate(scenarioFacts)) };
shots.push(await screenshot("mixed-arm-failure-handling.png"));

phase = "failure";
await loadScenario("S2B");
const beforeFailure = await evaluate(scenarioFacts);
await evaluate(`window.Jaunt.runRequest("/api/route", {site: "high-line", origin: {lat: 40.74, lon: -73.996},
  destination: {lat: 40.7408, lon: -73.9955}, bogus: 1}, {id: "invalid"})`);
const failOk = await waitFor(statusIs("invalid failed."));
await sleep(400);
const failure = { failed: failOk, before: { charts: beforeFailure.charts.length, cue_lists: beforeFailure.cue_lists.length },
  ...(await evaluate(scenarioFacts)),
  error_title: await evaluate(`document.getElementById("error-title").textContent`),
  retry_label: await evaluate(`document.getElementById("error-retry").textContent`) };
await evaluate(`(() => { const s = document.getElementById("scenario-select"); s.value = "S1"; s.dispatchEvent(new Event("change")); })()`);
const recoverOk = await waitFor(statusIs("S1 computed."));
await sleep(500);
failure.recovered = { computed: recoverOk, error_visible: await evaluate(`!document.getElementById("error-panel").hidden`),
  cue_lists: (await evaluate(scenarioFacts)).cue_lists.length };

// ------------------------------------------------------------------ 4. rapid switching: the last choice wins
phase = "rapid";
const order = ["S3", "S2B", "S6", "S4A"];
const postsBefore = requests.filter((r) => r.method === "POST").length;
await evaluate(`(async () => { const s = document.getElementById("scenario-select");
  for (const id of ${JSON.stringify(order)}) { s.value = id; s.dispatchEvent(new Event("change")); await new Promise((r) => setTimeout(r, 40)); } })()`);
const rapidOk = await waitFor(statusIs("S4A computed."));
await sleep(3000);
const rapid = { order, settled: rapidOk, posts_sent: requests.filter((r) => r.method === "POST").length - postsBefore,
  final: await evaluate(scenarioFacts), hash: await evaluate("location.hash") };

phase = "done";
const hosts = {};
for (const r of requests) {
  const u = new URL(r.url);
  const key = u.protocol.startsWith("http") ? u.host : u.protocol;
  hosts[key] = (hosts[key] || 0) + 1;
}
process.stdout.write(JSON.stringify({ base: BASE, startup, scenarios, mixed, failure, rapid, screenshots: shots.filter(Boolean),
  problems, hosts, request_count: requests.length,
  non_2xx: responses.filter((r) => r.status >= 300).map((r) => ({ phase: r.phase, url: r.url.replace(BASE, "/"), status: r.status })) }));
// The Python launcher owns Chrome and closes it; closing the socket lets Node exit on its own.
ws.close();
