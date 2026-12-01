// Field Service Assistant: phone web app. Plain JS, no build step.
"use strict";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const state = { tech: localStorage.getItem("tech"), techName: localStorage.getItem("techName"), photo: null, runId: null,
  poll: null, lastView: null, recorder: null, recTarget: "transcript" };

// ------------------------------------------------------------------ api
async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}), "X-Tech-Id": state.tech || "" };
  const r = await fetch(path, { ...opts, headers });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || `HTTP ${r.status}`);
  return body;
}

function show(view) {
  for (const v of ["login", "report", "run", "add"]) $("v-" + v).hidden = v !== view;
  $("who").hidden = !state.tech;
  $("nav-add").hidden = !state.tech || view === "add";
  $("who").textContent = state.techName ? `👷 ${state.techName}` : "";
  window.scrollTo(0, 0);
}

// ------------------------------------------------------------------ sign in
async function initLogin() {
  const meta = await api("/api/meta");
  $("tech-select").innerHTML = meta.technicians.map((t) => `<option value="${esc(t.tech_id)}">${esc(t.name)} (${esc(t.tech_id)})</option>`).join("");
  show("login");
}
$("login-btn").onclick = () => {
  const sel = $("tech-select");
  state.tech = sel.value; state.techName = sel.options[sel.selectedIndex].text.split(" (")[0];
  localStorage.setItem("tech", state.tech); localStorage.setItem("techName", state.techName);
  newReport();
};
$("who").onclick = () => { if (confirm("Sign out?")) { localStorage.clear(); state.tech = state.techName = null; initLogin(); } };

// ------------------------------------------------------------------ report form
function newReport() {
  stopPolling();
  state.photo = null; state.runId = null;
  $("desc").value = ""; $("transcript").value = "";
  $("photo-preview").hidden = true; $("photo-btn").classList.remove("done"); $("voice-btn").classList.remove("done");
  $("draft").innerHTML = ""; $("thread").innerHTML = "";
  refreshSend(); show("report");
}
function refreshSend() {
  $("send-btn").disabled = !($("desc").value.trim() || $("transcript").value.trim() || state.photo);
}
$("desc").oninput = $("transcript").oninput = refreshSend;

// photo: capture="environment" opens the phone's camera app directly (works on plain HTTP too)
$("photo-btn").onclick = () => $("photo-input").click();
$("gallery-btn").onclick = () => $("gallery-input").click();
$("photo-input").onchange = $("gallery-input").onchange = async (e) => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  state.photo = await shrink(f);
  $("photo-img").src = URL.createObjectURL(state.photo);
  $("photo-preview").hidden = false; $("photo-btn").classList.add("done");
  refreshSend();
};
$("photo-remove").onclick = () => { state.photo = null; $("photo-preview").hidden = true; $("photo-btn").classList.remove("done"); refreshSend(); };

// Downscale on the phone before upload: a 12 MP photo becomes ~300 KB (faster on mobile data).
async function shrink(file, maxSide = 1600) {
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
    const k = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    return await new Promise((res) => c.toBlob((b) => res(b || file), "image/jpeg", 0.85));
  } catch { return file; }
}

// voice: MediaRecorder needs a secure (HTTPS) page; otherwise fall back to the phone's recorder app
const canRecord = () => window.isSecureContext && navigator.mediaDevices?.getUserMedia && window.MediaRecorder;
$("voice-btn").onclick = () => toggleRecording("transcript");
$("answer-mic").onclick = () => toggleRecording("answer");
$("audio-input").onchange = async (e) => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  if (state.recTarget === "add") state.addAudio = f;
  await sendAudio(f, state.recTarget);
};

