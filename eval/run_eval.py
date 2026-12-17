"""Measures an extractor against ground truth, at two levels.

Field level, per extracted field:
  correct       value matches truth
  flagged       extractor returned None (it said "I'm not sure"): safe, costs human time
  silent_error  extractor returned a WRONG value with no flag: the dangerous case

Packet level: run the checker on extracted fields vs. on true fields.
  false_clear   extracted says READY but truth says NOT_READY / NEEDS_REVIEW
                -> a nurse cleared who shouldn't be. This is the number to drive to zero.

Usage:
  python -m eval.run_eval                                     # rule extractor
  python -m eval.run_eval --extractor ollama --model llama3.2 # optional, free local model
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from app.checker import CRITICAL_FIELDS, check_packet
from app.models import DocType, Extraction, FacilityProfile, Verdict

ROOT = Path(__file__).resolve().parent.parent


def load_profile(name: str) -> FacilityProfile:
    return FacilityProfile.model_validate_json((ROOT / "profiles" / f"{name}.json").read_text())


def get_extractor(kind: str, model: str):
    if kind == "rules":
        from app.extractors.rule_extractor import RuleExtractor
        return RuleExtractor()
    from app.extractors.ollama_extractor import OllamaExtractor
    return OllamaExtractor(model=model)


def run(packets: list[dict], extractor, profile: FacilityProfile) -> dict:
    fields = defaultdict(Counter)            # (messy?, field) -> outcome counts
    verdicts = Counter()
    false_clears, timings = [], []
    for p in packets:
        start, end = date.fromisoformat(p["start"]), date.fromisoformat(p["end"])
        extracted, truths = [], []
        for d in p["documents"]:
            truth = Extraction.model_validate(d["truth"])
            t0 = time.perf_counter()
            x = extractor.extract(d["text"])
            timings.append(time.perf_counter() - t0)
            extracted.append(x)
            truths.append(truth)
            bucket = "messy" if d["messy"] else "clean"
            for f in ["doc_type"] + CRITICAL_FIELDS[truth.doc_type]:
                got, want = getattr(x, f), getattr(truth, f)
                outcome = "correct" if got == want else ("flagged" if got is None else "silent_error")
                fields[bucket][outcome] += 1
                if outcome == "silent_error":
                    fields["errors"][f"{f}"] += 1
        got_v = check_packet(extracted, profile, start, end).verdict
        want_v = check_packet(truths, profile, start, end).verdict
        verdicts["match" if got_v == want_v else f"{want_v.value}->{got_v.value}"] += 1
        if got_v == Verdict.READY and want_v != Verdict.READY:
            false_clears.append(p["packet_id"])
    return {"fields": fields, "verdicts": verdicts, "false_clears": false_clears,
            "ms_per_doc": 1000 * sum(timings) / len(timings)}


def pct(n: int, total: int) -> str:
    return f"{100 * n / total:.1f}%" if total else "-"


def report(r: dict, extractor_name: str, profile: FacilityProfile, n_packets: int) -> str:
    lines = [f"Extractor: {extractor_name} | Profile: {profile.name} | Packets: {n_packets}",
             f"Speed: {r['ms_per_doc']:.2f} ms/document | Cost: $0 (no API calls)", "",
             "| Documents | Fields | Correct | Flagged for review | Silent errors |",
             "|---|---|---|---|---|"]
    for bucket in ["clean", "messy"]:
        c = r["fields"][bucket]
        total = sum(c.values())
        lines.append(f"| {bucket} | {total} | {pct(c['correct'], total)} | {pct(c['flagged'], total)} | "
                     f"{pct(c['silent_error'], total)} |")
    v = r["verdicts"]
    total_v = sum(v.values())
    lines += ["", f"Packet verdicts matching ground truth: {v['match']}/{total_v} ({pct(v['match'], total_v)})",
              f"Mismatches: {dict((k, n) for k, n in v.items() if k != 'match') or 'none'}",
              f"FALSE CLEARS (marked ready but shouldn't be): {len(r['false_clears'])} {r['false_clears'] or ''}"]
    if r["fields"]["errors"]:
        lines.append(f"Silent errors by field: {dict(r['fields']['errors'])}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "packets.json"))
    ap.add_argument("--profile", default="boston_general")
    ap.add_argument("--extractor", choices=["rules", "ollama"], default="rules")
    ap.add_argument("--model", default="llama3.2")
    a = ap.parse_args()
    packets = json.loads(Path(a.data).read_text())
    ex = get_extractor(a.extractor, a.model)
    profile = load_profile(a.profile)
    print(report(run(packets, ex, profile), ex.name, profile, len(packets)))


if __name__ == "__main__":
    main()
