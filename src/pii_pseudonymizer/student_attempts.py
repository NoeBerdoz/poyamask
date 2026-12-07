"""Validate student attempt histories for the launcher and scorer."""

import hashlib
import json
import re
from decimal import Decimal, InvalidOperation

from pii_pseudonymizer.student import QAT_EXPERIMENT, QAT_PROFILE, student_submission_id

MAX_WORKER_ATTEMPTS = 3
MAX_SUBMISSIONS = 12
QAT_SPEND_CEILING = Decimal(20)
QAT_COST_BASELINE = "cost-baseline.json"
QAT_COST_RESERVATION = "cost-reservation.json"
QAT_COST_REFUSAL = "cost-refusal.json"
FROZEN_EXPERIMENT = "c153b1e1d53f31ac7e6edc096a708486"
DEADLINE_PROFILE = "student-every-other-min10-a7"
FROZEN_DEADLINE = "2026-12-03T15:00:00Z"
ATTACHED_FIELDS = ("number", "submission_id", "input_fingerprint", "placement", "job")
OUTSTANDING = {"staging", "pending", "submitted"}
CUTOFF_STATUSES = {"placement_cutoff", "placement_cutoff_claimed"}
TERMINAL = {"job_failed", "training_failed", "succeeded"} | CUTOFF_STATUSES

# Canonical hashes of the 19 pre-amendment records, keyed by profile and submission order.
# The attached job keeps its identity while its status and terminal evidence can change.
FROZEN_HISTORY = {
    "student-every-other-full-a5": (
        ("49ddb3e1cb14eec6ffaf1a2a0361fcd4078d0119478944f9b2669b0b1c2a3c43", "job_failed"),
        ("381b45a7fa4ea29cb0072377543c303743487c1c540ab752e0d3260188132417", "succeeded"),
    ),
    "student-every-other-full-a7": (
        ("1063e4a811a0ae7ca50c103df5575f3fdef0674ab1b02789959abd6d6a1a197f", "job_failed"),
        ("aeff5a81dcc8b54a1bc977852657cece836589337b3601576fffdf9b448e4def", "job_failed"),
        ("e72b8f9a5f0c4e4db4b80202c0f494b1cf9b81aea2c91763209f9f77cb1382b3", "succeeded"),
    ),
    "student-every-other-min10-a5": (
        ("2caad531843dc43869ccf3f26e27631be9d4552123cfb030341fcfb8bcbf657e", "job_failed"),
        ("caf7fce9831641943f9909bfc735f873b205b7085b07a477680512453e26cec6", "succeeded"),
    ),
    "student-every-other-min10-a7": (
        ("1d7077cad720c139046200584ab7f2334d80d783531b76ebf06b26843eac89f7", "job_failed"),
        ("6fa23633d76d1629451d9aa2a51c760cfb333d383b03620aff979c4969d9a5c7", "job_failed"),
        ("7e3e8602ac7a57674950cc0b08106daabdd24f7a692712212784e9794b8c47e9", "attached"),
    ),
    "student-first-full-a5": (
        ("e0be10245789e1ccd24f5db0973b50dc6ddd46dc17daa9d505e2a67d53f960c4", "job_failed"),
        ("df4fcf167f8a8c2fdea92a344b9b466be0838f311d3aeb101c30255555ae11bf", "succeeded"),
    ),
    "student-first-full-a7": (
        ("73ee917a38159d8f919d87d699234c550e414fb00af316ef941b1b60a9378138", "job_failed"),
        ("570dc51083cd2d18cfa7fcc3a43e539b039b0a1db9255dd31e65af1cf839f5cf", "succeeded"),
    ),
    "student-first-min10-a5": (
        ("cd5b098f1330b7e3b01e008412ecb5e68d2c959957b17c016d1bc47cae7c6c1f", "job_failed"),
        ("87266146d86775a6fa42731f36fdd52a3a6e6853d32a6f0b1cb619b1277c9b1f", "succeeded"),
    ),
    "student-first-min10-a7": (
        ("54a9e41e9cfd9b525bf0e74acd8eb82b680d7a867605cd7e9c8bb3cae15a43ec", "job_failed"),
        ("687323d988733b48b0e3fcaa2529cf86412367b34f9f00efc5ee3eba4f7df7be", "job_failed"),
        ("e026c01188b221ef873eee34210f1f62e0761fd697184d309571a2b137725f46", "succeeded"),
    ),
}
LEGACY_PLACEMENTS = {
    digest
    for history in FROZEN_HISTORY.values()
    for digest, status in history
    if status == "job_failed"
}


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def provisioning_only(state, messages):
    """Validate older records written before Vertex task metadata was captured."""
    allowed = {
        "Waiting for job to be provisioned.",
        "Tearing down training program.",
        "Finished tearing down training program.",
    }
    if state == "JOB_STATE_EXPIRED":
        allowed.add("Job expired.")
    if state == "JOB_STATE_CANCELLED":
        if "Job cancelled." not in messages:
            return False
        allowed.add("Job cancelled.")
    return bool(messages) and all(
        message.startswith("Vertex AI is provisioning") or message in allowed
        for message in messages
    )