async function toggleRecording(target) {
  state.recTarget = target;
  if (state.recorder) { state.recorder.stop(); return; }
  if (!canRecord()) { $("audio-input").click(); return; }
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
  catch { alert("Microphone permission was denied. You can type instead."); return; }
  const chunks = [], rec = new MediaRecorder(stream);
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  rec.onstop = async () => {
    stream.getTracks().forEach((t) => t.stop());
    clearInterval(state.recTimer); state.recorder = null;
    $("rec").hidden = true; $("voice-btn").classList.remove("on"); $("voice-label").textContent = "Record voice";
    $("add-rec").hidden = true; $("add-voice-btn").classList.remove("on"); $("add-voice-label").textContent = "Voice note";
    const type = (rec.mimeType || "audio/webm").split(";")[0];
    const file = new File([new Blob(chunks, { type })], type.includes("mp4") ? "voice.m4a" : "voice.webm", { type });
    if (target === "add") state.addAudio = file;  // the recording itself is stored with the voice note
    await sendAudio(file, target);
  };
  rec.start(); state.recorder = rec;
  const t0 = Date.now();
  const timeEl = target === "add" ? $("add-rec-time") : $("rec-time");
  state.recTimer = setInterval(() => { const s = Math.floor((Date.now() - t0) / 1000); timeEl.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }, 250);
  if (target === "transcript") { $("rec").hidden = false; $("voice-btn").classList.add("on"); $("voice-label").textContent = "Stop"; }
  else if (target === "add") { $("add-rec").hidden = false; $("add-voice-btn").classList.add("on"); $("add-voice-label").textContent = "Stop"; }
  else { $("answer").placeholder = "Recording… tap 🎙️ again to stop"; }
}

async function sendAudio(file, target) {
  const box = { answer: $("answer"), add: $("add-transcript") }[target] || $("transcript");
  box.placeholder = "Transcribing…";
  try {
    const fd = new FormData(); fd.append("audio", file);
    const r = await api("/api/transcribe", { method: "POST", body: fd });
    box.value = (box.value ? box.value + " " : "") + r.text;
    if (target === "transcript") $("voice-btn").classList.add("done");
    if (target === "add") $("add-voice-btn").classList.add("done");
  } catch (e) { alert("Transcription failed: " + e.message); }
  box.placeholder = target === "answer" ? "Answer the assistant…" : "Appears after you record";
  refreshSend(); refreshAdd();
}

// ------------------------------------------------------------------ add equipment (description / photo / voice note)
const add = { mode: "new", photo: null };
async function openAdd() {
  stopPolling();
  const meta = await api("/api/meta");
  $("add-model").innerHTML = meta.fleet.map((m) => `<option value="${esc(m.model_id)}">${esc(m.model_id)} · ${esc(m.type_name)}</option>`).join("");
  for (const id of ["add-name", "add-type", "add-mfr", "add-desc", "add-transcript"]) $(id).value = "";
  add.photo = null; state.addAudio = null;
  $("add-photo-preview").hidden = true; $("add-result").innerHTML = "";
  ["add-photo-btn", "add-voice-btn"].forEach((id) => $(id).classList.remove("done"));
  setAddMode("new"); show("add");
}
function setAddMode(m) {
  add.mode = m;
  $("add-new").classList.toggle("on", m === "new"); $("add-existing").classList.toggle("on", m === "existing");
  $("add-new-fields").hidden = m !== "new"; $("add-existing-fields").hidden = m !== "existing";
  refreshAdd();
}
function refreshAdd() {
  if (!$("add-save")) return;
  const content = $("add-desc").value.trim() || add.photo || state.addAudio || $("add-transcript").value.trim();
  $("add-save").disabled = !content || (add.mode === "new" && !$("add-name").value.trim());
}
$("nav-add").onclick = openAdd;
$("add-cancel").onclick = newReport;
$("add-new").onclick = () => setAddMode("new");
$("add-existing").onclick = () => setAddMode("existing");
for (const id of ["add-name", "add-desc", "add-transcript"]) $(id).oninput = refreshAdd;
$("add-photo-btn").onclick = () => $("add-photo-input").click();
$("add-gallery-btn").onclick = () => $("add-gallery-input").click();
$("add-photo-input").onchange = $("add-gallery-input").onchange = async (e) => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  add.photo = await shrink(f);
  $("add-photo-img").src = URL.createObjectURL(add.photo);
  $("add-photo-preview").hidden = false; $("add-photo-btn").classList.add("done"); refreshAdd();
};
$("add-photo-remove").onclick = () => { add.photo = null; $("add-photo-preview").hidden = true; $("add-photo-btn").classList.remove("done"); refreshAdd(); };
$("add-voice-btn").onclick = () => toggleRecording("add");

