import json
from datetime import date
from unittest.mock import patch

from app.extractors.dates import parse_date
from app.extractors.ollama_extractor import OllamaExtractor
from app.extractors.rule_extractor import RuleExtractor
from app.models import DocType, TBResult, TBType

LICENSE = """MASSACHUSETTS BOARD OF NURSING (SYNTHETIC)
REGISTERED NURSE LICENSE
Licensee: Jane Doe
License Number: RN123456
Issue Date: Aug 09, 2025
Valid Through: 08/31/2027"""

BLS_CARD = """BASIC LIFE SUPPORT (BLS) PROVIDER CARD (SYNTHETIC)
Issued by: American Heart Association
Name: Jane Doe
Issued: 2026-01-10
Recommended Renewal: 01/2028"""

TB = """TUBERCULOSIS SCREENING REPORT (SYNTHETIC)
Test: Tuberculin Skin Test (Mantoux / PPD)
Patient Name: Jane Doe
Date Collected: March 2, 2027
Result: NEGATIVE (0 mm induration)"""


def test_dates_handle_mixed_formats_and_reject_garbage():
    assert parse_date("2027-03-01") == parse_date("03/01/2027") == parse_date("March 1, 2027") == date(2027, 3, 1)
    assert parse_date("01/2028") == date(2028, 1, 31)
    assert parse_date("03/16/2827") is None      # OCR misread year
    assert parse_date("11/??") is None


def test_license_extraction():
    x = RuleExtractor().extract(LICENSE)
    assert (x.doc_type, x.holder_name, x.issuing_state, x.license_number) == (DocType.RN_LICENSE, "Jane Doe", "MA", "RN123456")
    assert x.expiration_date == date(2027, 8, 31) and not x.ambiguous_fields


def test_bls_month_year_renewal():
    x = RuleExtractor().extract(BLS_CARD)
    assert x.doc_type == DocType.BLS and x.issuer == "American Heart Association"
    assert x.expiration_date == date(2028, 1, 31)


def test_tb_skin_test():
    x = RuleExtractor().extract(TB)
    assert (x.tb_type, x.tb_result, x.test_date) == (TBType.SKIN, TBResult.NEGATIVE, date(2027, 3, 2))


def test_smudged_value_is_flagged_not_guessed():
    x = RuleExtractor().extract(LICENSE.replace("08/31/2027", "08/3??"))
    assert x.expiration_date is None and "expiration_date" in x.ambiguous_fields


def test_inconsistent_bls_dates_are_flagged():
    # misread issue year: 2026 -> 2021 makes the card "valid" for 7 years
    x = RuleExtractor().extract(BLS_CARD.replace("2026-01-10", "2021-01-10"))
    assert x.expiration_date is None and x.ambiguous_fields


def test_ollama_output_is_schema_validated():
    good = json.dumps({"doc_type": "bls", "holder_name": "Jane Doe", "issuer": "American Heart Association",
                       "expiration_date": "2028-01-31"})
    with patch.object(OllamaExtractor, "_call", return_value=good):
        x = OllamaExtractor().extract(BLS_CARD)
    assert x.doc_type == DocType.BLS and x.expiration_date == date(2028, 1, 31)

    with patch.object(OllamaExtractor, "_call", return_value='{"doc_type": "passport"}'):
        assert OllamaExtractor().extract(BLS_CARD).ambiguous_fields == ["unparseable_model_output"]
