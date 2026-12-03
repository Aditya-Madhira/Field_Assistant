"""Models ship with the repo in models/ (large files split into .partNNN pieces).

resolve(model_id) returns the local folder when the model is bundled, joining any split
files on first use, so nothing is downloaded from the internet. Unknown ids are returned
unchanged and load the normal way.
"""
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
LOCAL = {
    "Snowflake/snowflake-arctic-embed-s": "snowflake-arctic-embed-s",
    "google/siglip-base-patch16-224": "siglip-base-patch16-224",
    "cross-encoder/ms-marco-MiniLM-L6-v2": "ms-marco-MiniLM-L6-v2",
    "small.en": "faster-whisper-small.en",  # faster-whisper model name
    "google/embeddinggemma-2": "embeddinggemma-2",
}


def _join_parts(folder):
    for first in folder.rglob("*.part000"):
        target = first.with_name(first.name[: -len(".part000")])
        parts = sorted(target.parent.glob(target.name + ".part[0-9][0-9][0-9]"))
        size = sum(p.stat().st_size for p in parts)
        if target.exists() and target.stat().st_size == size:
            continue
        tmp = target.with_name(target.name + ".tmp")
        with open(tmp, "wb") as out:
            for p in parts:
                out.write(p.read_bytes())
        tmp.replace(target)


def resolve(model_id):
    name = LOCAL.get(model_id)
    folder = MODELS_DIR / name if name else None
    if folder is None or not folder.is_dir():
        return model_id
    _join_parts(folder)
    return str(folder)
