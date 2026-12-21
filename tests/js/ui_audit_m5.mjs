// M5-T03 live UI audit over the DevTools protocol, in three phases against one running headless Chrome page:
//   main  - checks 1-8 and 10-12, ending with S2B loaded
//   down  - after the launcher stops the server: choose S1, expect cleared views and a connection error
//   up    - after the launcher restarts the server on the same port: press Retry, expect S1 to recover
// Usage: node ui_audit_m5.mjs <base-url> <devtools-port> <phase>
const [BASE, PORT, PHASE] = process.argv.slice(2);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const tabs = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
const ws = new WebSocket(tabs.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((resolve, reject) => { ws.addEventListener("open", resolve); ws.addEventListener("error", reject); });
let nextId = 0;
const pending = new Map();
const problems = [], requests = [], responses = [];
let step = PHASE;
ws.addEventListener("message", (event) => {
  const m = JSON.parse(event.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); return; }
  if (m.method === "Runtime.consoleAPICalled" && ["error", "warning", "assert"].includes(m.params.type)) {
    problems.push({ step, kind: m.params.type, text: m.params.args.map((a) => a.value ?? a.description).join(" ") });
  } else if (m.method === "Runtime.exceptionThrown") {
    const d = m.params.exceptionDetails;
    problems.push({ step, kind: "exception", text: d.text + " " + (d.exception?.description || "") });
  } else if (m.method === "Log.entryAdded" && m.params.entry.level === "error") {
    problems.push({ step, kind: "log", text: m.params.entry.text, url: m.params.entry.url || null });
  } else if (m.method === "Network.requestWillBeSent") {
    requests.push({ step, url: m.params.request.url, method: m.params.request.method });
  } else if (m.method === "Network.responseReceived") {
    responses.push({ step, url: m.params.response.url, status: m.params.response.status });
  }
});
const send = (method, params = {}) => new Promise((resolve) => {
  const id = ++nextId; pending.set(id, resolve); ws.send(JSON.stringify({ id, method, params }));
});
async function ev(expression) {
  const reply = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (reply.result.exceptionDetails) { throw new Error("evaluate failed: " + reply.result.exceptionDetails.text + " :: " + expression.slice(0, 160)); }
  return reply.result.result.value;
}
async function waitFor(expression, ms = 90000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { try { if (await ev(expression)) { return true; } } catch { /* loading */ } await sleep(100); }
  return false;
}
const statusIs = (t) => `(document.getElementById("run-status") || {}).textContent === ${JSON.stringify(t)}`;
async function load(id) {
  await send("Page.navigate", { url: "about:blank" });
  await sleep(150);
  await send("Page.navigate", { url: BASE + "#scenario=" + id });
  const ok = await waitFor(statusIs(id + " computed."));
  await sleep(700);
  return ok;
}
async function mouse(type, x, y, extra = {}) {
  await send("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1, ...extra });
}
async function click(x, y) {
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
  await mouse("mousePressed", x, y);
  await mouse("mouseReleased", x, y);
}
async function centre(selector) {
  return ev(`(() => { const n = document.querySelector(${JSON.stringify(selector)}); if (!n) { return null; }
    (n.closest(".leaflet-container") || n).scrollIntoView({block: "center"}); const r = n.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height}; })()`);
}
const KEYS = { Tab: 9, Enter: 13, " ": 32, Escape: 27, ArrowDown: 40 };
async function key(name) {
  const code = name === " " ? "Space" : name;
  const text = name === "Enter" ? "\r" : name === " " ? " " : undefined;
  await send("Input.dispatchKeyEvent", { type: text ? "keyDown" : "rawKeyDown", key: name, code, windowsVirtualKeyCode: KEYS[name], text });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: name, code, windowsVirtualKeyCode: KEYS[name] });
  await sleep(60);
}
const active = `(() => { const a = document.activeElement; return a ? (a.id || (a.tagName.toLowerCase() + (a.className ? "." + String(a.className).split(" ")[0] : ""))) : null; })()`;
const hiddenRendered = `[...document.querySelectorAll("[hidden]")].filter((n) => getComputedStyle(n).display !== "none").map((n) => n.id || n.className)`;
const cueLists = `[...document.querySelectorAll("#cue-columns ol.cue-list")].map((ol) => ({ arm: ol.dataset.armKey,
  action: ol.dataset.verticalEntryAction || null, cues: [...ol.querySelectorAll("li")].map((li) => ({ type: li.dataset.cueType,
  cls: li.dataset.segmentClass || null, header: li.querySelector(".cue-header").innerText.replace(/\\s+/g, " ").trim(),
  text: li.querySelector(".cue-instruction").textContent })) }))`;
