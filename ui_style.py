"""Visual layer for the Streamlit app: CSS and small HTML helpers.

Kept apart from app.py so the page logic stays readable. Everything dynamic that goes
into HTML passes through esc().
"""
import html

import streamlit as st

CSS = """
<style>
:root {
  --ink: #0F172A; --ink-2: #334155; --muted: #64748B; --line: #E3E7EF;
  --brand: #2F5BEA; --brand-soft: #EEF2FF;
  --ok: #059669; --ok-soft: #ECFDF5; --warn: #B45309; --warn-soft: #FFFBEB;
  --bad: #DC2626; --bad-soft: #FEF2F2; --info: #2563EB; --info-soft: #EFF6FF;
}

/* ---------- chrome ---------- */
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMainBlockContainer"] { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1240px; }
#MainMenu, footer { visibility: hidden; }
h1, h2, h3, h4 { letter-spacing: -0.015em; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { border-right: 1px solid #1B2740; }
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { padding-top: 1.25rem; }
.sb-brand { display: flex; gap: .75rem; align-items: center; margin: 0 0 1.4rem; }
.sb-logo { width: 40px; height: 40px; border-radius: 10px; display: grid; place-items: center;
  background: linear-gradient(135deg, #3B6CFF 0%, #2140B8 100%); color: #fff; font-weight: 700;
  font-size: 1.05rem; box-shadow: 0 6px 18px rgba(47, 91, 234, .35); }
.sb-name { color: #F8FAFC; font-weight: 650; font-size: 1rem; line-height: 1.2; }
.sb-org { color: #7C8BA5; font-size: .78rem; }
.sb-label { color: #64748B; font-size: .68rem; font-weight: 650; letter-spacing: .09em;
  text-transform: uppercase; margin: 1.1rem 0 .45rem; }
.sb-status { border: 1px solid #24304A; background: #121D33; border-radius: 10px; padding: .7rem .8rem;
  font-size: .78rem; color: #94A3B8; line-height: 1.65; }
.sb-status b { color: #E2E8F0; font-weight: 600; }
.sb-dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: #10B981;
  margin-right: .4rem; box-shadow: 0 0 0 3px rgba(16, 185, 129, .18); }
.sb-dot.off { background: #F59E0B; box-shadow: 0 0 0 3px rgba(245, 158, 11, .18); }

/* nav: radio rendered as menu items */
.st-key-nav [role="radiogroup"] { gap: .2rem; }
.st-key-nav [role="radiogroup"] label { width: 100%; padding: .55rem .75rem; border-radius: 8px;
  margin: 0; transition: background .15s; cursor: pointer; }
.st-key-nav [role="radiogroup"] label:hover { background: #17223A; }
.st-key-nav [data-testid="stRadioOption"] > div > div:not([data-testid="stMarkdownContainer"]) { display: none; }
.st-key-nav [data-testid="stRadioOption"][data-selected="true"] { background: #1D2B4A; box-shadow: inset 3px 0 0 #3B6CFF; }
.st-key-nav [data-testid="stRadioOption"][data-selected="true"] p { color: #FFFFFF; font-weight: 600; }
.st-key-nav [role="radiogroup"] label p { font-size: .9rem; }

/* example scenario buttons */
.st-key-examples button > div, .st-key-examples button span { justify-content: flex-start; width: 100%; }
.st-key-examples button { justify-content: flex-start; text-align: left; border-color: #24304A;
  background: transparent; padding: .45rem .7rem; min-height: 0; }
.st-key-examples button:hover { border-color: #3B6CFF; background: #17223A; color: #fff; }
.st-key-examples button p { font-size: .82rem; }

/* ---------- page header ---------- */
.pg-head { display: flex; justify-content: space-between; align-items: flex-end; gap: 1.5rem;
  flex-wrap: wrap; margin-bottom: 1.4rem; }
.pg-eyebrow { color: var(--brand); font-size: .74rem; font-weight: 650; letter-spacing: .09em;
  text-transform: uppercase; margin-bottom: .3rem; }
.pg-title { font-size: 1.85rem; font-weight: 700; color: var(--ink); margin: 0; line-height: 1.15; }
.pg-sub { color: var(--muted); margin-top: .35rem; font-size: .95rem; max-width: 640px; }

/* stepper */
.stepper { display: flex; align-items: center; gap: .35rem; background: #fff; border: 1px solid var(--line);
  border-radius: 999px; padding: .3rem; }
.step { display: flex; align-items: center; gap: .45rem; padding: .32rem .8rem .32rem .35rem;
  border-radius: 999px; font-size: .8rem; color: var(--muted); font-weight: 500; white-space: nowrap; }
.step .n { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; font-size: .72rem;
  font-weight: 650; background: #F1F5F9; color: var(--muted); }
.step.done .n { background: var(--ok-soft); color: var(--ok); }
.step.active { background: var(--brand-soft); color: var(--brand); font-weight: 600; }
.step.active .n { background: var(--brand); color: #fff; }
.step-sep { width: 14px; height: 1px; background: var(--line); }

/* ---------- cards ---------- */
.card-title { display: flex; align-items: center; gap: .55rem; font-weight: 650; color: var(--ink);
  font-size: .98rem; margin-bottom: .1rem; }
.card-ico { width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center;
  background: var(--brand-soft); font-size: .9rem; }
.card-sub { color: var(--muted); font-size: .82rem; margin: 0 0 .6rem 2.35rem; }
div[class*="st-key-card"] { background: #fff; border: 1px solid var(--line) !important; border-radius: 14px;
  padding: 1.15rem 1.25rem 1.2rem; box-shadow: 0 1px 2px rgba(15, 23, 42, .04); }

/* ---------- chips ---------- */
.chip { display: inline-flex; align-items: center; gap: .3rem; padding: .16rem .58rem; border-radius: 999px;
  font-size: .74rem; font-weight: 600; border: 1px solid transparent; line-height: 1.5; white-space: nowrap; }
.chip-neutral { background: #F1F5F9; color: #475569; border-color: #E2E8F0; }
.chip-brand { background: var(--brand-soft); color: var(--brand); border-color: #DCE3FF; }
.chip-ok { background: var(--ok-soft); color: var(--ok); border-color: #C9F0DF; }
.chip-warn { background: var(--warn-soft); color: var(--warn); border-color: #FBE7B5; }
.chip-bad { background: var(--bad-soft); color: var(--bad); border-color: #FBD5D5; }
.chip-info { background: var(--info-soft); color: var(--info); border-color: #D6E4FF; }
.chip-off { background: transparent; color: #94A3B8; border: 1px dashed #CBD5E1; font-weight: 500; }
.cite { font-family: ui-monospace, monospace; font-size: .7rem; font-weight: 500;
  background: #F1F5F9; color: #475569; border: 1px solid #E2E8F0; padding: .08rem .45rem; border-radius: 6px;
  white-space: nowrap; }
.chips { display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; }
.chips-label { color: var(--muted); font-size: .8rem; margin-right: .2rem; }

/* ---------- work order ---------- */
.wo-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; flex-wrap: wrap; }
.wo-kicker { color: var(--muted); font-size: .76rem; font-weight: 600; letter-spacing: .07em; text-transform: uppercase; }
.wo-title { font-size: 1.4rem; font-weight: 700; color: var(--ink); margin: .2rem 0 .1rem; line-height: 1.25; }
.wo-meta { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .75rem; margin: 1.1rem 0 .4rem; }
@media (max-width: 900px) { .wo-meta { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.meta { background: #F8FAFC; border: 1px solid #EDF0F5; border-radius: 10px; padding: .7rem .85rem; min-width: 0; }
.meta-k { color: var(--muted); font-size: .7rem; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; }
.meta-v { color: var(--ink); font-weight: 600; font-size: .95rem; margin-top: .2rem; overflow: hidden;
  text-overflow: ellipsis; }
.meta-s { color: var(--muted); font-size: .76rem; margin-top: .1rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.prose-k { color: var(--muted); font-size: .72rem; font-weight: 650; letter-spacing: .07em; text-transform: uppercase;
  margin: 1rem 0 .3rem; }
.prose-v { color: var(--ink-2); font-size: .95rem; line-height: 1.6; }
.actions { list-style: none; padding: 0; margin: .2rem 0 0; counter-reset: a; }
.actions li { counter-increment: a; display: flex; gap: .8rem; padding: .7rem 0; border-top: 1px solid #EEF1F6;
  color: var(--ink-2); line-height: 1.55; font-size: .94rem; }
.actions li:first-child { border-top: 0; }
.actions li::before { content: counter(a); flex: 0 0 24px; height: 24px; border-radius: 50%; background: var(--brand-soft);
  color: var(--brand); font-weight: 650; font-size: .76rem; display: grid; place-items: center; margin-top: .05rem; }
.actions .src { display: inline-flex; gap: .35rem; margin-left: .35rem; vertical-align: middle; flex-wrap: wrap; }
.callout { display: flex; gap: .8rem; border-radius: 12px; padding: .85rem 1rem; margin: 1rem 0 .3rem; font-size: .9rem; }
.callout-ico { font-size: 1.1rem; line-height: 1.4; }
.callout ul { margin: .25rem 0 0; padding-left: 1.1rem; }
.callout li { margin: .1rem 0; }
.callout-t { font-weight: 650; }
.callout.warn { background: var(--warn-soft); border: 1px solid #FBE7B5; color: #78350F; }
.callout.ok { background: var(--ok-soft); border: 1px solid #C9F0DF; color: #065F46; }
.callout.info { background: var(--info-soft); border: 1px solid #D6E4FF; color: #1E3A8A; }
.callout.bad { background: var(--bad-soft); border: 1px solid #FBD5D5; color: #7F1D1D; }
.parts { width: 100%; border-collapse: separate; border-spacing: 0; border: 1px solid #EDF0F5; border-radius: 10px;
  overflow: hidden; font-size: .88rem; }
.parts th { background: #F8FAFC; color: var(--muted); font-size: .7rem; font-weight: 650; letter-spacing: .06em;
  text-transform: uppercase; text-align: left; padding: .55rem .8rem; border: 0; border-bottom: 1px solid #EDF0F5; }
.parts td { padding: .6rem .8rem; border: 0; border-top: 1px solid #F1F4F8; color: var(--ink-2); }
.parts tbody tr:first-child td { border-top: 0; }
.parts .num { text-align: right; font-variant-numeric: tabular-nums; }
.st-key-card_photo [data-testid="stImage"] img { max-height: 300px; object-fit: cover; }
.assist-note { color: var(--muted); font-size: .85rem; border-left: 3px solid var(--line); padding: .1rem 0 .1rem .8rem;
  margin-top: .9rem; }

/* ---------- live agent stream ---------- */
.live-steps { display: flex; flex-direction: column; gap: .35rem; font-size: .9rem; }
.live-row { display: flex; align-items: center; gap: .55rem; color: var(--ink-2); }
.live-meta { color: var(--muted); font-size: .8rem; }
.live-spin { width: 14px; height: 14px; border-radius: 50%; border: 2px solid #DCE3FF; border-top-color: var(--brand);
  display: inline-block; animation: livespin .8s linear infinite; flex: 0 0 14px; }
@keyframes livespin { to { transform: rotate(360deg); } }
.live-draft { margin-top: .8rem; border: 1.5px dashed #BFCBFF; background: #FAFBFF; border-radius: 12px; padding: .8rem 1rem; }
.live-draft-k { display: flex; align-items: center; gap: .5rem; color: var(--brand); font-size: .75rem; font-weight: 650;
  letter-spacing: .06em; text-transform: uppercase; }
.live-draft .wo-title { font-size: 1.1rem; }
.live-acts { margin: .5rem 0 0; padding-left: 1.2rem; color: var(--ink-2); font-size: .9rem; }
.live-caret { display: inline-block; width: 8px; height: 1em; background: var(--brand); vertical-align: text-bottom;
  animation: caretblink 1s steps(1) infinite; }
@keyframes caretblink { 50% { opacity: 0; } }

/* ---------- empty state / how it works ---------- */
.hiw { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: .9rem; margin-top: 1.4rem; }
@media (max-width: 900px) { .hiw { grid-template-columns: 1fr; } }
.hiw-i { border: 1px dashed #D5DBE6; border-radius: 12px; padding: 1rem 1.05rem; background: rgba(255,255,255,.55); }
.hiw-n { color: var(--brand); font-size: .72rem; font-weight: 700; letter-spacing: .08em; }
.hiw-t { color: var(--ink); font-weight: 650; margin: .25rem 0 .2rem; font-size: .95rem; }
.hiw-d { color: var(--muted); font-size: .84rem; line-height: 1.5; }

/* ---------- widgets ---------- */
.stButton button[kind="primary"], .stFormSubmitButton button[kind="primary"] {
  font-weight: 600; box-shadow: 0 4px 14px rgba(47, 91, 234, .25); }
[data-testid="stMain"] [data-testid="stExpander"] details { border-radius: 10px; background: #fff; }
[data-testid="stSidebar"] [data-testid="stExpander"] details { background: transparent; border-color: #24304A; }
[data-testid="stExpander"] summary p { font-size: .9rem; }
[data-testid="stFileUploaderDropzone"] { background: #F8FAFC; border: 1.5px dashed #CBD5E1; }
[data-testid="stImage"] img { border-radius: 10px; }
[data-testid="stChatMessage"] { background: #fff; border: 1px solid var(--line); border-radius: 12px; }
.stTabs [data-baseweb="tab-list"] { gap: .25rem; }
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def esc(s):
    return html.escape(str(s if s is not None else ""))


def chip(text, tone="neutral"):
    return f'<span class="chip chip-{tone}">{esc(text)}</span>'


def cite(cid):
    return f'<span class="cite">{esc(cid)}</span>'


def card_title(icon, title, sub=None):
    st.markdown(f'<div class="card-title"><span class="card-ico">{icon}</span>{esc(title)}</div>'
                + (f'<div class="card-sub">{esc(sub)}</div>' if sub else ""), unsafe_allow_html=True)


def page_header(eyebrow, title, sub, right_html=""):
    st.markdown(f'<div class="pg-head"><div><div class="pg-eyebrow">{esc(eyebrow)}</div>'
                f'<h1 class="pg-title">{esc(title)}</h1><div class="pg-sub">{esc(sub)}</div></div>'
                f'{right_html}</div>', unsafe_allow_html=True)


def stepper(labels, active):
    """active: 0-based index of the current step; steps before it render as done."""
    parts = []
    for i, label in enumerate(labels):
        cls = "done" if i < active else "active" if i == active else ""
        mark = "✓" if i < active else str(i + 1)
        if i:
            parts.append('<span class="step-sep"></span>')
        parts.append(f'<span class="step {cls}"><span class="n">{mark}</span>{esc(label)}</span>')
    return f'<div class="stepper">{"".join(parts)}</div>'


def callout(kind, icon, title, body_html=""):
    st.markdown(f'<div class="callout {kind}"><div class="callout-ico">{icon}</div><div>'
                f'<div class="callout-t">{esc(title)}</div>{body_html}</div></div>', unsafe_allow_html=True)
