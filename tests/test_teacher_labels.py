import pytest

from pii_pseudonymizer.baselines import GLINER2_LABELS
from pii_pseudonymizer.swiss import KINDS
from pii_pseudonymizer.teacher_labels import (
    GRETEL,
    LABELS,
    NEW_LABELS,
    OPENPII,
    POLICY31,
    SOURCE_TARGETS,
    SWISS,
    TARGETS,
    gliner_label,
    to_example,
)

# From the dataset cards (Label Taxonomy of OpenPII-1M, Distinct PII Types of Gretel).
OPENPII_TYPES = {
    "DATE", "GIVENNAME", "SURNAME", "EMAIL", "CITY", "TITLE", "TELEPHONENUM", "AGE", "STREET",
    "BUILDINGNUM", "ZIPCODE", "IDCARDNUM", "CREDITCARDNUMBER", "DRIVERLICENSENUM", "GENDER",
    "TAXNUM", "SEX", "SOCIALNUM", "PASSPORTNUM",
}  # fmt: skip
GRETEL_TYPES = {
    "account_pin", "api_key", "bank_routing_number", "bban", "company", "credit_card_number",
    "credit_card_security_code", "customer_id", "date", "date_of_birth", "date_time",
    "driver_license_number", "email", "employee_id", "first_name", "iban", "ipv4", "ipv6",
    "last_name", "local_latlng", "name", "passport_number", "password", "phone_number", "ssn",
    "street_address", "swift_bic_code", "time", "user_name",
}  # fmt: skip


def test_every_type_of_our_data_has_a_label():
    assert OPENPII_TYPES | {"TIME"} == set(OPENPII)
    assert GRETEL_TYPES == set(GRETEL)
    assert set(KINDS.values()) == set(SWISS)


def test_the_issue_labels_are_new():
    assert {"title", "age", "sex", "gender", "date"} <= NEW_LABELS


def test_a_label_is_new_exactly_when_the_card_lacks_it():
    assert NEW_LABELS == set(TARGETS) - set(GLINER2_LABELS)


def test_targets_are_sorted_and_distinct():
    assert TARGETS == sorted(set(LABELS.values()))


def test_policy31_keeps_target_order_and_omits_only_the_four_round2_prompts():
    removed = {"company", "time", "coordinates", "swift_bic_code"}
    assert len(POLICY31) == 31
    assert set(TARGETS) - set(POLICY31) == removed
    assert POLICY31 == [label for label in TARGETS if label not in removed]
    assert removed.isdisjoint(GLINER2_LABELS)


def test_a_swiss_value_gets_the_label_of_its_kind():
    # A BBAN replaced by a Swiss IBAN becomes an IBAN, so only bban changes label.
    for gold, swiss in KINDS.items():
        if gold != "bban":
            assert gliner_label(gold) == gliner_label(swiss)
    assert gliner_label("bban") == "bank_account" and gliner_label("IBAN") == "iban"


def test_an_unknown_label_is_an_error():
    with pytest.raises(KeyError):
        gliner_label("FAVOURITECOLOUR")


def test_to_example():
    text = "Dr Anna Muster, 42, Anna again, 079 123 45 67"
    entities = [
        {"start": 32, "end": 45, "label": "PHONE"},
        {"start": 3, "end": 7, "label": "GIVENNAME"},
        {"start": 8, "end": 14, "label": "SURNAME"},
        {"start": 0, "end": 2, "label": "TITLE"},
        {"start": 16, "end": 18, "label": "AGE"},
        {"start": 20, "end": 24, "label": "GIVENNAME"},
    ]
    example = to_example(text, entities, "openpii-1m-train")
    assert list(example) == SOURCE_TARGETS["openpii-1m-train"]
    assert example["first_name"] == ["Anna"]
    assert example["last_name"] == ["Muster"]
    assert example["title"] == ["Dr"]
    assert example["age"] == ["42"]
    assert example["phone_number"] == ["079 123 45 67"]
    assert sum(map(len, example.values())) == 5


def test_values_lose_their_outer_spaces():
    text = "Call 03432 84389  now"
    entities = [{"start": 5, "end": 17, "label": "TELEPHONENUM"}]
    example = to_example(text, entities, "openpii-1m-train")
    assert example["phone_number"] == ["03432 84389"]


def test_all_targets_recreates_v1_negative_supervision():
    entities = [{"start": 0, "end": 4, "label": "GIVENNAME"}]
    fixed = to_example("Anna", entities, "openpii-1m-train")
    legacy = to_example("Anna", entities, "openpii-1m-train", supervision="all_targets")
    assert list(legacy) == TARGETS
    assert fixed["first_name"] == legacy["first_name"] == ["Anna"]
    assert "company" not in fixed
    assert legacy["company"] == legacy["time"] == []
    with pytest.raises(ValueError, match="unknown supervision"):
        to_example("Anna", entities, "openpii-1m-train", supervision="missing")


def test_gretel_row_omits_unannotated_labels():
    text = "Acme AG in Bern, IBAN CH93 0076 2011 6238 5295 7"
    entities = [
        {"start": 0, "end": 7, "label": "company"},
        {"start": 22, "end": 48, "label": "IBAN"},
    ]
    example = to_example(text, entities, "gretel-train")
    assert list(example) == SOURCE_TARGETS["gretel-train"]
    assert example["company"] == ["Acme AG"]
    assert example["iban"] == ["CH93 0076 2011 6238 5295 7"]
    for label in ("city", "postal_code", "title", "age", "sex", "gender", "building_number"):
        assert label not in example


def test_openpii_row_omits_unannotated_labels_unless_swiss_iban_injected():
    text = "Anna works at Acme AG, CH93 0076 2011 6238 5295 7"
    base = to_example(text, [{"start": 0, "end": 4, "label": "GIVENNAME"}], "openpii-1m-train")
    for label in ("iban", "company", "username", "account_id", "full_name"):
        assert label not in base

    entities = [
        {"start": 0, "end": 4, "label": "GIVENNAME"},
        {"start": 23, "end": 49, "label": "IBAN"},
    ]
    with_iban = to_example(text, entities, "openpii-1m-train")
    assert with_iban["iban"] == ["CH93 0076 2011 6238 5295 7"]
    for label in ("company", "username", "account_id", "full_name"):
        assert label not in with_iban


def test_openpii_row_omits_time():
    example = to_example(
        "(09:15) : Salut Anna",
        [{"start": 16, "end": 20, "label": "GIVENNAME"}],
        "openpii-1m-train",
    )
    assert "time" not in example
    assert len(example) == 19
    assert "time" in SOURCE_TARGETS["gretel-train"]
    assert gliner_label("TIME") == "time"


def test_to_example_rejects_unknown_source():
    with pytest.raises(ValueError, match="unknown source"):
        to_example("Anna", [], "other-source")