const routeBoxes = `["map-arm-1", "map-arm-2"].map((id) => { const el = document.getElementById(id); const c = el.getBoundingClientRect();
  const marker = (letter) => { const m = el.querySelector(".endpoint-" + letter.toLowerCase());
    if (!m) { return null; } const r = m.getBoundingClientRect(); return [Math.round((r.left + r.width / 2 - c.left) * 10) / 10, Math.round((r.top + r.height / 2 - c.top) * 10) / 10]; };
  return { id, A: marker("A"), B: marker("B") }; })`;

await send("Runtime.enable"); await send("Log.enable"); await send("Network.enable"); await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
const out = { phase: PHASE };

if (PHASE === "main") {
  // 1. S1 hover at the West 19th witness, through the chart's own x scale and a real mouse event.
  step = "1-hover";
  out.c1 = { loaded: await load("S1") };
  const point = await ev(`(() => { const c = document.querySelector("#profile-charts canvas"); c.scrollIntoView({block: "center"});
    const chart = Chart.getChart(c); const r = c.getBoundingClientRect(); const a = chart.chartArea;
    return { x: r.left + chart.scales.x.getPixelForValue(674.37), y: r.top + (a.top + a.bottom) / 2 }; })()`);
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: point.x, y: point.y });
  await sleep(400);
  out.c1.tooltip = await ev(`(() => { const t = Chart.getChart(document.querySelector("#profile-charts canvas")).tooltip;
    return { opacity: t.opacity, title: t.title, body: t.body.map((b) => b.lines), footer: t.footer,
      points: t.dataPoints.map((p) => ({ label: p.dataset.label, x: p.raw.x, y: p.raw.y })) }; })()`);
  out.c1.selectedRow = await ev(`(document.querySelector("#segment-lists tr.selected") || {}).innerText || null`);

  // 2. S2B map sync: zoom with the left control, then drag the left map; the right map must follow.
  step = "2-sync";
  out.c2 = { loaded: await load("S2B") };
  await centre("#map-arm-1");
  out.c2.before = await ev(routeBoxes);
  const zoom = await centre("#map-arm-1 .leaflet-control-zoom-in");
  await click(zoom.x, zoom.y);
  await sleep(900);
  out.c2.afterZoom = await ev(routeBoxes);
  const pane = await centre("#map-arm-1");
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: pane.x, y: pane.y });
  await mouse("mousePressed", pane.x, pane.y);
  for (let i = 1; i <= 8; i += 1) { await mouse("mouseMoved", pane.x + i * 10, pane.y + i * 5); await sleep(20); }
  await mouse("mouseReleased", pane.x + 80, pane.y + 40);
  await sleep(900);
  out.c2.afterDrag = await ev(routeBoxes);

  // 3. S2B overlay toggle and back.
  step = "3-overlay";
  out.c3 = { loaded: await load("S2B") };
  out.c3.summariesBefore = await ev(`[...document.querySelectorAll("#summaries-body .summary-card")].map((c) => c.innerText.split("\\n").slice(0, 3).join(" "))`);
  const toggle = await centre("#overlay-toggle");
  await click(toggle.x, toggle.y);
  await sleep(800);
  out.c3.on = await ev(`({ checked: document.getElementById("overlay-toggle").checked, single: !document.getElementById("map-single-wrap").hidden,
    dual: !document.getElementById("map-dual").hidden, paths: document.querySelectorAll("#map-single .leaflet-overlay-pane path").length,
    hidden: ${hiddenRendered} })`);
  await click(toggle.x, toggle.y);
  await sleep(800);
  out.c3.off = await ev(`({ checked: document.getElementById("overlay-toggle").checked, single: !document.getElementById("map-single-wrap").hidden,
    dual: !document.getElementById("map-dual").hidden, hidden: ${hiddenRendered},
    summaries: [...document.querySelectorAll("#summaries-body .summary-card")].map((c) => c.innerText.split("\\n").slice(0, 3).join(" ")) })`);

  // 4. S2B cues.
  step = "4-cues";
  out.c4 = { cues: await ev(cueLists) };

  // 5. S3 profile gap.
  step = "5-gap";
  out.c5 = { loaded: await load("S3") };
  out.c5.chart = await ev(`(() => { const canvas = document.querySelector("#profile-charts canvas"); const chart = Chart.getChart(canvas);
    const corner = Array.from(canvas.getContext("2d").getImageData(2, 2, 1, 1).data);
    return { beginAtZero: chart.options.scales.y.beginAtZero, yMin: chart.scales.y.min, corner,
      colorScheme: getComputedStyle(document.documentElement).colorScheme,
      intervals: (chart.options.plugins.jauntOverlay.intervals || []).map((i) => ({ start: i.start, end: i.end })),
      datasets: chart.data.datasets.map((d) => ({ label: d.label, spanGaps: d.spanGaps, nulls: d.data.filter((p) => p.y === null).length,
        min: Math.min(...d.data.filter((p) => p.y !== null).map((p) => p.y)) })) }; })()`);

  // 6. S5 lift marker popup, by a real click on the marker.
  step = "6-lift";
  out.c6 = { loaded: await load("S5") };
  const lift = await centre(".lift-marker");
  out.c6.marker = !!lift;
  if (lift) {
    out.c6.hit = await ev(`(() => { const n = document.elementFromPoint(${lift.x}, ${lift.y}); return n ? (n.closest(".lift-marker") ? "lift-marker" : (n.className && String(n.className)) || n.tagName) : null; })()`);
    await click(lift.x, lift.y); await sleep(500);
  }
  out.c6.centrePopup = await ev(`(document.querySelector(".leaflet-popup-content") || {}).innerText || null`);
  // The visible "Lift" text at the badge's right edge, after closing the popup the first click opened.
  await ev(`document.querySelector(".leaflet-popup-close-button") && document.querySelector(".leaflet-popup-close-button").click()`);
  await sleep(300);
  const edge = await centre(".lift-marker");
  const ex = edge.x + edge.w / 2 - 4;
  out.c6.edgeHit = await ev(`(() => { const n = document.elementFromPoint(${ex}, ${edge.y}); return n && n.closest(".lift-marker") ? "lift-marker" : (n ? (n.closest(".endpoint-marker") ? "endpoint-marker" : n.tagName) : null); })()`);
  await click(ex, edge.y);
  await sleep(500);
  out.c6.popup = await ev(`(document.querySelector(".leaflet-popup-content") || {}).innerText || null`);
  // The elevator cue opens the same details.
  await ev(`document.querySelector(".leaflet-popup-close-button") && document.querySelector(".leaflet-popup-close-button").click()`);
  const cue = await centre('#cue-columns li[data-cue-type="vertical_entry"]');
  await click(cue.x, cue.y);
  await sleep(500);
  out.c6.cuePopup = await ev(`(document.querySelector(".leaflet-popup-content") || {}).innerText || null`);
  out.c6.action = await ev(`(document.querySelector('#cue-columns ol.cue-list') || {dataset: {}}).dataset.verticalEntryAction || null`);
  out.c6.liftCue = await ev(`(document.querySelector('#cue-columns li[data-cue-type="vertical_entry"] .cue-header') || {}).innerText || null`);

  // 7. S5 linked views: elevator row, then the covered Chelsea Market deck row, then Escape.
  step = "7-linked";
  const linked = `(() => { const chart = Chart.getChart(document.querySelector("#profile-charts canvas"));
    return { row: (document.querySelector("#segment-lists tr.selected") || {}).innerText || null,
      band: chart.options.plugins.jauntOverlay.band ? { start: chart.options.plugins.jauntOverlay.band.start, end: chart.options.plugins.jauntOverlay.band.end } : null, popup: (document.querySelector(".leaflet-popup-content") || {}).innerText || null,
      heavy: [...document.querySelectorAll("#map-single .leaflet-overlay-pane path")].filter((p) => p.getAttribute("stroke-width") === "9").length }; })()`;
  out.c7 = { loaded: await load("S5") };
  const rows = await ev(`[...document.querySelectorAll("#segment-lists tbody tr")].map((tr, i) => ({ i, text: tr.innerText.replace(/\\s+/g, " ").trim() }))`);
  out.c7.rows = rows;
  const liftRow = rows.find((r) => / elevator /.test(" " + r.text + " "));
  const deckRow = rows.filter((r) => r.text.includes("elevated-path")).pop();
  for (const [name, row] of [["elevator", liftRow], ["deck", deckRow]]) {
    const box = await centre(`#segment-lists tbody tr:nth-child(${row.i + 1})`);
    await click(box.x, box.y);
    await sleep(400);
    out.c7[name] = { index: row.i, ...(await ev(linked)) };
  }
  await key("Escape");
  await sleep(300);
  out.c7.escape = await ev(linked);

  // 8. Rapid switching.
  step = "8-rapid";
  await load("S1");
  const posts = requests.filter((r) => r.method === "POST").length;
  await ev(`(async () => { const s = document.getElementById("scenario-select");
    for (const id of ["S3", "S2B", "S6", "S4A"]) { s.value = id; s.dispatchEvent(new Event("change")); await new Promise((r) => setTimeout(r, 40)); } })()`);
  const settled = await waitFor(statusIs("S4A computed."));
  await sleep(3000);
  out.c8 = { settled, posts: requests.filter((r) => r.method === "POST").length - posts, status: await ev(`document.getElementById("run-status").textContent`),
    hash: await ev("location.hash"), summaries: await ev(`[...document.querySelectorAll("#summaries-body .summary-card")].map((c) => c.innerText.split("\\n").slice(0, 3).join(" "))`),
    cues: await ev(cueLists) };

  // 10. Narrow viewport, 390 x 844.
  step = "10-narrow";
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
  out.c10 = {};
  for (const id of ["S2B", "S5"]) {
    const ok = await load(id);
    out.c10[id] = { loaded: ok, ...(await ev(`(() => { const box = (sel) => { const n = document.querySelector(sel); if (!n) { return null; }
        const r = n.getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height), left: Math.round(r.left), right: Math.round(r.right) }; };
      const wide = [...document.querySelectorAll("main *")].filter((n) => n.getBoundingClientRect().right > window.innerWidth + 2 && !n.closest(".table-scroller, .segment-table-wrap, .leaflet-container"))
        .map((n) => n.id || n.tagName.toLowerCase() + "." + String(n.className).split(" ")[0]).slice(0, 10);
      return { scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
        select: box("#scenario-select"), run: box("#run-button"), card: box(".summary-card"), chart: box("#profile-charts canvas"),
        cue: box("#cue-columns li"), hidden: ${hiddenRendered}, overflowing: wide }; })()`)) };
  }
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });

  // 11. Keyboard only: Tab to the selector, ArrowDown to change preset, Enter on Re-run, Space on overlay,
  //     focus a segment row (focus selects), Escape clears.
  step = "11-keyboard";
  await send("Page.navigate", { url: "about:blank" });
  await sleep(150);
  await send("Page.navigate", { url: BASE + "#scenario=S1" });
  await waitFor(statusIs("S1 computed."));
  await sleep(500);
  await ev(`document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0)`);
  const trail = [];
  async function tabTo(test, limit = 80) {
    for (let i = 0; i < limit; i += 1) {
      await key("Tab");
      const a = await ev(active);
      trail.push(a);
      if (await ev(test)) { return true; }
    }
    return false;
  }
  out.c11 = {};
  out.c11.reachedSelect = await tabTo(`document.activeElement && document.activeElement.id === "scenario-select"`);
  const before = await ev(`document.getElementById("scenario-select").value`);
  await key("ArrowDown");
  const after = await ev(`document.getElementById("scenario-select").value`);
  out.c11.select = { before, after, computed: await waitFor(statusIs(after + " computed."), 60000) };
  await sleep(500);
  out.c11.reachedRun = await tabTo(`document.activeElement && document.activeElement.id === "run-button"`, 10);
  const postsBefore = requests.filter((r) => r.method === "POST").length;
  await key("Enter");
  out.c11.rerun = { computed: await waitFor(statusIs(after + " computed."), 60000), posts: 0 };
  await sleep(500);
  out.c11.rerun.posts = requests.filter((r) => r.method === "POST").length - postsBefore;
  const overlayEnabled = await ev(`!document.getElementById("overlay-toggle").disabled`);
  out.c11.overlay = { enabled: overlayEnabled };
  if (overlayEnabled) {
    out.c11.overlay.reached = await tabTo(`document.activeElement && document.activeElement.id === "overlay-toggle"`, 20);
    await key(" ");
    await sleep(600);
    out.c11.overlay.checked = await ev(`document.getElementById("overlay-toggle").checked`);
    await key(" ");
    await sleep(600);
    out.c11.overlay.uncheckedAgain = !(await ev(`document.getElementById("overlay-toggle").checked`));
  }
  out.c11.reachedRow = await tabTo(`document.activeElement && document.activeElement.tagName === "TR"`, 120);
  await key("Enter");
  await sleep(300);
  out.c11.rowSelected = await ev(`!!document.querySelector("#segment-lists tr.selected")`);
  await key("Escape");
  await sleep(300);
  out.c11.clearedByEscape = !(await ev(`!!document.querySelector("#segment-lists tr.selected")`));
  out.c11.trail = trail.slice(0, 40);

  // End on S2B for the stop/restart phases.
  step = "9-setup";
  out.c9setup = { loaded: await load("S2B"), cueLists: (await ev(cueLists)).length,
    charts: await ev(`document.querySelectorAll("#profile-charts canvas").length`) };
} else if (PHASE === "down") {
  step = "9-down";
  await ev(`(() => { const s = document.getElementById("scenario-select"); s.value = "S1"; s.dispatchEvent(new Event("change")); })()`);
  const failed = await waitFor(statusIs("S1 failed."), 30000);
  await sleep(300);
  out.c9down = { failed, ...(await ev(`({ errorVisible: !document.getElementById("error-panel").hidden,
    title: document.getElementById("error-title").textContent, retry: document.getElementById("error-retry").textContent,
    charts: document.querySelectorAll("#profile-charts canvas").length, cueLists: document.querySelectorAll("#cue-columns ol.cue-list").length,
    summaries: document.querySelectorAll("#summaries-body .summary-card").length, segmentRows: document.querySelectorAll("#segment-lists tbody tr").length,
    endpointMarkers: document.querySelectorAll(".endpoint-marker").length, liftMarkers: document.querySelectorAll(".lift-marker").length,
    mapNote: document.getElementById("map-note").hidden ? null : document.getElementById("map-note").textContent })`)) };
} else if (PHASE === "up") {
  step = "9-up";
  const retry = await centre("#error-retry");
  await click(retry.x, retry.y);
  const recovered = await waitFor(statusIs("S1 computed."), 60000);
  await sleep(500);
  out.c9up = { recovered, ...(await ev(`({ errorVisible: !document.getElementById("error-panel").hidden,
    summary: [...document.querySelectorAll("#summaries-body .summary-card")].map((c) => c.innerText.split("\\n").slice(0, 3).join(" ")),
    cueLists: document.querySelectorAll("#cue-columns ol.cue-list").length })`)) };
}

process.stdout.write(JSON.stringify({ ...out, problems, requests: requests.map((r) => ({ step: r.step, method: r.method, url: r.url })),
  responses: responses.map((r) => ({ step: r.step, url: r.url, status: r.status })) }));
ws.close();
