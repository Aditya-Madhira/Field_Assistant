"""Observability: one structured JSON record per agent run, plus approval / rejection events.

Files (JSON Lines, one object per line, append-only):
    logs/runs.jsonl     one record per agent run (latency per stage, tokens, cost, guardrail hits, outcome)
    logs/events.jsonl   technician decisions on drafts (approved / rejected)
Override the run log with FSA_RUN_LOG (the eval writes eval/sample_runs.jsonl this way).

Each run record is also logged as a single JSON line on the "fsa.telemetry" logger, so in a
deployment the same data goes to stdout -> any log pipeline (CloudWatch, Loki, Datadog, ...).

Privacy: records keep what was sent (modalities, character counts), never the technician's text,
transcript or photo.
"""
import json
import logging
import os
import statistics
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
SAMPLE_RUNS = ROOT / "eval" / "sample_runs.jsonl"
_lock = threading.Lock()
log = logging.getLogger("fsa.telemetry")

# draft_work_order rejection message -> guardrail name (see agent_tools.draft_work_order)
GUARDRAILS = [
    ("citations not returned", "invented_citation"),
    ("different equipment model", "wrong_equipment_citation"),
    ("cite at least one manual", "no_manual_citation"),
    ("is a safety issue: priority", "safety_must_be_P1"),
    ("reported a hazard", "hazard_keyword_override"),
    ("safety_notes must", "missing_safety_notes"),
    ("equipment not confirmed", "unconfirmed_equipment"),
    ("unknown asset_id", "unknown_asset"),
    ("is not a ", "asset_model_mismatch"),
    ("too long", "length_limit"),
]


def runs_path():
    return Path(os.environ.get("FSA_RUN_LOG") or LOG_DIR / "runs.jsonl")


def _append(path, rec):
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock, path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, default=str, ensure_ascii=False) + "\n")


def _guardrail(msg):
    return next((name for key, name in GUARDRAILS if key in msg), "other")


def build_run_record(run_id, source, text=None, transcript=None, photos=None, events=(), trace=None, error=None):
    """Summarise one run from its live events (preferred) or, without events, from the trace."""
    trace = trace or {}
    d = trace.get("draft") or {}
    ev = list(events)
    t_llm = [e for e in ev if e["type"] == "llm_start"]
    t_first = [e for e in ev if e["type"] == "first_token"]
    llm = [{"turn": e["turn"], "ms": e["ms"], **(e.get("usage") or {})} for e in ev if e["type"] == "llm_end"]
    tools = [{"tool": e["tool"], "ms": e["ms"], "ok": e["ok"]} for e in ev if e["type"] == "tool_result"]
    if not ev:  # no live events (e.g. a direct agent.run): fall back to the trace
        tools = [{"tool": c["tool"], "ms": c.get("ms"), "ok": not c["result_summary"].startswith("ERROR")}
                 for c in trace.get("tool_calls", [])]
    rejections = [m for e in ev if e["type"] == "tool_result" and e.get("errors") for m in e["errors"]]
    if not ev:
        rejections = [c["result_summary"] for c in trace.get("tool_calls", [])
                      if c["result_summary"].startswith("draft rejected")]
    questions = trace.get("questions") or []
    stopped = trace.get("final_message") or ""
    outcome = ("error" if error or (trace.get("error") and not d) else "draft" if d
               else "stopped_budget" if stopped.startswith("Stopped") else "no_draft")
    try:
        import platform_client
        platform_mode = platform_client.status()["mode"]
    except Exception:  # noqa: BLE001
        platform_mode = "unknown"
    return {
        "run_id": run_id, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "source": source,
        "provider": os.environ.get("LLM_PROVIDER", "anthropic").strip().lower(), "model": trace.get("model"),
        "modalities": [m for m, v in (("text", text), ("voice", transcript), ("image", photos)) if v],
        "input_chars": len(text or "") + len(transcript or ""),
        "outcome": outcome, "error": error or trace.get("error"),
        "seconds": trace.get("seconds"),
        "ttft_ms": round((t_first[0]["t"] - t_llm[0]["t"]) * 1000) if t_llm and t_first else None,
        "llm_turns": llm, "tools": tools,
        "llm_ms": sum(x["ms"] for x in llm), "tool_ms": sum((x["ms"] or 0) for x in tools),
        "questions": len(questions),
        "guardrail_rejections": [{"guardrail": _guardrail(m), "message": m[:200]} for m in rejections],
        "equipment": d.get("model_id"), "equipment_confirmed": d.get("equipment_confirmed"),
        "priority": d.get("priority"), "issue_category": d.get("issue_category"), "confidence": d.get("confidence"),
        "citations": len(d.get("evidence") or []),
        "usage": trace.get("usage"), "cost_usd": trace.get("cost_usd"), "platform": platform_mode,
    }


