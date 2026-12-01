"""Multimodal retrieval for the field-service POC.

Inputs the technician can send: typed text, a photo, and speech. Speech is
transcribed by Whisper in the app and arrives here as text, so retrieval sees
two query types: text and image.

What is indexed (Qdrant, local mode, index/qdrant):
  knowledge_chunks  manual sections (source_modality="text") AND past technician
                    voice notes stored as transcripts (source_modality="audio_transcript")
  equipment_images  reference photos, 3 per equipment model

Pipeline for retrieve(text=None, image=None):

  1. Equipment identification (only if a photo is given)
       SigLIP vision embedding of the photo is compared to
         a) every reference photo (best match per model), and
         b) several text prompts per equipment type (zero-shot image->text).
       Blended into a probability per model. If confident, it becomes a hard
       model_id filter; otherwise the result is flagged needs_confirmation and
       the search runs unfiltered.

  2. Hybrid candidate generation over knowledge chunks
       dense : arctic-embed-s embeddings (semantic: "too hot" ~ "over-temperature")
       sparse: BM25 keyword match (exact: fault codes "SD-34", part numbers "CMP-SEP-75")
       Fused with Reciprocal Rank Fusion (RRF).

  3. Cross-encoder rerank (ms-marco-MiniLM-L6) of the fused candidates. When
     there is no photo filter, chunks below a relevance threshold are dropped.

  4. Output: one list of tagged items (modality / source_type / model_id /
     citation) so the agent knows whether evidence came from a manual, a voice
     note or a photo.

Why not CLIP/SigLIP for the text: their text towers stop at 77 / 64 tokens and
roughly half the manual sections are longer, so the end of a section (usually
the corrective action) would be cut. SigLIP is used only for images and short prompts.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from local_models import resolve
from qdrant_client import QdrantClient
from qdrant_client.models import (Distance, FieldCondition, Filter, MatchValue,
                                  PointStruct, VectorParams)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
INDEX_PATH = ROOT / "index" / "qdrant"
TEXT_COLLECTION = "knowledge_chunks"    # manual sections + voice-note transcripts
IMAGE_COLLECTION = "equipment_images"   # reference photos, several per model

TEXT_MODEL = "Snowflake/snowflake-arctic-embed-s"  # US (Snowflake), 384-dim, Apache-2.0
TEXT_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
SIGLIP_MODEL = "google/siglip-base-patch16-224"
CLIP_MODEL = "openai/clip-vit-base-patch32"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2"
# Rerankers whose raw output is a logit; we apply a sigmoid so scores are 0..1.
LOGIT_RERANKERS = {"cross-encoder/ms-marco-MiniLM-L6-v2"}

RRF_K = 60                 # standard RRF constant
CANDIDATES = 20            # per retriever, before fusion
RERANK_MIN_SCORE = 0.05    # drop chunks the reranker thinks are irrelevant (0..1)
EQUIP_MIN_CONF = 0.5       # below this the photo is not trusted as a filter
EQUIP_MIN_ZS = 0.1         # photo must also look like SOME type we service (SigLIP sigmoid prob)

torch.set_grad_enabled(False)


def _norm(x):
    x = np.asarray(x, dtype=np.float32)
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def _softmax(x):
    e = np.exp(x - x.max())
    return e / e.sum()


# ------------------------------------------------------------------ encoders
class TextEncoder:
    name = "arctic-embed-s (512 tok)"
    max_tokens = 512

    def __init__(self):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(resolve(TEXT_MODEL), device="cpu")
        self.tokenizer = self.model.tokenizer

    def docs(self, texts):
        return _norm(self.model.encode(texts, batch_size=16))

    def queries(self, texts):
        return _norm(self.model.encode([TEXT_QUERY_PREFIX + t for t in texts]))


class HFDualEncoder:
    """CLIP or SigLIP via transformers. Text is truncated at the model's limit."""

    def __init__(self, model_id):
        from transformers import AutoModel, AutoProcessor
        self.model = AutoModel.from_pretrained(resolve(model_id)).eval()
        self.processor = AutoProcessor.from_pretrained(resolve(model_id))
        self.tokenizer = self.processor.tokenizer
        self.is_siglip = "siglip" in model_id
        self.max_tokens = 64 if self.is_siglip else 77
        self.name = f"{'SigLIP' if self.is_siglip else 'CLIP'} text ({self.max_tokens} tok)"

    @torch.no_grad()  # grad mode is per thread; web servers call this from worker threads
    def _text(self, texts):
        pad = "max_length" if self.is_siglip else True  # SigLIP was trained with max_length padding
        inp = self.tokenizer(texts, padding=pad, truncation=True, max_length=self.max_tokens, return_tensors="pt")
        out = self.model.get_text_features(**inp)
        return _norm(getattr(out, "pooler_output", out))

    docs = queries = _text

    @torch.no_grad()
    def images(self, imgs):
        inp = self.processor(images=imgs, return_tensors="pt")
        out = self.model.get_image_features(**inp)
        return _norm(getattr(out, "pooler_output", out))

    def zero_shot_logits(self, img_vecs, txt_vecs):
        """SigLIP's calibrated image-text logits (sigmoid gives a per-pair probability)."""
        scale = self.model.logit_scale.exp().item()
        bias = self.model.logit_bias.item() if hasattr(self.model, "logit_bias") else 0.0
        return img_vecs @ txt_vecs.T * scale + bias


