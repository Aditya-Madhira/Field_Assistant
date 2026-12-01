"""Backend for the mobile web app: a small REST API around the same agent.

Run (from the project root):
    .venv\\Scripts\\python mobile\\serve.py            # HTTPS on :8443 (needed for phone camera/mic)
    .venv\\Scripts\\python mobile\\serve.py --http     # plain HTTP on :8000 (desktop testing)

Flow: POST /api/runs -> follow GET /api/runs/{id}/stream (Server-Sent Events: live LLM output,
tool calls, questions; GET /api/runs/{id} is the polling fallback) -> if status == "question",
POST /api/runs/{id}/answer -> ... -> status == "done" with a draft ->
POST /api/runs/{id}/approve (submits) or /reject (starts a revised run).
"""
import io
import json
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from dotenv import load_dotenv  # noqa: E402

import telemetry  # noqa: E402

load_dotenv(ROOT / ".env")
DATA = ROOT / "data"
UPLOADS = ROOT / "uploads"
UPLOADS.mkdir(exist_ok=True)
STATIC = Path(__file__).parent / "static"
MAX_PHOTO_MB, MAX_AUDIO_MB, MAX_SIDE = 15, 15, 1600
RUN_TTL_S = 3600
RATE_LIMIT = (6, 60)          # max new reports per technician per 60 s (caps cost from abuse or a stuck client)
MAX_ACTIVE_RUNS = 2           # unfinished runs per technician

app = FastAPI(title="Field Service Assistant API")


def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


CHUNKS, IMAGES, MODELS = {}, {}, {}


def reload_tables():
    """Lookup tables for the UI (refreshed after equipment is added)."""
    CHUNKS.clear(); IMAGES.clear(); MODELS.clear()
    CHUNKS.update({json.loads(l)["chunk_id"]: json.loads(l) for l in (DATA / "chunks.jsonl").read_text(encoding="utf-8").splitlines()})
    IMAGES.update({r["image_id"]: r for r in _load("images/manifest.json")})
    MODELS.update({m["model_id"]: m for m in _load("equipment_models.json")})


reload_tables()
ASSETS = {a["asset_id"]: a for a in _load("assets.json")}
TECHS = {t["tech_id"]: t for t in _load("technicians.json")}

# ------------------------------------------------------------------ retriever (loaded once, in the background)
_state = {"retriever": None, "error": None}


def _load_retriever():
    try:
        import torch
        torch.set_grad_enabled(False)
        from retrieval import Retriever
        _state["retriever"] = Retriever()
    except Exception as e:  # surfaced via /api/health
        _state["error"] = str(e)


threading.Thread(target=_load_retriever, daemon=True).start()


def retriever():
    if _state["retriever"] is None:
        raise HTTPException(503, _state["error"] or "models are still loading, try again in a few seconds")
    return _state["retriever"]


# ------------------------------------------------------------------ access control (demo level)
def tech_from_header(x_tech_id):
    """Every call names the signed-in technician. Demo only: a real deployment would use SSO tokens."""
    if not x_tech_id or x_tech_id not in TECHS:
        raise HTTPException(401, "sign in as a known technician")
    return x_tech_id


RUNS = {}  # run_id -> {"run": AgentRun, "tech": tech_id, "inputs": {...}, "submitted": wo or None}


def get_run(run_id, tech):
    r = RUNS.get(run_id)
    if not r:
        raise HTTPException(404, "unknown run")
    if r["tech"] != tech:
        raise HTTPException(403, "this report belongs to another technician")
    return r


def _cleanup():
    now = time.time()
    for k in [k for k, v in RUNS.items() if v["run"].done and now - v["run"].started > RUN_TTL_S]:
        RUNS.pop(k, None)


_recent = {}  # tech -> recent start timestamps


def _check_limits(tech):
    now = time.time()
    ts = [t for t in _recent.get(tech, []) if now - t < RATE_LIMIT[1]]
    if len(ts) >= RATE_LIMIT[0]:
        raise HTTPException(429, "too many reports in a minute, wait a moment")
    if sum(1 for r in RUNS.values() if r["tech"] == tech and not r["run"].done) >= MAX_ACTIVE_RUNS:
        raise HTTPException(429, "finish or wait for your open reports first")
    _recent[tech] = ts + [now]


