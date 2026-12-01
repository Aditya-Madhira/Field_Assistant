# Architecture

## Components

| Component | What is used | Where |
|---|---|---|
| Agent | One tool-using LLM agent (Claude Opus 5.5 by default), streamed, prompt-cached, `effort=low` | `scripts/agent.py` |
| Tools | `identify_equipment`, `search_knowledge`, `lookup_asset`, `get_work_order_history`, `check_parts`, `ask_technician`, `draft_work_order` | `scripts/agent_tools.py` |
| Service platform | **MCP server** (stdio) for assets, work orders and parts; mock CMMS backed by JSON | `mcp_server/service_platform.py`, `scripts/platform_client.py` |
| Vector DB | Qdrant (local mode). Collections `knowledge_chunks`, `equipment_images` | `index/` (built by `scripts/build_index.py`) |
| Text embeddings | `Snowflake/snowflake-arctic-embed-s` | `scripts/retrieval.py` |
| Keyword search | BM25 (`rank_bm25`), for fault codes and part numbers | `scripts/retrieval.py` |
| Fusion + rerank | Reciprocal Rank Fusion, then `cross-encoder/ms-marco-MiniLM-L6-v2` (drops chunks below 0.05) | `scripts/retrieval.py` |
| Equipment from photo | `google/siglip-base-patch16-224`: nearest reference photo + zero-shot type check | `scripts/retrieval.py` |
| Speech to text | Local Whisper `small.en` (faster-whisper, CPU int8), primed with fault codes and part numbers | `scripts/transcribe.py` |
| Live runs | Background agent thread + append-only event log (pause/resume for questions) | `scripts/agent_run.py` |
| Observability | One JSON record per run + decision events; Metrics page; `/api/metrics` | `scripts/telemetry.py`, `metrics_page.py` |
| UIs | Streamlit (desktop, :8501); phone PWA + FastAPI with Server-Sent Events (:8443 HTTPS / :8000 HTTP) | `app.py`, `mobile/` |

## Request flow

```mermaid
flowchart LR
  T[Technician: text / photo / voice] --> UI[Streamlit or phone PWA]
  UI -->|voice| W[Local Whisper] --> UI
  UI --> RUN[AgentRun thread] --> A[Agent loop: Claude, streamed]
  A -->|identify_equipment| S[SigLIP] --> QI[(Qdrant: equipment_images)]
  A -->|search_knowledge| R[Hybrid retrieval: dense + BM25 -> RRF -> cross-encoder] --> QK[(Qdrant: knowledge_chunks)]
  A -->|lookup_asset / history / parts| MCPC[MCP client] -->|stdio| MCPS[MCP server: service platform] --> DB[(Mock CMMS: data/*.json)]
  A -->|ask_technician| UI
  A -->|draft_work_order + code guardrails| WO[Cited work-order draft]
  RUN -. live events: SSE / Streamlit .-> UI
  RUN -. one record per run .-> TEL[(logs/runs.jsonl)]
  WO --> AP{Technician approves?}
  AP -->|yes| MCPC2[MCP create_work_order] --> DB
  AP -->|no + feedback| A
```

## Why these choices

- **One agent, guardrails in code.** The job is a short chain (identify, retrieve, maybe ask, draft). A single agent
  keeps context; hard rules are code, not a second "checker" LLM: tool-call and token budgets, citations must be ids a
  tool returned in this run, citations must belong to the drafted equipment, safety categories force P1, hazard
  words in the technician's input force a safety category, and the agent has no submit tool at all.
- **MCP at the system-of-record boundary.** Retrieval is part of the assistant; the asset register, work-order system
  and parts inventory belong to other teams. Putting them behind an MCP server means a real CMMS replaces one file,
  any MCP client (or the MCP Inspector) can use the same tools, and the write tool is enforced server-side
  (known approver, only pending drafts, idempotency key).
- **Streaming everywhere.** The model's output streams token by token; tool calls appear the moment the model starts
  writing them, and the work-order draft fills in field by field. Time to first streamed output is 1.9 s (p50) instead
  of waiting for the whole 10-15 s run.
- **Hybrid retrieval.** Dense embeddings handle symptoms in plain words; BM25 catches exact fault codes and part numbers
  that dense models blur; the cross-encoder fixes the order and drops weak chunks. See `eval/report.md`.
- **Speech becomes text.** Voice notes are transcribed locally (no audio leaves the machine) and passed to the model
  labelled as a Whisper transcript, so it knows the text may contain recognition errors.

## Equipment in the demo data

| Model ID | Product | Type | Assets |
|---|---|---|---|
| AQF-CP200 | AquaForce CP-200 End-Suction Pump | Centrifugal Pump | 3 |
| CMP-RS75 | Compressa RS-75 Rotary Screw Compressor | Rotary Screw Air Compressor | 1 |
| CLM-RTU15 | ClimaTek RTU-15 Packaged Rooftop Unit | Rooftop HVAC Unit | 2 |
| VLT-DG500 | Voltrion DG-500 Diesel Standby Generator | Diesel Standby Generator | 1 |
| LG-DUAL-INVERTER-AC | LG Dual Inverter AC | Air Conditioner (added through the Add equipment page) | 0 |

The company, sites, technicians, assets, manuals, work orders and voice notes are synthetic
(`scripts/generate_data.py`, `scripts/catalog.py`).

## Failure handling

| Failure | What happens |
|---|---|
| LLM error / timeout | Run ends with an error the UI shows; nothing is submitted |
| Model sends a bad tool call | Up to 2 automatic retries with the error fed back |
| Agent loops | Stops at 10 tool calls or 80k input tokens per run |
| Draft breaks a rule | `draft_work_order` returns the errors; the agent fixes and resubmits (counted as guardrail catches) |
| MCP server won't start | Client falls back to the in-process backend and reports `local-fallback` in health / sidebar |
| MCP call fails mid-run | The agent is told the platform is unavailable and continues without that data |
| Technician never answers | After 15 min the agent proceeds and marks confidence low |
| Phone offline | Report is saved in IndexedDB and sent when back online; the app shell is cached by a service worker |
| Stream drops | Phone app reconnects from the last event id, or falls back to polling |
| Double tap on Approve | Idempotency key: the same work order is returned, not a second one |
