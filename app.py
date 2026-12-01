"""Streamlit UI for the multimodal field-service assistant (demo).

Run:  .venv\\Scripts\\streamlit run app.py

Technician flow: describe the issue (type, speak, photo) -> agent identifies
the equipment, retrieves cited evidence, may ask a question -> draft work order
-> technician approves (submitted) or rejects with feedback (agent revises).
"""
import json
import os
import sys
import uuid
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
# Heavy modules (torch, embedding models, LLM client) are imported lazily, only when
# the real agent runs, so the UI itself starts instantly.

from ui_style import callout, card_title, chip, cite, esc, inject_css, page_header, stepper  # noqa: E402

load_dotenv(ROOT / ".env")
UPLOADS = ROOT / "uploads"
UPLOADS.mkdir(exist_ok=True)
DATA = ROOT / "data"
TEST_PHOTOS = ROOT / "eval" / "test_photos"

st.set_page_config(page_title="Field Service Assistant · Northwind", page_icon="🛠️", layout="wide",
                   initial_sidebar_state="expanded")
inject_css()

EXAMPLES = {
    "Pump seal leak": {"hint": "photo + text", "text": "seal is leaking, steady drip under the pump", "voice": "",
                       "photo": TEST_PHOTOS / "AQF-CP200_2.jpg"},
    "Compressor E01": {"hint": "photo + voice", "text": "",
                       "voice": "uh yeah the compressor threw E01 again, it's running really hot",
                       "photo": TEST_PHOTOS / "CMP-RS75_1.jpg"},
    "Generator SD-34": {"hint": "text only", "text": "Generator at Lakeshore shut down and shows SD-34", "voice": "",
                        "photo": None},
    "Unknown equipment": {"hint": "agent must ask", "text": "it's leaking, there's water everywhere", "voice": "",
                          "photo": TEST_PHOTOS / "NONE_1.jpg"},
    "Smoke from motor": {"hint": "safety", "text": "burning smell and smoke coming from the motor terminal box on this pump",
                         "voice": "", "photo": TEST_PHOTOS / "AQF-CP200_1.jpg"},
}
BADGE = {"text": "📄 Manual", "audio_transcript": "🎙️ Voice note", "image": "🖼️ Photo", "work_order": "🧾 Work order"}
PRIORITY = {"P1": ("bad", "Critical"), "P2": ("warn", "High"), "P3": ("info", "Normal"), "P4": ("neutral", "Low")}
CONFIDENCE = {"high": "ok", "medium": "warn", "low": "bad"}
STEPS = ["Capture", "Diagnose", "Review", "Submitted"]


STEP_LABEL = {"identify_equipment": "Looking at the photo", "search_knowledge": "Searching manuals & voice notes",
              "lookup_asset": "Looking up the asset (MCP)", "get_work_order_history": "Checking past work orders (MCP)",
              "check_parts": "Checking parts stock (MCP)", "draft_work_order": "Writing the work-order draft",
              "ask_technician": "Asking you a question"}


def _live_steps_html(steps, phase):
    rows = []
    for s in steps:
        icon = ("✅" if s.get("ok", True) else "⚠️") if s.get("done") else '<span class="live-spin"></span>'
        meta = " · ".join(x for x in (s.get("detail"), s.get("ms_txt")) if x)
        rows.append(f'<div class="live-row">{icon}<span>{esc(STEP_LABEL.get(s["tool"], s["tool"]))}</span>'
                    + (f'<span class="live-meta">{esc(meta)}</span>' if meta else "") + "</div>")
    if phase:
        rows.append(f'<div class="live-row"><span class="live-spin"></span><span>{esc(phase)}</span></div>')
    return '<div class="live-steps">' + "".join(rows) + "</div>"


def _live_draft_html(f):
    acts = "".join(f"<li>{esc(a.get('step'))}</li>" for a in f.get("recommended_actions") or []
                   if isinstance(a, dict) and a.get("step"))
    return ('<div class="live-draft"><div class="live-draft-k"><span class="live-spin"></span>Drafting the work order · live</div>'
            + (f'<div class="wo-title">{esc(f["title"])}</div>' if f.get("title") else "")
            + (f'<div class="chips" style="margin:.3rem 0 .4rem">{chip(f["priority"], PRIORITY.get(f["priority"], ("neutral",))[0])}'
               + (chip(f["issue_category"]) if f.get("issue_category") else "") + "</div>" if f.get("priority") else "")
            + (f'<div class="prose-v">{esc(f["problem_summary"])}</div>' if f.get("problem_summary") else "")
            + (f'<ol class="live-acts">{acts}</ol>' if acts else "") + '<span class="live-caret"></span></div>')


