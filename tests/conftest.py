import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

_ISOLATED_CHILD = "PII_PSEUDONYMIZER_QUANTIZATION_TEST_CHILD"


@pytest.fixture
def isolate_quantized_engine():
    """Keep engine changes in a child process when the initial engine cannot be restored."""


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem):
    if "isolate_quantized_engine" not in pyfuncitem.fixturenames or _ISOLATED_CHILD in os.environ:
        return None

    import torch

    backend = torch.backends.quantized
    if backend.engine in backend.supported_engines:
        return None

    config = pyfuncitem.config
    filename, separator, test = pyfuncitem.nodeid.partition("::")
    selector = f"{config.rootpath / filename}{separator}{test}"
    with TemporaryDirectory() as directory:
        outcome_path = Path(directory) / "outcome.json"
        result = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                selector,
                str(outcome_path),
                *config.invocation_params.args,
            ],
            cwd=config.invocation_params.dir,
            env={**os.environ, _ISOLATED_CHILD: "1"},
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode or not outcome_path.is_file():
            pytest.fail(
                f"Isolated pytest exited with code {result.returncode}.\n"
                f"{result.stdout}{result.stderr}",
                pytrace=False,
            )
        outcome, reason = json.loads(outcome_path.read_text(encoding="utf-8"))
    if outcome == "xfail":
        pytest.xfail(reason)
    if outcome == "skip":
        pytest.skip(reason)
    return True


class _SingleTestRun:
    def __init__(self, selector):
        self.selector = selector
        self.outcome = None

    @pytest.hookimpl(tryfirst=True)
    def pytest_sessionstart(self, session):
        # Pytest has parsed all the parent's options. Replace only its node selection.
        session.config.args[:] = [self.selector]

    def pytest_runtest_logreport(self, report):
        if report.skipped:
            xfail = getattr(report, "wasxfail", None)
            if xfail is not None:
                self.outcome = ("xfail", xfail)
            else:
                _, _, reason = report.longrepr
                self.outcome = ("skip", reason.removeprefix("Skipped: "))
        elif report.when == "call" and report.passed:
            self.outcome = ("pass", "")


if __name__ == "__main__":
    selector, outcome_path, *args = sys.argv[1:]
    run = _SingleTestRun(selector)
    exit_code = pytest.main(args, plugins=[run])
    if run.outcome is not None:
        Path(outcome_path).write_text(json.dumps(run.outcome), encoding="utf-8")
    raise SystemExit(exit_code)


@pytest.fixture
def sentry_sent(monkeypatch):
    """Start Sentry with the project's settings and a fake DSN. Returns a function that flushes
    and gives everything that would have reached Sentry, as one decoded text."""
    import sentry_sdk
    from sentry_sdk.transport import Transport

    from pii_pseudonymizer.monitoring import init_sentry

    class Keep(Transport):
        """Keeps what would be sent, as bytes, instead of sending it."""

        envelopes: list[bytes] = []

        def capture_envelope(self, envelope):
            self.envelopes.append(envelope.serialize())

    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.example/1")
    keep = Keep()
    keep.envelopes = []
    init_sentry(transport=keep)

    def sent() -> str:
        sentry_sdk.flush()
        return b"\n".join(keep.envelopes).decode("utf-8", errors="replace")

    yield sent
    sentry_sdk.get_client().close()
    sentry_sdk.init(dsn=None)


@pytest.fixture
def map_model_folder(monkeypatch):
    from pii_pseudonymizer import operating_points
    from pii_pseudonymizer.model_identity import folder_digest

    def register(folder, archive_sha256, *, name="fixture-v2", threshold=0.40):
        entry = operating_points.Settings(
            name, tuple(operating_points.POLICY31), threshold, folder_digest(folder)
        )
        monkeypatch.setattr(
            operating_points, "MAPPING", dict(operating_points.MAPPING) | {archive_sha256: entry}
        )
        return entry

    return register


@pytest.fixture
def qat_history(tmp_path):
    from pii_pseudonymizer.student import QAT_PROFILE, student_experiment_id, student_submission_id

    experiment = student_experiment_id("revision", "params", QAT_PROFILE)
    cell = tmp_path / experiment / QAT_PROFILE

    def write(number, status):
        attempt = {
            "number": number,
            "input_fingerprint": "frozen",
            "submission_id": student_submission_id(experiment, QAT_PROFILE, number),
            "placement": {"region": "us-central1", "mode": "spot", "max_wait_seconds": None},
            "status": status if status == "succeeded" else "job_failed",
            "worker_started": status != "placement",
        }
        if status == "placement":
            attempt.update(
                failure="Capacity refused",
                evidence={"create_http_status": 429, "training_outputs": []},
            )
        else:
            attempt["job"] = f"job-{number}"
        if status == "interruption":
            attempt.update(
                failure="Worker preempted",
                evidence={
                    "state": "JOB_STATE_FAILED",
                    "training_outputs": [],
                    "vertex_error_info": {
                        "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                        "domain": "aiplatform.googleapis.com",
                        "reason": "PREEMPTED",
                    },
                },
            )
        folder = cell / f"attempt-{number}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "attempt.json").write_text(json.dumps(attempt))
        return folder, attempt

    return cell, write
