"""Checks a few synthetic packets against two facility profiles and prints
the verdicts with reasons. Usage: python -m scripts.demo"""
import json
import time
from datetime import date
from pathlib import Path

from app.checker import check_packet
from app.extractors.rule_extractor import RuleExtractor
from eval.run_eval import load_profile

ROOT = Path(__file__).resolve().parent.parent
ICON = {"ready": "READY       ", "needs_review": "NEEDS REVIEW", "not_ready": "NOT READY   "}

packets = {p["packet_id"]: p for p in json.loads((ROOT / "data" / "packets.json").read_text())}
wanted = ["clean_ready", "bls_expires_during", "tb_skin", "name_variant", "messy_flag"]
picked = []
for p in packets.values():
    tag = p["problem"]
    if tag == "none":
        tag = "messy_flag" if any(d["messy"] and "??" in d["text"] for d in p["documents"]) else "clean_ready"
    if tag in wanted:
        wanted.remove(tag)
        picked.append(p)

ex = RuleExtractor()
for profile_name in ["boston_general", "strict_ma_hospital"]:
    profile = load_profile(profile_name)
    print(f"\n=== {profile.name}: TB within {profile.tb_max_age_days} days, "
          f"TB types {[t.value for t in profile.tb_accepted_types]} ===")
    for p in picked:
        time.sleep(0.6)
        docs = [ex.extract(d["text"]) for d in p["documents"]]
        r = check_packet(docs, profile, date.fromisoformat(p["start"]), date.fromisoformat(p["end"]))
        print(f"\n{p['packet_id']}  {ICON[r.verdict.value]}  (assignment {p['start']} to {p['end']})")
        for i in r.issues:
            print(f"    [{i.severity.value}] {i.code}: {i.message}")