def wait_run(run):
    """Render the agent's live event stream until it asks something or finishes."""
    import time
    seq = getattr(run, "_ui_seq", 0)
    steps, phase = getattr(run, "_ui_steps", []), None
    t0 = time.time()
    with st.status("Agent is working…", expanded=True) as box:
        steps_ph, draft_ph = box.empty(), box.empty()
        while True:
            evs = run.events_after(seq, timeout=0.25)
            for e in evs:
                seq = e["seq"] + 1
                t = e["type"]
                if t == "llm_start":
                    phase = "Reading your report…" if e["turn"] == 1 else "Thinking…"
                elif t == "tool_start":
                    steps.append({"tool": e["tool"]})
                    phase = None
                elif t == "tool_call":
                    s = next((x for x in steps if x["tool"] == e["tool"] and not x.get("called")), None)
                    if s is None:
                        steps.append(s := {"tool": e["tool"]})
                    s["called"] = True
                elif t == "tool_result":
                    s = next((x for x in steps if x["tool"] == e["tool"] and x.get("called") and not x.get("done")), None)
                    if s:
                        s.update(done=True, ok=e["ok"], ms_txt=f"{e['ms']} ms" if e["ms"] < 1000 else f"{e['ms'] / 1000:.1f} s")
                        if "guess=" in e["summary"]:
                            g = dict(kv.split("=") for kv in e["summary"].split() if "=" in kv)
                            s["detail"] = f"looks like {g.get('guess')} ({float(g.get('conf', 0)):.0%})"
                        elif e["summary"].startswith("["):
                            s["detail"] = f"{e['summary'].count('(')} sources"
                elif t == "draft_partial":
                    phase = "Writing the work order…"
                    draft_ph.markdown(_live_draft_html(e["fields"]), unsafe_allow_html=True)
                elif t in ("question", "end"):
                    phase = None
            steps_ph.markdown(_live_steps_html(steps, phase), unsafe_allow_html=True)
            label = f"Agent is working… {time.time() - t0:.0f}s"
            if label != getattr(box, "_last_label", None):  # an update without expanded= would collapse the box
                box.update(label=label, expanded=True)
                box._last_label = label
            if run.wake.is_set() and not run.events_after(seq):
                break
        draft_ph.empty()
        run._ui_seq, run._ui_steps = seq, steps  # resume from here after the technician answers
        box.update(label="Waiting for your answer" if run.question else f"Done in {time.time() - t0:.1f}s",
                   state="running" if run.question else "complete", expanded=False)


@st.cache_resource(show_spinner="Loading models and index…")
def get_retriever():
    from retrieval import Retriever
    return Retriever()


def sample_trace(inp):
    """UI preview only: a canned result so the layout can be reviewed without models or an LLM."""
    voice = bool(inp["voice"])
    return {
        "seconds": 0.0, "error": None, "questions": [],
        "final_message": "Preview mode: this is sample output, not a real agent run.",
        "tool_calls": [
            {"tool": "identify_equipment", "args": {"photo_id": "photo_1"},
             "result_summary": "model=CMP-RS75 guess=CMP-RS75 conf=0.681 confirm=False"},
            {"tool": "search_knowledge", "args": {"query": "E01 running hot", "model_id": "CMP-RS75"},
             "result_summary": "[CMP-RS75#fault-E01(text), VN-004(audio_transcript), CMP-RS75#fault-E07(text)]"},
        ],
        "draft": {
            "status": "pending_technician_approval", "model_id": "CMP-RS75", "asset_id": "A-0003",
            "title": "E01 high discharge temperature trip", "issue_category": "FAULT_CODE", "priority": "P2",
            "problem_summary": "Compressor tripped on E01 (high discharge temperature) twice this week.",
            "probable_cause": "Cooler fins blocked with dust, restricting cooling.",
            "recommended_actions": [
                {"step": "Check oil level in the sight glass and top up if low.", "citation": "CMP-RS75#fault-E01"},
                {"step": "Clean the cooler fins from the inside out with dry air.", "citation": "CMP-RS75#fault-E01"},
                {"step": "Test the thermal valve; previous tech found it OK after cleaning.", "citation": "VN-004"},
            ],
            "parts": [{"part_number": "CMP-OF-75", "known": True, "in_stock": 7, "unit_price_usd": 54.0}],
            "safety_notes": ["Lock out and tag out the compressor before opening panels."],
            "evidence": [{"citation": "CMP-RS75#fault-E01", "modality": "text"},
                         {"citation": "VN-004", "modality": "audio_transcript"},
                         {"citation": "IMG-CMP-RS75-2", "modality": "image"},
                         {"citation": "IMG-CMP-RS75-3", "modality": "image"}],
            "input_modalities": ["voice" if voice else "text", "image"], "clarifying_questions": [], "confidence": "high",
        },
    }


