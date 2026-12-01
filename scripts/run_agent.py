"""Interactive demo.

  python scripts/run_agent.py --text "seal is leaking" --photo eval/test_photos/AQF-CP200_2.jpg
  python scripts/run_agent.py --voice "uh the compressor threw E01 again" --photo eval/test_photos/CMP-RS75_1.jpg

--voice takes the transcript text (in the app, Whisper produces it from the mic).
The agent drafts; you approve or reject in the terminal before anything is submitted.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from agent import FieldServiceAgent, submit_work_order  # noqa: E402
from retrieval import Retriever  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--text")
ap.add_argument("--voice", help="voice-note transcript")
ap.add_argument("--photo", action="append", default=[])
a = ap.parse_args()

photos = {f"photo_{i + 1}": p for i, p in enumerate(a.photo)}
R = Retriever()
trace = FieldServiceAgent(R).run(text=a.text, transcript=a.voice, photos=photos)
R.close()

print("\n=== agent ===\n" + (trace["final_message"] or ""))
if not trace["draft"]:
    print("\nNo draft produced.")
    sys.exit(1)
print("\n=== draft (pending approval) ===\n" + json.dumps(trace["draft"], indent=2))
if input("\nApprove and submit? [y/N] ").strip().lower() == "y":
    who = input("Your technician id: ").strip() or "T-001"
    wo = submit_work_order(trace["draft"], approved_by=who)
    print(f"Submitted as {wo['wo_id']} (data/submitted_work_orders.json)")
else:
    print("Not submitted.")