def capacity_refused(code, message):
    return code in (8, 14) or "resources are insufficient" in message.casefold()


def placement_failure(attempt):
    if attempt["status"] != "job_failed":
        return False
    if canonical_hash(attempt) in LEGACY_PLACEMENTS:
        return True
    evidence = attempt.get("evidence", {})
    if attempt.get("worker_started") is not False or evidence.get("training_outputs") != []:
        return False
    http_status = evidence.get("create_http_status", 0)
    if not attempt.get("job") and 400 <= http_status < 500 and http_status != 408:
        return True
    if not attempt.get("job"):
        return False
    state = evidence.get("state")
    messages = evidence.get("provisioning_logs", [])
    if evidence.get("vertex_service_logs") is not True:
        return provisioning_only(state, messages)
    if evidence.get("logs_complete") is not True or not messages or "Job is running." in messages:
        return False
    if state == "JOB_STATE_CANCELLED":
        return "Job cancelled." in messages
    if state == "JOB_STATE_FAILED":
        return capacity_refused(evidence.get("error_code"), evidence.get("error_message", ""))
    return state == "JOB_STATE_EXPIRED"


def vertex_interruption(detail):
    return (
        detail.get("@type") == "type.googleapis.com/google.rpc.ErrorInfo"
        and detail.get("domain") == "aiplatform.googleapis.com"
        and detail.get("reason") in {"PREEMPTED", "HOST_LOST", "HOST_FAILURE"}
    )


def budget_exhaustion(attempts, profile=None):
    worker_attempts = sum(not placement_failure(attempt) for attempt in attempts)
    if worker_attempts >= MAX_WORKER_ATTEMPTS:
        return "worker_attempts_exhausted"
    if profile == QAT_PROFILE:
        if len(attempts) - worker_attempts >= MAX_SUBMISSIONS:
            return "placement_failures_exhausted"
    elif len(attempts) >= MAX_SUBMISSIONS:
        return "submissions_exhausted"
    return None


def budget_available(attempts, profile=None):
    return budget_exhaustion(attempts, profile) is None


def qat_retryable_failure(attempt):
    if not attempt.get("failure"):
        return False
    evidence = attempt.get("evidence", {})
    if placement_failure(attempt):
        return not attempt.get("job") or evidence.get("vertex_service_logs") is True
    return (
        attempt.get("worker_started") is True
        and bool(attempt.get("job"))
        and isinstance(evidence.get("training_outputs"), list)
        and "training.json" not in evidence["training_outputs"]
        and vertex_interruption(evidence.get("vertex_error_info", {}))
    )


