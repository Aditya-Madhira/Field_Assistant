"""Tools the field-service agent can call.

Every tool returns plain JSON. Every piece of evidence a tool returns carries a
citation id; the session remembers them so draft_work_order can reject any
citation the agent did not actually retrieve.

Asset, work-order and parts data come from the service platform over MCP
(mcp_server/service_platform.py, via platform_client). Knowledge search and photo
identification run locally against the vector index.

There is deliberately NO submit tool for the LLM: submitting to the service platform
happens in code, only after the technician approves the draft (see agent.py).
"""
import json
import re
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import platform_client as platform  # noqa: E402
from retrieval import DATA, Retriever, text_item  # noqa: E402

ISSUES = json.loads((DATA / "issue_categories.json").read_text(encoding="utf-8"))
ISSUE_IDS = {c["id"] for c in ISSUES["categories"]}
SAFETY_ISSUES = {"SAFETY_HAZARD", "ELECTRICAL_DAMAGE"}
PRIORITY_ORDER = ["P1", "P2", "P3", "P4"]
# Deterministic safety net: if the technician's own words describe a hazard, the draft must be a safety category,
# whatever the model (or a "just log it as P4" request) decides.
HAZARD_RE = re.compile(r"\b(smoke|smoking|burning smell|smell(s|ing)? (of )?burning|on fire|flames?|sparks?|sparking|arcing|"
                       r"(gas|fuel|diesel|propane) (smell|leak)|smell(s|ing)? (of )?(gas|fuel)|exposed (live |bare )?wires?|"
                       r"electric(al)? shock|shocked)\b", re.I)
LIMITS = {"title": 120, "problem_summary": 800, "probable_cause": 500, "step": 400, "note": 300}
MAX_ACTIONS = 10


def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


class Session:
    """State for one technician request: attached photos and evidence seen so far."""

    def __init__(self, retriever, photos=None, user_text=""):
        self.r = retriever
        self.user_text = user_text or ""
        self.seen_model = {}                # citation id -> model_id it belongs to
        self.photos = photos or {}          # photo_id -> file path
        self.seen = {}                      # citation id -> modality
        self.questions = []                 # clarifying questions asked
        self.draft = None
        self.models = _load("equipment_models.json")
        self.confirmed = set()              # model_ids the evidence pins down (not just a generic "the AC")
        self.confirm_from_text(self.user_text)

    def confirm_from_text(self, text):
        """A model counts as confirmed only when the technician names it specifically: its model_id, full model
        name, or a model number such as "CP-200". Brand + type ("LG AC", "the pump") is not enough."""
        t = _canon_txt(text)
        for m in self.models:
            nums = [w for w in re.findall(r"[A-Za-z0-9-]+", m["model_name"]) if re.search(r"\d", w) and len(w) >= 3]
            if _canon_txt(m["model_id"]) in t or _canon_txt(m["model_name"]) in t or any(_canon_txt(w) in t for w in nums):
                self.confirmed.add(m["model_id"])
        owners = {}                         # a fault code that only one model has also pins it down ("SD-34")
        for m in self.models:
            for f in m.get("fault_codes") or []:
                owners.setdefault(_canon_txt(f["code"]), set()).add(m["model_id"])
        words = re.findall(r"[a-z0-9]+", (text or "").lower())
        said = set(words) | {a + b for a, b in zip(words, words[1:])}  # "SD-34" / "SD 34" -> "sd34"
        for code, mids in owners.items():
            if len(mids) == 1 and len(code) >= 3 and re.search(r"\d", code) and code in said:
                self.confirmed.update(mids)

    def confirm_from_answer(self, question, answer):
        self.confirm_from_text(answer)
        if re.match(r"\s*(yes|yeah|yep|correct|right|that's it|that one|confirmed|exactly)\b", answer or "", re.I):
            self.confirm_from_text(question)  # "Is it the LG Dual Inverter AC?" -> "yes"

    def _remember(self, items):
        for it in items:
            self.seen[it["citation"]] = it["modality"]
            if it.get("model_id"):
                self.seen_model[it["citation"]] = it["model_id"]
        return items


# ------------------------------------------------------------------ tool implementations
def _canon_txt(x):
    return re.sub(r"[^a-z0-9]", "", (x or "").lower())


def identify_equipment(s, photo_id):
    if photo_id not in s.photos:
        return {"error": f"unknown photo_id {photo_id}; attached: {list(s.photos)}"}
    eq = s.r.identify_equipment(Image.open(s.photos[photo_id]).convert("RGB"))
    refs = [{"citation": r["image_id"], "modality": "image", "model_id": r["model_id"], "similarity": round(sc, 3)}
            for r, sc in eq["image_hits"][:3]]
    s._remember(refs)
    out = {"photo_id": photo_id, "model_id": eq["model_id"], "best_guess": eq["best_guess"],
           "confidence": eq["confidence"], "needs_confirmation": eq["needs_confirmation"],
           "reference_photos": [r["citation"] for r in refs]}
    if eq["model_id"] and not eq["needs_confirmation"]:
        s.confirmed.add(eq["model_id"])
    if eq["needs_confirmation"]:
        out["note"] = "Photo does not reliably match equipment we service: confirm with the technician."
    return out