$("add-save").onclick = async () => {
  const fd = new FormData();
  if (add.mode === "existing") fd.append("model_id", $("add-model").value);
  else { fd.append("name", $("add-name").value.trim()); fd.append("type_name", $("add-type").value.trim()); fd.append("manufacturer", $("add-mfr").value.trim()); }
  fd.append("description", $("add-desc").value.trim());
  fd.append("transcript", $("add-transcript").value.trim());
  if (add.photo) fd.append("photo", add.photo, "photo.jpg");
  if (state.addAudio) fd.append("audio", state.addAudio, state.addAudio.name);
  $("add-save").disabled = true; $("add-save").textContent = "Saving…";
  try {
    const r = await api("/api/knowledge", { method: "POST", body: fd });
    const parts = [r.chunks.length ? `${r.chunks.length} description chunk(s)` : "", r.image_id ? `reference photo ${r.image_id}` : "",
      r.voice_note ? `voice note ${r.voice_note}` : ""].filter(Boolean).join(", ");
    $("add-result").innerHTML = `<div class="ok-box">✅ ${r.created_model ? "Created" : "Updated"} <b>${esc(r.model_id)}</b>: ${esc(parts)}. Searchable now.
      ${r.transcript ? `<br><small>Transcript: ${esc(r.transcript)}</small>` : ""}</div>`;
    // clear the form so a second tap cannot add the same thing twice
    for (const id of ["add-name", "add-type", "add-mfr", "add-desc", "add-transcript"]) $(id).value = "";
    add.photo = null; state.addAudio = null; $("add-photo-preview").hidden = true;
    ["add-photo-btn", "add-voice-btn"].forEach((id) => $(id).classList.remove("done"));
    window.scrollTo(0, document.body.scrollHeight);
  } catch (e) { $("add-result").innerHTML = `<div class="card error">${esc(e.message)}</div>`; }
  $("add-save").textContent = "Save to knowledge base"; refreshAdd();
};

// ------------------------------------------------------------------ send (with offline outbox)
$("send-btn").onclick = async () => {
  const report = { text: $("desc").value.trim(), transcript: $("transcript").value.trim(), photo: state.photo };
  if (!navigator.onLine) { await saveOutbox(report); alert("Saved on this phone. It will be sent when you're back online."); newReport(); return; }
  await startRun(report);
};

async function startRun(report) {
  $("send-btn").disabled = true;
  const fd = new FormData();
  fd.append("text", report.text); fd.append("transcript", report.transcript);
  if (report.photo) fd.append("photo", report.photo, "photo.jpg");
  try {
    const r = await api("/api/runs", { method: "POST", body: fd });
    openRun(r.run_id, report);
  } catch (e) {
    if (e instanceof TypeError || !navigator.onLine) { await saveOutbox(report); alert("Network problem: saved on this phone, will retry."); newReport(); }
    else { alert(e.message); refreshSend(); }
  }
}

function openRun(runId, report) {
  state.runId = runId; state.lastView = null; state.lastSeq = 0; state.live = { steps: [], phase: null };
  const t = $("thread"); t.innerHTML = "";
  const parts = [];
  if (report?.text) parts.push(esc(report.text));
  if (report?.transcript) parts.push(`🎙️ <i>${esc(report.transcript)}</i>`);
  const me = el("div", "bubble me", parts.join("<br>") || "📷 Photo");
  if (report?.photo) { const img = document.createElement("img"); img.src = URL.createObjectURL(report.photo); me.appendChild(img); }
  t.appendChild(me);
  t.appendChild(el("div", "steps", `<div><span class="spin"></span>Starting…</div>`, "steps"));
  $("draft").innerHTML = ""; $("decide").hidden = true; $("answer-bar").hidden = true;
  show("run"); follow();
}

