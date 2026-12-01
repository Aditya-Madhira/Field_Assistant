"""Generate the synthetic dataset for the field-service assistant POC.

Outputs (under data/):
  company.json, sites.json, technicians.json, issue_categories.json
  equipment_models.json   catalog with specs, fault codes, symptoms, parts
  assets.json             installed equipment instances at customer sites
  parts.json              parts inventory
  work_orders.json        historical work orders
  manuals/<model_id>.md   maintenance manual per model (human readable)
  voice_notes.json        technician voice notes (stored as Whisper-style transcripts)
  chunks.jsonl            everything text-searchable: manual sections + voice-note
                          transcripts, each tagged source_type / source_modality

Deterministic: seeded RNG, so re-running gives the same data.
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

from faker import Faker

from catalog import (COMPANY, GENERIC_SAFETY, ISSUE_CATEGORIES, MANUFACTURERS,
                     MODELS, PRIORITIES, SITE_FLEET, SITES, VOICE_NOTES)

SEED = 42
random.seed(SEED)
fake = Faker("en_US")
Faker.seed(SEED)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
(DATA / "manuals").mkdir(parents=True, exist_ok=True)
TODAY = date(2026, 11, 30)
MODEL_BY_ID = {m["model_id"]: m for m in MODELS}


def dump(name, obj):
    (DATA / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- catalog
catalog = []
for m in MODELS:
    catalog.append({
        "model_id": m["model_id"],
        "type": m["type"],
        "type_name": m["type_name"],
        "category": m["category"],
        "manufacturer": MANUFACTURERS[m["mfr"]]["name"],
        "model_name": m["model_name"],
        "specs": m["specs"],
        "pm_schedule": [{"interval": i, "task": t} for i, t in m["pm_tasks"]],
        "fault_codes": [{"code": c, "description": d, "likely_causes": lc, "action": a} for c, d, lc, a in m["fault_codes"]],
        "symptoms": [{"symptom": s, "issue_category": cat, "likely_causes": lc, "action": a} for s, cat, lc, a in m["symptoms"]],
        "parts": [p[0] for p in m["parts"]],
        "manual": f"manuals/{m['model_id']}.md",
    })

parts = []
for m in MODELS:
    for pn, desc, price in m["parts"]:
        parts.append({"part_number": pn, "description": desc, "fits_models": [m["model_id"]],
                      "unit_price_usd": price, "stock_on_hand": random.randint(0, 25),
                      "warehouse": random.choice(["Columbus-Main", "Pittsburgh-Satellite", "Louisville-Satellite"])})

# ---------------------------------------------------------------- technicians
skills_pool = sorted({m["category"] for m in MODELS})
certs_pool = ["EPA 608 Universal", "OSHA 30", "NFPA 70E", "Boiler Operator License", "Forklift Trainer", "Confined Space"]
technicians = []
for i in range(1, 5):
    technicians.append({
        "tech_id": f"T-{i:03d}",
        "name": fake.name(),
        "home_base": random.choice(["Columbus", "Pittsburgh", "Louisville"]),
        "skills": random.sample(skills_pool, k=random.randint(1, len(skills_pool))),
        "certifications": random.sample(certs_pool, k=random.randint(1, 3)),
        "years_experience": random.randint(1, 25),
        "role": "technician" if i > 2 else "lead_technician",
        "can_approve_work_orders": True,
    })
technicians.append({"tech_id": "SUP-001", "name": fake.name(), "home_base": "Columbus", "skills": skills_pool,
                    "certifications": certs_pool[:3], "years_experience": 22, "role": "supervisor", "can_approve_work_orders": True})

# ---------------------------------------------------------------- assets
assets = []
n = 0
for site in SITES:
    for model_id, count in SITE_FLEET[site["site_id"]].items():
        m = MODEL_BY_ID[model_id]
        for k in range(count):
            n += 1
            install = TODAY - timedelta(days=random.randint(200, 365 * 12))
            area = random.choice(["Mechanical Room A", "Mechanical Room B", "Roof", "Production Line 1", "Production Line 2",
                                  "Warehouse Floor", "Boiler House", "Yard", "Electrical Room", "Loading Dock"])
            if m["type"] == "rooftop_hvac":
                area = "Roof"
            elif m["type"] == "firetube_boiler":
                area = "Boiler House"
            status = random.choices(["operational", "degraded", "down", "decommissioned"], [0.78, 0.14, 0.05, 0.03])[0]
            assets.append({
                "asset_id": f"A-{n:04d}",
                "asset_tag": f"{site['site_id']}-{m['type'][:4].upper()}-{k + 1:02d}",
                "model_id": model_id,
                "type": m["type"],
                "type_name": m["type_name"],
                "manufacturer": MANUFACTURERS[m["mfr"]]["name"],
                "serial_number": f"{m['mfr']}{install.year % 100:02d}{random.randint(100000, 999999)}",
                "site_id": site["site_id"],
                "location": area,
                "install_date": install.isoformat(),
                "warranty_until": (install + timedelta(days=365 * random.choice([1, 2, 3, 5]))).isoformat(),
                "status": status,
                "criticality": random.choice(["high", "medium", "low"]) if site["industry"] != "Healthcare" else "high",
                "run_hours": random.randint(500, 60000),
                "last_pm_date": (TODAY - timedelta(days=random.randint(5, 200))).isoformat(),
                "qr_code": f"NFS-QR-{n:04d}",
            })

# ---------------------------------------------------------------- work orders
work_orders = []
techs_only = [t for t in technicians if t["role"] != "supervisor"]
issue_by_id = {c["id"]: c for c in ISSUE_CATEGORIES}
wo_n = 0
for asset in assets:
    m = MODEL_BY_ID[asset["model_id"]]
    for _ in range(random.randint(1, 2)):
        wo_n += 1
        opened = TODAY - timedelta(days=random.randint(3, 900))
        if m["fault_codes"] and random.random() < 0.45:
            code, desc, causes, action = random.choice(m["fault_codes"])
            cat = "FAULT_CODE"
            title = f"{code}: {desc}"
            report = f"Controller showing {code} ({desc.lower()}). " + random.choice(["Unit tripped overnight.", "Operator reset once, came back.", "Alarm on HMI at shift start."])
            cause = random.choice(causes)
            cite = f"{m['model_id']}#fault-{code}"
        else:
            sym, cat, causes, action = random.choice(m["symptoms"])
            title = sym
            report = sym + ". " + random.choice(["Noticed during walk-through.", "Reported by operator.", "Getting worse over the last week.", "Seen on morning inspection."])
            cause = random.choice(causes)
            cite = f"{m['model_id']}#symptom-{m['symptoms'].index(next(s for s in m['symptoms'] if s[0] == sym)) + 1}"
        prio = issue_by_id[cat]["default_priority"]
        if asset["criticality"] == "high" and prio in ("P3", "P4"):
            prio = "P2"
        tech = random.choice(techs_only)
        closed = opened + timedelta(hours=random.randint(2, PRIORITIES[prio]["response_hours"] + 48))
        is_open = (TODAY - opened).days < 10 and random.random() < 0.5
        used = random.sample([p[0] for p in m["parts"]], k=random.randint(0, 2))
        work_orders.append({
            "wo_id": f"WO-{opened.year}-{wo_n:05d}",
            "asset_id": asset["asset_id"],
            "site_id": asset["site_id"],
            "model_id": asset["model_id"],
            "title": title,
            "issue_category": cat,
            "priority": prio,
            "status": "open" if is_open else "closed",
            "reported_by": fake.name(),
            "problem_description": report,
            "root_cause": None if is_open else cause,
            "resolution": None if is_open else action,
            "parts_used": [] if is_open else used,
            "labor_hours": None if is_open else round(random.uniform(0.5, 8), 1),
            "assigned_tech": tech["tech_id"],
            "approved_by": None if is_open else tech["tech_id"],
            "opened_at": opened.isoformat(),
            "closed_at": None if is_open else closed.isoformat(),
            "citations": [cite],
        })

# ---------------------------------------------------------------- manuals + chunks
chunks = []


def add_chunk(m, section_id, title, text, section_type, extra=None):
    chunk = {
        "chunk_id": f"{m['model_id']}#{section_id}",
        "model_id": m["model_id"],
        "type": m["type"],
        "type_name": m["type_name"],
        "section_type": section_type,
        "title": f"{m['model_name']} – {title}",
        "text": text,
        "source": f"manuals/{m['model_id']}.md",
        "source_type": "manual",
        "source_modality": "text",
    }
    if extra:
        chunk.update(extra)
    chunks.append(chunk)


for m in MODELS:
    mfr = MANUFACTURERS[m["mfr"]]["name"]
    md = [f"# {m['model_name']} — Service & Maintenance Manual",
          f"_Manufacturer: {mfr} · Model ID: {m['model_id']} · Equipment type: {m['type_name']}_",
          "> Fictional manual generated for a demo. Do not use on real equipment.", ""]

    spec_lines = "\n".join(f"- **{k.replace('_', ' ')}**: {v}" for k, v in m["specs"].items())
    overview = f"The {m['model_name']} is a {m['type_name'].lower()} manufactured by {mfr}, used in {m['category'].lower()} applications.\n\n{spec_lines}"
    md += ["## 1. Overview & specifications", overview, ""]
    add_chunk(m, "overview", "Overview & specifications", overview, "overview")

    safety = "\n".join(f"- {s}" for s in GENERIC_SAFETY)
    md += ["## 2. Safety", safety, ""]
    add_chunk(m, "safety", "Safety", safety, "safety")

    pm = "\n".join(f"- **{i}**: {t}" for i, t in m["pm_tasks"])
    md += ["## 3. Preventive maintenance schedule", pm, ""]
    add_chunk(m, "pm", "Preventive maintenance schedule", pm, "pm")

    if m["fault_codes"]:
        md.append("## 4. Fault codes")
        for code, desc, causes, action in m["fault_codes"]:
            body = f"**Fault {code} – {desc}.**\n\nLikely causes: {'; '.join(causes)}.\n\nCorrective action: {action}"
            md += [f"### 4.{code} {desc}", body, ""]
            add_chunk(m, f"fault-{code}", f"Fault {code}: {desc}", body, "fault_code", {"fault_code": code})

    md.append("## 5. Troubleshooting by symptom")
    for i, (sym, cat, causes, action) in enumerate(m["symptoms"], 1):
        body = f"**Symptom: {sym}.** (Issue category: {issue_by_id[cat]['name']})\n\nLikely causes: {'; '.join(causes)}.\n\nCorrective action: {action}"
        md += [f"### 5.{i} {sym}", body, ""]
        add_chunk(m, f"symptom-{i}", f"Troubleshooting: {sym}", body, "symptom", {"issue_category": cat})

    part_lines = "\n".join(f"- `{pn}` — {d} (list ${p:,.2f})" for pn, d, p in m["parts"])
    md += ["## 6. Replacement parts", part_lines, ""]
    add_chunk(m, "parts", "Replacement parts", part_lines, "parts")

    (DATA / "manuals" / f"{m['model_id']}.md").write_text("\n".join(md), encoding="utf-8")

# ---------------------------------------------------------------- voice notes
voice_notes = []
for i, vn in enumerate(VOICE_NOTES, 1):
    m = MODEL_BY_ID[vn["model_id"]]
    asset = random.choice([a for a in assets if a["model_id"] == vn["model_id"]])
    wo = next((w for w in work_orders if w["asset_id"] == asset["asset_id"]), None)
    tech = random.choice(techs_only)
    note_id = f"VN-{i:03d}"
    rec = {
        "chunk_id": note_id,
        "note_id": note_id,
        "source_type": "voice_note",
        "source_modality": "audio_transcript",
        "model_id": m["model_id"],
        "type": m["type"],
        "type_name": m["type_name"],
        "section_type": "voice_note",
        "title": f"Voice note from {tech['name']} on {asset['asset_tag']} ({m['type_name']})",
        "text": vn["text"],
        "related_chunk": vn["related_chunk"],
        "asset_id": asset["asset_id"],
        "wo_id": wo["wo_id"] if wo else None,
        "tech_id": tech["tech_id"],
        "recorded_at": (TODAY - timedelta(days=random.randint(5, 300))).isoformat(),
        "audio_file": f"audio/{note_id}.m4a",
        "audio_included": False,
        "duration_s": vn["duration_s"],
        "asr_model": "whisper-small (simulated: transcript written by hand)",
        "asr_confidence": round(random.uniform(0.86, 0.97), 2),
        "language": "en",
        "source": f"voice_notes.json#{note_id}",
    }
    voice_notes.append(rec)
    if wo:
        wo.setdefault("voice_notes", []).append(note_id)

# ---------------------------------------------------------------- write
dump("company.json", COMPANY)
dump("sites.json", SITES)
dump("technicians.json", technicians)
dump("issue_categories.json", {"categories": ISSUE_CATEGORIES, "priorities": PRIORITIES})
dump("equipment_models.json", catalog)
dump("assets.json", assets)
dump("parts.json", parts)
dump("work_orders.json", work_orders)
dump("voice_notes.json", voice_notes)
with open(DATA / "chunks.jsonl", "w", encoding="utf-8") as f:
    for c in chunks + voice_notes:
        f.write(json.dumps(c, ensure_ascii=False) + "\n")

print(f"models={len(catalog)} sites={len(SITES)} techs={len(technicians)} assets={len(assets)} "
      f"parts={len(parts)} work_orders={len(work_orders)} manual_chunks={len(chunks)} voice_notes={len(voice_notes)}")