@st.cache_data
def lookup_tables():
    chunks = {json.loads(l)["chunk_id"]: json.loads(l) for l in (DATA / "chunks.jsonl").read_text(encoding="utf-8").splitlines()}
    images = {r["image_id"]: r for r in json.loads((DATA / "images" / "manifest.json").read_text(encoding="utf-8"))}
    models = {m["model_id"]: m for m in json.loads((DATA / "equipment_models.json").read_text(encoding="utf-8"))}
    assets = {a["asset_id"]: a for a in json.loads((DATA / "assets.json").read_text(encoding="utf-8"))}
    wos = {w["wo_id"]: w for w in json.loads((DATA / "work_orders.json").read_text(encoding="utf-8"))}
    return chunks, images, models, assets, wos


ss = st.session_state
for k, v in {"preview": False, "text": "", "voice": "", "photo_path": None, "answers": [], "pending_q": None, "trace": None,
             "submitted": None, "inputs": None, "feedback": "", "run": None}.items():
    ss.setdefault(k, v)


def reset_run():
    ss.answers, ss.pending_q, ss.trace, ss.submitted, ss.feedback, ss.run = [], None, None, None, "", None


def _collect():
    """Copy the background run's state into the session after it pauses or finishes."""
    r = ss.run
    ss.pending_q = r.question
    if r.done:
        ss.trace = r.trace or {"error": r.error, "draft": None, "tool_calls": [], "questions": [], "final_message": None}


def run_agent():
    """Starts a fresh agent run and waits until it asks a question or finishes."""
    inp = ss.inputs
    if ss.preview:
        if inp["photo"] and "NONE_" in inp["photo"] and not ss.answers:  # show the question screen
            ss.trace, ss.pending_q = None, "I couldn't recognise the equipment in the photo. Which unit is this?"
        else:
            ss.trace, ss.pending_q = sample_trace(inp), None
        return
    text = inp["text"] or None
    if ss.feedback:
        text = (text or "") + f"\nTechnician feedback on the previous draft (revise accordingly): {ss.feedback}"
    photos = {"photo_1": inp["photo"]} if inp["photo"] else {}
    from agent_run import AgentRun
    ss.run = AgentRun(get_retriever(), text, inp["voice"] or None, photos, source="streamlit")
    wait_run(ss.run)
    _collect()


def answer_agent(ans):
    """Hand the technician's answer to the paused agent and wait for its next step."""
    ss.answers.append(ans)
    if ss.preview:
        ss.trace, ss.pending_q = sample_trace(ss.inputs), None
        return
    ss.run.answer(ans)
    wait_run(ss.run)
    _collect()


