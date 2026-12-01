"""Speech -> text for technician voice input (OpenAI Whisper run locally with faster-whisper; no cloud call).

1. Whisper is primed with our vocabulary (fault codes, model ids, part numbers)
   so it is more likely to spell them right.
2. A cleanup pass turns spoken codes back into the real ones, e.g.
   "e zero one" -> "E01", "SD 34" -> "SD-34". It only replaces when the result
   is a code that actually exists, so normal words are never touched.
The technician sees and can edit the transcript before it is used.
"""
import json
import os
import re
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small.en")  # tiny.en/base.en/small.en/medium.en
DIGITS = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
          "six": "6", "seven": "7", "eight": "8", "nine": "9"}


@lru_cache
def vocabulary():
    models = json.loads((ROOT / "data" / "equipment_models.json").read_text(encoding="utf-8"))
    codes = [f["code"] for m in models for f in m["fault_codes"]]
    parts = [p for m in models for p in m["parts"]]
    names = [m["model_id"] for m in models] + [m["type_name"] for m in models]
    return codes, parts, names


def _canon(s):
    return re.sub(r"[\s\-]", "", s).upper()


def normalize_codes(text):
    codes, parts, _ = vocabulary()
    known = {_canon(c): c for c in codes + parts}
    num = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine|\d+)"
    pattern = re.compile(rf"\b([A-Za-z]{{1,4}})[\s\-]*((?:{num})(?:[\s\-]+{num})*)\b", re.IGNORECASE)

    def repl(m):
        digits = "".join(DIGITS.get(t.lower(), t) for t in re.split(r"[\s\-]+", m.group(2)))
        cand = _canon(m.group(1) + digits)
        return known.get(cand, m.group(0))

    return pattern.sub(repl, text)


@lru_cache
def _whisper():
    from faster_whisper import WhisperModel
    from local_models import resolve  # small.en ships in models/; other sizes download once
    return WhisperModel(resolve(WHISPER_MODEL), device="cpu", compute_type="int8")


def transcribe(audio_bytes, filename="voice.wav"):
    import io
    codes, parts, names = vocabulary()
    prompt = "Field service voice note. Equipment: " + ", ".join(names) + ". Fault codes: " + ", ".join(codes) +              ". Part numbers: " + ", ".join(parts) + "."
    segs, _ = _whisper().transcribe(io.BytesIO(audio_bytes), language="en", temperature=0.0,
                                    initial_prompt=prompt[:850], vad_filter=True)
    raw = " ".join(s.text.strip() for s in segs).strip()
    return {"raw": raw, "text": normalize_codes(raw), "model": f"faster-whisper {WHISPER_MODEL} (local)"}


if __name__ == "__main__":
    for t in ["the compressor threw e zero one again", "generator shows SD 34", "need a CMP SEP 75 and it says I G N 3",
              "replace the seal kit, one more thing"]:
        print(f"{t!r} -> {normalize_codes(t)!r}")