def _start(tech, text, transcript, photo_path, feedback=None):
    from agent_run import AgentRun
    _cleanup()
    _check_limits(tech)
    full_text = text or None
    if feedback:
        full_text = (full_text or "") + f"\nTechnician feedback on the previous draft (revise accordingly): {feedback}"
    photos = {"photo_1": photo_path} if photo_path else {}
    run_id = uuid.uuid4().hex[:12]
    RUNS[run_id] = {"run": AgentRun(retriever(), full_text, transcript or None, photos, run_id=run_id, source="mobile"), "tech": tech, "submitted": None,
                    "inputs": {"text": text, "transcript": transcript, "photo": photo_path}}
    return run_id


def _evidence(draft):
    out = []
    for e in draft.get("evidence", []):
        c, item = e["citation"], {"citation": e["citation"], "modality": e["modality"]}
        if c in CHUNKS:
            ch = CHUNKS[c]
            item.update(title=ch["title"], source_type=ch["source_type"], text=ch["text"][:1200])
        elif c in IMAGES:
            im = IMAGES[c]
            item.update(title=f"Reference photo · {im['model_id']}", source_type="reference_photo",
                        image_url="/ref/" + Path(im["file"]).name)
        out.append(item)
    return out


def _view(run_id, r):
    run = r["run"]
    body = {"run_id": run_id, "status": run.status, "steps": run.steps, "question": run.question, "qa": run.qa,
            "seconds": round(time.time() - run.started, 1), "submitted": r["submitted"]}
    if run.done:
        tr = run.trace or {}
        d = tr.get("draft")
        body.update(error=run.error or tr.get("error"), final_message=tr.get("final_message"), draft=d,
                    usage=tr.get("usage"), cost_usd=tr.get("cost_usd"))
        if d:
            m, a = MODELS.get(d["model_id"], {}), ASSETS.get(d.get("asset_id") or "", {})
            body["equipment"] = {"model_id": d["model_id"], "type_name": m.get("type_name"), "model_name": m.get("model_name")}
            body["asset"] = {k: a.get(k) for k in ("asset_id", "asset_tag", "site_id", "location")} if a else None
            body["evidence"] = _evidence(d)
    return body


# ------------------------------------------------------------------ endpoints
@app.get("/api/health")
def health():
    import platform_client
    try:
        plat = platform_client.status()
    except Exception as e:  # noqa: BLE001
        plat = {"mode": "down", "detail": str(e)}
    return {"ready": _state["retriever"] is not None, "error": _state["error"], "service_platform": plat}


@app.get("/api/metrics")
def metrics():
    """Observability summary: latency p50/p95, time to first token, cost per run, guardrail hits, outcomes."""
    runs, sample = telemetry.load_runs()
    return {"sample_data": sample, **telemetry.summarize(runs, telemetry.load_events())}


@app.get("/api/meta")
def meta():
    import os
    from llm_config import llm_label
    p, model = llm_label().split(" · ", 1)
    return {"technicians": [{"tech_id": t["tech_id"], "name": t["name"]} for t in TECHS.values()],
            "fleet": [{"model_id": m["model_id"], "type_name": m["type_name"]} for m in MODELS.values()],
            "llm": f"{p} · {model}"}


@app.post("/api/transcribe")
async def transcribe_audio(audio: UploadFile = File(...), x_tech_id: str = Header(None)):
    tech_from_header(x_tech_id)
    data = await audio.read()
    if len(data) > MAX_AUDIO_MB * 2**20:
        raise HTTPException(413, f"recording too large (max {MAX_AUDIO_MB} MB)")
    from transcribe import transcribe
    try:
        return transcribe(data, filename=audio.filename or "voice.webm")
    except Exception as e:
        raise HTTPException(502, f"transcription failed: {e}")


def _save_photo(data):
    """Validate, fix phone rotation, downscale (fewer tokens, faster upload to the LLM)."""
    if len(data) > MAX_PHOTO_MB * 2**20:
        raise HTTPException(413, f"photo too large (max {MAX_PHOTO_MB} MB)")
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except Exception:
        raise HTTPException(415, "not a readable image (use JPG, PNG or WEBP)")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    path = UPLOADS / f"m_{uuid.uuid4().hex[:10]}.jpg"
    img.save(path, "JPEG", quality=88)
    return str(path)


@app.post("/api/runs")
async def create_run(text: str = Form(""), transcript: str = Form(""), photo: UploadFile | None = File(None),
                     x_tech_id: str = Header(None)):
    tech = tech_from_header(x_tech_id)
    photo_path = _save_photo(await photo.read()) if photo is not None and photo.filename else None
    if not (text.strip() or transcript.strip() or photo_path):
        raise HTTPException(422, "send a description, a voice note or a photo")
    return {"run_id": _start(tech, text.strip(), transcript.strip(), photo_path)}


