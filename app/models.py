"""Types shared by extractors, the checker and the eval."""
from __future__ import annotations

import enum
from datetime import date

from pydantic import BaseModel, Field


class DocType(str, enum.Enum):
    RN_LICENSE = "rn_license"
    BLS = "bls"
    TB_TEST = "tb_test"


class TBType(str, enum.Enum):
    IGRA = "igra"        # blood test, e.g. QuantiFERON
    SKIN = "skin"        # tuberculin skin test (TST / PPD / Mantoux)


class TBResult(str, enum.Enum):
    NEGATIVE = "negative"
    POSITIVE = "positive"


class Extraction(BaseModel):
    """What an extractor read from ONE document. Any field it could not read
    confidently is None and listed in ambiguous_fields; it is never guessed."""

    doc_type: DocType | None = None
    holder_name: str | None = None
    license_number: str | None = None
    issuing_state: str | None = None
    issuer: str | None = None              # BLS issuing body
    issue_date: date | None = None         # BLS / license issue date
    expiration_date: date | None = None    # license / BLS
    test_date: date | None = None          # TB
    tb_type: TBType | None = None
    tb_result: TBResult | None = None
    ambiguous_fields: list[str] = Field(default_factory=list)


class FacilityProfile(BaseModel):
    """One facility's requirements. Real rules vary by facility, so they live
    in config (profiles/*.json), not in code."""

    name: str
    state: str
    accepted_license_states: list[str]
    accepted_bls_issuers: list[str]
    tb_max_age_days: int
    tb_accepted_types: list[TBType]
    expiring_soon_days: int = 30


class Severity(str, enum.Enum):
    BLOCKER = "blocker"      # cannot start
    REVIEW = "review"        # a human must decide
    WARNING = "warning"      # can start, but act soon


class Issue(BaseModel):
    code: str
    severity: Severity
    doc_type: DocType | None = None
    message: str


class Verdict(str, enum.Enum):
    READY = "ready"
    NEEDS_REVIEW = "needs_review"
    NOT_READY = "not_ready"


class PacketResult(BaseModel):
    verdict: Verdict
    issues: list[Issue]
