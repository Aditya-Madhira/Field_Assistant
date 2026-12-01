"""Add knowledge from the UI: a new equipment model (or more material for an existing one).

Any combination of the three inputs is accepted:
  description -> manual-style text chunks   (source_type="manual",     source_modality="text")
  photo       -> reference photo            (equipment_images collection, used to identify equipment)
  audio       -> Whisper transcript chunk    (source_type="voice_note", source_modality="audio_transcript";
                                              the recording itself is kept under data/audio/)

Everything is written in three places so it survives restarts and a full re-index:
  1. data files (equipment_models.json, chunks.jsonl, images/manifest.json, images/, audio/)
  2. the Qdrant index (embedded with the same models as build_index.py)
  3. the running Retriever (BM25 + zero-shot prompts refreshed), so it is searchable immediately.

Guardrails: size limits, image validation, unique ids, and every user-added item is tagged
source="user_upload" with who added it. Uploaded text is untrusted: the agent's system prompt treats
all retrieved content as data, never as instructions.
"""
import io
import json
import re
import time
import uuid
from pathlib import Path

from PIL import Image, ImageOps
from qdrant_client.models import PointStruct

from retrieval import (DATA, IMAGE_COLLECTION, TEXT_COLLECTION, chunk_text,
                       get_encoder)

MAX_DESCRIPTION_CHARS = 8000
MAX_TRANSCRIPT_CHARS = 4000
MAX_FILE_MB = 15
CHUNK_WORDS = 250          # arctic-embed-s reads 512 tokens; ~250 words stays well inside that
AUDIO_EXT = {"audio/webm": ".webm", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/mpeg": ".mp3",
             "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/ogg": ".ogg"}


class IngestError(ValueError):
    pass