chunks, images, models, assets, wos = lookup_tables()

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.markdown('<div class="sb-brand"><div class="sb-logo">NW</div><div>'
                '<div class="sb-name">Field Service Assistant</div>'
                '<div class="sb-org">Northwind Field Services</div></div></div>', unsafe_allow_html=True)

    st.markdown('<div class="sb-label">Workspace</div>', unsafe_allow_html=True)
    if ss.pop("_goto_report", False):
        ss.nav = "🛠️  Report an issue"
    page = st.radio("Page", ["🛠️  Report an issue", "➕  Add equipment", "📊  Metrics"], label_visibility="collapsed", key="nav")

    st.markdown('<div class="sb-label">Demo scenarios</div>', unsafe_allow_html=True)
    with st.container(key="examples"):
        for name, ex in EXAMPLES.items():
            if st.button(f"{name}  ·  {ex['hint']}", use_container_width=True, key=f"ex_{name}"):
                ss.text, ss.voice = ex["text"], ex["voice"]
                ss.photo_path = str(ex["photo"]) if ex["photo"] else None
                ss.inputs = None
                reset_run()
                ss._goto_report = True
                st.rerun()

    st.markdown('<div class="sb-label">Settings</div>', unsafe_allow_html=True)
    ss.preview = st.toggle("Preview mode", value=ss.preview,
                           help="Shows sample output without loading models or calling the LLM. Useful for demos of the UI.")

    st.markdown('<div class="sb-label">System</div>', unsafe_allow_html=True)
    from llm_config import model_name, provider_name
    _p, _m = provider_name(), model_name()
    if ss.preview:
        _plat = "MCP (not used in preview)"
    else:
        try:
            import platform_client
            _plat = {"mcp": "MCP · connected", "local": "local backend",
                     "local-fallback": "MCP down · local fallback"}[platform_client.status()["mode"]]
        except Exception:  # noqa: BLE001
            _plat = "unavailable"
    n_manual = sum(c["source_type"] == "manual" for c in chunks.values())
    n_voice = sum(c["source_type"] == "voice_note" for c in chunks.values())
    st.markdown(
        f'<div class="sb-status"><span class="sb-dot{" off" if ss.preview else ""}"></span>'
        f'<b>{"Preview mode" if ss.preview else "Live agent"}</b><br>'
        f'LLM&nbsp;&nbsp;<b>{esc(_p)}</b> · {esc(_m)}<br>'
        f'Speech&nbsp;&nbsp;<b>Whisper</b> (local)<br>'
        f'Platform&nbsp;&nbsp;<b>{esc(_plat)}</b><br>'
        f'Index&nbsp;&nbsp;<b>{n_manual}</b> manual · <b>{n_voice}</b> voice · <b>{len(images)}</b> photos<br>'
        f'Fleet&nbsp;&nbsp;<b>{len(models)}</b> equipment models</div>', unsafe_allow_html=True)
    with st.expander("Equipment models"):
        for m in models.values():
            st.markdown(f"`{m['model_id']}`  {m['type_name']}")
    st.caption("Demo with synthetic data.")

# ------------------------------------------------------------------ metrics (observability)
if page.endswith("Metrics"):
    from metrics_page import render_metrics
    render_metrics()
    st.stop()

