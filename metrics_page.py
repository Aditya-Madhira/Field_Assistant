"""Metrics page (observability): reads logs/runs.jsonl written by scripts/telemetry.py."""
import altair as alt
import pandas as pd
import streamlit as st

from ui_style import card_title, esc, page_header

BRAND = "#2F5BEA"
STEP_NAMES = {"identify_equipment": "Photo ID (SigLIP)", "search_knowledge": "Knowledge search (RAG)",
              "lookup_asset": "Asset lookup (MCP)", "get_work_order_history": "WO history (MCP)",
              "check_parts": "Parts check (MCP)", "draft_work_order": "Draft validation",
              "ask_technician": "Waiting for technician"}


def _tile(label, value, sub=""):
    return (f'<div class="meta"><div class="meta-k">{esc(label)}</div><div class="meta-v" style="font-size:1.35rem">'
            f'{esc(value)}</div><div class="meta-s">{esc(sub) or "&nbsp;"}</div></div>')


def _fmt_s(x):
    return "–" if x is None else f"{x:.1f} s"


def _bar(df, x, y, x_title, y_title, tooltip, horizontal=False, height=240):
    mark = alt.Chart(df).mark_bar(color=BRAND, cornerRadiusEnd=4, **({"size": 14} if horizontal else {}))
    enc = (dict(y=alt.Y(f"{y}:N", sort="-x", title=None, axis=alt.Axis(labelLimit=220)), x=alt.X(f"{x}:Q", title=x_title))
           if horizontal else dict(x=alt.X(f"{x}:N", sort=None, title=x_title, axis=alt.Axis(labelAngle=0)),
                                   y=alt.Y(f"{y}:Q", title=y_title)))
    return (mark.encode(**enc, tooltip=tooltip).properties(height=height)
            .configure_axis(grid=False, domainColor="#E3E7EF", tickColor="#E3E7EF", labelColor="#64748B",
                            titleColor="#64748B", labelFontSize=11, titleFontSize=11, titleFontWeight=500)
            .configure_axisY(grid=not horizontal, gridColor="#EEF1F6")
            .configure_view(strokeWidth=0))


def render_metrics():
    import telemetry
    runs, sample = telemetry.load_runs()
    s = telemetry.summarize(runs, telemetry.load_events())
    page_header("Observability", "Metrics",
                "Every agent run is logged as one structured record (logs/runs.jsonl): latency per stage, "
                "time to first token, tokens, cost, guardrail catches and outcome. No technician text is stored.")
    if sample:
        st.info("No runs on this machine yet, so this shows the telemetry recorded during the agent eval "
                "(eval/sample_runs.jsonl). Your own runs replace it as soon as you use the app.", icon="ℹ️")
    if not runs:
        st.caption("No telemetry yet. Run the assistant once and come back.")
        return

    guard_total = sum(s["guardrail_rejections"].values())
    st.markdown(
        '<div class="wo-meta" style="grid-template-columns:repeat(6,minmax(0,1fr))">'
        + _tile("Runs", s["runs"], f"{s['runs_with_question']} asked a question")
        + _tile("Draft rate", f"{s['draft_rate']:.0%}" if s["draft_rate"] is not None else "–",
                ", ".join(f"{k}: {v}" for k, v in s["outcomes"].items()))
        + _tile("Latency p50", _fmt_s(s["latency_s"]["p50"]), f"p95 {_fmt_s(s['latency_s']['p95'])}")
        + _tile("First token p50", f"{s['ttft_ms']['p50'] / 1000:.1f} s" if s["ttft_ms"]["p50"] else "–",
                "streamed to the UI")
        + _tile("Cost per run", f"${s['cost_usd']['avg']:.3f}" if s["cost_usd"]["avg"] is not None else "–",
                f"total ${s['cost_usd']['total']:.2f}")
        + _tile("Guardrail catches", guard_total, "drafts rejected & fixed")
        + "</div>", unsafe_allow_html=True)

    df = pd.DataFrame([{
        "run": r["run_id"], "time": r["ts"], "source": r["source"], "outcome": r["outcome"],
        "seconds": r.get("seconds") or 0, "first token (s)": (r["ttft_ms"] / 1000) if r.get("ttft_ms") else None,
        "LLM calls": len(r.get("llm_turns") or []), "tool calls": len(r.get("tools") or []),
        "questions": r.get("questions", 0), "guardrail catches": len(r.get("guardrail_rejections") or []),
        "equipment": r.get("equipment"), "priority": r.get("priority"), "cost ($)": r.get("cost_usd"),
        "inputs": " + ".join(r.get("modalities") or []), "model": r.get("model"),
    } for r in runs[-200:]])

    c1, c2 = st.columns(2, gap="medium")
    with c1:
        with st.container(key="card_m_latency"):
            card_title("⏱️", "End-to-end latency per run", "Seconds from send to draft (includes waiting for answers).")
            st.altair_chart(_bar(df.tail(40), "run", "seconds", None, "seconds",
                                 ["run", "time", "outcome", "inputs", alt.Tooltip("seconds:Q", format=".1f"),
                                  alt.Tooltip("cost ($):Q", format="$.3f")]), use_container_width=True)
    with c2:
        with st.container(key="card_m_stages"):
            card_title("🧭", "Where the time goes", "Median milliseconds per stage, across all runs.")
            rows = [{"stage": STEP_NAMES.get(k, k), "ms": v} for k, v in s["tool_ms_p50"].items()
                    if k != "ask_technician" and v is not None]
            llm_turn = [t["ms"] for r in runs for t in (r.get("llm_turns") or [])]
            if llm_turn:
                rows.append({"stage": "LLM turn (Claude, streamed)", "ms": telemetry.pct(llm_turn, 50)})
            st.altair_chart(_bar(pd.DataFrame(rows), "ms", "stage", "median ms", None,
                                 ["stage", alt.Tooltip("ms:Q", format=",.0f")], horizontal=True),
                            use_container_width=True)

    c3, c4 = st.columns(2, gap="medium")
    with c3:
        with st.container(key="card_m_guard"):
            card_title("🛡️", "Guardrail catches", "Drafts the code-level checks rejected; the agent then fixed them.")
            if s["guardrail_rejections"]:
                g = pd.DataFrame([{"guardrail": k.replace("_", " "), "count": v}
                                  for k, v in s["guardrail_rejections"].items()])
                st.altair_chart(_bar(g, "count", "guardrail", "times triggered", None, ["guardrail", "count"],
                                     horizontal=True, height=max(120, 40 * len(g))), use_container_width=True)
            else:
                st.caption("No draft was rejected in these runs.")
    with c4:
        with st.container(key="card_m_cost"):
            card_title("💲", "Cost per run", "USD at list price, with prompt caching.")
            st.altair_chart(_bar(df.tail(40), "run", "cost ($)", None, "USD",
                                 ["run", "outcome", alt.Tooltip("cost ($):Q", format="$.4f"), "LLM calls"]),
                            use_container_width=True)

    with st.container(key="card_m_table"):
        card_title("📋", "Recent runs", "Newest first. Full records are in logs/runs.jsonl.")
        st.dataframe(df.iloc[::-1], hide_index=True, use_container_width=True,
                     column_config={"seconds": st.column_config.NumberColumn(format="%.1f"),
                                    "first token (s)": st.column_config.NumberColumn(format="%.2f"),
                                    "cost ($)": st.column_config.NumberColumn(format="$%.4f")})