function el(tag, cls, html, id) { const e = document.createElement(tag); e.className = cls; e.innerHTML = html; if (id) e.id = id; return e; }

// ------------------------------------------------------------------ live progress
const STEP_LABEL = { identify_equipment: "📷 Looking at the photo", search_knowledge: "🔎 Searching manuals & voice notes",
  lookup_asset: "🏷️ Looking up the asset (MCP)", get_work_order_history: "🧾 Checking past work orders (MCP)",
  check_parts: "📦 Checking parts stock (MCP)", draft_work_order: "📝 Writing the work-order draft" };
function stepHtml(s) {
  const name = s.split("(")[0].trim();
  if (name === "ask_technician") return "";
  if (s.startsWith("!!")) return `<div>⚠️ Retrying a step</div>`;
  const detail = name === "identify_equipment" ? (s.match(/guess=(\S+) conf=(\S+)/) || []) : [];
  const extra = detail.length ? ` <span class="muted">· looks like ${esc(detail[1])} (${Math.round(detail[2] * 100)}%)</span>` : "";
  return `<div>${STEP_LABEL[name] || "⚙️ " + esc(name)}${extra}</div>`;
}

// ------------------------------------------------------------------ live stream (Server-Sent Events over fetch)
// fetch + ReadableStream instead of EventSource, because EventSource cannot send the X-Tech-Id header.
// If the stream fails (old browser, proxy, network blip) we fall back to polling GET /api/runs/{id}.
async function follow() {
  stopPolling();
  const runId = state.runId;
  try {
    const r = await fetch(`/api/runs/${runId}/stream?after=${state.lastSeq}`, { headers: { "X-Tech-Id": state.tech || "" } });
    if (!r.ok || !r.body) throw new Error(`stream HTTP ${r.status}`);
    const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done || runId !== state.runId) break;
      buf += value;
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const block = buf.slice(0, i); buf = buf.slice(i + 2);
        const data = block.split("\n").filter((l) => l.startsWith("data: ")).map((l) => l.slice(6)).join("\n");
        if (!data) continue; // keep-alive comment
        const ev = JSON.parse(data);
        state.lastSeq = ev.seq + 1;
        onEvent(ev);
      }
    }
  } catch (e) { console.warn("live stream unavailable, polling instead:", e); }
  if (runId !== state.runId) return;
  await tick();
  if (state.lastView?.status === "working") startPolling();
}

function onEvent(ev) {
  const L = state.live;
  const step = (tool, pred) => L.steps.find((s) => s.tool === tool && pred(s));
  switch (ev.type) {
    case "llm_start": L.phase = ev.turn === 1 ? "Reading your report…" : "Thinking…"; break;
    case "tool_start": L.steps.push({ tool: ev.tool }); L.phase = null; break;
    case "tool_call": {
      const s = step(ev.tool, (x) => !x.called) || (L.steps.push({ tool: ev.tool }), L.steps.at(-1));
      s.called = true; break;
    }
    case "tool_result": {
      const s = step(ev.tool, (x) => x.called && !x.done);
      if (s) {
        Object.assign(s, { done: true, ok: ev.ok, ms: ev.ms });
        const m = ev.summary.match(/guess=(\S+) conf=(\S+)/);
        if (m) s.detail = `looks like ${m[1]} (${Math.round(m[2] * 100)}%)`;
        else if (ev.summary.startsWith("[")) s.detail = `${ev.summary.split("),").length} sources`;
      }
      break;
    }
    case "draft_partial": L.phase = "Writing the work order…"; renderDraftPartial(ev.fields); break;
    case "question": case "end": tick(); return;
    default: return;
  }
  const steps = $("steps");
  if (steps) steps.innerHTML = liveStepsHtml(true);
}

