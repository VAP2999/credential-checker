"""Synthetic credential packets with ground truth. NO real people or data.

Each packet = RN license + BLS card + TB result for one fictional nurse, plus
an assignment window. Some packets get real-world problems injected (expired
BLS, old TB test, wrong license state, name variant, positive TB, missing doc).
Each document is rendered as 'clean' or 'messy' OCR text: label variants,
mixed date formats, stray lines, damaged labels, smudged values, and
occasional digit misreads (the source of silent errors).

Usage: python -m data.generate --packets 60 --seed 7 --out data/packets.json
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import date, timedelta

FIRST = ["Maria", "James", "Aisha", "Daniel", "Priya", "Kevin", "Sofia", "Marcus", "Elena", "Tomas",
         "Grace", "Omar", "Hannah", "Luis", "Mei", "Andre", "Nadia", "Samuel", "Leah", "Victor"]
LAST = ["Alvarez", "Brooks", "Chen", "Dubois", "Evans", "Fischer", "Garcia", "Hughes", "Ibrahim",
        "Jensen", "Kowalski", "Lopez", "Morgan", "Nguyen", "Okafor", "Patel", "Quinn", "Reyes"]
STATE_NAMES = {"MA": "Massachusetts", "NH": "New Hampshire", "NY": "New York", "RI": "Rhode Island"}
DATE_FMTS = ["%Y-%m-%d", "%m/%d/%Y", "%B %d, %Y", "%b %d, %Y"]
LABEL_VARIANTS = {
    "name": ["Name", "Licensee", "Holder", "Patient Name"],
    "exp": ["Expires", "Expiration Date", "Valid Through", "Exp."],
    "issued": ["Issued", "Issue Date", "Date Issued"],
    "lic": ["License No", "License Number", "Lic. #"],
    "tbdate": ["Collection Date", "Date Collected", "Test Date"],
}
OCR_LABEL_DAMAGE = {"Expires": "Exp1res", "Expiration Date": "Expirati0n Date", "Name": "Nam e",
                    "Issued": "lssued", "Collection Date": "Col1ection Date"}


def _end_of_month(d: date) -> date:
    """BLS cards are valid through the end of their renewal month."""
    nxt = d.replace(day=28) + timedelta(days=4)
    return nxt - timedelta(days=nxt.day)


def _fmt(d: date, rng: random.Random, messy: bool) -> str:
    return d.strftime(rng.choice(DATE_FMTS) if messy else "%Y-%m-%d")


def _misread(s: str, rng: random.Random) -> str:
    """OCR digit confusion on a date string: 8->3, 7->1, 6->5, 0->8."""
    swaps = {"8": "3", "7": "1", "6": "5", "0": "8"}
    idx = [i for i, c in enumerate(s) if c in swaps]
    if not idx:
        return s
    i = rng.choice(idx)
    return s[:i] + swaps[s[i]] + s[i + 1:]


class Renderer:
    def __init__(self, rng: random.Random, messy: bool, p_smudge: float, p_misread: float, p_label_damage: float):
        self.rng, self.messy = rng, messy
        self.p_smudge, self.p_misread, self.p_label_damage = p_smudge, p_misread, p_label_damage

    def label(self, key: str) -> str:
        lab = self.rng.choice(LABEL_VARIANTS[key]) if self.messy else LABEL_VARIANTS[key][0]
        if self.messy and lab in OCR_LABEL_DAMAGE and self.rng.random() < self.p_label_damage:
            lab = OCR_LABEL_DAMAGE[lab]
        return lab

    def value(self, v: str, is_date: bool = False) -> str:
        if self.messy and self.rng.random() < self.p_smudge:
            return v[: max(1, len(v) // 3)] + "??"
        if self.messy and is_date and self.rng.random() < self.p_misread:
            return _misread(v, self.rng)
        return v

    def date(self, d: date) -> str:
        return self.value(_fmt(d, self.rng, self.messy), is_date=True)

    def noise(self) -> str:
        if not self.messy:
            return ""
        return self.rng.choice(["", "\nPage 1 of 1", "\n*** COPY ***", "\n  ~~ scanned ~~", "\nFax: (617) 555-0100"])


def make_packet(i: int, rng: random.Random, p_messy: float, **noise) -> dict:
    first, last = rng.choice(FIRST), rng.choice(LAST)
    name = f"{first} {last}"
    start = date(2027, 1, 4) + timedelta(days=rng.randint(0, 120))
    end = start + timedelta(weeks=13)

    truth = {
        "rn_license": {"doc_type": "rn_license", "holder_name": name, "license_number": f"RN{rng.randint(100000, 999999)}",
                       "issuing_state": "MA", "issue_date": start - timedelta(days=rng.randint(400, 1500))},
        "bls": {"doc_type": "bls", "holder_name": name, "issuer": "American Heart Association",
                "issue_date": start - timedelta(days=rng.randint(30, 600))},
        "tb_test": {"doc_type": "tb_test", "holder_name": name, "tb_type": "igra", "tb_result": "negative",
                    "test_date": start - timedelta(days=rng.randint(10, 80))},
    }
    truth["rn_license"]["expiration_date"] = start + timedelta(days=rng.randint(200, 900))
    truth["bls"]["expiration_date"] = _end_of_month(truth["bls"]["issue_date"] + timedelta(days=730))

    problem = rng.choices(["none", "bls_expired", "bls_expires_during", "tb_old", "tb_skin", "wrong_state",
                           "name_variant", "tb_positive", "missing_tb", "red_cross"],
                          weights=[40, 8, 8, 8, 6, 6, 8, 4, 6, 6])[0]
    if problem == "bls_expired":
        truth["bls"]["issue_date"] = start - timedelta(days=760)
        truth["bls"]["expiration_date"] = _end_of_month(start - timedelta(days=45))
    elif problem == "bls_expires_during":
        truth["bls"]["issue_date"] = start - timedelta(days=700)
        truth["bls"]["expiration_date"] = _end_of_month(start + timedelta(days=20))
    elif problem == "tb_old":
        truth["tb_test"]["test_date"] = start - timedelta(days=rng.randint(120, 400))
    elif problem == "tb_skin":
        truth["tb_test"]["tb_type"] = "skin"
    elif problem == "wrong_state":
        truth["rn_license"]["issuing_state"] = rng.choice(["NH", "NY", "RI"])
    elif problem == "name_variant":
        truth["bls"]["holder_name"] = f"{first} {rng.choice([l for l in LAST if l != last])}"
    elif problem == "tb_positive":
        truth["tb_test"]["tb_result"] = "positive"
    elif problem == "red_cross":
        truth["bls"]["issuer"] = "American Red Cross"
    if problem == "missing_tb":
        del truth["tb_test"]

    docs = []
    for kind, t in truth.items():
        r = Renderer(rng, rng.random() < p_messy, **noise)
        if kind == "rn_license":
            text = (f"{STATE_NAMES[t['issuing_state']].upper()} BOARD OF NURSING (SYNTHETIC)\n"
                    f"REGISTERED NURSE LICENSE\n{r.label('name')}: {r.value(t['holder_name'])}\n"
                    f"{r.label('lic')}: {t['license_number']}\n{r.label('issued')}: {r.date(t['issue_date'])}\n"
                    f"{r.label('exp')}: {r.date(t['expiration_date'])}{r.noise()}")
        elif kind == "bls":
            exp = (t["expiration_date"].strftime("%m/%Y") if r.messy and rng.random() < 0.4 else None)
            exp_line = f"Recommended Renewal: {r.value(exp, True)}" if exp else f"{r.label('exp')}: {r.date(t['expiration_date'])}"
            text = (f"BASIC LIFE SUPPORT (BLS) PROVIDER CARD (SYNTHETIC)\nIssued by: {t['issuer']}\n"
                    f"{r.label('name')}: {r.value(t['holder_name'])}\n{r.label('issued')}: {r.date(t['issue_date'])}\n"
                    f"{exp_line}{r.noise()}")
        else:
            test = "QuantiFERON-TB Gold Plus (IGRA)" if t["tb_type"] == "igra" else "Tuberculin Skin Test (Mantoux / PPD)"
            result = "NEGATIVE" if t["tb_result"] == "negative" else "POSITIVE"
            if t["tb_type"] == "skin":
                result += " (0 mm induration)" if t["tb_result"] == "negative" else " (15 mm induration)"
            text = (f"TUBERCULOSIS SCREENING REPORT (SYNTHETIC)\nTest: {test}\n"
                    f"{r.label('name')}: {r.value(t['holder_name'])}\n{r.label('tbdate')}: {r.date(t['test_date'])}\n"
                    f"Result: {r.value(result)}{r.noise()}")
        docs.append({"text": text, "messy": r.messy,
                     "truth": {k: (v.isoformat() if isinstance(v, date) else v) for k, v in t.items()}})

    return {"packet_id": f"PKT-{i:03d}", "problem": problem, "start": start.isoformat(),
            "end": end.isoformat(), "documents": docs}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packets", type=int, default=60)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--p-messy", type=float, default=0.5)
    ap.add_argument("--out", default="data/packets.json")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    packets = [make_packet(i, rng, a.p_messy, p_smudge=0.06, p_misread=0.05, p_label_damage=0.15)
               for i in range(a.packets)]
    with open(a.out, "w") as f:
        json.dump(packets, f, indent=1)
    n_docs = sum(len(p["documents"]) for p in packets)
    print(f"wrote {len(packets)} packets / {n_docs} documents to {a.out}")


if __name__ == "__main__":
    main()
