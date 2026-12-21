// M5-T04 release-candidate browser pass and screenshots against a running container.
// Usage: node capture_release_screenshots.mjs <base-url> <devtools-port> <output-dir>
// Visits all eight presets at 1440 px, records every request, console problem and hidden-but-rendered
// element, and writes five PNGs: S1 (hovered at the West 19th witness), S2B, S3, S5 and S2B at 390 px.
import { writeFileSync } from "node:fs";
import { join } from "node:path";

const [BASE, PORT, OUT] = process.argv.slice(2);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const tabs = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
const ws = new WebSocket(tabs.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((resolve, reject) => { ws.addEventListener("open", resolve); ws.addEventListener("error", reject); });
let nextId = 0;
const pending = new Map(), problems = [], requests = [], responses = [];
ws.addEventListener("message", (event) => {
  const m = JSON.parse(event.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); return; }
  if (m.method === "Runtime.consoleAPICalled" && ["error", "warning", "assert"].includes(m.params.type)) { problems.push(m.params.type); }
  if (m.method === "Runtime.exceptionThrown") { problems.push("exception: " + m.params.exceptionDetails.text); }
  if (m.method === "Log.entryAdded" && m.params.entry.level === "error") { problems.push("log: " + m.params.entry.text); }
  if (m.method === "Network.requestWillBeSent") { requests.push(m.params.request.url); }
  if (m.method === "Network.responseReceived") { responses.push(m.params.response.status); }
});
const send = (method, params = {}) => new Promise((resolve) => { const id = ++nextId; pending.set(id, resolve); ws.send(JSON.stringify({ id, method, params })); });
const ev = async (e) => (await send("Runtime.evaluate", { expression: e, awaitPromise: true, returnByValue: true })).result.result.value;
async function load(id) {
  await send("Page.navigate", { url: "about:blank" });
  await sleep(150);
  await send("Page.navigate", { url: BASE + "#scenario=" + id });
  for (let i = 0; i < 600; i += 1) {
    if (await ev(`(document.getElementById("run-status") || {}).textContent === "${id} computed."`)) { break; }
    await sleep(100);
  }
  await sleep(900);
}
async function shot(name, width) {
  const size = (await send("Page.getLayoutMetrics")).result.cssContentSize;
  const res = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true,
    clip: { x: 0, y: 0, width, height: Math.ceil(size.height), scale: 1 } });
  writeFileSync(join(OUT, name), Buffer.from(res.result.data, "base64"));
  return { file: name, width, height: Math.ceil(size.height) };
}
const hidden = `[...document.querySelectorAll("[hidden]")].filter((n) => getComputedStyle(n).display !== "none").length`;

await send("Runtime.enable"); await send("Log.enable"); await send("Network.enable"); await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
const presets = (await (await fetch(BASE + "api/scenarios")).json()).scenarios.map((p) => p.id);
const visits = {}, shots = [];
for (const id of presets) {
  await load(id);
  visits[id] = await ev(`({ status: document.getElementById("run-status").textContent, hidden: ${hidden},
    error: !document.getElementById("error-panel").hidden, charts: document.querySelectorAll("#profile-charts canvas").length,
    cues: document.querySelectorAll("#cue-columns li").length })`);
  if (id === "S1") {
    const point = await ev(`(() => { const c = document.querySelector("#profile-charts canvas"); c.scrollIntoView({block: "center"});
      const chart = Chart.getChart(c); const r = c.getBoundingClientRect(); const a = chart.chartArea;
      return { x: r.left + chart.scales.x.getPixelForValue(674.37), y: r.top + (a.top + a.bottom) / 2 }; })()`);
    await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: point.x, y: point.y });
    await sleep(500);
    shots.push(await shot("s1-high-line-held-geometry.png", 1440));
  }
  if (id === "S2B") { await ev("window.scrollTo(0, 0)"); shots.push(await shot("s2b-high-line-vs-street.png", 1440)); }
  if (id === "S3") { await ev("window.scrollTo(0, 0)"); shots.push(await shot("s3-brooklyn-bridge-tier4-gap.png", 1440)); }
  if (id === "S5") { await ev("window.scrollTo(0, 0)"); shots.push(await shot("s5-elevator-and-disclosures.png", 1440)); }
}
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
await load("S2B");
const narrow = await ev(`({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth, hidden: ${hidden} })`);
shots.push(await shot("s2b-narrow-390px.png", 390));
const hosts = {};
for (const url of requests) { const u = new URL(url); const k = u.protocol.startsWith("http") ? u.host : u.protocol; hosts[k] = (hosts[k] || 0) + 1; }
process.stdout.write(JSON.stringify({ visits, narrow, shots, problems, hosts, requests: requests.length,
  statuses: responses.reduce((a, s) => ((a[s] = (a[s] || 0) + 1), a), {}) }));
ws.close();
