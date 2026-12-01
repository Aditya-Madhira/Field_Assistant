"""Evaluate the retrieval pipeline. Run after build_index.py.

Sections
  0. Why not CLIP/SigLIP for manual text (context length + accuracy).
  1. TEXT only    : dense vs BM25 vs hybrid vs +cross-encoder, on semantic and keyword queries.
  2. IMAGE only   : real held-out photos, simulated phone photos, and distractors.
  3. IMAGE + TEXT : vague question + photo; compares no-photo vs photo, across retrieval modes.

Metrics
  R@k      correct section is in the top k
  MRR      mean 1/rank of the first correct section
  WrongEq  share of top-3 chunks that belong to a DIFFERENT piece of equipment
           (that is what would mislead the LLM)
  Final    after the reranker threshold: chunks actually handed to the LLM,
           their precision (correct / returned) and recall (correct one kept)

Writes eval/results.json and eval/report.md.
"""
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from retrieval import (RERANK_MIN_SCORE, ROOT, Retriever, chunk_text,  # noqa: E402
                       get_encoder, load_chunks, load_images)

random.seed(0)
Q = json.loads((ROOT / "eval" / "queries.json").read_text(encoding="utf-8"))
chunks = load_chunks()
chunk_ids = [c.get("related_chunk") or c["chunk_id"] for c in chunks]  # voice notes map to their manual section
R = Retriever()
md = ["# Retrieval evaluation", ""]
results = {}

MODES = ["dense", "bm25", "hybrid", "dense_rerank", "hybrid_rerank"]


def eid(c):
    """Voice notes count as the manual section they are about."""
    return c.get("related_chunk") or c["chunk_id"]


def model_of(cid):
    return cid.split("#")[0]


def score(ranked_ids, relevant):
    rel = set(relevant)
    hit = next((i for i, x in enumerate(ranked_ids) if x in rel), None)
    exp_model = model_of(relevant[0])
    top3 = ranked_ids[:3]
    return {"r1": hit == 0, "r3": hit is not None and hit < 3, "r5": hit is not None and hit < 5,
            "rr": 1 / (hit + 1) if hit is not None else 0.0,
            "wrong_eq": sum(model_of(c) != exp_model for c in top3) / max(len(top3), 1)}


def agg(rows):
    keys = rows[0].keys()
    return {k: round(float(np.mean([r[k] for r in rows])), 3) for k in keys} | {"n": len(rows)}


def final_context(out, relevant):
    """What the LLM would actually get after thresholding."""
    ids = [eid(c) for c, _ in out["chunks"]]
    correct = [i for i in ids if i in set(relevant)]
    return {"returned": len(ids), "precision": len(correct) / len(ids) if ids else 0.0, "kept_correct": bool(correct)}


