"""Deterministic extractor for OCR'd credential documents. Free, fast and
auditable; the eval shows exactly where it breaks."""
from __future__ import annotations

import re

from app.checker import CRITICAL_FIELDS
from app.extractors.dates import parse_date
from app.models import DocType, Extraction, TBResult, TBType

STATES = {"massachusetts": "MA", "new hampshire": "NH", "new york": "NY", "rhode island": "RI",
          "connecticut": "CT", "california": "CA", "texas": "TX", "florida": "FL"}
ISSUERS = {"american heart association": "American Heart Association",
           "american red cross": "American Red Cross",
           "national safety council": "National Safety Council"}

LABELS = {
    "holder_name": r"(?:(?:(?:patient|card\s*holder|licensee|holder)\s+)?name|card\s*holder|holder|licensee|patient)",
    "license_number": r"(?:license\s*(?:no\.?|number|#)|lic\.?\s*#)",
    "issue_date": r"(?:issued?(?:\s*date)?|issue\s*date|date\s*issued)",
    "expiration_date": r"(?:expires?|expiration(?:\s*date)?|exp\.?|valid\s*(?:thru|through|until)|renew\s*by|recommended\s*renewal)",
    "test_date": r"(?:collection\s*date|date\s*(?:read|collected|of\s*test)|test\s*date)",
    "result": r"(?:result|interpretation)",
}


def _field(text: str, label: str) -> str | None:
    m = re.search(rf"^\s*{label}\s*[:\-]\s*(.+?)\s*$", text, re.IGNORECASE | re.MULTILINE)
    return m.group(1) if m else None


def _classify(t: str) -> DocType | None:
    hits = set()
    if re.search(r"registered\s+nurse|board\s+of\s+(registration\s+in\s+)?nursing", t, re.I):
        hits.add(DocType.RN_LICENSE)
    if re.search(r"basic\s+life\s+support|\bBLS\b", t):
        hits.add(DocType.BLS)
    if re.search(r"tubercul|quantiferon|\bIGRA\b|\bPPD\b|mantoux", t, re.I):
        hits.add(DocType.TB_TEST)
    return hits.pop() if len(hits) == 1 else None


class RuleExtractor:
    name = "rules"

    def extract(self, text: str) -> Extraction:
        x = Extraction(doc_type=_classify(text))
        ambiguous: list[str] = []
        if x.doc_type is None:
            return Extraction(ambiguous_fields=["doc_type"])

        name = _field(text, LABELS["holder_name"])
        x.holder_name = name if name and "?" not in name else None

        if x.doc_type == DocType.RN_LICENSE:
            num = _field(text, LABELS["license_number"])
            x.license_number = num.upper().replace(" ", "") if num and "?" not in num else None
            for full, code in STATES.items():
                if re.search(rf"\b{full}\b", text, re.I):
                    x.issuing_state = code
                    break
            x.issue_date = parse_date(_field(text, LABELS["issue_date"]))
            x.expiration_date = parse_date(_field(text, LABELS["expiration_date"]))

        elif x.doc_type == DocType.BLS:
            for key, canonical in ISSUERS.items():
                if key in text.lower():
                    x.issuer = canonical
                    break
            x.issue_date = parse_date(_field(text, LABELS["issue_date"]))
            x.expiration_date = parse_date(_field(text, LABELS["expiration_date"]))

        elif x.doc_type == DocType.TB_TEST:
            if re.search(r"quantiferon|\bIGRA\b|interferon", text, re.I):
                x.tb_type = TBType.IGRA
            elif re.search(r"tuberculin\s+skin|\bTST\b|\bPPD\b|mantoux", text, re.I):
                x.tb_type = TBType.SKIN
            x.test_date = parse_date(_field(text, LABELS["test_date"]))
            res = (_field(text, LABELS["result"]) or "").lower()
            pos, neg = "positive" in res, "negative" in res
            if pos != neg and "?" not in res:
                x.tb_result = TBResult.POSITIVE if pos else TBResult.NEGATIVE

        # Sanity check: an expiration before the issue date means OCR misread a
        # digit somewhere. Flag both rather than trust either.
        if x.issue_date and x.expiration_date and x.expiration_date <= x.issue_date:
            x.issue_date = x.expiration_date = None
            ambiguous.append("issue_date/expiration_date inconsistent")

        # Heuristic: a nursing license term shorter than ~6 months is implausible.
        if (x.doc_type == DocType.RN_LICENSE and x.issue_date and x.expiration_date
                and (x.expiration_date - x.issue_date).days < 180):
            x.issue_date = x.expiration_date = None
            ambiguous.append("license term implausibly short")

        # Cross-check: a BLS card is valid for two years (through the end of the
        # renewal month). If the dates disagree with that, one was misread.
        if (x.doc_type == DocType.BLS and x.issue_date and x.expiration_date
                and abs((x.expiration_date - x.issue_date).days - 745) > 45):
            x.issue_date = x.expiration_date = None
            ambiguous.append("bls dates fail two-year validity check")

        ambiguous += [f for f in CRITICAL_FIELDS[x.doc_type] if getattr(x, f) is None]
        x.ambiguous_fields = sorted(set(ambiguous))
        return x