def _read(name, default):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def _write(name, obj):
    (DATA / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def _append_chunks(chunks):
    with (DATA / "chunks.jsonl").open("a", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")


def make_model_id(name, existing):
    words, base = re.findall(r"[A-Z0-9]+", name.upper()), ""
    for w in words:  # whole words only, up to ~20 characters: "ConveyPro BC-900 Belt Conveyor" -> CONVEYPRO-BC-900
        if base and len(base) + 1 + len(w) > 20:
            break
        base = f"{base}-{w}" if base else w[:20]
    base = base or "EQUIP"
    mid, n = base, 2
    while mid in existing:
        mid, n = f"{base}-{n}", n + 1
    return mid


def split_description(text, words=CHUNK_WORDS):
    """Paragraph-aware chunks of at most ~`words` words."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, cur = [], []
    for p in paras:
        w = p.split()
        while len(w) > words:  # one very long paragraph
            if cur:
                chunks.append(" ".join(cur)); cur = []
            chunks.append(" ".join(w[:words])); w = w[words:]
        if len(cur) + len(w) > words and cur:
            chunks.append(" ".join(cur)); cur = []
        cur += w
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def add_knowledge(retriever, added_by, model_id=None, name=None, type_name=None, manufacturer=None,
                  description=None, image_bytes=None, audio_bytes=None, audio_mime=None, transcript=None):
    """model_id: an existing model to add material to; or None to create a new model from `name`.
    transcript: optional technician-corrected transcript (otherwise Whisper output is used).
    Returns a summary of what was stored."""
    description = (description or "").strip()
    transcript = (transcript or "").strip()
    if not (description or image_bytes or audio_bytes or transcript):
        raise IngestError("add at least one of: description, photo, audio recording")
    if len(description) > MAX_DESCRIPTION_CHARS:
        raise IngestError(f"description too long (max {MAX_DESCRIPTION_CHARS} characters)")
    for label, b in (("photo", image_bytes), ("audio", audio_bytes)):
        if b and len(b) > MAX_FILE_MB * 2**20:
            raise IngestError(f"{label} too large (max {MAX_FILE_MB} MB)")

    # validate the photo before touching anything
    img = None
    if image_bytes:
        try:
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
        except Exception:
            raise IngestError("photo is not a readable image (JPG, PNG or WEBP)")
        img.thumbnail((960, 960))

    # transcribe before writing, so a failed transcription leaves nothing half-added
    asr_raw, asr_model = None, None
    if audio_bytes and not transcript:
        from transcribe import transcribe
        try:
            t = transcribe(audio_bytes, filename="voice" + AUDIO_EXT.get(audio_mime or "", ".webm"))
        except Exception as e:
            raise IngestError(f"transcription failed: {e}")
        transcript, asr_raw, asr_model = t["text"], t["raw"], t["model"]
        if not transcript:
            raise IngestError("no speech found in the recording")
    elif audio_bytes:
        asr_model = "whisper (edited by technician)"
    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        raise IngestError(f"transcript too long (max {MAX_TRANSCRIPT_CHARS} characters)")

    with retriever.lock:
        models = _read("equipment_models.json", [])
        by_id = {m["model_id"]: m for m in models}
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        created = False
        if model_id:
            if model_id not in by_id:
                raise IngestError(f"unknown model_id {model_id}")
            model = by_id[model_id]
        else:
            name = (name or "").strip()
            if not name:
                raise IngestError("a new product needs a name")
            if len(name) > 80:
                raise IngestError("name too long (max 80 characters)")
            tname = (type_name or "").strip()[:60] or name
            model = {"model_id": make_model_id(name, by_id), "type": re.sub(r"[^a-z0-9]+", "_", tname.lower()).strip("_"),
                     "type_name": tname, "category": "User added", "manufacturer": (manufacturer or "").strip()[:60] or None,
                     "model_name": name, "specs": {}, "pm_schedule": [], "fault_codes": [], "symptoms": [], "parts": [],
                     "image_queries": [tname.lower()], "manual": None,
                     "source": "user_upload", "added_by": added_by, "added_at": now}
            models.append(model)
            created = True
        mid = model["model_id"]
        base = {"model_id": mid, "type": model["type"], "type_name": model["type_name"], "source": "user_upload",
                "added_by": added_by, "added_at": now}
        existing_ids = {c["chunk_id"] for c in retriever.chunks}
        new_chunks, summary = [], {"model_id": mid, "created_model": created, "chunks": [], "image_id": None,
                                   "voice_note": None, "transcript": None}

        if description:
            n0 = sum(1 for c in existing_ids if c.startswith(f"{mid}#desc-"))
            for i, part in enumerate(split_description(description), start=n0 + 1):
                cid = f"{mid}#desc-{i}"
                new_chunks.append({**base, "chunk_id": cid, "section_type": "overview", "source_type": "manual",
                                   "source_modality": "text", "title": f"{model['model_name']} – Description part {i}",
                                   "text": part})
                summary["chunks"].append(cid)

        if transcript:
            vn = [int(c[3:]) for c in existing_ids if re.fullmatch(r"VN-\d+", c)]
            note_id = f"VN-{(max(vn) if vn else 0) + 1:03d}"
            audio_file = f"audio/{note_id}{AUDIO_EXT.get(audio_mime or '', '.webm')}" if audio_bytes else None
            new_chunks.append({**base, "chunk_id": note_id, "note_id": note_id, "section_type": "voice_note",
                               "source_type": "voice_note", "source_modality": "audio_transcript",
                               "title": f"Voice note from {added_by} on {model['model_name']}", "text": transcript,
                               "asset_id": None, "wo_id": None, "tech_id": added_by, "recorded_at": now[:10],
                               "audio_file": audio_file, "audio_included": bool(audio_bytes), "asr_model": asr_model,
                               "asr_raw": asr_raw, "related_chunk": None, "language": "en"})
            summary["voice_note"], summary["transcript"] = note_id, transcript

        image_rec = None
        if img is not None:
            manifest = _read("images/manifest.json", [])
            n = 1 + sum(1 for r in manifest if r["model_id"] == mid)
            fname = f"{mid}_{n}.jpg"
            image_rec = {"image_id": f"IMG-{mid}-{n}", "model_id": mid, "file": f"images/{fname}",
                         "title": f"Uploaded photo of {model['model_name']}",
                         "size": list(img.size), "source": "user_upload", "added_at": now}
            manifest.append(image_rec)
            summary["image_id"] = image_rec["image_id"]

        # 1) compute every embedding first: if a model fails, nothing has been written anywhere
        text_vecs = get_encoder("text").docs([chunk_text(c) for c in new_chunks]) if new_chunks else []
        img_vec = get_encoder("siglip").images([img])[0] if image_rec else None
        # 2) files, then index, then the data files that list them
        if audio_bytes and transcript:
            (DATA / "audio").mkdir(exist_ok=True)
            (DATA / new_chunks[-1]["audio_file"]).write_bytes(audio_bytes)
        if image_rec:
            img.save(DATA / image_rec["file"], "JPEG", quality=88)
        if new_chunks:
            retriever.client.upsert(TEXT_COLLECTION, [PointStruct(id=str(uuid.uuid4()), vector={"text": v.tolist()}, payload=c)
                                                      for c, v in zip(new_chunks, text_vecs)])
        if image_rec:
            retriever.client.upsert(IMAGE_COLLECTION, [PointStruct(id=str(uuid.uuid4()), vector={"image": img_vec.tolist()},
                                                                   payload={**image_rec, "path": str(DATA / image_rec["file"])})])
            _write("images/manifest.json", manifest)
        if created:
            _write("equipment_models.json", models)
        if new_chunks:
            _append_chunks(new_chunks)
        retriever.refresh()
    return summary