def table(title, rows, cols):
    lines = ["", f"### {title}", "", "| Mode | " + " | ".join(c for c, _ in cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for name, r in rows.items():
        lines.append(f"| {name} | " + " | ".join(str(r[k]) for _, k in cols) + " |")
    return lines


RANK_COLS = [("R@1", "r1"), ("R@3", "r3"), ("R@5", "r5"), ("MRR", "rr"), ("WrongEq@3", "wrong_eq")]

# ---------------------------------------------------------------- 0. encoders
texts = [chunk_text(c) for c in chunks]
enc_rows = {}
sem = Q["text_queries"]
for kind in ("text", "siglip", "clip"):
    try:
        enc = get_encoder(kind)
    except OSError as err:  # CLIP is only a comparison baseline and is not bundled in models/
        print(f"skipping {kind} encoder comparison: {err.__class__.__name__}")
        continue
    lens = np.array([len(enc.tokenizer(t, truncation=False)["input_ids"]) for t in texts])
    dv, qv = enc.docs(texts), enc.queries([x["q"] for x in sem])
    rows = [score([chunk_ids[i] for i in np.argsort(-(dv @ q))[:5]], x["relevant"]) for x, q in zip(sem, qv)]
    enc_rows[enc.name] = agg(rows) | {"truncated_pct": round(100 * float((lens > enc.max_tokens).mean()), 1)}
results["encoders"] = enc_rows
md += ["## 0. Text encoder choice (dense only, semantic queries)"]
md += table("Encoder", enc_rows, [("Chunks truncated %", "truncated_pct"), ("R@1", "r1"), ("R@3", "r3"), ("MRR", "rr")])

# ---------------------------------------------------------------- 1. text only
md += ["", "## 1. Text only"]
results["text_only"] = {}
for set_name in ("text_queries", "keyword_queries"):
    qs = Q[set_name]
    rows = {}
    for mode in MODES:
        rr = []
        for x in qs:
            if mode.startswith("hybrid_rerank ("):
                fused = R.rrf(R.dense(x["q"]), R.sparse(x["q"]))[:20]
                res = R.rerank(x["q"], fused, "cross-encoder/ms-marco-MiniLM-L12-v2")[:5]
            else:
                res = R.search_chunks(x["q"], k=5, mode=mode)
            rr.append(score([eid(c) for c, _ in res], x["relevant"]))
        rows[mode] = agg(rr)
    fin = agg([final_context(R.retrieve(text=x["q"]), x["relevant"]) for x in qs])
    rows["hybrid_rerank"] |= {"final_returned": fin["returned"], "final_precision": fin["precision"], "final_recall": fin["kept_correct"]}
    results["text_only"][set_name] = rows
    label = "Semantic symptom questions" if set_name == "text_queries" else "Keyword queries (fault codes / part numbers, no equipment named)"
    md += table(f"{label} — {len(qs)} queries", rows, RANK_COLS)
    md += ["", f"Final context (hybrid_rerank, threshold {RERANK_MIN_SCORE}): avg {fin['returned']} chunks, "
               f"precision {fin['precision']}, correct chunk kept {fin['kept_correct']}"]

# ---------------------------------------------------------------- photos
real = json.loads((ROOT / "eval" / "test_photos" / "manifest.json").read_text(encoding="utf-8"))
real_photos = [(Image.open(ROOT / "eval" / "test_photos" / r["file"]).convert("RGB"), r["expected_model"], r["file"]) for r in real]


def sim_photo(img):
    w, h = img.size
    s = random.uniform(0.55, 0.8)
    cw, ch = int(w * s), int(h * s)
    x, y = random.randint(0, w - cw), random.randint(0, h - ch)
    out = img.crop((x, y, x + cw, y + ch)).rotate(random.uniform(-12, 12))
    out = ImageEnhance.Brightness(out).enhance(random.uniform(0.6, 1.3))
    if random.random() < 0.5:
        out = out.filter(ImageFilter.GaussianBlur(1.5))
    return out.resize((max(1, cw // 2), max(1, ch // 2)))


sim_photos = [(sim_photo(Image.open(r["path"]).convert("RGB")), r["model_id"], f"sim_{r['model_id']}_{i}")
              for r in load_images() for i in range(1)]
in_domain_real = [p for p in real_photos if p[1]]
distractors = [p for p in real_photos if not p[1]]

# ---------------------------------------------------------------- 2. image only
md += ["", "## 2. Image only (photo, no text)"]
img_rows, per_photo = {}, []
for name, photos in (("real held-out photos", in_domain_real), ("simulated phone photos", sim_photos)):
    rr = []
    for img, exp, fname in photos:
        out = R.retrieve(image=img)
        eq = out["equipment"]
        got = [c["model_id"] for c, _ in out["chunks"]]
        rr.append({"equip_acc": eq["model_id"] == exp, "top1_guess_acc": eq["best_guess"] == exp,
                   "image_top1": bool(out["images"]) and out["images"][0]["model_id"] == exp,
                   "chunk_precision": (sum(g == exp for g in got) / len(got)) if got else 0.0,
                   "flagged": eq["needs_confirmation"]})
        per_photo.append({"photo": fname, "expected": exp, "guess": eq["best_guess"], "confidence": eq["confidence"],
                          "zero_shot_prob": eq["zero_shot_prob"], "accepted": eq["model_id"] is not None})
    img_rows[name] = agg(rr)
fl = [R.identify_equipment(img) for img, _, _ in distractors]
for (img, _, fname), eq in zip(distractors, fl):
    per_photo.append({"photo": fname, "expected": None, "guess": eq["best_guess"], "confidence": eq["confidence"],
                      "zero_shot_prob": eq["zero_shot_prob"], "accepted": eq["model_id"] is not None})
results["image_only"] = img_rows | {"distractors_flagged": f"{sum(e['needs_confirmation'] for e in fl)}/{len(fl)}", "per_photo": per_photo}
md += table("Photo -> equipment, image, manual chunks", img_rows,
            [("Equipment accepted & correct", "equip_acc"), ("Best guess correct", "top1_guess_acc"),
             ("Correct image top-1", "image_top1"), ("Chunks from right equipment", "chunk_precision"), ("Flagged unsure", "flagged")])
md += ["", f"Distractor photos (forklift, conveyor — not in our fleet) flagged as unrecognised: {results['image_only']['distractors_flagged']}",
       "", "| Photo | Expected | Best guess | Confidence | Zero-shot prob | Accepted |", "|---|---|---|---|---|---|"]
md += [f"| {p['photo']} | {p['expected']} | {p['guess']} | {p['confidence']} | {p['zero_shot_prob']} | {p['accepted']} |" for p in per_photo if not p["photo"].startswith("sim_")]

# ---------------------------------------------------------------- 3. image + text
md += ["", "## 3. Image + text (vague question + photo)"]
tpl = {k: v for k, v in Q["multimodal_templates"].items() if not k.startswith("_")}
cases = []
for img, exp, fname in in_domain_real:
    for q, per_model in tpl.items():
        if exp in per_model:
            cases.append((img, exp, fname, q, [f"{exp}#{per_model[exp]}"]))
mm_rows = {}
for mode in ["text only (no photo)", "photo + hybrid", "photo + hybrid_rerank"]:
    rr, fin = [], []
    for img, exp, fname, q, rel in cases:
        if mode.startswith("text only"):
            res = R.search_chunks(q, k=5, mode="hybrid_rerank")
            rr.append(score([eid(c) for c, _ in res], rel))
            continue
        m = mode.split(" + ")[1]
        out = R.retrieve(text=q, image=img, k=5, mode=m)
        rr.append(score([eid(c) for c, _ in out["chunks"]], rel) | {"image_ok": bool(out["images"]) and out["images"][0]["model_id"] == exp})
        if m == "hybrid_rerank":
            fin.append(final_context(out, rel))
    mm_rows[mode] = agg(rr)
    if fin:
        f = agg(fin)
        mm_rows[mode] |= {"final_returned": f["returned"], "final_precision": f["precision"], "final_recall": f["kept_correct"]}
results["image_text"] = mm_rows
md += table(f"{len(cases)} photo+question cases ({len(in_domain_real)} real held-out photos)", mm_rows, RANK_COLS)
f = mm_rows["photo + hybrid_rerank"]
md += ["", f"Final context (photo + hybrid_rerank): avg {f['final_returned']} chunks, precision {f['final_precision']}, "
           f"correct chunk kept {f['final_recall']}, correct image {f['image_ok']}"]

dist_txt = [R.retrieve(text="it's leaking, there's a puddle underneath", image=img) for img, _, _ in distractors]
md += ["", f"Distractor photo + text: flagged needs_confirmation {sum(o['equipment']['needs_confirmation'] for o in dist_txt)}/{len(dist_txt)} "
           "(search then runs unfiltered instead of forcing the wrong manual)"]

# ---------------------------------------------------------------- 4. cross-source
md += ["", "## 4. Cross-source: manual + voice note + photo together", ""]
xs = Q["cross_source_queries"]
rows, lines = [], []
for x in xs:
    img = Image.open(ROOT / "eval" / "test_photos" / x["photo"]).convert("RGB") if x["photo"] else None
    out = R.retrieve(text=x["q"], image=img, k=5)
    ids = [it["id"] for it in out["results"]]
    mods = {it["modality"] for it in out["results"]}
    row = {"manual_in_top5": x["manual"] in ids, "voice_note_in_top5": x["voice"] in ids,
           "right_photo": bool(out["images"]) and out["images"][0]["model_id"] == x["model"],
           "all_three": x["manual"] in ids and x["voice"] in ids and bool(out["images"]) and out["images"][0]["model_id"] == x["model"]}
    rows.append(row)
    ok = {k: ("yes" if v else "NO") for k, v in row.items()}
    returned = ", ".join(f"{it['id']} ({it['modality']})" for it in out["results"])
    lines.append(f"| {x['q']} | {x['photo'] or '-'} | {ok['manual_in_top5']} | {ok['voice_note_in_top5']} | {ok['right_photo']} | {returned} |")
xa = agg(rows)
results["cross_source"] = xa
md += [f"{len(xs)} queries: manual section in results {xa['manual_in_top5']}, voice note in results {xa['voice_note_in_top5']}, "
       f"right photo {xa['right_photo']}, all three together {xa['all_three']}", "",
       "| Query | Photo | Manual | Voice note | Photo match | Returned (id, modality) |", "|---|---|---|---|---|---|"] + lines

# ---------------------------------------------------------------- failures
fails = []
for img, exp, fname, q, rel in cases:
    out = R.retrieve(text=q, image=img)
    ids = [eid(c) for c, _ in out["chunks"]]
    if not ids or ids[0] not in rel:
        fails.append(f"- [{fname}] \"{q}\" → expected `{rel[0]}`, got `{ids[:2]}` (equipment: {out['equipment']['best_guess']}, conf {out['equipment']['confidence']})")
for set_name in ("text_queries", "keyword_queries"):
    for x in Q[set_name]:
        ids = [eid(c) for c, _ in R.retrieve(text=x["q"])["chunks"]]
        if not ids or ids[0] not in x["relevant"]:
            fails.append(f"- [text] \"{x['q']}\" → expected `{x['relevant'][0]}`, got `{ids[:2]}`")
results["failures"] = fails
md += ["", "## Rank-1 failures of the full pipeline", ""] + (fails or ["- none"])

(ROOT / "eval" / "results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
(ROOT / "eval" / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print("\n".join(md))
R.close()