def record_run(**kw):
    """Build, persist and log one run record. Never raises: telemetry must not break a technician's run."""
    try:
        rec = build_run_record(**kw)
        _append(runs_path(), rec)
        log.info(json.dumps({k: rec[k] for k in ("run_id", "source", "outcome", "seconds", "ttft_ms", "cost_usd")}))
        return rec
    except Exception as e:  # noqa: BLE001
        log.warning("telemetry write failed: %s", e)
        return None


def record_event(kind, **data):
    """Technician decisions: kind = approved | rejected."""
    try:
        _append(LOG_DIR / "events.jsonl", {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind, **data})
    except Exception as e:  # noqa: BLE001
        log.warning("telemetry write failed: %s", e)


def _read(path):
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a half-written line from a crash should not break the dashboard
    return out


def load_runs():
    """(runs, is_sample): this machine's runs, or the committed eval sample when there are none yet."""
    runs = _read(runs_path())
    return (runs, False) if runs else (_read(SAMPLE_RUNS), True)


def load_events():
    return _read(LOG_DIR / "events.jsonl")


def pct(values, p):
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    k = (len(v) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def summarize(runs, events=()):
    secs = [r["seconds"] for r in runs if r.get("seconds")]
    ttft = [r["ttft_ms"] for r in runs if r.get("ttft_ms")]
    costs = [r["cost_usd"] for r in runs if r.get("cost_usd") is not None]
    by_tool = {}
    for r in runs:
        for t in r.get("tools", []):
            if t.get("ms") is not None:
                by_tool.setdefault(t["tool"], []).append(t["ms"])
    guard = {}
    for r in runs:
        for g in r.get("guardrail_rejections", []):
            guard[g["guardrail"]] = guard.get(g["guardrail"], 0) + 1
    outcomes = {}
    for r in runs:
        outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
    decided = [e for e in events if e["kind"] in ("approved", "rejected")]
    return {
        "runs": len(runs),
        "draft_rate": round(outcomes.get("draft", 0) / len(runs), 3) if runs else None,
        "latency_s": {"p50": pct(secs, 50), "p95": pct(secs, 95), "max": max(secs) if secs else None},
        "ttft_ms": {"p50": pct(ttft, 50), "p95": pct(ttft, 95)},
        "cost_usd": {"avg": round(statistics.mean(costs), 4) if costs else None, "total": round(sum(costs), 4)},
        "llm_ms_avg": round(statistics.mean([r["llm_ms"] for r in runs if r.get("llm_ms")]), 0) if any(
            r.get("llm_ms") for r in runs) else None,
        "tool_ms_p50": {k: pct(v, 50) for k, v in sorted(by_tool.items())},
        "guardrail_rejections": guard,
        "runs_with_question": sum(1 for r in runs if r.get("questions")),
        "outcomes": outcomes,
        "approval_rate": round(sum(e["kind"] == "approved" for e in decided) / len(decided), 3) if decided else None,
    }
