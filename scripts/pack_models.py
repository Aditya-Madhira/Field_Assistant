"""Copy the models this project uses from the local Hugging Face cache into models/,
splitting large weight files into <50 MB parts so they can live in a normal git repo.

Only needed by the maintainer. Users get the parts with the repo; scripts/local_models.py
joins them back together the first time a model is loaded.
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "models"
CACHE = Path.home() / ".cache" / "huggingface" / "hub"
PART = 45 * 1024 * 1024
SKIP = {"README.md", ".gitattributes"}

MODELS = {  # HF cache folder -> folder in models/
    "models--Snowflake--snowflake-arctic-embed-s": "snowflake-arctic-embed-s",
    "models--google--siglip-base-patch16-224": "siglip-base-patch16-224",
    "models--cross-encoder--ms-marco-MiniLM-L6-v2": "ms-marco-MiniLM-L6-v2",
    "models--Systran--faster-whisper-small.en": "faster-whisper-small.en",
}


def main():
    for cache_name, name in MODELS.items():
        snap = next((CACHE / cache_name / "snapshots").iterdir())
        dest = OUT / name
        shutil.rmtree(dest, ignore_errors=True)
        for src in snap.rglob("*"):
            if src.is_dir() or src.name in SKIP:
                continue
            rel = src.relative_to(snap)
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            data = src.read_bytes()
            if len(data) <= PART:
                (dest / rel).write_bytes(data)
                continue
            for i in range(0, len(data), PART):
                (dest / rel).with_name(f"{rel.name}.part{i // PART:03d}").write_bytes(data[i:i + PART])
        print(f"{name}: {sum(f.stat().st_size for f in dest.rglob('*') if f.is_file()) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