# ------------------------------------------------------------------ add equipment / knowledge
if page.endswith("Add equipment"):
    page_header("Knowledge base", "Add equipment",
                "Index a description, a photo, a voice recording, or any mix. Each is embedded right away and "
                "becomes searchable by the assistant.")
    if ss.get("add_result"):
        callout("ok", "✅", "Saved to the knowledge base", f"<div>{ss.add_result}</div>")
        ss.add_result = None
    if ss.preview:
        callout("info", "ℹ️", "Preview mode is on",
                "<div>Adding knowledge needs the embedding models. Turn off preview mode in the sidebar.</div>")
        st.stop()
    v = ss.setdefault("add_v", 0)
    target = st.segmented_control("This is", ["New product", "Existing product"], default="New product",
                                  key=f"add_target_{v}") or "New product"
    a1, a2 = st.columns([3, 2], gap="medium")
    with a1:
        with st.container(key="card_add_details"):
            card_title("📋", "Product details", "Descriptions are stored and searched as manual text.")
            if target == "New product":
                name = st.text_input("Product name *", placeholder="e.g. ConveyPro BC-900 Belt Conveyor", key=f"add_name_{v}")
                n1, n2 = st.columns(2)
                type_name = n1.text_input("Equipment type", placeholder="e.g. Belt Conveyor", key=f"add_type_{v}")
                mfr = n2.text_input("Manufacturer", placeholder="optional", key=f"add_mfr_{v}")
                existing = None
            else:
                existing = st.selectbox("Product", list(models), format_func=lambda m: f"{m} · {models[m]['type_name']}")
                name = type_name = mfr = None
            desc = st.text_area("Description / instructions", height=170, key=f"add_desc_{v}",
                                placeholder="What it is, common faults and fault codes, and how to fix them…")
        with st.container(key="card_add_voice"):
            card_title("🎙️", "Voice note", "Transcribed with Whisper and tagged as a technician voice note.")
            rec = st.audio_input("Record a voice note", label_visibility="collapsed", key=f"add_audio_{v}")
            if rec is not None and st.button("Transcribe to check", key="add_tr"):
                with st.spinner("Transcribing…"):
                    from transcribe import transcribe
                    ss.add_transcript = transcribe(rec.getvalue())["text"]
            add_tr = st.text_area("Transcript (edit if Whisper misheard)", value=ss.get("add_transcript", ""), height=80,
                                  key=f"add_tr_text_{v}", placeholder="Leave empty to transcribe automatically on save")
    with a2:
        with st.container(key="card_add_photo"):
            card_title("📷", "Reference photo", "Used to recognise this equipment in technicians' photos.")
            add_img = st.file_uploader("Reference photo", type=["jpg", "jpeg", "png", "webp"],
                                       label_visibility="collapsed", key=f"add_img_{v}")
            if add_img is not None:
                st.image(add_img, use_container_width=True)
        with st.container(key="card_add_save"):
            card_title("💾", "Save")
            tech = st.text_input("Added by (technician id)", value="T-005")
            has_any = bool(desc.strip() or add_img or rec or add_tr.strip())
            save = st.button("Save to knowledge base", type="primary", disabled=not has_any, use_container_width=True)
            if not has_any:
                st.caption("Add at least a description, photo or recording.")
    if save:
        from ingest import IngestError, add_knowledge
        try:
            with st.spinner("Embedding and indexing…"):
                res = add_knowledge(get_retriever(), added_by=tech.strip() or "unknown", model_id=existing, name=name,
                                    type_name=type_name, manufacturer=mfr, description=desc,
                                    image_bytes=add_img.getvalue() if add_img else None,
                                    audio_bytes=rec.getvalue() if rec else None,
                                    audio_mime=rec.type if rec else None, transcript=add_tr)
            lookup_tables.clear()
            ss.add_transcript = ""
            ss.add_v = v + 1  # new widget keys = an empty form, so the same item is not saved twice
            parts = ([f"{len(res['chunks'])} description chunk(s) {' '.join(cite(c) for c in res['chunks'])}"]
                     if res["chunks"] else []) + \
                    ([f"reference photo {cite(res['image_id'])}"] if res["image_id"] else []) + \
                    ([f"voice note {cite(res['voice_note'])}"] if res["voice_note"] else [])
            ss.add_result = (f"{'Created' if res['created_model'] else 'Updated'} <b>{esc(res['model_id'])}</b>: "
                             + ", ".join(parts) + ". It is searchable now; try it on the Report page."
                             + (f"<br><i>Stored transcript: {esc(res['transcript'])}</i>" if res["transcript"] else ""))
            st.rerun()
        except IngestError as e:
            callout("bad", "⛔", "Could not save", f"<div>{esc(e)}</div>")
    st.stop()

# ------------------------------------------------------------------ report an issue
d_now = (ss.trace or {}).get("draft")
stage = 3 if ss.submitted else 2 if d_now else 1 if (ss.pending_q or ss.inputs) else 0
page_header("Technician workspace", "Report an issue",
            "Describe what you see by typing, speaking or snapping a photo. The assistant identifies the equipment, "
            "finds cited fixes and drafts a work order for your approval.", stepper(STEPS, stage))

c1, c2 = st.columns([3, 2], gap="medium")
with c1:
    with st.container(key="card_describe"):
        card_title("✍️", "Describe the problem", "Symptoms, fault codes, sounds, smells: whatever you notice.")
        ss.text = st.text_area("Describe the problem", value=ss.text, height=100, label_visibility="collapsed",
                               placeholder="e.g. compressor shows E01 and shut down")
    with st.container(key="card_voice"):
        card_title("🎙️", "Voice note", "Record hands-free, then check the transcript before running.")
        audio = st.audio_input("Record what you see", label_visibility="collapsed")
        if audio is not None and st.button("Transcribe recording", icon=":material/graphic_eq:"):
            with st.spinner("Transcribing…"):
                try:
                    if ss.preview:
                        ss.voice = "uh yeah the compressor threw E01 again, it's running really hot (sample transcript)"
                    else:
                        from transcribe import transcribe
                        ss.voice = transcribe(audio.getvalue())["text"]
                except Exception as e:
                    st.error(f"Transcription failed: {e}")
            st.rerun()
        ss.voice = st.text_area("Transcript", value=ss.voice, height=72,
                                placeholder="Appears here after you record and transcribe")
