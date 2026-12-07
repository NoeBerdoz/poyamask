"""Apply the frozen union target-form rule on the two validation sets."""

import argparse
import json
import os
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path

from pii_pseudonymizer.baselines import (
    GLINER2_REVISION,
    GLINER2_WEIGHTS_SHA256,
    Gliner2Detector,
)
from pii_pseudonymizer.benchmark import set_thread_variables
from pii_pseudonymizer.candidate_report import (
    DEFAULT_DATASET,
    FORMATS,
    PUBLIC_DATASET,
    PUBLISHED,
    SWEEP,
    TEACHER,
    Counts,
    ModeScores,
    Result,
    ValidationSets,
    format_precision,
    format_recall,
    is_holdout_path,
    markdown_table,
    result_payload,
)
from pii_pseudonymizer.evaluate import _verified_model_sha256
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.teacher_labels import TARGETS
from pii_pseudonymizer.union_scores import (
    CandidateWindow,
    capture_scores,
    decode,
    fuse_window,
    mask_target,
    sparse_window,
    verify_member,
)

REFERENCE_THRESHOLD = 0.50
TEACHER_SHA256 = "5911bc56afd95c3884401550ceee1deb39cb8f088ddab598518a015b503bc65b"
GLINER2_VERSION = "2.1.0"
RECALL_BAND = Fraction(2, 933)
PUBLISHED_PRECISION = Fraction(18_931, 21_100)

# Label, comparison, exact floor.
FLOORS = (
    ("T2-val weighted strict recall", ">", Fraction(2441, 2799)),
    ("T2-val weighted character precision", ">=", Fraction(18173, 21949)),
    ("Public strict recall", ">=", Fraction(10393, 11450)),
    ("T2-val CSV strict recall", ">=", Fraction(421, 459) - Fraction(3, 100)),
    ("T2-val plain-text strict recall", ">=", Fraction(88, 102) - Fraction(3, 100)),
)


def failed_floors(row: Result) -> list[str]:
    t2 = row.model.t2
    actual = (
        t2.weighted.recall,
        t2.weighted.precision,
        row.model.public.recall,
        t2.by_format["csv"].recall,
        t2.by_format["txt"].recall,
    )
    return [
        name
        for (name, comparison, floor), value in zip(FLOORS, actual, strict=True)
        if value is None or value < floor or (comparison == ">" and value == floor)
    ]


@dataclass(frozen=True)
class Verdict:
    form: str | None
    threshold: float | None
    reason: str
    swept: bool = False


def choose(measure: Callable[[str, float], Result]) -> tuple[Verdict, list[Result]]:
    initial = [measure(form, REFERENCE_THRESHOLD) for form in ("M", "P")]
    examined = list(initial)
    qualifying = [row for row in examined if not failed_floors(row)]
    swept = not qualifying
    if swept:
        for threshold in SWEEP:
            if threshold != REFERENCE_THRESHOLD:
                examined.extend(measure(form, threshold) for form in ("M", "P"))
        qualifying = [row for row in examined if not failed_floors(row)]
        if not qualifying:
            return Verdict(
                "M", REFERENCE_THRESHOLD, "neither detector met all floors", True
            ), examined

    best_recall = max(row.model.t2.weighted.recall for row in qualifying)
    shortlist = [
        row for row in qualifying if best_recall - row.model.t2.weighted.recall <= RECALL_BAND
    ]
    winner = min(
        shortlist,
        key=lambda row: (
            -row.model.t2.weighted.precision,
            row.model.t2.lost,
            abs(Fraction(str(row.threshold)) - Fraction(1, 2)),
            row.name != "M",
            row.threshold,
        ),
    )
    return Verdict(winner.name, winner.threshold, "met all five floors", swept), examined


def metric_groups(mode: ModeScores) -> dict:
    t2 = mode.t2
    return {
        "T2-val pooled": t2.weighted,
        **t2.by_kind,
        **{FORMATS[key]: counts for key, counts in t2.by_format.items()},
        **t2.by_label_group,
        "Public": mode.public,
    }


def count_string(counts) -> str:
    fields = [counts.protected, counts.gold]
    if isinstance(counts, Counts):
        fields.extend((counts.correct_chars, counts.predicted_chars))
    return " ".join(map(str, fields))


