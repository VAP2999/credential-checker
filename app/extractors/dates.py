"""Date parsing for messy documents. US conventions (MM/DD/YYYY) are assumed;
anything unparseable returns None so the caller flags it instead of guessing."""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime

FULL_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d-%b-%Y"]
MONTH_YEAR_FORMATS = ["%m/%Y", "%B %Y", "%b %Y"]


MIN_YEAR, MAX_YEAR = 1990, 2045  # anything outside is an OCR misread, not a real date


def _plausible(d: date) -> date | None:
    return d if MIN_YEAR <= d.year <= MAX_YEAR else None


def parse_date(raw: str | None) -> date | None:
    if not raw or "?" in raw:
        return None
    raw = re.sub(r"\s+", " ", raw.strip().rstrip(".,"))
    for fmt in FULL_FORMATS:
        try:
            return _plausible(datetime.strptime(raw, fmt).date())
        except ValueError:
            pass
    # Card-style "renew by 01/2028": treat as valid through the end of that month.
    for fmt in MONTH_YEAR_FORMATS:
        try:
            d = datetime.strptime(raw, fmt).date()
            return _plausible(d.replace(day=calendar.monthrange(d.year, d.month)[1]))
        except ValueError:
            pass
    return None