@lru_cache
def get_encoder(kind):
    return {"text": TextEncoder, "siglip": lambda: HFDualEncoder(SIGLIP_MODEL),
            "clip": lambda: HFDualEncoder(CLIP_MODEL)}[kind]()


@lru_cache
def get_reranker(model_id=RERANKER_MODEL):
    from sentence_transformers import CrossEncoder
    return CrossEncoder(resolve(model_id), device="cpu")


# ------------------------------------------------------------------ data
def load_chunks():
    """All text-searchable items: manual sections and voice-note transcripts."""
    return [json.loads(l) for l in (DATA / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]


@lru_cache
def load_models():
    return {m["model_id"]: m for m in json.loads((DATA / "equipment_models.json").read_text(encoding="utf-8"))}


def load_images():
    manifest = json.loads((DATA / "images" / "manifest.json").read_text(encoding="utf-8"))
    for rec in manifest:
        rec["path"] = str(DATA / rec["file"])
    return manifest


def type_prompts(model):
    """Several zero-shot prompts per equipment type (prompt ensembling)."""
    from catalog import MODELS
    # hand-written catalog models carry image_queries there; products added from the UI carry their own
    queries = model.get("image_queries") or next((m["image_queries"] for m in MODELS if m["model_id"] == model["model_id"]), [])
    names = [model["type_name"].lower()] + [q.lower() for q in queries]
    return [f"a photo of a {n}" for n in dict.fromkeys(names)]


def chunk_text(c):
    return f"{c['title']}\n{c['text']}"


# ------------------------------------------------------------------ BM25
_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_STOP = set("a an the of to and or in on for is it at be with this that my i do does what how when why which from by as are was".split())


def bm25_tokens(text):
    """Keeps codes like 'sd-34' / 'cmp-sep-75' whole and also adds their parts."""
    out = []
    for tok in _TOKEN.findall(text.lower()):
        if tok in _STOP:
            continue
        out.append(tok)
        if "-" in tok:
            out += [p for p in tok.split("-") if p and p not in _STOP]
    return out


class BM25Index:
    def __init__(self, chunks):
        from rank_bm25 import BM25Okapi
        self.chunks = chunks
        self.bm25 = BM25Okapi([bm25_tokens(f"{chunk_text(c)} {c['model_id']} {c['type_name']}") for c in chunks])

    def search(self, query, k=CANDIDATES, model_id=None):
        scores = self.bm25.get_scores(bm25_tokens(query))
        order = [i for i in np.argsort(-scores) if scores[i] > 0 and (model_id is None or self.chunks[i]["model_id"] == model_id)]
        return [(self.chunks[i], float(scores[i])) for i in order[:k]]


# ------------------------------------------------------------------ index
def _recreate(client, name, dims):
    if client.collection_exists(name):
        client.delete_collection(name)
    client.create_collection(name, vectors_config={k: VectorParams(size=d, distance=Distance.COSINE) for k, d in dims.items()})


def build_index(path=INDEX_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    client = QdrantClient(path=str(path))
    chunks, images = load_chunks(), load_images()
    if client.collection_exists("manual_chunks"):  # old name
        client.delete_collection("manual_chunks")

    vecs = get_encoder("text").docs([chunk_text(c) for c in chunks])
    _recreate(client, TEXT_COLLECTION, {"text": vecs.shape[1]})
    client.upsert(TEXT_COLLECTION, [PointStruct(id=i, vector={"text": v.tolist()}, payload=c)
                                    for i, (c, v) in enumerate(zip(chunks, vecs))])

    sig = get_encoder("siglip")
    img_vecs = sig.images([Image.open(r["path"]).convert("RGB") for r in images])
    _recreate(client, IMAGE_COLLECTION, {"image": img_vecs.shape[1]})
    client.upsert(IMAGE_COLLECTION, [PointStruct(id=i, vector={"image": v.tolist()}, payload=r)
                                     for i, (r, v) in enumerate(zip(images, img_vecs))])
    return client


# ------------------------------------------------------------------ unified result items
def text_item(c, score):
    """One retrieved text item. modality tells the agent where it came from:
    'text' = written manual, 'audio_transcript' = technician voice note (via Whisper)."""
    item = {"id": c["chunk_id"], "modality": c.get("source_modality", "text"),
            "source_type": c.get("source_type", "manual"), "model_id": c["model_id"],
            "score": round(float(score), 4), "citation": c["chunk_id"], "title": c["title"], "content": c["text"]}
    if item["source_type"] == "voice_note":
        item["metadata"] = {k: c.get(k) for k in ("asset_id", "wo_id", "tech_id", "recorded_at", "audio_file",
                                                  "duration_s", "asr_model", "asr_confidence", "related_chunk")}
    else:
        item["metadata"] = {"section_type": c["section_type"], "source": c["source"]}
    return item


def image_item(r, score):
    return {"id": r["image_id"], "modality": "image", "source_type": "reference_photo", "model_id": r["model_id"],
            "score": round(float(score), 4), "citation": r["image_id"], "title": r["title"], "path": r["path"]}


# ------------------------------------------------------------------ retriever
class Retriever:
    def __init__(self, path=INDEX_PATH):
        import threading
        self.client = QdrantClient(path=str(path))
        self.lock = threading.Lock()  # serialises writes (ingestion) on the single local Qdrant client
        self.refresh()

    def refresh(self):
        """Reload everything derived from the data files / index (call after adding knowledge)."""
        load_models.cache_clear()
        self.chunks = load_chunks()
        self.bm25 = BM25Index(self.chunks)
        self.models = load_models()
        self.image_recs = [p.payload for p in self.client.scroll(IMAGE_COLLECTION, limit=10000)[0]]
        images_by_model = {}
        for r in sorted(self.image_recs, key=lambda r: r["image_id"]):
            images_by_model.setdefault(r["model_id"], []).append(r)
        self.images_by_model = images_by_model
        sig = get_encoder("siglip")
        self.model_ids = list(self.models)
        self.prompts = {mid: sig.queries(type_prompts(self.models[mid])) for mid in self.model_ids}

    def close(self):
        self.client.close()

    # --- step 1: what equipment is in the photo?
    def identify_equipment(self, image):
        sig = get_encoder("siglip")
        v = sig.images([image])[0]
        hits = self.client.query_points(IMAGE_COLLECTION, query=v.tolist(), using="image",
                                        limit=len(self.image_recs)).points
        img_sim = {}
        for p in hits:  # best-matching reference photo per model
            img_sim[p.payload["model_id"]] = max(img_sim.get(p.payload["model_id"], -1.0), p.score)
        # zero-shot: average SigLIP logit over each type's prompt ensemble
        zs = np.array([sig.zero_shot_logits(v[None], self.prompts[m])[0].mean() for m in self.model_ids])
        ref = np.array([img_sim.get(m, 0.0) for m in self.model_ids])
        prob = 0.5 * _softmax(zs) + 0.5 * _softmax(ref / 0.05)
        # absolute evidence: does the photo look like ANY of our equipment types?
        best_zs_prob = float(1 / (1 + np.exp(-zs.max())))
        order = np.argsort(-prob)
        best = self.model_ids[order[0]]
        conf = float(prob[order[0]])
        recognised = conf >= EQUIP_MIN_CONF and best_zs_prob >= EQUIP_MIN_ZS
        return {"model_id": best if recognised else None, "best_guess": best, "confidence": round(conf, 3),
                "zero_shot_prob": round(best_zs_prob, 4), "needs_confirmation": not recognised,
                "ranking": [(self.model_ids[i], round(float(prob[i]), 3)) for i in order],
                "image_hits": [(p.payload, p.score) for p in hits]}

    # --- step 2: candidates
    def dense(self, query, k=CANDIDATES, model_id=None):
        qv = get_encoder("text").queries([query])[0]
        flt = Filter(must=[FieldCondition(key="model_id", match=MatchValue(value=model_id))]) if model_id else None
        res = self.client.query_points(TEXT_COLLECTION, query=qv.tolist(), using="text", limit=k, query_filter=flt).points
        return [(p.payload, p.score) for p in res]

    def sparse(self, query, k=CANDIDATES, model_id=None):
        return self.bm25.search(query, k=k, model_id=model_id)

    @staticmethod
    def rrf(*ranked_lists, k=RRF_K):
        scores, by_id = {}, {}
        for lst in ranked_lists:
            for rank, (c, _) in enumerate(lst):
                scores[c["chunk_id"]] = scores.get(c["chunk_id"], 0) + 1 / (k + rank + 1)
                by_id[c["chunk_id"]] = c
        return [(by_id[i], s) for i, s in sorted(scores.items(), key=lambda x: -x[1])]

    # --- step 3: rerank
    @staticmethod
    def rerank(query, cands, model_id=RERANKER_MODEL):
        if not cands:
            return []
        scores = np.asarray(get_reranker(model_id).predict([(query, chunk_text(c)) for c, _ in cands], batch_size=16))
        if model_id in LOGIT_RERANKERS:
            scores = 1 / (1 + np.exp(-scores))
        return sorted([(c, float(s)) for (c, _), s in zip(cands, scores)], key=lambda x: -x[1])

    def search_chunks(self, query, k=5, model_id=None, mode="hybrid_rerank", reranker=RERANKER_MODEL):
        if mode == "dense":
            return self.dense(query, k, model_id)
        if mode == "bm25":
            return self.sparse(query, k, model_id)
        if mode == "dense_rerank":
            return self.rerank(query, self.dense(query, CANDIDATES, model_id), reranker)[:k]
        fused = self.rrf(self.dense(query, CANDIDATES, model_id), self.sparse(query, CANDIDATES, model_id))
        if mode == "hybrid":
            return fused[:k]
        return self.rerank(query, fused[:CANDIDATES], reranker)[:k]

    # --- the one entry point the app / agent calls
    def retrieve(self, text=None, image=None, k=5, mode="hybrid_rerank", min_score=RERANK_MIN_SCORE):
        """text : typed text and/or the Whisper transcript of what the technician said
        image: the technician's photo
        Returns equipment (photo identification), chunks [(payload, score)] (manuals
        and voice notes), images (reference photos), and results: all evidence as
        one list of tagged items for the agent."""
        if text is None and image is None:
            raise ValueError("need text, image or both")
        equipment = self.identify_equipment(image) if image is not None else None
        model_id = equipment["model_id"] if equipment else None

        if text:
            # The model_id filter already scopes the search to the photographed unit.
            # (Prefixing the type name to the query made the reranker favour the
            # overview section, so the text is passed through unchanged.)
            chunks = self.search_chunks(text, k=k, model_id=model_id, mode=mode)
            # Threshold only when unfiltered: with a photo filter every candidate is
            # already the right equipment, so cutting only loses recall.
            if mode.endswith("rerank") and min_score and not model_id:
                kept = [c for c in chunks if c[1] >= min_score]
                chunks = kept or chunks[:1]
        elif model_id:  # photo only: the identified unit's core manual sections
            order = {"overview": 0, "pm": 1, "fault_code": 2, "symptom": 3, "parts": 4, "safety": 5}
            chunks = sorted([(c, 1.0) for c in self.chunks if c["model_id"] == model_id and c["source_type"] == "manual"],
                            key=lambda x: order[x[0]["section_type"]])[:k]
        else:
            chunks = []

        votes = {}  # which equipment does the text evidence point to?
        for c, s in chunks:
            votes[c["model_id"]] = votes.get(c["model_id"], 0) + max(s, 1e-6)
        text_model = max(votes, key=votes.get) if votes else None
        if model_id:  # confident photo
            images = [(r, s) for r, s in equipment["image_hits"] if r["model_id"] == model_id][:2]
        else:  # no photo, or photo not trusted: follow the text, else the photo's best guess
            img_model = text_model or (equipment["best_guess"] if equipment else None)
            hit_score = {r["image_id"]: s for r, s in equipment["image_hits"]} if equipment else {}
            images = [(r, hit_score.get(r["image_id"], 0.0)) for r in self.images_by_model.get(img_model, [])[:2]]

        results = [text_item(c, s) for c, s in chunks] + [image_item(r, s) for r, s in images]
        return {"equipment": equipment, "chunks": chunks, "images": [r for r, _ in images], "results": results}