# Round 2 exact counts in metric_groups order, then weighted losses against published-42.
# Each group lists protected/gold as two fields, followed by correct/predicted where available.
ROUND2_COUNTS = {
    (PUBLISHED, "model"): (
        "2441/3 933 37862/3 42200/3",
        "615 683 9402 10372",
        "596/3 250 9656/3 11084/3",
        "533/3 197 8132/3 8708/3",
        "644/3 241 11834/3 13385/3",
        "319/3 134 4711/3 5326/3",
        "260/3 106 4007/3 4493/3",
        "421/3 153 5227/3 6091/3",
        "88 102 1317 1399",
        "135 176",
        "2036/3 757",
        "5221 6870 61123 69763",
        "0",
    ),
    (PUBLISHED, "regex+model"): (
        "2564/3 933 39638/3 43976/3",
        "615 683 9402 10372",
        "719/3 250 11432/3 12860/3",
        "183 197 2790 2982",
        "221 241 4037 4554",
        "358/3 134 5278/3 5893/3",
        "100 106 1522 1684",
        "430/3 153 5362/3 6226/3",
        "88 102 1317 1399",
        "176 176",
        "2036/3 757",
        "5224 6870 61165 69815",
        "0",
    ),
    (TEACHER, "model"): (
        "792 933 36346/3 43898/3",
        "583 683 8795 10717",
        "209 250 9961/3 11747/3",
        "515/3 197 7643/3 8381/3",
        "650/3 241 11803/3 14104/3",
        "353/3 134 5056/3 6149/3",
        "277/3 106 4156/3 4918/3",
        "326/3 153 4184/3 6182/3",
        "85 102 1168 1388",
        "151 176",
        "641 757",
        "6564 6870 70208 73651",
        "337/3",
    ),
    (TEACHER, "regex+model"): (
        "817 933 37582/3 45620/3",
        "583 683 8795 10781",
        "234 250 11197/3 13277/3",
        "177 197 2639 2885",
        "221 241 12058/3 14845/3",
        "121 134 1737 6304/3",
        "98 106 1479 1733",
        "115 153 1485 2151",
        "85 102 1168 1388",
        "176 176",
        "641 757",
        "6564 6870 70208 73705",
        "301/3",
    ),
}