function liveStepsHtml(working) {
  const L = state.live;
  const rows = L.steps.filter((s) => s.tool !== "ask_technician").map((s) =>
    `<div>${s.done ? (s.ok ? "✅" : "⚠️") : `<span class="spin"></span>`} ${STEP_LABEL[s.tool] || "⚙️ " + esc(s.tool)}` +
    `${s.detail ? ` <span class="muted">· ${esc(s.detail)}</span>` : ""}` +
    `${s.ms != null ? ` <span class="muted">· ${s.ms < 1000 ? s.ms + " ms" : (s.ms / 1000).toFixed(1) + " s"}</span>` : ""}</div>`);
  if (working && L.phase) rows.push(`<div><span class="spin"></span>${esc(L.phase)}</div>`);
  return rows.join("") || (working ? `<div><span class="spin"></span>Starting…</div>` : "");
}

function renderDraftPartial(f) {
  const acts = (f.recommended_actions || []).filter((a) => a && a.step).map((a) => `<li>${esc(a.step)}</li>`).join("");
  $("draft").innerHTML = `<div class="card live">
    <div class="status"><span class="spin"></span> Writing the draft… (live)</div>
    ${f.title ? `<h2>${esc(f.title)}</h2>` : ""}
    <div class="meta">${f.priority ? `<span class="pill ${esc(f.priority)}">${esc(f.priority)}</span>` : ""}${f.issue_category ? `<span class="pill">${esc(f.issue_category)}</span>` : ""}</div>
    ${f.problem_summary ? `<h3>Problem</h3><div>${esc(f.problem_summary)}</div>` : ""}
    ${f.probable_cause ? `<h3>Probable cause</h3><div>${esc(f.probable_cause)}</div>` : ""}
    ${acts ? `<h3>Recommended actions</h3><ol class="actions">${acts}</ol>` : ""}<span class="caret"></span></div>`;
}

function startPolling() { stopPolling(); tick(); state.poll = setInterval(tick, 1200); }
function stopPolling() { clearInterval(state.poll); state.poll = null; }

async function tick() {
  if (!state.runId) return;
  let v;
  try { v = await api(`/api/runs/${state.runId}`); } catch (e) { return; } // transient network error: keep polling
  render(v);
  if (v.status === "done" || v.status === "error") stopPolling();
}

function render(v) {
  const t = $("thread");
  // Q&A bubbles (answered ones), then the pending question
  t.querySelectorAll(".qa").forEach((n) => n.remove());
  const steps = $("steps");
  for (const qa of v.qa) {
    t.insertBefore(el("div", "bubble bot qa", esc(qa.question)), steps);
    t.insertBefore(el("div", "bubble me qa", esc(qa.answer)), steps);
  }
  if (v.status === "question") t.insertBefore(el("div", "bubble bot ask qa", `<b>Question</b><br>${esc(v.question)}`), steps);

  const working = v.status === "working";
  const live = state.live?.steps.length;
  steps.innerHTML = (live ? liveStepsHtml(working) : v.steps.map(stepHtml).join("")) +
    (working && !live ? `<div><span class="spin"></span>Working… ${v.seconds}s</div>` : v.status === "question" ? `<div>⏸️ Paused, waiting for your answer</div>` : "");

  const askChanged = v.status === "question" && state.lastView?.question !== v.question;
  $("answer-bar").hidden = v.status !== "question";
  if (askChanged) { $("answer").value = ""; $("answer").focus(); window.scrollTo(0, document.body.scrollHeight); }

  if (v.status === "error") $("draft").innerHTML = `<div class="card error">Something went wrong: ${esc(v.error)}</div>`;
  if (v.status === "done" && state.lastView?.status !== "done") renderDraft(v);
  if (v.status === "done" && v.submitted) renderSubmitted(v.submitted);
  state.lastView = v;
}