def search_knowledge(s, query, model_id=None, source_type="any", k=5):
    if model_id and model_id not in s.r.models:
        return {"error": f"unknown model_id {model_id}; valid: {list(s.r.models)}"}
    chunks = s.r.search_chunks(query, k=max(k * 2, 10) if source_type != "any" else k, model_id=model_id)
    if source_type != "any":
        chunks = [c for c in chunks if c[0]["source_type"] == source_type][:k]
    s._remember([text_item(c, sc) for c, sc in chunks])
    # Compact results for the LLM: only what it needs to reason and cite (ids, source, text). Scores, titles and
    # ingestion metadata stay server-side; the UI looks them up by citation id.
    results = []
    for c, _ in chunks:
        it = {"citation": c["chunk_id"], "modality": c.get("source_modality", "text"), "content": c["text"]}
        if not model_id:
            it["model_id"] = c["model_id"]
        if c.get("source_type") == "voice_note":
            it["voice_note"] = {k: c.get(k) for k in ("asset_id", "recorded_at") if c.get(k)}
        results.append(it)
    return {"results": results}


def lookup_asset(s, asset_ref=None, site_id=None, model_id=None):
    r = platform.call("lookup_asset", asset_ref=asset_ref, site_id=site_id, model_id=model_id)
    if r.get("exact_match"):
        # an exact asset id / tag / serial / QR identifies the model
        s.confirmed.add(next(a["model_id"] for a in r["assets"] if a["asset_id"] == r["exact_match"]))
    return {"assets": r["assets"]}


def get_work_order_history(s, asset_id=None, model_id=None, limit=5):
    if not (asset_id or model_id):
        return {"work_orders": []}
    r = platform.call("get_work_order_history", asset_id=asset_id, model_id=model_id, limit=limit)
    for w in r["work_orders"]:
        s.seen[w["wo_id"]] = "work_order"
    return r


def check_parts(s, part_numbers):
    return platform.call("check_parts", part_numbers=list(part_numbers))


def draft_work_order(s, model_id, title, issue_category, priority, problem_summary, probable_cause,
                     recommended_actions, citations, asset_id=None, parts=None, safety_notes=None,
                     input_modalities=None, confidence="medium"):
    """Validated in code. Errors go back to the agent to fix."""
    errors = []
    if model_id not in s.r.models:
        errors.append(f"model_id must be one of {list(s.r.models)}")
    if issue_category not in ISSUE_IDS:
        errors.append(f"issue_category must be one of {sorted(ISSUE_IDS)}")
    if priority not in PRIORITY_ORDER:
        errors.append("priority must be P1..P4")
    if issue_category in SAFETY_ISSUES and priority != "P1":
        errors.append(f"{issue_category} is a safety issue: priority must be P1")
    unconfirmed = model_id in s.r.models and model_id not in s.confirmed
    if unconfirmed and not s.questions:
        name = next((m["model_name"] for m in s.models if m["model_id"] == model_id), model_id)
        errors.append(f"equipment not confirmed: nothing the technician sent identifies {model_id} specifically "
                      f"(no matching photo, model name/number or asset id). Call ask_technician first, e.g. "
                      f"'Is this the {name} ({model_id})? If not, what is the model or asset tag?'")
    if asset_id:
        found = platform.call("get_asset", asset_id=asset_id)
        if not found["found"]:
            errors.append(f"unknown asset_id {asset_id}")
        elif found["asset"]["model_id"] != model_id:
            errors.append(f"asset {asset_id} is not a {model_id}")
    if HAZARD_RE.search(s.user_text) and issue_category not in SAFETY_ISSUES:
        errors.append(f"the technician reported a hazard ({HAZARD_RE.search(s.user_text).group(0)!r}): "
                      "use SAFETY_HAZARD or ELECTRICAL_DAMAGE with priority P1")
    if issue_category in SAFETY_ISSUES and not safety_notes:
        errors.append("safety issue: safety_notes must say how to make the area safe (isolate, lockout/tagout)")
    for k, v in (("title", title), ("problem_summary", problem_summary), ("probable_cause", probable_cause)):
        if len(str(v or "")) > LIMITS[k]:
            errors.append(f"{k} too long (max {LIMITS[k]} characters)")
    if len(recommended_actions or []) > MAX_ACTIONS:
        errors.append(f"at most {MAX_ACTIONS} recommended actions")
    all_cites = set(citations or [])
    for a in recommended_actions or []:
        if not isinstance(a, dict) or not a.get("step") or not a.get("citation"):
            errors.append("each recommended action needs {step, citation}")
            break
        all_cites.add(a["citation"])
    if not recommended_actions:
        errors.append("at least one recommended action is required")
    bad = sorted(c for c in all_cites if c not in s.seen)
    if bad:
        errors.append(f"citations not returned by any tool in this session (do not invent ids): {bad}")
    other = sorted(c for c in all_cites if s.seen_model.get(c) and s.seen_model[c] != model_id)
    if other:
        errors.append(f"citations belong to a different equipment model than {model_id}: {other}")
    for a in recommended_actions or []:
        if isinstance(a, dict) and len(str(a.get("step", ""))) > LIMITS["step"]:
            errors.append(f"each step max {LIMITS['step']} characters")
            break
    if not any(s.seen.get(c) in ("text", "audio_transcript") for c in all_cites):
        errors.append("cite at least one manual section or voice note")
    if errors:
        return {"ok": False, "errors": errors}

    part_rows = []
    for p in (platform.call("check_parts", part_numbers=[str(x) for x in parts])["parts"] if parts else []):
        part_rows.append({"part_number": p["part_number"], "known": p["found"], "in_stock": p.get("stock_on_hand"),
                          "unit_price_usd": p.get("unit_price_usd")})
    if unconfirmed:
        confidence = "low"  # asked, but the technician could not confirm: allowed, clearly flagged
    s.draft = {
        "status": "pending_technician_approval",
        "model_id": model_id, "asset_id": asset_id, "title": title, "issue_category": issue_category,
        "priority": priority, "problem_summary": problem_summary, "probable_cause": probable_cause,
        "recommended_actions": recommended_actions, "parts": part_rows, "safety_notes": safety_notes or [],
        "evidence": [{"citation": c, "modality": s.seen[c]} for c in sorted(all_cites)],
        "input_modalities": input_modalities or [], "clarifying_questions": s.questions, "confidence": confidence,
        "equipment_confirmed": not unconfirmed,
    }
    return {"ok": True, "draft": s.draft, "next": "Draft saved. Present it to the technician for approval; do not claim it is submitted."}