# Round 2 false-positive characters by predicted label, per reference row and mode.
ROUND2_FALSE_POSITIVES = {
    (PUBLISHED, "model"): {
        "t2_val": {
            "first_name": "0",
            "person": "34",
            "full_name": "0",
            "last_name": "0",
            "government_id": "0",
            "transaction_date": "101",
            "account_id": "24",
            "sensitive_account_id": "98",
            "city": "392",
            "email": "390",
            "street_address": "100",
            "address": "81",
            "postal_code": "30",
            "recovery_code": "15",
            "username": "16",
            "ip_address": "0",
            "phone_number": "0",
            "date_of_birth": "12",
            "iban": "114",
            "document_date": "95",
            "national_id_number": "0",
            "password": "0",
            "secret": "7",
            "access_token": "0",
            "expiration_date": "22",
            "drivers_license_number": "12",
            "license_number": "12",
            "passport_number": "0",
            "tax_number": "3",
            "state_or_region": "22",
            "api_key": "0",
            "card_expiry": "11",
            "sensitive_date": "0",
            "bank_account": "0",
            "routing_number": "0",
            "account_number": "0",
            "card_number": "0",
            "tax_id": "3",
            "middle_name": "0",
            "payment_card": "0",
        },
        "public_val": {
            "date_of_birth": "195",
            "person": "71",
            "first_name": "120",
            "full_name": "288",
            "middle_name": "9",
            "last_name": "318",
            "email": "150",
            "phone_number": "253",
            "account_id": "244",
            "sensitive_account_id": "103",
            "drivers_license_number": "0",
            "license_number": "8",
            "tax_id": "253",
            "tax_number": "125",
            "city": "579",
            "postal_code": "203",
            "government_id": "101",
            "national_id_number": "159",
            "document_date": "143",
            "street_address": "591",
            "transaction_date": "1005",
            "username": "212",
            "iban": "1112",
            "bank_account": "425",
            "account_number": "597",
            "address": "427",
            "payment_card": "332",
            "card_number": "1116",
            "card_cvv": "36",
            "sensitive_date": "73",
            "state_or_region": "156",
            "secret": "58",
            "expiration_date": "139",
            "card_expiry": "131",
            "passport_number": "24",
            "country": "677",
            "access_token": "138",
            "recovery_code": "2",
            "ip_address": "0",
            "routing_number": "51",
            "password": "62",
            "api_key": "68",
        },
    },
    (PUBLISHED, "regex+model"): {
        "t2_val": {
            "first_name": "0",
            "person": "34",
            "full_name": "0",
            "last_name": "0",
            "government_id": "0",
            "transaction_date": "101",
            "account_id": "24",
            "sensitive_account_id": "98",
            "city": "392",
            "EMAIL": "390",
            "email": "390",
            "street_address": "100",
            "address": "81",
            "postal_code": "30",
            "recovery_code": "15",
            "username": "16",
            "ip_address": "0",
            "PHONE": "0",
            "phone_number": "0",
            "date_of_birth": "12",
            "iban": "114",
            "document_date": "95",
            "national_id_number": "0",
            "password": "0",
            "secret": "7",
            "access_token": "0",
            "expiration_date": "22",
            "drivers_license_number": "12",
            "license_number": "12",
            "passport_number": "0",
            "tax_number": "3",
            "state_or_region": "22",
            "api_key": "0",
            "card_expiry": "11",
            "sensitive_date": "0",
            "AVS": "0",
            "IBAN": "0",
            "bank_account": "0",
            "routing_number": "0",
            "account_number": "0",
            "card_number": "0",
            "tax_id": "3",
            "middle_name": "0",
            "payment_card": "0",
        },
        "public_val": {
            "EMAIL": "105",
            "PHONE": "30",
            "date_of_birth": "195",
            "person": "71",
            "first_name": "120",
            "full_name": "288",
            "middle_name": "9",
            "last_name": "318",
            "email": "150",
            "phone_number": "253",
            "account_id": "244",
            "sensitive_account_id": "103",
            "drivers_license_number": "0",
            "license_number": "8",
            "tax_id": "253",
            "tax_number": "125",
            "city": "579",
            "postal_code": "203",
            "government_id": "101",
            "national_id_number": "159",
            "document_date": "143",
            "street_address": "591",
            "transaction_date": "1005",
            "username": "212",
            "iban": "1112",
            "bank_account": "425",
            "account_number": "597",
            "address": "427",
            "payment_card": "332",
            "card_number": "1116",
            "card_cvv": "36",
            "sensitive_date": "73",
            "state_or_region": "156",
            "secret": "58",
            "expiration_date": "139",
            "card_expiry": "131",
            "passport_number": "24",
            "AVS": "0",
            "country": "677",
            "access_token": "138",
            "recovery_code": "2",
            "ip_address": "0",
            "routing_number": "51",
            "password": "62",
            "api_key": "68",
        },
    },
    (TEACHER, "model"): {
        "t2_val": {
            "first_name": "6",
            "last_name": "16",
            "government_id": "30",
            "title": "39",
            "city": "421",
            "age": "4",
            "date": "447",
            "email": "228",
            "street_address": "159",
            "building_number": "5",
            "postal_code": "8",
            "employee_id": "0",
            "full_name": "19",
            "ip_address": "0",
            "time": "1204/3",
            "company": "807",
            "phone_number": "0",
            "account_id": "0",
            "sex": "0",
            "password": "0",
            "pin": "0",
            "gender": "0",
            "drivers_license_number": "24",
            "passport_number": "0",
            "tax_number": "0",
            "api_key": "0",
            "username": "0",
            "national_id_number": "0",
            "iban": "0",
            "bank_account": "0",
            "card_number": "0",
        },
        "public_val": {
            "date": "583",
            "title": "44",
            "first_name": "5",
            "last_name": "12",
            "email": "82",
            "phone_number": "60",
            "government_id": "5",
            "drivers_license_number": "0",
            "national_id_number": "24",
            "city": "29",
            "postal_code": "5",
            "building_number": "9",
            "street_address": "633",
            "age": "29",
            "sex": "27",
            "gender": "33",
            "tax_number": "0",
            "card_number": "0",
            "passport_number": "0",
            "password": "11",
            "full_name": "484",
            "company": "1091",
            "bank_account": "22",
            "time": "114",
            "iban": "22",
            "username": "22",
            "employee_id": "0",
            "pin": "0",
            "coordinates": "11",
            "card_cvv": "0",
            "api_key": "116",
            "swift_bic_code": "48",
            "account_id": "0",
            "ip_address": "0",
        },
    },
    (TEACHER, "regex+model"): {
        "t2_val": {
            "first_name": "6",
            "last_name": "16",
            "government_id": "30",
            "title": "39",
            "city": "421",
            "age": "4",
            "date": "447",
            "EMAIL": "390",
            "email": "228",
            "street_address": "159",
            "building_number": "5",
            "postal_code": "8",
            "employee_id": "0",
            "full_name": "19",
            "ip_address": "0",
            "time": "1204/3",
            "PHONE": "0",
            "company": "807",
            "phone_number": "0",
            "account_id": "0",
            "sex": "0",
            "password": "0",
            "pin": "0",
            "gender": "0",
            "drivers_license_number": "24",
            "passport_number": "0",
            "tax_number": "0",
            "api_key": "0",
            "username": "0",
            "AVS": "0",
            "IBAN": "0",
            "national_id_number": "0",
            "iban": "0",
            "bank_account": "0",
            "card_number": "0",
        },
        "public_val": {
            "EMAIL": "105",
            "PHONE": "30",
            "date": "583",
            "title": "44",
            "first_name": "5",
            "last_name": "12",
            "email": "82",
            "phone_number": "60",
            "government_id": "5",
            "drivers_license_number": "0",
            "national_id_number": "24",
            "city": "29",
            "postal_code": "5",
            "building_number": "9",
            "street_address": "633",
            "age": "29",
            "sex": "27",
            "gender": "33",
            "tax_number": "0",
            "card_number": "0",
            "passport_number": "0",
            "AVS": "0",
            "password": "11",
            "full_name": "484",
            "company": "1091",
            "bank_account": "22",
            "time": "114",
            "iban": "22",
            "username": "22",
            "employee_id": "0",
            "pin": "0",
            "coordinates": "11",
            "card_cvv": "0",
            "api_key": "116",
            "swift_bic_code": "48",
            "account_id": "0",
            "ip_address": "0",
        },
    },
}


