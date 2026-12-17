"""Checks one nurse's credential packet against a facility profile.

Verdict precedence: any BLOCKER -> not_ready; else any REVIEW -> needs_review;
else ready (warnings are reported but don't block).

Design rule: missing or unreadable information is never treated as passing.
An unreadable expiration date is a REVIEW issue, not a silent "probably fine".
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from app.models import (DocType, Extraction, FacilityProfile, Issue, PacketResult,
                        Severity, TBResult, Verdict)

B, R, W = Severity.BLOCKER, Severity.REVIEW, Severity.WARNING
CRITICAL_FIELDS = {
    DocType.RN_LICENSE: ["holder_name", "issuing_state", "expiration_date"],
    DocType.BLS: ["holder_name", "issuer", "expiration_date"],
    DocType.TB_TEST: ["holder_name", "test_date", "tb_type", "tb_result"],
}


def normalize_name(name: str) -> tuple[str, str]:
    """('jane', 'doe') from 'DOE, Jane A.' or 'Jane A. Doe'."""
    name = name.strip()
    if "," in name:
        last, first = [p.strip() for p in name.split(",", 1)]
    else:
        parts = name.split()
        first, last = parts[0], parts[-1]
    clean = lambda s: re.sub(r"[^a-z]", "", s.lower().split()[0]) if s else ""
    return clean(first), clean(last)


def check_packet(docs: list[Extraction], profile: FacilityProfile,
                 start: date, end: date) -> PacketResult:
    issues: list[Issue] = []
    by_type: dict[DocType, Extraction] = {}
    for d in docs:
        if d.doc_type is None:
            issues.append(Issue(code="UNKNOWN_DOCUMENT", severity=R,
                                message="a document could not be classified"))
        elif d.doc_type in by_type:
            issues.append(Issue(code="DUPLICATE_DOCUMENT", severity=R, doc_type=d.doc_type,
                                message=f"more than one {d.doc_type.value} document"))
        else:
            by_type[d.doc_type] = d

    for t in DocType:
        if t not in by_type:
            issues.append(Issue(code="MISSING", severity=B, doc_type=t,
                                message=f"no {t.value} document in packet"))

    for t, d in by_type.items():
        unreadable = [f for f in CRITICAL_FIELDS[t] if getattr(d, f) is None]
        if unreadable:
            issues.append(Issue(code="UNREADABLE", severity=R, doc_type=t,
                                message=f"could not read: {', '.join(unreadable)}"))

    def check_expiry(t: DocType, label: str) -> None:
        d = by_type.get(t)
        if not d or d.expiration_date is None:
            return
        if d.expiration_date < start:
            issues.append(Issue(code="EXPIRED", severity=B, doc_type=t,
                                message=f"{label} expired {d.expiration_date}"))
        elif d.expiration_date < end:
            issues.append(Issue(code="EXPIRES_DURING_ASSIGNMENT", severity=B, doc_type=t,
                                message=f"{label} expires {d.expiration_date}, before assignment ends {end}"))
        elif d.expiration_date < end + timedelta(days=profile.expiring_soon_days):
            issues.append(Issue(code="EXPIRING_SOON", severity=W, doc_type=t,
                                message=f"{label} expires {d.expiration_date}, soon after assignment ends"))

    check_expiry(DocType.RN_LICENSE, "RN license")
    check_expiry(DocType.BLS, "BLS")

    lic = by_type.get(DocType.RN_LICENSE)
    if lic and lic.issuing_state and lic.issuing_state not in profile.accepted_license_states:
        issues.append(Issue(code="LICENSE_STATE_NOT_ACCEPTED", severity=B, doc_type=DocType.RN_LICENSE,
                            message=f"license from {lic.issuing_state}; {profile.name} accepts "
                                    f"{', '.join(profile.accepted_license_states)}"))

    bls = by_type.get(DocType.BLS)
    if bls and bls.issuer and bls.issuer not in profile.accepted_bls_issuers:
        issues.append(Issue(code="BLS_ISSUER_NOT_ACCEPTED", severity=B, doc_type=DocType.BLS,
                            message=f"BLS from {bls.issuer} is not accepted"))

    tb = by_type.get(DocType.TB_TEST)
    if tb:
        if tb.test_date and (start - tb.test_date).days > profile.tb_max_age_days:
            issues.append(Issue(code="TB_TOO_OLD", severity=B, doc_type=DocType.TB_TEST,
                                message=f"TB test from {tb.test_date} is older than "
                                        f"{profile.tb_max_age_days} days at start"))
        if tb.tb_type and tb.tb_type not in profile.tb_accepted_types:
            issues.append(Issue(code="TB_TYPE_NOT_ACCEPTED", severity=B, doc_type=DocType.TB_TEST,
                                message=f"{tb.tb_type.value} TB test not accepted by {profile.name}"))
        if tb.tb_result == TBResult.POSITIVE:
            issues.append(Issue(code="TB_POSITIVE", severity=R, doc_type=DocType.TB_TEST,
                                message="positive TB result; follow-up documentation needed"))

    names = {t: normalize_name(d.holder_name) for t, d in by_type.items() if d.holder_name}
    if len(set(names.values())) > 1:
        # Could be a legal name change, so a human decides; not an automatic fail.
        issues.append(Issue(code="NAME_MISMATCH", severity=R,
                            message="names differ across documents: " +
                                    "; ".join(f"{t.value}={by_type[t].holder_name}" for t in names)))

    if any(i.severity == B for i in issues):
        verdict = Verdict.NOT_READY
    elif any(i.severity == R for i in issues):
        verdict = Verdict.NEEDS_REVIEW
    else:
        verdict = Verdict.READY
    return PacketResult(verdict=verdict, issues=issues)