$("answer-send").onclick = sendAnswer;
$("answer").onkeydown = (e) => { if (e.key === "Enter") sendAnswer(); };
async function sendAnswer() {
  const a = $("answer").value.trim();
  if (!a) return;
  $("answer-send").disabled = true;
  try { await api(`/api/runs/${state.runId}/answer`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ answer: a }) }); $("answer-bar").hidden = true; follow(); }
  catch (e) { alert(e.message); }
  $("answer-send").disabled = false;
}

// ------------------------------------------------------------------ draft
function renderDraft(v) {
  const d = v.draft;
  if (!d) { $("draft").innerHTML = `<div class="card">${esc(v.final_message || "No draft was produced.")}</div>`; return; }
  const ev = Object.fromEntries((v.evidence || []).map((e) => [e.citation, e]));
  state.evidence = ev;
  const cite = (c) => `<button class="cite" data-cite="${esc(c)}">${badge(ev[c]?.modality)} ${esc(c)}</button>`;
  const eq = v.equipment || {}, as = v.asset;
  $("draft").innerHTML = `
    <div class="card">
      <div id="wo-status" class="status">● Draft: waiting for your approval. Nothing has been sent yet.</div>
      <h2>${esc(d.title)}</h2>
      <div class="meta">
        <span class="pill ${esc(d.priority)}">${esc(d.priority)}</span>
        <span class="pill">${esc(d.issue_category)}</span>
        <span class="pill">${esc(eq.type_name || "")} · ${esc(d.model_id)}</span>
        ${d.equipment_confirmed === false ? `<span class="pill P2">⚠ equipment not confirmed</span>` : ""}
        ${as ? `<span class="pill">🏷️ ${esc(as.asset_tag)}</span>` : `<span class="pill">asset: not set</span>`}
        <span class="pill">confidence: ${esc(d.confidence)}</span>
      </div>
      <h3>Problem</h3><div>${esc(d.problem_summary)}</div>
      <h3>Probable cause</h3><div>${esc(d.probable_cause)}</div>
      <h3>Recommended actions</h3>
      <ol class="actions">${d.recommended_actions.map((a) => `<li>${esc(a.step)} ${cite(a.citation)}</li>`).join("")}</ol>
      ${d.safety_notes?.length ? `<h3>Safety</h3><ul class="safety">${d.safety_notes.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
      ${d.parts?.length ? `<h3>Parts</h3><table class="parts">${d.parts.map((p) => `<tr><td>${esc(p.part_number)}</td><td>${p.known ? `${p.in_stock} in stock` : "unknown part"}</td><td>${p.unit_price_usd != null ? "$" + p.unit_price_usd : ""}</td></tr>`).join("")}</table>` : ""}
      <h3>Evidence (tap to read)</h3>
      ${(v.evidence || []).map((e) => `<button class="ev" data-cite="${esc(e.citation)}">${e.image_url ? `<img src="${esc(e.image_url)}" alt="">` : `<span style="font-size:26px">${badge(e.modality)}</span>`}<span><b>${esc(e.citation)}</b><small>${esc(e.title || "")}</small></span></button>`).join("")}
    </div>
    ${v.final_message ? `<div class="card"><b>Assistant:</b> ${esc(v.final_message)}</div>` : ""}
    ${v.usage ? `<p class="muted" style="font-size:13px">⏱ ${v.seconds}s · ${v.usage.llm_calls} LLM calls · ${v.usage.input + v.usage.cache_read + v.usage.cache_write} input tokens (${v.usage.cache_read} cached) · ${v.usage.output} output${v.cost_usd != null ? ` · $${v.cost_usd.toFixed(3)}` : ""}</p>` : ""}`;
  $("decide").hidden = false;
  $("draft").querySelectorAll("[data-cite]").forEach((b) => (b.onclick = () => openEvidence(b.dataset.cite)));
}
const badge = (m) => ({ text: "📄", audio_transcript: "🎙️", image: "🖼️", work_order: "🧾" }[m] || "📎");

function openEvidence(c) {
  const e = state.evidence[c] || { citation: c };
  const kind = { manual: "Manual section", voice_note: "Technician voice note (transcribed audio)", reference_photo: "Reference photo" }[e.source_type] || e.modality;
  $("sheet-content").innerHTML = `<h3>${esc(e.citation)}</h3><p class="muted">${esc(kind)}</p><b>${esc(e.title || "")}</b>
    ${e.image_url ? `<img src="${esc(e.image_url)}" alt="">` : `<p>${esc((e.text || "").replace(/\*\*/g, ""))}</p>`}`;
  $("sheet").hidden = false;
}
$("sheet-close").onclick = () => ($("sheet").hidden = true);
$("sheet").onclick = (e) => { if (e.target.id === "sheet") $("sheet").hidden = true; };

$("approve").onclick = async () => {
  if (!confirm("Submit this work order to the service platform?")) return;
  $("approve").disabled = true;
  try { renderSubmitted(await api(`/api/runs/${state.runId}/approve`, { method: "POST" })); }
  catch (e) { alert(e.message); }
  $("approve").disabled = false;
};
$("revise").onclick = async () => {
  const fb = prompt("What should change? (e.g. asset is S-001-CENT-02, make it P1)");
  if (!fb?.trim()) return;
  try {
    const r = await api(`/api/runs/${state.runId}/reject`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ feedback: fb.trim() }) });
    openRun(r.run_id, { text: "Change request: " + fb.trim() });
  } catch (e) { alert(e.message); }
};

function renderSubmitted(wo) {
  const s = $("wo-status");
  if (s) { s.className = "status ok"; s.textContent = `✅ Submitted as ${wo.wo_id} (approved by ${wo.approved_by})`; }
  $("decide").innerHTML = `<button id="again" class="btn primary block">New report</button>`;
  $("again").onclick = () => location.reload();
}

// ------------------------------------------------------------------ offline outbox (IndexedDB keeps photos as blobs)
function db() {
  return new Promise((res, rej) => { const r = indexedDB.open("fsa", 1); r.onupgradeneeded = () => r.result.createObjectStore("outbox", { autoIncrement: true }); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
}
async function saveOutbox(report) {
  const d = await db(); d.transaction("outbox", "readwrite").objectStore("outbox").add({ ...report, saved: Date.now() }); showOutbox();
}
async function readOutbox() {
  const d = await db();
  return new Promise((res) => { const out = []; const c = d.transaction("outbox").objectStore("outbox").openCursor();
    c.onsuccess = () => { const cur = c.result; if (cur) { out.push({ key: cur.key, ...cur.value }); cur.continue(); } else res(out); }; });
}
async function showOutbox() {
  const n = (await readOutbox()).length;
  $("outbox").hidden = !n;
  $("outbox").innerHTML = `📤 ${n} saved report${n > 1 ? "s" : ""} waiting to send. <button class="link" id="flush">Send now</button>`;
  if (n) $("flush").onclick = flushOutbox;
}
async function flushOutbox() {
  if (!navigator.onLine || state.runId) return;
  const items = await readOutbox();
  if (!items.length) return;
  const it = items[0], d = await db();
  d.transaction("outbox", "readwrite").objectStore("outbox").delete(it.key);
  await showOutbox();
  await startRun(it);
}
function netStatus() { $("offline").hidden = navigator.onLine; if (navigator.onLine) showOutbox(); }
window.addEventListener("online", netStatus);
window.addEventListener("offline", netStatus);

// ------------------------------------------------------------------ boot
if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(() => {});
netStatus();
(async () => {
  try {
    if (!state.tech) await initLogin(); else newReport();
  } catch (e) { document.body.insertAdjacentHTML("beforeend", `<p class="view error">Can't reach the server: ${esc(e.message)}</p>`); }
})();