def false_positive_mismatches(
    row_name: str,
    mode_name: str,
    dataset: str,
    frozen: dict[str, str],
    measured: dict[str, Fraction],
) -> list[str]:
    """Compare one false-positive map label by label, reading a missing label as zero."""
    disagreements = []
    extra = [label for label in measured if label not in frozen]
    for label in (*frozen, *extra):
        expected = Fraction(frozen.get(label, "0"))
        actual = measured.get(label, Fraction(0))
        if expected != actual:
            disagreements.append(
                f"{row_name} {mode_name}, false positives {dataset} {label} "
                f"(Round 2 [{expected}], measured [{actual}])"
            )
    return disagreements


def reference_mismatches(rows: Sequence[Result]) -> list[str]:
    disagreements = []
    for row in rows:
        for name, mode in (("model", row.model), ("regex+model", row.combined)):
            measured = {
                label: count_string(counts) for label, counts in metric_groups(mode).items()
            }
            measured["Weighted losses"] = str(mode.t2.lost)
            expected = ROUND2_COUNTS[row.name, name]
            for (label, counts), frozen in zip(measured.items(), expected, strict=True):
                if counts != frozen:
                    disagreements.append(
                        f"{row.name} {name}, {label} (Round 2 [{frozen}], measured [{counts}])"
                    )
            expected_positives = ROUND2_FALSE_POSITIVES[row.name, name]
            for dataset, positives in (
                ("t2_val", mode.t2.false_positive_chars_by_label),
                ("public_val", mode.public_false_positive_chars_by_label),
            ):
                disagreements.extend(
                    false_positive_mismatches(
                        row.name,
                        name,
                        dataset,
                        expected_positives[dataset],
                        positives,
                    )
                )
    return disagreements


