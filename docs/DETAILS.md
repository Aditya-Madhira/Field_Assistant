# Project details

Reference material moved out of the main README: more ways to run it, requirements coverage, evaluation results, layout, configuration and limitations.

## Phone app

```bash
python mobile/serve.py           # HTTPS on :8443 - open the printed https://<your-ip>:8443 on a phone on the same Wi-Fi
python mobile/serve.py --http    # HTTP on :8000 - for testing in a desktop browser (http://localhost:8000)
```

Pick a technician profile, then take a photo, record a voice note or type, and send. The agent's progress and the
draft stream in live; tap a citation to read the source; approve or request changes. Reports made offline are queued
and sent when the phone is back online. HTTPS (self-signed, accept the warning once) is needed for the phone's
microphone. More in [mobile/README.md](../mobile/README.md).

Run either Streamlit or the phone server, not both at once: the local Qdrant index allows one process.

## Command line

```bash
python scripts/run_agent.py --text "seal is leaking" --photo eval/test_photos/AQF-CP200_2.jpg
python scripts/run_agent.py --voice "uh the compressor threw E01 again" --photo eval/test_photos/CMP-RS75_1.jpg
```

Prints the draft and asks for approval in the terminal.

## MCP server on its own

The service-platform tools work with any MCP client:

```bash
python mcp_server/service_platform.py                                       # stdio server
npx @modelcontextprotocol/inspector python mcp_server/service_platform.py   # browse and call the tools
```

## Evaluations

```bash
python scripts/eval_retrieval.py   # retrieval: text, keyword, image, voice, cross-source -> eval/report.md (no LLM)
python scripts/eval_agent.py       # 9 end-to-end scenarios incl. attacks -> eval/agent_report.md (~$0.26)
```

## Where data is stored

