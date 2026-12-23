"use strict";
const $ = (id) => document.getElementById(id);
const number = (value, digits = 0) => value == null ? "—" : Number(value).toLocaleString(undefined, {maximumFractionDigits: digits});
const names = {resource_aware: "Resource aware", round_robin: "Round robin", static: "Static assignment"};
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}
async function getJSON(path) {
  const response = await fetch(path, {signal: AbortSignal.timeout(5000)});
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}
function renderWorkers(workers) {
  const body = $("workers");
  body.replaceChildren();
  if (!workers.length) {
    const cell = element("td", "empty", "Start a worker to join the network.");
    cell.colSpan = 5;
    const row = element("tr"); row.append(cell); body.append(row);
  }
  workers.forEach(worker => {
    const row = element("tr");
    const identity = element("td");
    identity.append(element("span", "node-name", worker.worker_id),
      element("span", "node-detail", `${worker.model} · ${worker.device.toUpperCase()}${worker.backend === "simulated" ? " · SIMULATED" : ""}`));
    const status = !worker.online ? "Offline" : worker.active_tasks ? "Busy" : "Ready";
    const statusCell = element("td");
    statusCell.append(element("span", `badge ${!worker.online ? "offline" : worker.active_tasks ? "busy" : ""}`, status));
    const loadCell = element("td");
    loadCell.append(element("div", "load", `${number(worker.cpu_percent)}% CPU · ${number(worker.memory_percent)}% RAM`));
    const bar = element("div", "bar"); const fill = element("span");
    fill.style.width = `${worker.cpu_percent}%`; bar.append(fill); loadCell.append(bar);
    if (worker.gpu_percent != null) loadCell.append(element("div", "load", `${number(worker.gpu_percent)}% GPU`));
    row.append(identity, statusCell, loadCell,
      element("td", "", `${number(worker.inference_ewma_ms, 1)} ms`), element("td", "", number(worker.completed)));
    body.append(row);
  });
  const select = $("model"); const previous = select.value;
  select.replaceChildren(new Option("Any available model", ""));
  [...new Set(workers.filter(w => w.online).map(w => w.model))].sort().forEach(model => select.add(new Option(model, model)));
  if ([...select.options].some(option => option.value === previous)) select.value = previous;
}
function renderEvents(events) {
  const body = $("events"); body.replaceChildren();
  if (!events.length) body.append(element("p", "empty", "Inference results will appear here."));
  events.forEach(event => {
    const row = element("div", "event"); const identity = element("div");
    identity.append(element("div", "event-title", `${event.camera_id} / #${event.frame_id} → ${event.worker_id}`),
      element("div", "event-detail", event.backend === "simulated" ? "SIMULATED · test box only" :
        event.detections.map(d => `${d.label} ${Math.round(d.confidence * 100)}%`).join(" · ") || "No objects detected"));
    const metrics = element("div", "event-metrics", `${number(event.manager_time_ms)} ms`);
    metrics.append(element("small", "", `${event.detections.length} box${event.detections.length === 1 ? "" : "es"} · ${new Date(event.received_at * 1000).toLocaleTimeString()}`));
    row.append(identity, metrics); body.append(row);
  });
}
async function poll() {
  try {
    const [fleet, metrics] = await Promise.all([getJSON("/workers"), getJSON("/metrics")]);
    $("connection").textContent = "Manager connected"; $("connection").className = "connection live";
    $("poll-error").hidden = true;
    $("policy").textContent = names[metrics.scheduler] || metrics.scheduler;
    $("online").textContent = fleet.workers.filter(w => w.online).length;
    $("registered").textContent = `${fleet.workers.length} registered in this session`;
    $("throughput").textContent = number(metrics.throughput_fps_10s, 1);
    $("latency").textContent = number(metrics.p95_manager_ms);
    $("completed").textContent = number(metrics.counts.completed || 0);
    $("failovers").textContent = `${metrics.counts.successful_failovers || 0} successful failovers`;
    $("updated").textContent = `Updated ${new Date().toLocaleTimeString()}`;
    renderWorkers(fleet.workers); renderEvents(metrics.recent);
  } catch (error) {
    $("connection").textContent = "Disconnected"; $("connection").className = "connection offline";
    $("poll-error").textContent = `Cannot refresh the manager: ${error.message}. Retrying…`;
    $("poll-error").hidden = false;
  } finally { setTimeout(poll, 2000); }
}
let previewImage = null;
let previewURL = null;
$("image").addEventListener("change", async () => {
  const file = $("image").files[0];
  if (!file) return;
  $("file-name").textContent = file.name;
  if (previewURL) URL.revokeObjectURL(previewURL);
  const source = URL.createObjectURL(file); previewURL = source;
  const image = new Image(); image.src = source;
  try {
    await image.decode();
    if (source !== previewURL) return;
    previewImage = image;
    const canvas = $("preview"); canvas.width = image.naturalWidth; canvas.height = image.naturalHeight;
    canvas.getContext("2d").drawImage(image, 0, 0); canvas.hidden = false;
  } catch { $("inference-status").textContent = "Could not read that image."; previewImage = null; }
});
$("detect-form").addEventListener("submit", async event => {
  event.preventDefault();
  const file = $("image").files[0];
  if (!file) return;
  if (file.size > 5 * 1024 * 1024) { $("inference-status").textContent = "Choose an image smaller than 5 MiB."; return; }
  const submittedImage = previewImage;
  $("submit").disabled = true; $("image").disabled = true;
  $("inference-status").textContent = "Selecting a worker and processing…";
  const data = new FormData(); data.append("image", file); data.append("camera_id", "dashboard");
  data.append("frame_id", String(Date.now())); data.append("deadline_ms", "10000");
  if ($("model").value) data.append("model", $("model").value);
  const started = performance.now();
  try {
    const response = await fetch("/detect", {method: "POST", body: data, signal: AbortSignal.timeout(11000)});
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : `HTTP ${response.status}`);
    $("inference-status").textContent = `${result.worker_id} · ${number(performance.now() - started)} ms browser round trip`;
    $("result").replaceChildren();
    if (result.backend === "simulated") $("result").append(element("p", "simulation", "SIMULATED RESULT — no object recognition"));
    result.detections.forEach(detection => $("result").append(element("p", "", `${detection.label} · ${number(detection.confidence * 100)}% · [${detection.bbox.map(Math.round).join(", ")}]`)));
    if (!result.detections.length) $("result").append(element("p", "", "No objects detected."));
    if (submittedImage) {
      const canvas = $("preview"); const ctx = canvas.getContext("2d");
      ctx.drawImage(submittedImage, 0, 0); ctx.strokeStyle = "#abedb5"; ctx.fillStyle = "#abedb5";
      ctx.lineWidth = Math.max(2, canvas.width / 250); ctx.font = `${Math.max(14, canvas.width / 35)}px sans-serif`;
      result.detections.forEach(detection => {
        const [x1, y1, x2, y2] = detection.bbox;
        ctx.strokeRect(x1, y1, x2 - x1, y2 - y1); ctx.fillText(detection.label, x1, Math.max(18, y1 - 8));
      });
    }
  } catch (error) { $("inference-status").textContent = `Inference failed: ${error.message}`; }
  finally { $("submit").disabled = false; $("image").disabled = false; }
});
poll();