def gained_vs_published(mode: ModeScores, published: Result) -> Fraction:
    t2 = mode.t2
    # score_t2 compares each mask to the published model-only mask.
    return t2.weighted.protected - published.model.t2.weighted.protected + t2.lost


def row_payload(row: Result, published: Result, *, target: bool) -> dict:
    payload = result_payload(row)
    for name, mode in (("model", row.model), ("regex+model", row.combined)):
        payload[name]["t2_val"]["gained_vs_published"] = gained_vs_published(mode, published)
    if target:
        payload["failed_floors"] = failed_floors(row)
    return payload


def write_report(
    out_dir: Path,
    datasets: dict,
    references: Sequence[Result],
    examined: Sequence[Result],
    verdict: Verdict,
    disagreements: Sequence[str],
) -> None:
    published = references[0]
    payload = {
        "datasets": datasets,
        "published_revision": GLINER2_REVISION,
        "teacher_archive_sha256": TEACHER_SHA256,
        "gliner2_version": GLINER2_VERSION,
        "floors": {name: {"comparison": op, "fraction": floor} for name, op, floor in FLOORS},
        "published_42_precision": PUBLISHED_PRECISION,
        "recall_band": RECALL_BAND,
        "reference_mismatches": disagreements,
        "references": [row_payload(row, published, target=False) for row in references],
        "examined": [row_payload(row, published, target=True) for row in examined],
        "verdict": asdict(verdict),
    }
    lines = ["# Union target-form validation", ""]
    if verdict.form is None:
        lines.append(verdict.reason)
    else:
        lines.append(f"**{verdict.form} at {verdict.threshold:.2f}** — {verdict.reason}.")
    if disagreements:
        lines.extend(["", "Round 2 reference count differences", ""])
        lines.extend(f"- {difference}" for difference in disagreements)
    else:
        lines.extend(["", "Both reference rows reproduce the exact Round 2 counts."])

    lines.extend(["", "## Model-only floors", ""])
    lines.extend(f"- {name} {op} {floor}" for name, op, floor in FLOORS)
    lines.append(f"- Published-42 weighted character precision reference {PUBLISHED_PRECISION}")
    lines.extend(
        [
            "",
            "Realistic rows have weight 1, planted rows 1/3, and public rows 1. "
            "Counts are pooled before division. Gains and losses use the published-42 "
            "model-only mask as the reference in both columns.",
            "",
            "The verdict selects the distillation target for "
            "NoeBerdoz/poyamask#68. The student's own measurements determine "
            "O1–O3, with union recall retention reported alongside.",
        ]
    )
    for row in (*references, *examined):
        lines.extend(["", f"## {row.name} at {row.threshold:.2f}", ""])
        if row.name in {"M", "P"}:
            failed = failed_floors(row)
            lines.extend(
                ["Failed floors — " + ", ".join(failed) if failed else "Met all floors.", ""]
            )
        table = []
        for (group, model), combined in zip(
            metric_groups(row.model).items(), metric_groups(row.combined).values(), strict=True
        ):
            table.append(
                [
                    group,
                    format_recall(model),
                    format_precision(model) if isinstance(model, Counts) else "—",
                    format_recall(combined),
                    format_precision(combined) if isinstance(combined, Counts) else "—",
                ]
            )
        table.extend(
            [
                [
                    "Weighted entities gained vs published-42",
                    str(gained_vs_published(row.model, published)),
                    "—",
                    str(gained_vs_published(row.combined, published)),
                    "—",
                ],
                [
                    "Weighted entities lost vs published-42",
                    str(row.model.t2.lost),
                    "—",
                    str(row.combined.t2.lost),
                    "—",
                ],
            ]
        )
        lines.append(
            markdown_table(
                [
                    "Slice",
                    "Model recall",
                    "Model precision",
                    "Regex + model recall",
                    "Regex + model precision",
                ],
                table,
            )
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "union-form.json").write_text(
        json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8"
    )
    (out_dir / "union-form.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(args: argparse.Namespace) -> bool:
    # Validate all explicit paths before the validation loader or model archive opens a file.
    for path in (
        args.t2_val,
        args.public_val,
        args.teacher_dir,
        args.teacher_archive,
        args.out_dir,
    ):
        if is_holdout_path(path) or is_holdout_path(path.resolve()):
            raise ValueError(f"Holdout paths are unavailable for union scoring: {path}")
    os.environ["HF_HUB_OFFLINE"] = "1"
    set_thread_variables()
    if version("gliner2") != GLINER2_VERSION:
        raise ValueError(f"Union scoring requires GLiNER2 {GLINER2_VERSION}")

    datasets = ValidationSets(args.t2_val, args.public_val, official=True)
    if _verified_model_sha256(args.teacher_archive, [args.teacher_dir]) != TEACHER_SHA256:
        raise ValueError("Teacher v1 checkpoint differs from its frozen archive")
    published = Gliner2Detector()
    if sha256_file(next(path for path in published.files if path.name == "model.safetensors")) != (
        GLINER2_WEIGHTS_SHA256
    ):
        raise ValueError("Published model weights differ from the pinned revision")
    teacher = Gliner2Detector(checkpoint_dir=args.teacher_dir, labels=TARGETS)

    references, examined, verdict, disagreements = evaluate_forms(
        datasets, published, teacher, references_only=args.references_only
    )
    write_report(args.out_dir, datasets.datasets, references, examined, verdict, disagreements)
    return not disagreements


def evaluate_forms(
    datasets: ValidationSets,
    published: Gliner2Detector,
    teacher: Gliner2Detector,
    *,
    references_only: bool,
) -> tuple[list[Result], list[Result], Verdict, list[str]]:
    published_predictions: list[list[Span]] = []
    teacher_predictions: list[list[Span]] = []
    fused: list[list[CandidateWindow]] = []
    texts = [row.text for row in (*datasets.t2, *datasets.public)]
    for text in texts:
        published_spans, card_scores = capture_scores(published, text)
        teacher_spans, teacher_scores = capture_scores(teacher, text)
        verify_member(published, text, published_spans, card_scores)
        verify_member(teacher, text, teacher_spans, teacher_scores)
        published_predictions.append(published_spans)
        teacher_predictions.append(teacher_spans)
        if not references_only:
            fused.append(
                [
                    sparse_window(fuse_window(card, v1), min(SWEEP))
                    for card, v1 in zip(card_scores, teacher_scores, strict=True)
                ]
            )

    t2_count = len(datasets.t2)
    datasets.set_published(published_predictions[:t2_count])
    references = [
        datasets.measure(
            name,
            detector.labels,
            REFERENCE_THRESHOLD,
            detector.runtime,
            predictions[:t2_count],
            predictions[t2_count:],
        )
        for name, detector, predictions in (
            (PUBLISHED, published, published_predictions),
            (TEACHER, teacher, teacher_predictions),
        )
    ]
    disagreements = reference_mismatches(references)
    if disagreements:
        return (
            references,
            [],
            Verdict(None, None, "Verdict withheld due to reference count differences."),
            disagreements,
        )
    if references_only:
        return references, [], Verdict(None, None, "Reference verification complete."), []

    runtime = f"{published.runtime} + {teacher.runtime}"
    masks = [
        mask_target(text, card, v1)
        for text, card, v1 in zip(texts, published_predictions, teacher_predictions, strict=True)
    ]
    measured_m = datasets.measure(
        "M", [], REFERENCE_THRESHOLD, runtime, masks[:t2_count], masks[t2_count:]
    )

    def measure(form: str, threshold: float) -> Result:
        if form == "M":
            return replace(measured_m, threshold=threshold)
        predictions = [
            decode(text, windows, TARGETS, threshold)
            for text, windows in zip(texts, fused, strict=True)
        ]
        return datasets.measure(
            "P", TARGETS, threshold, runtime, predictions[:t2_count], predictions[t2_count:]
        )

    verdict, examined = choose(measure)
    return references, examined, verdict, []


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--teacher-dir", type=Path, required=True)
    parser.add_argument("--teacher-archive", type=Path, required=True)
    parser.add_argument("--t2-val", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--public-val", type=Path, default=PUBLIC_DATASET)
    parser.add_argument("--references-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        if not run(args):
            parser.exit(1, "Verdict withheld due to reference count differences.\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