@app.get("/api/runs/{run_id}")
def read_run(run_id: str, x_tech_id: str = Header(None)):
    return _view(run_id, get_run(run_id, tech_from_header(x_tech_id)))


@app.get("/api/runs/{run_id}/stream")
def stream_run(run_id: str, after: int = 0, x_tech_id: str = Header(None)):
    """Live run events as Server-Sent Events (text/event-stream). Each event: `id` = sequence number,
    `event` = type (llm_start, text, tool_start, tool_call, tool_result, draft_partial, question, answer, end),
    `data` = JSON. Reconnect with ?after=<last id + 1> to resume without losing events. A comment line is sent
    every 15 s so proxies keep the connection open. The stream closes after the `end` event."""
    run = get_run(run_id, tech_from_header(x_tech_id))["run"]

    def gen():
        seq = after
        while True:
            evs = run.events_after(seq, timeout=15)
            if not evs:
                if run.done:
                    return
                yield ": keep-alive\n\n"
                continue
            for e in evs:
                yield f"id: {e['seq']}\nevent: {e['type']}\ndata: {json.dumps(e, default=str)}\n\n"
                seq = e["seq"] + 1
                if e["type"] == "end":
                    return

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class Answer(BaseModel):
    answer: str


@app.post("/api/runs/{run_id}/answer")
def answer_run(run_id: str, body: Answer, x_tech_id: str = Header(None)):
    r = get_run(run_id, tech_from_header(x_tech_id))
    if not body.answer.strip():
        raise HTTPException(422, "empty answer")
    try:
        r["run"].answer(body.answer.strip())
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"ok": True}


@app.post("/api/runs/{run_id}/approve")
def approve_run(run_id: str, x_tech_id: str = Header(None)):
    """Human approval gate: the only path that updates the (simulated) service platform."""
    tech = tech_from_header(x_tech_id)
    r = get_run(run_id, tech)
    d = (r["run"].trace or {}).get("draft")
    if not r["run"].done or not d:
        raise HTTPException(409, "no finished draft to approve")
    if r["submitted"]:
        return r["submitted"]  # idempotent: a double tap on a slow network does not submit twice
    from agent import submit_work_order
    r["submitted"] = submit_work_order(d, approved_by=tech, idempotency_key=f"run-{run_id}")
    telemetry.record_event("approved", run_id=run_id, source="mobile", tech=tech, wo_id=r["submitted"]["wo_id"],
                           priority=d["priority"])
    return r["submitted"]


class Reject(BaseModel):
    feedback: str


@app.post("/api/runs/{run_id}/reject")
def reject_run(run_id: str, body: Reject, x_tech_id: str = Header(None)):
    tech = tech_from_header(x_tech_id)
    r = get_run(run_id, tech)
    if r["submitted"]:
        raise HTTPException(409, "already submitted")
    i = r["inputs"]
    telemetry.record_event("rejected", run_id=run_id, source="mobile", tech=tech, feedback_chars=len(body.feedback))
    return {"run_id": _start(tech, i["text"], i["transcript"], i["photo"], feedback=body.feedback.strip())}


@app.post("/api/knowledge")
async def add_equipment(model_id: str = Form(""), name: str = Form(""), type_name: str = Form(""),
                        manufacturer: str = Form(""), description: str = Form(""), transcript: str = Form(""),
                        photo: UploadFile | None = File(None), audio: UploadFile | None = File(None),
                        x_tech_id: str = Header(None)):
    """Add a new product (or more material for an existing one): any of description / photo / recording."""
    from ingest import IngestError, add_knowledge
    tech = tech_from_header(x_tech_id)
    img = await photo.read() if photo is not None and photo.filename else None
    aud = await audio.read() if audio is not None and audio.filename else None
    try:
        res = add_knowledge(retriever(), added_by=tech, model_id=model_id or None, name=name, type_name=type_name,
                            manufacturer=manufacturer, description=description, image_bytes=img, audio_bytes=aud,
                            audio_mime=(audio.content_type or "").split(";")[0] if aud else None, transcript=transcript)
    except IngestError as e:
        raise HTTPException(422, str(e))
    reload_tables()
    return res


# ------------------------------------------------------------------ static files (the phone app)
app.mount("/ref", StaticFiles(directory=DATA / "images"), name="ref")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/sw.js")
def service_worker():  # served from the root so it can control the whole app
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")
