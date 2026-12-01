# Multimodal Field-Service Assistant

An AI assistant for field technicians. Describe a problem by **typing, speaking or taking a photo**, and it identifies
the equipment, finds the right maintenance instructions, asks a question if unsure, and drafts a **work order with
cited sources**. Nothing is submitted until the technician **approves** it.

Runs as a desktop web app (Streamlit) and a phone web app. All company and equipment data is **synthetic**
("Northwind Field Services" is fictional).

| Desktop | Cited work order | Phone |
|---|---|---|
| ![Report](docs/screenshots/live.jpg) | ![Work order](docs/screenshots/workorder.jpg) | ![Phone](docs/screenshots/phone.jpg) |

## Tech stack

| Part | Used |
|---|---|
| LLM agent | **Claude Opus 5.5** (Anthropic API, streaming, tool use). Foundry or Ollama also supported |
| Speech-to-text | **Whisper `small.en`** (faster-whisper, runs locally on CPU) |
| Text embeddings | **`Snowflake/snowflake-arctic-embed-s`** |
| Photo -> equipment | **`google/siglip-base-patch16-224`** |
| Search | Hybrid: embeddings + **BM25**, fused with RRF, reranked by **`ms-marco-MiniLM-L6-v2`** |
| Vector DB | **Qdrant** (local) |
| Asset / work-order system | **MCP server** (official `mcp` SDK) over a mock CMMS |
| Apps | **Streamlit** (desktop), **FastAPI + SSE + PWA** (phone) |
| Observability | Per-run JSON telemetry + Metrics page |

## How it works

```mermaid
flowchart LR
  T[Text / photo / voice] --> A[Claude agent]
  A --> P[Identify equipment: SigLIP]
  A --> R[Search manuals + voice notes: hybrid RAG]
  A --> M[Assets, history, parts: MCP]
  A -->|unsure| Q[Ask technician]
  A --> D[Cited work-order draft]
  D --> H{Technician approves?}
  H -->|yes| M
  H -->|no| A
```

Guardrails are enforced in code: every step must cite a real retrieved source, safety issues are forced to P1, and the
agent has no submit tool. Only the technician's approval writes to the platform.
More: [architecture](docs/ARCHITECTURE.md).

## Install

Needs Python 3.11+, ~5 GB disk, and **your own Anthropic API key**. No GPU.

All local models (Whisper, embeddings, SigLIP, reranker) are **included in the repo** under `models/`, so nothing is
downloaded from Hugging Face. The first run joins the split model files once (a few seconds).

```bash
git clone <repo-url>
cd <repo-folder>
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cp .env.example .env              # then put your ANTHROPIC_API_KEY in .env
python scripts/check_llm.py       # checks the key
python scripts/build_index.py     # builds the search index (once, ~2 min)
```

## Run

```bash
streamlit run app.py              # desktop app -> http://localhost:8501
python mobile/serve.py            # phone app -> open the printed https://<your-ip>:8443 on your phone
```

1. Pick a **demo scenario** in the sidebar (or type, record and/or add a photo) and press **Run assistant**.
2. Watch the agent work live; answer if it asks a question.
3. Review the cited draft, then **Approve and submit** or **Reject and revise**.

Other pages: **Add equipment** (teach it a new machine from a description, photo or voice note) and **Metrics**
(latency, cost, guardrail catches). No API key yet? Turn on **Preview mode** in the sidebar.

## Results

- **Agent eval: 9/9 scenarios passed**, including prompt-injection and safety-downgrade attacks
- **~$0.03 per interaction**, first output in ~2 s, full draft in ~12 s
- Retrieval: right manual section in the top 3 for 100% of test questions

## More

- [docs/DETAILS.md](docs/DETAILS.md): requirements coverage, full eval results, CLI, config, troubleshooting, limitations
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): design choices and failure handling
- [mobile/README.md](mobile/README.md): phone app setup
