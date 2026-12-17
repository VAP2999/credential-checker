from datetime import date

import pytest

from app.checker import check_packet, normalize_name
from app.models import DocType, Extraction, FacilityProfile, TBResult, TBType, Verdict

START, END = date(2027, 2, 1), date(2027, 5, 3)
PROFILE = FacilityProfile(name="Test", state="MA", accepted_license_states=["MA"],
                          accepted_bls_issuers=["American Heart Association"], tb_max_age_days=365,
                          tb_accepted_types=[TBType.IGRA, TBType.SKIN])


def packet(**overrides):
    lic = Extraction(doc_type=DocType.RN_LICENSE, holder_name="Jane Doe", issuing_state="MA",
                     expiration_date=date(2028, 6, 1))
    bls = Extraction(doc_type=DocType.BLS, holder_name="Jane Doe", issuer="American Heart Association",
                     expiration_date=date(2028, 1, 31))
    tb = Extraction(doc_type=DocType.TB_TEST, holder_name="Jane Doe", test_date=date(2027, 1, 10),
                    tb_type=TBType.IGRA, tb_result=TBResult.NEGATIVE)
    docs = {"lic": lic, "bls": bls, "tb": tb}
    for key, changes in overrides.items():
        if changes is None:
            del docs[key]
        else:
            docs[key] = docs[key].model_copy(update=changes)
    return list(docs.values())


def codes(result):
    return {i.code for i in result.issues}


def test_complete_valid_packet_is_ready():
    assert check_packet(packet(), PROFILE, START, END).verdict == Verdict.READY


@pytest.mark.parametrize("overrides,code", [
    ({"bls": {"expiration_date": date(2027, 1, 15)}}, "EXPIRED"),
    ({"bls": {"expiration_date": date(2027, 3, 31)}}, "EXPIRES_DURING_ASSIGNMENT"),
    ({"lic": {"issuing_state": "NY"}}, "LICENSE_STATE_NOT_ACCEPTED"),
    ({"bls": {"issuer": "American Red Cross"}}, "BLS_ISSUER_NOT_ACCEPTED"),
    ({"tb": {"test_date": date(2025, 12, 1)}}, "TB_TOO_OLD"),
    ({"tb": None}, "MISSING"),
])
def test_blockers_make_packet_not_ready(overrides, code):
    r = check_packet(packet(**overrides), PROFILE, START, END)
    assert r.verdict == Verdict.NOT_READY and code in codes(r)


def test_unreadable_field_needs_review_never_passes():
    r = check_packet(packet(bls={"expiration_date": None}), PROFILE, START, END)
    assert r.verdict == Verdict.NEEDS_REVIEW and "UNREADABLE" in codes(r)


def test_name_mismatch_goes_to_human_not_auto_fail():
    r = check_packet(packet(bls={"holder_name": "Jane Smith"}), PROFILE, START, END)
    assert r.verdict == Verdict.NEEDS_REVIEW and "NAME_MISMATCH" in codes(r)


def test_name_formats_are_normalized():
    assert normalize_name("DOE, Jane A.") == normalize_name("Jane A. Doe") == normalize_name("jane doe")


def test_positive_tb_needs_review():
    r = check_packet(packet(tb={"tb_result": TBResult.POSITIVE}), PROFILE, START, END)
    assert "TB_POSITIVE" in codes(r) and r.verdict == Verdict.NEEDS_REVIEW


def test_expiring_soon_is_a_warning_only():
    r = check_packet(packet(bls={"expiration_date": date(2027, 5, 20)}), PROFILE, START, END)
    assert r.verdict == Verdict.READY and "EXPIRING_SOON" in codes(r)


def test_strict_profile_rejects_skin_test():
    strict = PROFILE.model_copy(update={"tb_accepted_types": [TBType.IGRA]})
    r = check_packet(packet(tb={"tb_type": TBType.SKIN}), strict, START, END)
    assert "TB_TYPE_NOT_ACCEPTED" in codes(r)