def read_attempts(cell, profile, guard=lambda *paths: None):
    """Read consecutive, bounded attempts belonging to this experiment and recipe."""
    guard(cell)
    attempts = []
    paths = []
    experiment = cell.parent.name
    for directory in cell.glob("attempt-*"):
        path = directory / "attempt.json"
        guard(directory, path)
        if not path.is_file():
            continue
        number = re.fullmatch(r"attempt-([1-9][0-9]*)", path.parent.name)
        if not number:
            raise ValueError(f"{profile}: invalid attempt directory")
        paths.append((int(number[1]), path))
    for number, path in sorted(paths):
        attempt = json.loads(path.read_bytes())
        origin = attempt.get("origin_experiment", experiment)
        proof = attempt.get("continuation")
        if (
            number != len(attempts) + 1
            or not budget_available(attempts, profile)
            or attempt["number"] != number
            or attempt["status"] not in OUTSTANDING | TERMINAL
            or not isinstance(attempt["input_fingerprint"], str)
            or type(attempt.get("worker_started", False)) is not bool
            or attempt["submission_id"] != student_submission_id(origin, profile, number)
            or (
                "origin_experiment" in attempt
                and (
                    number != 1
                    or attempt["status"] != "job_failed"
                    or not attempt.get("origin_input_fingerprint")
                )
            )
            or (
                attempts
                and (
                    attempts[-1]["status"] != "job_failed"
                    or attempts[-1]["input_fingerprint"] != attempt["input_fingerprint"]
                )
            )
            or (proof is not None and experiment != FROZEN_EXPERIMENT)
            or (
                profile == QAT_PROFILE
                and (
                    origin != experiment
                    or (attempt["status"] == "job_failed" and not qat_retryable_failure(attempt))
                )
            )
        ):
            raise ValueError(f"{profile}: inconsistent attempt history")
        if experiment == FROZEN_EXPERIMENT:
            from pii_pseudonymizer.student_continuation import validate_frozen_attempt

            validate_frozen_attempt(profile, attempt)
        attempts.append(attempt)
    if experiment == FROZEN_EXPERIMENT and len(attempts) < len(FROZEN_HISTORY.get(profile, ())):
        raise ValueError(f"{profile}: incomplete frozen attempt history")
    return attempts


def read_qat_cell(cell, guard):
    if cell.name != QAT_PROFILE or cell.parent.name != QAT_EXPERIMENT:
        raise ValueError("Expected the frozen QAT experiment directory")
    return read_attempts(cell, QAT_PROFILE, guard)


def read_qat_history(folder, guard):
    """Require an attempt directory in the frozen QAT experiment's current history."""
    history = read_qat_cell(folder.parent, guard)
    if not history or folder.name != f"attempt-{history[-1]['number']}":
        raise ValueError("QAT input must name the latest recorded attempt")
    return history


def qat_amount(value):
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError("Invalid QAT spend amount") from error
    if not amount.is_finite() or amount < 0:
        raise ValueError("Invalid QAT spend amount")
    return amount


def qat_cost_projection(cell, history, baseline, proposed_bound, guard=lambda *paths: None):
    """Price the next worker against the reservations belonging to the current history."""
    baseline, proposed_bound = qat_amount(baseline), qat_amount(proposed_bound)
    if proposed_bound == 0:
        raise ValueError("The proposed QAT worker bound must be positive")
    projected = baseline + proposed_bound
    reservations = []
    for attempt in history:
        if placement_failure(attempt):
            continue
        path = cell / f"attempt-{attempt['number']}" / QAT_COST_RESERVATION
        guard(path)
        bound = qat_amount(json.loads(path.read_bytes())["per_worker_ceiling_usd"])
        if bound == 0:
            raise ValueError("A started QAT worker reservation must be positive")
        projected += bound
        reservations.append(
            {"submission_id": attempt["submission_id"], "per_worker_ceiling_usd": str(bound)}
        )
    return {
        "ceiling_usd": str(QAT_SPEND_CEILING),
        "pre_qat_usd": str(baseline),
        "reservations": reservations,
        "proposed_worker_ceiling_usd": str(proposed_bound),
        "projected_usd": str(projected),
        "history_sha256": canonical_hash(history),
    }


def verify_qat_spend_refusal(path, history, guard):
    """Verify a live refusal against the current history, baseline and worker receipts."""
    if history and (
        history[-1]["status"] != "job_failed"
        or history[-1].get("evidence", {}).get("placement_deadline")
        or not budget_available(history, QAT_PROFILE)
    ):
        raise ValueError("QAT spend refusal does not match a retryable history")
    baseline_path = path.parent / QAT_COST_BASELINE
    guard(path, baseline_path)
    try:
        raw = path.read_bytes()
        receipt = json.loads(raw)
        baseline = json.loads(baseline_path.read_bytes())["pre_qat_usd"]
        expected = qat_cost_projection(
            path.parent, history, baseline, receipt["proposed_worker_ceiling_usd"], guard
        )
        if receipt == expected and qat_amount(expected["projected_usd"]) > QAT_SPEND_CEILING:
            return receipt, hashlib.sha256(raw).hexdigest()
    except (KeyError, OSError, TypeError, ValueError) as error:
        raise ValueError("QAT spend refusal has incomplete or invalid cost evidence") from error
    raise ValueError("QAT spend refusal differs from the current history or cost evidence")