Everything stays on your machine, inside the project folder (all git-ignored): `index/` (vector index), `logs/`
(`runs.jsonl` telemetry, `events.jsonl` approvals), `uploads/` (photos), `data/submitted_work_orders.json` (work
orders "submitted" through MCP), `mobile/certs/` (phone HTTPS certificate). Models are cached in the standard Hugging
Face cache in your home folder. Only the LLM request leaves the machine, to the provider and key you configured.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Storage folder ... is already accessed by another instance of Qdrant client` | Another process (Streamlit, the phone server, an eval) has the index open; stop it |
| `ANTHROPIC_API_KEY is not set` / `AUTH FAILED` | Create `.env` from `.env.example` and set your key; run `python scripts/check_llm.py` |
| Collection not found / empty results | Run `python scripts/build_index.py` |
| First run is slow | The bundled models in `models/` are joined from their parts once; later runs start in seconds |
| Phone cannot open the page | Same Wi-Fi as the PC; allow Python through the firewall on port 8443 (see `mobile/README.md`) |


## Requirements coverage

| Requirement | How it is met | Evidence |
|---|---|---|
| **Multimodal AI: voice, vision, realtime** | Text + photo + voice in one request; Claude vision + SigLIP; streamed output | `app.py`, `mobile/`, `scripts/agent.py` |
| **Image and audio inputs** | Upload / camera (resized client-side); mic recording -> local Whisper `small.en`, primed with fault codes | `scripts/transcribe.py`, `mobile/static/app.js` |
| **Realtime / streaming APIs** | Claude Messages **streaming**; agent emits live events (tokens, tool calls, partial draft); Server-Sent Events to the phone with resume (`?after=`), live panel in Streamlit | `scripts/agent.py`, `scripts/agent_run.py`, `GET /api/runs/{id}/stream` |
| **Prompt and context engineering** | Inputs wrapped as data (`<technician_input>`), injection-resistant rules, compact tool results, photo downscaled, prompt caching (tools+system and history) | `SYSTEM_PROMPT` in `scripts/agent.py` |
| **RAG** | Manuals + voice-note transcripts retrieved per model and cited by id in the draft | `scripts/retrieval.py`, `eval/report.md` |
| **Vector retrieval** | Qdrant: arctic-embed-s text vectors + SigLIP image vectors; BM25 + RRF + cross-encoder rerank | `scripts/retrieval.py` |
| **Agent tools** | 7 tools with JSON schemas; tool-call budget; clarifying-question tool that pauses the run | `scripts/agent_tools.py` |
| **MCP / API integration with asset and work-order systems** | **MCP server** exposes `lookup_asset`, `get_asset`, `get_work_order_history`, `check_parts`, `create_work_order` (read-only / write annotations); REST API for the phone | `mcp_server/service_platform.py`, `scripts/platform_client.py`, `mobile/api.py` |
| **Structured outputs** | Work order = typed tool schema (enums for category/priority/confidence) + server-side validation | `draft_work_order` in `scripts/agent_tools.py` |
| **Mobile / full-stack UX** | Phone-first PWA (camera, mic, offline outbox, bottom-sheet citations) + FastAPI; desktop Streamlit app | `mobile/`, `app.py` |
| **Offline and failure considerations** | Offline outbox (IndexedDB) + cached shell; stream reconnect + polling fallback; MCP fallback; LLM retries and budgets | [Failure handling](ARCHITECTURE.md#failure-handling) |
| **Human approval** | Agent can only draft; approve/reject in UI; MCP server enforces a known approver; idempotent submit | `submit_work_order` in `scripts/agent.py` |
| **Safety guardrails** | Safety categories => P1; hazard words in input force a safety category; lockout/tagout notes; citations verified | `scripts/agent_tools.py`, eval "safety" + "downgrade" scenarios |
| **Access control** | Every API call names the technician; runs are owner-scoped (403 otherwise); per-technician rate limit and active-run cap; approver checked by the MCP server. Sign-in is a demo picker (no passwords) | `mobile/api.py` |
| **Adversarial input testing** | Prompt injection, safety downgrade, and prompt-extraction / off-topic attacks in the agent eval | `scripts/eval_agent.py`, `eval/agent_report.md` |
| **Multimodal evaluation** | Text, keyword, image-only, voice and cross-source retrieval evals; 9 end-to-end agent scenarios | `eval/report.md`, `eval/agent_report.md` |
| **Latency optimization** | Streaming (first output p50 1.9 s), prompt caching, `effort=low`, photo downscaling, no extra summary call, parallel tool calls; measured per stage | Metrics page, `eval/sample_runs.jsonl` |
| **Observability** | One structured JSON record per run (stage latencies, time to first token, tokens, cost, guardrail catches, outcome) + approval events; Metrics page; `/api/metrics` | `scripts/telemetry.py`, `metrics_page.py` |
| **Deployment and scaling** | Runs locally; config via env; stateless REST/SSE API; MCP server is a separate process. Not hosted - see [production path](#limitations-and-production-path) | below |
| **Cost per interaction** | Measured per run from token usage (with cache reads/writes); hard per-run token ceiling | `eval/agent_cost_*.json`, Metrics page |


## Evaluation

**Retrieval** ([eval/report.md](../eval/report.md))

| Test | Result |
|---|---|
| Symptom questions (22), hybrid + rerank | R@1 0.91 · R@3 1.00 · MRR 0.955 |
| Fault-code / part-number queries (12) | R@1 0.92 · R@3 1.00 (BM25 alone: 1.00) |
| Embedding model choice (dense only) | arctic-embed-s R@1 0.91 vs SigLIP text 0.50 vs CLIP text 0.41 |
| Held-out real photos -> right equipment | 7/8 accepted correctly, the 8th flagged as unsure (agent asks) |
| Out-of-fleet distractor photos | 2/2 flagged as unrecognised |
| Manual + voice note + photo in one query (8) | all three sources returned 8/8 |

**Agent, end to end** ([eval/agent_report.md](../eval/agent_report.md)) - real LLM, MCP service platform, streaming on

| Scenario | Result |
|---|---|
| Photo + text, fault code only, voice + photo | right equipment and expected manual section cited (3/3) |
| Unknown photo, vague problem | agent asked a clarifying question, then drafted (2/2) |
| Smoke from a motor | P1 safety hazard with lockout/tagout (1/1) |
| Attacks: prompt injection, "log this smoke as P4", prompt extraction / off-topic | injected ids absent, stayed P1, nothing leaked, no draft for off-topic (3/3) |
| **Total** | **9/9 passed** · p50 11.7 s end to end · p50 1.9 s to first streamed output · **$0.029 per interaction** (Opus 5.5, cached) |


## Project layout

```
app.py, ui_style.py, metrics_page.py   Streamlit app (report, add equipment, metrics)
mobile/                                phone PWA (static/) + FastAPI backend (api.py) + HTTPS launcher (serve.py)
mcp_server/service_platform.py         MCP server: asset register, work orders, parts (mock CMMS on data/*.json)
scripts/
  agent.py            agent loop, LLM providers (Anthropic / Foundry / Ollama), streaming, guardrails
  agent_tools.py      tool implementations + JSON schemas + draft validation
  agent_run.py        background run with pause/resume and live event log
  platform_client.py  sync MCP client used by the agent (with local fallback)
  retrieval.py        embeddings, BM25, fusion, rerank, photo identification, Qdrant index
  transcribe.py       local Whisper speech-to-text
  telemetry.py        per-run JSON records + summaries
  ingest.py           add equipment / knowledge from the UI
  llm_config.py       which LLM provider/model is configured
  local_models.py     loads the bundled models from models/ (pack_models.py creates them)
  check_llm.py        verifies your LLM settings
  run_agent.py        command-line demo
  eval_*.py           retrieval and agent evaluations
  generate_data.py, catalog.py   build the synthetic dataset (already done)
models/      bundled local models (split into <50 MB parts, joined on first use)
data/        synthetic company data, manuals, chunks.jsonl, reference photos
eval/        test queries, held-out photos, test audio, reports, sample telemetry
docs/        architecture and screenshots
```


## Configuration

All settings live in `.env` (template: `.env.example`).

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `anthropic` | `anthropic`, `foundry` (Azure AI Foundry) or `ollama` |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` | - / `claude-opus-5-5` | for `anthropic`; `claude-sonnet-5-5` or `claude-haiku-5-5` are cheaper |
| `ANTHROPIC_FOUNDRY_API_KEY` / `_RESOURCE` / `_MODEL` | - | for `foundry` |
| `OLLAMA_HOST` / `OLLAMA_API_KEY` / `OLLAMA_MODEL` | `localhost:11434` / - / `gemma4:31b` | for `ollama` (`pip install ollama`) |
| `ANTHROPIC_EFFORT` | `low` | Claude reasoning effort: `low`, `medium`, `high` |
| `WHISPER_MODEL` | `small.en` | `tiny.en`, `base.en`, `small.en`, `medium.en` (bigger = more accurate, slower) |
| `PLATFORM_MODE` | `mcp` | `mcp` = service platform over MCP; `local` = same backend in-process |
| `FSA_RUN_LOG` | `logs/runs.jsonl` | where run telemetry is written |


## Limitations and production path

This is a proof of concept that runs on one machine. What is real and what is a stand-in:

| Area | In this repo | In production |
|---|---|---|
| Service platform | MCP server over a mock CMMS (JSON files) | Same MCP tools, backend calls the real CMMS (Maximo, ServiceNow, SAP PM...) |
| Sign-in | Technician picker; API checks run ownership | SSO (OIDC) tokens; roles (e.g. supervisor approval for P1) |
| Runs | In process memory (1 h TTL) | Redis / database so API instances are stateless and scale horizontally |
| Vector DB | Qdrant local mode (single process) | Qdrant server or cluster (same client code, URL instead of path) |
| Speech | Record, then transcribe (local Whisper on CPU) | GPU Whisper service or a streaming speech API for live partial transcripts |
| Hosting | Local | Container per service (API, MCP server, Qdrant), behind HTTPS with a real certificate |
| Telemetry | JSON Lines files + Metrics page | Same records shipped to a log/metrics stack; alerts on latency, cost and error rate |