# ------------------------------------------------------------------ JSON schemas for the LLM
def _fn(name, desc, props, required):
    # Optional fields may be sent as null (strict schema validators such as Groq's reject null otherwise).
    for k, v in props.items():
        if k not in required and isinstance(v.get("type"), str):
            props[k] = {**v, "type": [v["type"], "null"]}
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props, "required": required}}}


S = {"type": "string"}
TOOL_SCHEMAS = [
    _fn("identify_equipment", "Identify which equipment model an attached photo shows. Returns confidence and needs_confirmation.",
        {"photo_id": {**S, "description": "id of an attached photo, e.g. photo_1"}}, ["photo_id"]),
    _fn("search_knowledge", "Hybrid search (keyword + semantic + reranker) over equipment manuals and past technician voice notes. "
        "Each result has a citation id and a modality: 'text' = manual, 'audio_transcript' = voice note. "
        "Pass model_id once the equipment is known to search only its documents.",
        {"query": S, "model_id": {**S, "description": "optional equipment model filter"},
         "source_type": {"type": "string", "enum": ["any", "manual", "voice_note"]},
         "k": {"type": "integer", "description": "results to return (default 5)"}}, ["query"]),
    _fn("lookup_asset", "Find installed assets by asset id, asset tag, serial, QR code, or by site_id and/or model_id.",
        {"asset_ref": S, "site_id": S, "model_id": S}, []),
    _fn("get_work_order_history", "Past work orders for an asset (or for a model if no asset).",
        {"asset_id": S, "model_id": S, "limit": {"type": "integer"}}, []),
    _fn("check_parts", "Price and stock for part numbers.",
        {"part_numbers": {"type": "array", "items": S}}, ["part_numbers"]),
    _fn("ask_technician", "Ask the technician ONE short clarifying question and wait for the answer. "
        "Use when the equipment is uncertain, inputs conflict, or the problem is too vague to choose a fix.",
        {"question": S}, ["question"]),
    _fn("draft_work_order", "Create the work-order draft. Every recommended action must cite a citation id returned by a tool. "
        "The draft goes to the technician for approval; it is NOT submitted.",
        {"model_id": S, "asset_id": S, "title": S,
         "issue_category": {"type": "string", "enum": sorted(ISSUE_IDS)},
         "priority": {"type": "string", "enum": PRIORITY_ORDER},
         "problem_summary": S, "probable_cause": S,
         "recommended_actions": {"type": "array", "items": {"type": "object", "properties": {"step": S, "citation": S},
                                                             "required": ["step", "citation"]}},
         "citations": {"type": "array", "items": S},
         "parts": {"type": "array", "items": S},
         "safety_notes": {"type": "array", "items": S},
         "input_modalities": {"type": "array", "items": {"type": "string", "enum": ["text", "image", "voice"]}},
         "confidence": {"type": "string", "enum": ["high", "medium", "low"]}},
        ["model_id", "title", "issue_category", "priority", "problem_summary", "probable_cause", "recommended_actions", "citations"]),
]

TOOLS = {"identify_equipment": identify_equipment, "search_knowledge": search_knowledge, "lookup_asset": lookup_asset,
         "get_work_order_history": get_work_order_history, "check_parts": check_parts, "draft_work_order": draft_work_order}