with c2:
    with st.container(key="card_photo"):
        card_title("📷", "Photo", "Helps the assistant recognise the exact unit.")
        if ss.photo_path:
            st.image(ss.photo_path, use_container_width=True)
            if st.button("Remove photo", icon=":material/close:", use_container_width=True):
                ss.photo_path = None
                st.rerun()
        else:
            up = st.file_uploader("Upload a photo", type=["jpg", "jpeg", "png", "webp"], label_visibility="collapsed")
            # camera only starts when asked for, so the page does not request camera access on load
            cam = st.camera_input("Take a photo", label_visibility="collapsed") if st.toggle("Use camera") else None
            new_img = up or cam
            if new_img is not None and ss.get("last_upload") != new_img.file_id:
                path = UPLOADS / f"{uuid.uuid4().hex[:8]}_{getattr(new_img, 'name', 'camera.jpg')}"
                path.write_bytes(new_img.getvalue())
                ss.photo_path, ss.last_upload = str(path), new_img.file_id
                st.rerun()

modalities = {"text": bool(ss.text.strip()), "voice": bool(ss.voice.strip()), "image": bool(ss.photo_path)}
labels = {"text": "⌨️ Text", "voice": "🎙️ Voice", "image": "📷 Photo"}
with st.container(key="card_run"):
    r1, r2 = st.columns([3, 1], vertical_alignment="center")
    r1.markdown('<div class="chips"><span class="chips-label">Inputs</span>'
                + "".join(chip(labels[m], "brand") if on else f'<span class="chip chip-off">{labels[m]}</span>'
                          for m, on in modalities.items())
                + ("" if any(modalities.values()) else '<span class="chips-label">&nbsp;Add at least one to start</span>')
                + "</div>", unsafe_allow_html=True)
    if r2.button("Run assistant", type="primary", disabled=not any(modalities.values()), use_container_width=True,
                 icon=":material/play_arrow:"):
        ss.inputs = {"text": ss.text.strip(), "voice": ss.voice.strip(), "photo": ss.photo_path}
        reset_run()
        run_agent()
        st.rerun()

if not (ss.trace or ss.pending_q or (ss.run and ss.run.qa)):
    st.markdown(
        '<div class="hiw">'
        '<div class="hiw-i"><div class="hiw-n">01 · IDENTIFY</div><div class="hiw-t">Recognises the equipment</div>'
        '<div class="hiw-d">Matches your photo and description against the fleet, and asks if it is unsure.</div></div>'
        '<div class="hiw-i"><div class="hiw-n">02 · RETRIEVE</div><div class="hiw-t">Finds cited evidence</div>'
        '<div class="hiw-d">Searches manuals, past work orders and other technicians\' voice notes.</div></div>'
        '<div class="hiw-i"><div class="hiw-n">03 · DRAFT</div><div class="hiw-t">Drafts the work order</div>'
        '<div class="hiw-d">Steps, parts and safety notes. Nothing is submitted until you approve.</div></div>'
        '</div>', unsafe_allow_html=True)

# ------------------------------------------------------------------ clarifying question
if ss.pending_q or (ss.run and ss.run.qa):
    st.markdown("#### Conversation")
    for x in (ss.run.qa if ss.run else []):
        st.chat_message("assistant").write(x["question"])
        st.chat_message("user").write(x["answer"])
if ss.pending_q:
    callout("info", "💬", "The assistant needs your answer to continue", f"<div>{esc(ss.pending_q)}</div>")
    ans = st.chat_input("Answer the assistant…")
    if ans and ans.strip():
        answer_agent(ans.strip())
        st.rerun()

# ------------------------------------------------------------------ results
tr = ss.trace
if tr:
    st.write("")
    if tr.get("error"):
        callout("bad", "⛔", "The agent hit an error", f"<div>{esc(tr['error'])}</div>")

    d = tr.get("draft")
    if not d:
        callout("warn", "⚠️", "No work-order draft was produced",
                f"<div>{esc(tr['final_message'])}</div>" if tr.get("final_message") else "")
    else:
        m = models.get(d["model_id"], {})
        a = assets.get(d.get("asset_id") or "")
        p_tone, p_label = PRIORITY.get(d["priority"], ("neutral", ""))
        conf = d.get("confidence")
        if ss.submitted:
            status = chip(f"✓ Submitted · {ss.submitted['wo_id']}", "ok")
        else:
            status = chip("Awaiting approval", "warn")

        with st.container(key="card_wo"):
            st.markdown(
                f'<div class="wo-top"><div><div class="wo-kicker">Work-order draft</div>'
                f'<div class="wo-title">{esc(d["title"])}</div></div>'
                f'<div class="chips">{status}'
                + (chip(f"{conf.capitalize()} confidence", CONFIDENCE.get(conf, "neutral")) if conf else "")
                + "</div></div>"
                f'<div class="wo-meta">'
                f'<div class="meta"><div class="meta-k">Equipment</div>'
                f'<div class="meta-v">{esc(m.get("type_name", d["model_id"]))}</div>'
                f'<div class="meta-s">{esc(d["model_id"])}'
                + ("" if d.get("equipment_confirmed", True) else ' · <span style="color:var(--warn)">not confirmed</span>')
                + '</div></div>'
                f'<div class="meta"><div class="meta-k">Priority</div><div class="meta-v">{chip(d["priority"], p_tone)}'
                f' <span style="font-weight:500;font-size:.85rem;color:var(--muted)">{esc(p_label)}</span></div></div>'
                f'<div class="meta"><div class="meta-k">Category</div>'
                f'<div class="meta-v">{esc(d["issue_category"].replace("_", " ").title())}</div></div>'
                f'<div class="meta"><div class="meta-k">Asset</div>'
                f'<div class="meta-v">{esc(a["asset_tag"]) if a else "Not identified"}</div>'
                f'<div class="meta-s">{esc(a["location"]) if a else "&nbsp;"}</div></div>'
                f'</div>', unsafe_allow_html=True)

            pc1, pc2 = st.columns(2, gap="large")
            pc1.markdown(f'<div class="prose-k">Problem</div><div class="prose-v">{esc(d["problem_summary"])}</div>',
                         unsafe_allow_html=True)
            pc2.markdown(f'<div class="prose-k">Probable cause</div><div class="prose-v">{esc(d["probable_cause"])}</div>',
                         unsafe_allow_html=True)

            if d.get("safety_notes"):
                callout("warn", "⚠️", "Safety first",
                        "<ul>" + "".join(f"<li>{esc(s)}</li>" for s in d["safety_notes"]) + "</ul>")

            items = []
            for act in d["recommended_actions"]:
                src = chunks.get(act["citation"])
                badge = BADGE.get(src.get("source_modality", "text"), "") if src else ""
                items.append(f'<li><div>{esc(act["step"])}<span class="src">{cite(act["citation"])}'
                             + (chip(badge, "neutral") if badge else "") + "</span></div></li>")
            st.markdown('<div class="prose-k">Recommended actions</div><ol class="actions">' + "".join(items) + "</ol>",
                        unsafe_allow_html=True)

            if d.get("parts"):
                rows = "".join(
                    f'<tr><td>{cite(p["part_number"])}</td>'
                    f'<td>{chip("In catalog", "ok") if p["known"] else chip("Unknown part", "warn")}</td>'
                    f'<td>{chip(str(p["in_stock"]) + " in stock", "ok") if p["in_stock"] else chip("Out of stock", "bad")}</td>'
                    f'<td class="num">{"$%.2f" % p["unit_price_usd"] if p["unit_price_usd"] else "–"}</td></tr>'
                    for p in d["parts"])
                st.markdown('<div class="prose-k">Parts</div><table class="parts"><thead><tr><th>Part</th>'
                            '<th>Catalog</th><th>Stock</th><th class="num">Unit price</th></tr></thead>'
                            f'<tbody>{rows}</tbody></table>', unsafe_allow_html=True)

            if tr.get("final_message"):
                st.markdown(f'<div class="assist-note">💬 {esc(tr["final_message"])}</div>', unsafe_allow_html=True)

        # ---- evidence
        docs = [e for e in d["evidence"] if e["modality"] != "image"]
        imgs = [e for e in d["evidence"] if e["modality"] == "image" and images.get(e["citation"])]
        with st.container(key="card_evidence"):
            card_title("🔎", "Evidence", "Sources the assistant cited. Open any item to read it.")
            t_docs, t_imgs, t_trace = st.tabs([f"Documents ({len(docs)})", f"Photos ({len(imgs)})",
                                               f"Agent steps ({len(tr['tool_calls'])})"])
            with t_docs:
                if not docs:
                    st.caption("No documents cited.")
                for e in docs:
                    cid, mod = e["citation"], e["modality"]
                    if cid in chunks:
                        c = chunks[cid]
                        with st.expander(f"{BADGE.get(mod, mod)}  ·  {c['title']}  ·  `{cid}`"):
                            st.markdown(c["text"])
                            if c["source_type"] == "voice_note":
                                st.caption(f"Recorded {c['recorded_at']} by {c['tech_id']} on asset {c['asset_id']} · "
                                           f"{c.get('duration_s', '?')} s audio · transcribed by {c.get('asr_model')} "
                                           f"(confidence {c.get('asr_confidence', 'n/a')}) · related manual section "
                                           f"{c.get('related_chunk')}")
                    elif cid in wos:
                        with st.expander(f"{BADGE['work_order']}  ·  {wos[cid]['title']}  ·  `{cid}`"):
                            st.json(wos[cid], expanded=False)
            with t_imgs:
                if not imgs:
                    st.caption("No reference photos cited.")
                else:
                    cols = st.columns(min(len(imgs), 4))
                    for col, e in zip(cols, imgs):
                        r = images[e["citation"]]
                        col.image(str(DATA / r["file"]), caption=e["citation"],
                                  use_container_width=True)
            with t_trace:
                u = tr.get("usage") or {}
                cost = f" · ${tr['cost_usd']:.3f}" if tr.get("cost_usd") is not None else ""
                st.caption(f"{len(tr['tool_calls'])} tool calls · {tr.get('seconds', '?')} s{cost}"
                           + (f" · tokens: {u['input']} in · {u['cache_read']} cached · {u['cache_write']} cache-write · "
                              f"{u['output']} out · {u['llm_calls']} LLM calls · {tr.get('model', '')}" if u else ""))
                for q in tr.get("questions", []):
                    st.markdown(f"❓ **Asked:** {q['question']}  \n💬 **Answer:** {q['answer']}")
                for i, c in enumerate(tr["tool_calls"], 1):
                    via = " · via MCP" if c["tool"] in ("lookup_asset", "get_work_order_history", "check_parts") else ""
                    ms = f" · {c['ms']} ms" if c.get("ms") is not None else ""
                    st.markdown(f"**{i}.** `{c['tool']}`{via}{ms} · `{json.dumps(c['args'])[:160]}`")
                    st.caption(c["result_summary"][:400])

        # ---- approval
        if ss.submitted:
            callout("ok", "✅", f"Submitted as {ss.submitted['wo_id']}",
                    f"<div>Approved by {esc(ss.submitted['approved_by'])} and sent to the service platform.</div>")
        else:
            with st.container(key="card_approve"):
                card_title("✅", "Review and submit",
                           "Nothing is sent to the service platform until you approve this draft.")
                b1, b2 = st.columns(2, gap="large")
                with b1:
                    tech = st.text_input("Technician id", value="T-001")
                    if st.button("Approve and submit", type="primary", use_container_width=True,
                                 icon=":material/check:"):
                        if ss.preview:
                            ss.submitted = {"wo_id": "WO-PREVIEW", "approved_by": tech}
                        else:
                            from agent import submit_work_order
                            ss.submitted = submit_work_order(d, approved_by=tech,
                                                             idempotency_key=tr.setdefault("idem", uuid.uuid4().hex))
                            import telemetry
                            telemetry.record_event("approved", run_id=ss.run.run_id if ss.run else None,
                                                   source="streamlit", tech=tech, wo_id=ss.submitted["wo_id"],
                                                   priority=d["priority"])
                        st.rerun()
                with b2:
                    fb = st.text_input("What should change?", placeholder="e.g. asset is S-001-CENT-02, priority P1")
                    if st.button("Reject and revise", use_container_width=True, icon=":material/undo:",
                                 disabled=not fb.strip()):
                        import telemetry
                        telemetry.record_event("rejected", run_id=ss.run.run_id if ss.run else None,
                                               source="streamlit", feedback_chars=len(fb.strip()))
                        ss.feedback, ss.answers, ss.trace = fb.strip(), [], None
                        run_agent()
                        st.rerun()
