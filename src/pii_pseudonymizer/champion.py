"""Promote a demo model automatically when it beats its channel's champion, and roll back.

Each delivery channel has one production model: the version that the MLflow registered-model
alias `champion` names. The desktop app installs it from `pii-student-demo`, the web site serves
it from `pii-student-web`. The demo workflow (.github/workflows/demo-publish.yml) runs:

    python -m pii_pseudonymizer.champion resolve --channel desktop|web --out <record>   (gate)
    python -m pii_pseudonymizer.champion fetch --record <record> --out <archive>        (web gate)
    ... the channel's gate scores the challenger and the champion in the same job ...
    python -m pii_pseudonymizer.champion check --channel <c> --gate-run-id <id>          (publish)
    ... registration, and for the web the Hosting release ...
    python -m pii_pseudonymizer.champion promote --channel <c> --version <n> --gate-run-id <id>

`resolve` reads the alias with a read-only login. Before the first promotion there is no alias:
the champion is then the newest verified version of a pinned archive, the release pin of
params.yaml (desktop) or WEB_BOOTSTRAP_SHA256 (web, what the site served on 9 December 2026).
The backend uses the same resolver. `check` refuses a publication whose gate scored another
champion than the current one, before any side effect, and `promote` moves the alias by
compare-and-set: read, check that it still names the champion the gate scored, set, read back.
`web-plan` and `web-recover` keep the live site and the web alias on the same version when a
web promotion or rollback is interrupted. A person rolls a channel back with
.github/workflows/rollback.yml:

    python -m pii_pseudonymizer.champion rollback-check --channel <c> --version <n> --sha256 <s> \
        --out <archive> --record <record>
    python -m pii_pseudonymizer.champion move --record <record>

docs/demonstration.md explains the rules and docs/model-registry.md the alias.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from pii_pseudonymizer.demo_students import REGISTRY_MODEL as DESKTOP_MODEL

ALIAS = "champion"
RULE = "champion-challenger"
PROFILE = "demonstration"
WEB_MODEL = "pii-student-web"
CHANNELS = {"desktop": DESKTOP_MODEL, "web": WEB_MODEL}
# The web champion before the first web promotion: the archive the site served on 9 December
# 2026 (pii-student-web v1, the CI export of run 48262866085).
WEB_BOOTSTRAP_SHA256 = "de0e0f83e5a02d4a1e2f41081b72177d52ad2223ca220cdde5c1ceb34bf4d362"
# What runs the model in the browser. A web version was approved with these files at its gate
# commit, so the site may only serve it with the same files.
BROWSER_RUNTIME = (
    "web/browser/src/",
    "web/browser/worker.js",
    "web/browser/package.json",
    "web/browser/package-lock.json",
    "web/browser/tokenizer_config.json",
)
PARAMS = Path("params.yaml")
T2_DEV_ENTITIES = 1080
SWISS_LABELS = ("AVS", "IBAN", "PHONE")

DESKTOP_RULE = (
    "Desktop channel (pii-student-demo), 9 December 2026. The challenger PyTorch archive and the "
    "desktop champion archive are scored in the same job, on the same runner, with the same int8 "
    "runtime when both are int8, on frozen T2-dev with model-only scoring. The challenger passes "
    "when, as exact fractions: its strict recall and, separately, its character precision are "
    "each at least the champion's same-job fraction; its recall is at least "
    "quality_gate.release.min_teacher_recall_ratio (95/100) of teacher v1's same-job recall; "
    "the Swiss recall of regex plus the challenger is at least min_swiss_recall (99/100); its "
    "size is at most max_size_ratio (1/8) of teacher_size_bytes; its p95 latency is at most "
    "max_p95_ratio (2/3) of teacher v1's same-job p95; and the champion is the archive pinned in "
    "quality_gate.release. Equality passes."
)
WEB_RULE = (
    "Web channel (pii-student-web), 9 December 2026. The challenger ONNX archive, exported in "
    "CI from the fp32 checkpoint of the dispatched student (delivered or control) at the page's "
    "0.40 cutoff, and the web champion ONNX archive, fetched from the "
    "registry by its recorded generation and SHA-256, are scored in the same job with native "
    "ONNX Runtime 1.32.0 at graph optimization basic on frozen T2-dev. The challenger passes "
    "when, as exact fractions: its strict recall and, separately, its character precision are "
    "each at least the champion's same-job fraction; its size is at most max_size_ratio (1/8) "
    "of teacher_size_bytes; and ONNX Runtime Web 1.31.1 in headless Chrome gives exactly the "
    "labelled spans of the native basic session on all 105 parity texts. Equality passes. The "
    "ONNX archive is never compared with the PyTorch champion."
)

_SHA256 = re.compile(r"[0-9a-f]{64}")
_RUN_ID = re.compile(r"[0-9a-f]{32}")
_GENERATION = re.compile(r"[1-9][0-9]*")


class ChampionError(ValueError):
    """A champion, a verdict, a promotion or a rollback could not be verified."""


class _Missing(ValueError):
    """Missing or inconsistent evidence for one check."""


# The rules


def _check(name: str, passed: bool, detail: str) -> dict:
    return {"name": name, "passed": bool(passed), "detail": detail}


def _guarded(name: str, evaluate) -> dict:
    try:
        return evaluate()
    except _Missing as exc:
        return _check(name, False, f"missing evidence: {exc}")


def _counts(row: dict, top: str, bottom: str) -> tuple[int, int]:
    try:
        numerator, denominator = int(row[top]), int(row[bottom])
    except (KeyError, TypeError, ValueError):
        raise _Missing(f"missing or invalid {top}/{bottom}") from None
    if denominator <= 0 or not 0 <= numerator <= denominator:
        raise _Missing(f"invalid {top}/{bottom}")
    return numerator, denominator


def _ratio(value: object, name: str) -> Fraction:
    try:
        ratio = Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        raise _Missing(f"missing or invalid {name}") from None
    if not 0 <= ratio <= 1:
        raise _Missing(f"{name} must lie between 0 and 1")
    return ratio


def _teacher_size_limit(release: dict) -> Fraction:
    size = release.get("teacher_size_bytes")
    if type(size) is not int or size <= 0:
        raise _Missing("missing or invalid teacher_size_bytes")
    return size * _ratio(release.get("max_size_ratio"), "max_size_ratio")


def _paired(name: str, candidate: tuple[int, int], champion: tuple[int, int]) -> dict:
    """The challenger's same-job fraction against the champion's. Equality passes."""
    passed = Fraction(*candidate) >= Fraction(*champion)
    detail = (
        f"challenger {candidate[0]}/{candidate[1]} {'>=' if passed else '<'} "
        f"champion {champion[0]}/{champion[1]}"
    )
    return _check(name, passed, detail)


def _size(size_bytes: object, release: dict) -> dict:
    limit = _teacher_size_limit(release)
    try:
        size = int(str(size_bytes))
    except ValueError:
        raise _Missing("missing or invalid size_bytes") from None
    if size <= 0:
        raise _Missing("invalid size_bytes")
    passed = size <= limit
    detail = f"{size} bytes {'<=' if passed else '>'} {int(limit)} bytes"
    return _check("model size", passed, detail)


def _one(rows: list[dict], model: str) -> dict:
    found = [row for row in rows if row.get("model") == model]
    if len(found) != 1:
        raise _Missing(f"{'no' if not found else 'several'} T2-dev rows for {model} in this job")
    return found[0]


def decide_desktop(
    rows: list[dict],
    per_type: list[dict],
    runtime: dict,
    champion: dict,
    release: dict,
    dataset_sha256: str,
    candidate: str = "checkpoint",
) -> tuple[str, list[dict]]:
    """Apply DESKTOP_RULE to the rows of one evaluation job. Pure.

    `rows` and `per_type` are the job's results.csv and recall_per_type.csv rows, `runtime` the
    int8 settings each model was loaded with, `champion` the resolved champion record and
    `release` quality_gate.release of params.yaml.
    """
    if not any(row.get("model") == candidate for row in rows):
        detail = f"no T2-dev evaluation results for {candidate} in this job"
        return "FAIL", [_check("T2-dev evaluation", False, detail)]
    challenger = _one(rows, candidate)

    def common(row: dict) -> tuple[int, int]:
        if row.get("dataset_sha256") != dataset_sha256:
            raise _Missing(f"{row['model']} was not scored on frozen T2-dev")
        if row.get("cpu") != challenger.get("cpu") or not challenger.get("cpu"):
            raise _Missing(f"{row['model']} was scored on another CPU")
        counts = _counts(row, "n_protected", "n_entities")
        if counts[1] != T2_DEV_ENTITIES:
            raise _Missing(f"{row['model']} was scored on {counts[1]} entities")
        return counts

    def champion_row() -> dict:
        row = _one(rows, "champion")
        common(row)
        common(challenger)
        if row.get("model_sha256") != champion.get("archive_sha256"):
            raise _Missing("the champion row is not the champion archive")
        models = runtime.get("models", {})
        settings = models.get(candidate), models.get("champion")
        if not settings[1] or settings[1].get("precision") != "int8":
            raise _Missing("the champion was not loaded as int8")
        if settings[0] and settings[0].get("precision") == "int8" and settings[0] != settings[1]:
            raise _Missing("challenger and champion int8 runtimes differ")
        return row

    def champion_recall() -> dict:
        row = champion_row()
        return _paired(
            "champion recall",
            _counts(challenger, "n_protected", "n_entities"),
            _counts(row, "n_protected", "n_entities"),
        )

    def champion_precision() -> dict:
        row = champion_row()
        return _paired(
            "champion character precision",
            _counts(challenger, "correct_chars", "predicted_chars"),
            _counts(row, "correct_chars", "predicted_chars"),
        )

    def teacher_recall() -> dict:
        teacher = _one(rows, "teacher")
        protected = common(teacher)[0]
        found = common(challenger)[0]
        if protected == 0:
            raise _Missing("teacher v1 protected nothing, so the ratio is undefined")
        minimum = _ratio(release.get("min_teacher_recall_ratio"), "min_teacher_recall_ratio")
        passed = Fraction(found, protected) >= minimum
        shown = release.get("min_teacher_recall_ratio")
        detail = f"{found}/{protected} of teacher v1 {'>=' if passed else '<'} {shown}"
        return _check("teacher recall", passed, detail)

    def swiss_recall() -> dict:
        union = [row for row in per_type if row.get("model") == f"regex+{candidate}"]
        protected = total = 0
        for label in SWISS_LABELS:
            row = _one([item for item in union if item.get("label") == label], f"regex+{candidate}")
            if row.get("dataset_sha256") != dataset_sha256:
                raise _Missing(f"{label} was not scored on frozen T2-dev")
            if row.get("model_sha256") != challenger.get("model_sha256"):
                raise _Missing(f"{label} was scored for another archive")
            found, count = _counts(row, "n_protected", "n_entities")
            protected += found
            total += count
        minimum = _ratio(release.get("min_swiss_recall"), "min_swiss_recall")
        passed = Fraction(protected, total) >= minimum
        detail = f"{protected}/{total} {'>=' if passed else '<'} {release.get('min_swiss_recall')}"
        return _check("Swiss recall", passed, detail)

    def latency() -> dict:
        teacher = _one(rows, "teacher")
        for key in ("cpu", "threads", "latency_ids_sha256", "latency_inputs", "latency_calls"):
            if not challenger.get(key) or challenger.get(key) != teacher.get(key):
                raise _Missing(f"challenger and teacher latency differ in {key}")
        from pii_pseudonymizer.gate import GateInputError, latency_protocol

        for row in (challenger, teacher):
            try:
                latency_protocol(row)
            except GateInputError as exc:
                raise _Missing(f"{row['model']}: {exc}") from None
        try:
            measured = Fraction(challenger["latency_p95_ms_raw"])
            reference = Fraction(teacher["latency_p95_ms_raw"])
        except (KeyError, ValueError, ZeroDivisionError):
            raise _Missing("missing or invalid p95 latency") from None
        if measured <= 0 or reference <= 0:
            raise _Missing("p95 latency must be positive")
        maximum = _ratio(release.get("max_p95_ratio"), "max_p95_ratio")
        passed = measured <= reference * maximum
        detail = (
            f"{float(measured):.2f} ms {'<=' if passed else '>'} {release.get('max_p95_ratio')} "
            f"of teacher v1's "
            f"{float(reference):.2f} ms"
        )
        return _check("p95 latency", passed, detail)

    def pins() -> dict:
        pinned = release.get("champion_archive_sha256")
        actual = champion.get("archive_sha256")
        passed = bool(actual) and actual == pinned
        detail = f"champion {str(actual)[:12]}, quality_gate.release pins {str(pinned)[:12]}"
        return _check("champion release pins", passed, detail)

    checks = [
        _guarded("champion recall", champion_recall),
        _guarded("champion character precision", champion_precision),
        _guarded("teacher recall", teacher_recall),
        _guarded("Swiss recall", swiss_recall),
        _guarded("model size", lambda: _size(challenger.get("size_bytes"), release)),
        _guarded("p95 latency", latency),
        pins(),
    ]
    return ("PASS" if all(check["passed"] for check in checks) else "FAIL"), checks


def _onnx_runtime(score: dict) -> str:
    """The runtime string of a native ONNX score without the archive it names."""
    return str(score.get("runtime", "")).split(" onnx@", 1)[0]


def decide_web(
    score: dict,
    champion_score: dict,
    parity: dict,
    archive_sha256: str,
    champion: dict,
    release: dict,
    t2_dev_sha256: str,
    versions: dict,
) -> tuple[str, list[dict]]:
    """Apply WEB_RULE to the challenger's and the champion's native scores and to the browser
    parity of the challenger. Pure. `versions` names the native and web runtime versions."""

    def counts(record: dict, expected_sha256: str, top: str, bottom: str) -> tuple[int, int]:
        if record.get("archive_sha256") != expected_sha256:
            raise _Missing("a score names another archive")
        if record.get("dataset_sha256") != t2_dev_sha256:
            raise _Missing("a score was not made on frozen T2-dev")
        if record.get("graph_optimization") != versions["graph_optimization"]:
            raise _Missing("a score did not use graph optimization basic")
        values = record.get("counts", {})
        if _counts(values, "n_protected", "n_entities")[1] != T2_DEV_ENTITIES:
            raise _Missing(f"a score did not cover the {T2_DEV_ENTITIES} entities")
        return _counts(values, top, bottom)

    def paired(name: str, top: str, bottom: str) -> dict:
        if not champion.get("archive_sha256"):
            raise _Missing("no web champion was resolved")
        same = ("cpu", "machine")
        if any(not score.get(key) or score.get(key) != champion_score.get(key) for key in same) or (
            _onnx_runtime(score) != _onnx_runtime(champion_score)
        ):
            raise _Missing("challenger and champion were not scored on the same runner and runtime")
        return _paired(
            name,
            counts(score, archive_sha256, top, bottom),
            counts(champion_score, champion["archive_sha256"], top, bottom),
        )

    agreement = parity.get("span_agreement", {})
    native = parity.get("native_ort", {})
    web = parity.get("ort_web", {})
    ids = parity.get("text_ids", {})
    texts = versions["parity_invented"] + versions["parity_t2_dev"]
    parity_ok = (
        parity.get("archive_sha256") == archive_sha256
        and parity.get("t2_dev_sha256") == t2_dev_sha256
        and native.get("version") == versions["native_ort"]
        and native.get("graph_optimization") == versions["graph_optimization"]
        and web.get("version") == versions["ort_web"]
        and web.get("execution_provider") == "wasm"
        and len(ids.get("invented", [])) == versions["parity_invented"]
        and len(ids.get("t2_dev", [])) == versions["parity_t2_dev"]
        and agreement == {"matched": texts, "total": texts}
    )
    checks = [
        _guarded(
            "web champion recall",
            lambda: paired("web champion recall", "n_protected", "n_entities"),
        ),
        _guarded(
            "web champion character precision",
            lambda: paired("web champion character precision", "correct_chars", "predicted_chars"),
        ),
        _guarded("model size", lambda: _size(score.get("size_bytes"), release)),
        _check(
            "browser parity",
            parity_ok,
            f"{agreement.get('matched')}/{agreement.get('total')} texts with equal labelled "
            f"spans, ORT Web {web.get('version')} vs native {native.get('version')} at "
            f"{native.get('graph_optimization')}",
        ),
    ]
    return ("PASS" if all(check["passed"] for check in checks) else "FAIL"), checks


def fractions(checks: list[dict]) -> dict[str, dict[str, str]]:
    """The challenger and champion fractions of the paired checks, for the record."""
    found = {}
    pattern = re.compile(r"challenger (\d+/\d+) (?:>=|<) champion (\d+/\d+)")
    for check in checks:
        if match := pattern.fullmatch(check["detail"]):
            found[check["name"]] = {"challenger": match[1], "champion": match[2]}
    return found


# The registry


def release_config(params: Path = PARAMS) -> dict:
    import yaml

    return yaml.safe_load(params.read_bytes())["quality_gate"]["release"]


def _policy(params: Path):
    from pii_pseudonymizer import registry

    try:
        return registry._approved_policy(params, PROFILE)
    except registry.PublicationError as exc:
        raise ChampionError(str(exc)) from None


def verify_version(client, channel: str, version, params: Path = PARAMS) -> dict:
    """Recheck a registered version against its gate and return its champion record.

    Uses the publishers' own checks: a READY version that is not archived, whose gate run still
    records PASS for its SHA-256 under the approved params.yaml, and whose source, run and tags
    are the ones the publisher registered, including the archive URI and GCS generation.
    """
    from pii_pseudonymizer import registry
    from pii_pseudonymizer import web_delivery as web

    name = CHANNELS[channel]
    tags = version.tags
    digest, generation = tags.get("model_sha256", ""), tags.get("archive_generation", "")
    if (
        version.name != name
        or version.status != "READY"
        or version.current_stage == "Archived"
        or not _SHA256.fullmatch(digest)
        or not _GENERATION.fullmatch(generation)
    ):
        raise ChampionError(f"{name} version {version.version} is not a ready, verified archive")
    policy = _policy(params)
    try:
        if channel == "desktop":
            bucket, object_name, _ = registry._verify_published_version(client, version, policy)
            uri = f"gs://{bucket}/{object_name}"
        else:
            roots = web._web_evidence(client, policy, tags.get("gate_run_id", ""), digest)
            training_root, gate_root, evidence = roots
            bucket = registry._gcs_path(training_root)[0]
            if registry._gcs_path(gate_root)[0] != bucket:
                raise ChampionError("The gate and training artifacts need the same GCS bucket")
            uri = f"gs://{bucket}/{web.object_name(digest)}"
            evidence |= {"archive_uri": uri, "archive_generation": generation}
            registry._verify_version(client, version, uri.removesuffix("/model.tar.gz"), evidence)
    except (registry.PublicationError, web.WebDeliveryError) as exc:
        raise ChampionError(f"{name} version {version.version}: {exc}") from None
    return {
        "channel": channel,
        "registered_model": name,
        "version": int(version.version),
        "archive_sha256": digest,
        "archive_uri": uri,
        "archive_generation": generation,
        "gate_run_id": tags["gate_run_id"],
    }


def current_alias(client, channel: str) -> int | None:
    aliases = dict(client.get_registered_model(CHANNELS[channel]).aliases or {})
    value = aliases.get(ALIAS)
    return None if value is None else int(value)


def _versions(client, name: str):
    token = None
    while True:
        page = client.search_model_versions(
            f"name = '{name}'", order_by=["version_number DESC"], page_token=token
        )
        yield from sorted(page, key=lambda version: -int(version.version))
        token = page.token
        if not token:
            return


def resolve(
    client,
    channel: str,
    bootstrap: str | None = None,
    params: Path = PARAMS,
    *,
    skip_gate_run_id: str | None = None,
) -> dict:
    """The channel's champion: the alias, or before the first promotion the bootstrap SHA-256.

    `skip_gate_run_id` leaves out, before the first promotion, a version published from that
    gate run: a publication compares the champion its gate scored with the champion as it was
    without its own registration.
    """
    name = CHANNELS[channel]
    number = current_alias(client, channel)
    if number is not None:
        version = client.get_model_version(name, str(number))
        return verify_version(client, channel, version, params) | {"source": "alias"}
    if not bootstrap or not _SHA256.fullmatch(bootstrap):
        raise ChampionError(f"{name} has no {ALIAS} alias and no bootstrap SHA-256")
    for version in _versions(client, name):
        if version.tags.get("model_sha256") != bootstrap:
            continue
        if skip_gate_run_id and version.tags.get("gate_run_id") == skip_gate_run_id:
            continue
        try:
            return verify_version(client, channel, version, params) | {"source": "bootstrap"}
        except ChampionError:
            print(f"Skipped {name} version {version.version}: its checks failed.")
    raise ChampionError(f"{name} has no verified version of the bootstrap SHA-256")


def bootstrap_sha256(channel: str, params: Path = PARAMS) -> str | None:
    """The champion's archive before the first promotion: the release pin, or the web pin."""
    if channel == "desktop":
        return release_config(params).get("champion_archive_sha256")
    return WEB_BOOTSTRAP_SHA256


def gate_champion(client, gate_run_id: str, channel: str) -> dict:
    """The champion a gate run was scored against, from its own parameters."""
    from mlflow.exceptions import MlflowException

    if not _RUN_ID.fullmatch(gate_run_id or ""):
        raise ChampionError("Pass the gate run ID of this workflow run")
    try:
        params = client.get_run(gate_run_id).data.params
    except MlflowException as exc:
        raise ChampionError(f"Cannot read the gate run ({exc.error_code})") from None
    expected = {
        "gate_status": "PASS",
        "gate_rule": RULE,
        "gate_channel": channel,
        "champion.registered_model": CHANNELS[channel],
    }
    version = params.get("champion.version", "")
    if (
        any(params.get(key) != value for key, value in expected.items())
        or not version.isdigit()
        or not _SHA256.fullmatch(params.get("champion.archive_sha256", ""))
        or params.get("champion.source") not in ("alias", "bootstrap")
    ):
        raise ChampionError("The gate run did not record a champion/challenger PASS")
    return {
        "version": int(version),
        "archive_sha256": params["champion.archive_sha256"],
        "source": params["champion.source"],
    }


def check_current(client, channel: str, gate_run_id: str, params: Path = PARAMS) -> dict:
    """Refuse a publication whose gate scored another champion than the current one.

    Runs before any side effect. The current champion is resolved as the gate resolved it,
    without a version an earlier attempt of the same job registered; an alias that an earlier
    attempt already moved to this gate's version counts as current, so a retried job can finish.
    """
    scored = gate_champion(client, gate_run_id, channel)
    current = resolve(
        client, channel, bootstrap_sha256(channel, params), params, skip_gate_run_id=gate_run_id
    )
    same = (current["version"], current["archive_sha256"], current["source"]) == (
        scored["version"],
        scored["archive_sha256"],
        scored["source"],
    )
    # An earlier attempt of this job already moved the alias to this gate's version.
    done = current["source"] == "alias" and current["gate_run_id"] == gate_run_id
    if not same and not done:
        raise ChampionError(
            f"The {CHANNELS[channel]} champion is now v{current['version']} "
            f"({current['source']}); this gate scored v{scored['version']}. Run the gate again"
        )
    return current | {"scored": scored}


def fetch(record: dict, out: Path) -> None:
    """Download the record's exact GCS generation and check its SHA-256 (and web manifest)."""
    from google.cloud import storage

    from pii_pseudonymizer import web_delivery as web

    digest = record.get("archive_sha256", "")
    generation = str(record.get("archive_generation", ""))
    match = re.fullmatch(r"gs://([a-z0-9][a-z0-9._-]*)/(.+)", record.get("archive_uri", ""))
    if not _SHA256.fullmatch(digest) or not match or not _GENERATION.fullmatch(generation):
        raise ChampionError("The champion record does not name an archive generation")
    if out.exists():
        raise ChampionError(f"{out} exists")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".champion-", dir=out.parent) as temporary:
        downloaded = Path(temporary) / out.name
        number = int(generation)
        storage.Client().bucket(match[1]).blob(match[2], generation=number).download_to_filename(
            str(downloaded), raw_download=True, if_generation_match=number
        )
        with downloaded.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
                raise ChampionError("The stored archive SHA-256 differs from the registry")
        if record.get("channel") == "web":
            files = web.read_manifest(downloaded, digest)["files"]
            if "files" in record and record["files"] != files:
                raise ChampionError("The archive's files differ from the record")
            record["files"] = files
        downloaded.replace(out)


def read_record(path: Path, channel: str | None = None) -> dict:
    record = json.loads(path.read_bytes())
    if (
        record.get("channel") not in CHANNELS
        or (channel and record["channel"] != channel)
        or record.get("registered_model") != CHANNELS[record["channel"]]
        or type(record.get("version")) is not int
        or record["version"] <= 0
        or not _SHA256.fullmatch(record.get("archive_sha256", ""))
        or not _GENERATION.fullmatch(str(record.get("archive_generation", "")))
        or not _RUN_ID.fullmatch(record.get("gate_run_id", ""))
    ):
        raise ChampionError(f"{path} is not a champion record")
    return record


def _move(client, channel: str, version: int, expected: int | None) -> int | None:
    """Compare-and-set: point the alias at `version` if it still names `expected`.

    Every writer runs in the `demo-model-publish` concurrency group of the two workflows, so
    the read, the set and the read back are not interleaved with another move.
    """
    name = CHANNELS[channel]
    current = current_alias(client, channel)
    if current != expected:
        raise ChampionError(
            f"The {name} champion changed since it was read (now {current}, expected {expected})"
        )
    client.set_registered_model_alias(name, ALIAS, str(version))
    if current_alias(client, channel) != version:
        raise ChampionError(f"The {name} {ALIAS} alias did not move to version {version}")
    return current


def promote(client, channel: str, version: int, gate_run_id: str, params: Path = PARAMS) -> dict:
    """Move the channel's alias to a version whose gate beat the current champion.

    Refuses unless the version verifies, was published from this gate run, and the gate run
    recorded PASS under the champion/challenger rule against the version that is still the
    alias (or, before the first promotion, with no alias set). A move already done by an earlier
    attempt of the same job is not repeated.
    """
    name = CHANNELS[channel]
    record = verify_version(client, channel, client.get_model_version(name, str(version)), params)
    if record["gate_run_id"] != gate_run_id:
        raise ChampionError("The version was not published from this gate run")
    scored = gate_champion(client, gate_run_id, channel)
    if current_alias(client, channel) == version:
        return record | {"previous": None, "already": True}
    expected = scored["version"] if scored["source"] == "alias" else None
    if expected is None:
        # Before the first promotion: the bootstrap champion must still be the one scored.
        bootstrap = resolve(
            client, channel, bootstrap_sha256(channel, params), params, skip_gate_run_id=gate_run_id
        )
        if (bootstrap["source"], bootstrap["version"]) != ("bootstrap", scored["version"]):
            raise ChampionError(
                f"The {name} champion changed since it was read (now v{bootstrap['version']}, "
                f"{bootstrap['source']}; the gate scored v{scored['version']})"
            )
    previous = _move(client, channel, version, expected)
    return record | {"previous": previous, "already": False}


def ensure_web_gate_commit(repository: Path, gate_sha: str) -> None:
    """Load the exact commit recorded by the registry for a browser runtime comparison."""
    import subprocess

    if not re.fullmatch(r"[0-9a-f]{40}", gate_sha):
        raise ChampionError("The web version does not record its gate commit")

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(repository), *args], capture_output=True, text=True, check=False
        )

    # A full checkout can still lack an earlier release's commit. Fetch only that commit
    # and its tree, without checking out code or creating any local or remote refs.
    if git("cat-file", "-t", gate_sha).stdout.strip() == "commit":
        return
    result = git(
        "fetch",
        "--depth=1",
        "--no-tags",
        "--no-write-fetch-head",
        "--no-recurse-submodules",
        "--refmap=",
        "origin",
        gate_sha,
    )
    if result.returncode or git("cat-file", "-t", gate_sha).stdout.strip() != "commit":
        raise ChampionError(f"Cannot load web gate commit {gate_sha} from origin")


def browser_runtime_changes(repository: Path, gate_sha: str, commit: str) -> list[str]:
    """Browser runtime files that differ between a web version's gate commit and `commit`."""
    import subprocess

    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ChampionError("Invalid browser runtime commit")
    ensure_web_gate_commit(repository, gate_sha)
    result = subprocess.run(
        ["git", "-C", str(repository), "diff", "--name-only", gate_sha, commit, "--"]
        + [path.rstrip("/") for path in BROWSER_RUNTIME],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise ChampionError("Cannot compare the browser runtime with the web version's gate commit")
    return sorted(line for line in result.stdout.splitlines() if line)


def prepare_rollback(
    client,
    channel: str,
    version: int,
    sha256: str,
    out: Path,
    params: Path = PARAMS,
    *,
    repository: Path | None = None,
    commit: str | None = None,
) -> dict:
    """Verify an earlier version and its archive bytes before a rollback moves the alias.

    Desktop: only versions of the archive pinned in quality_gate.release, because the desktop
    rule requires the champion to be that archive. Web: only versions whose gate checked the
    browser runtime that `commit` (the code the site is staged from) ships.
    """
    name = CHANNELS[channel]
    if not _SHA256.fullmatch(sha256):
        raise ChampionError("Pass the archive SHA-256 of the version to roll back to")
    current = current_alias(client, channel)
    if current is None:
        raise ChampionError(f"{name} has no {ALIAS} alias to roll back from")
    if version >= current:
        raise ChampionError(
            f"Roll back to a version before the champion v{current}: a newer model goes through "
            "the gate"
        )
    if channel == "desktop" and sha256 != bootstrap_sha256("desktop", params):
        raise ChampionError(
            "A desktop rollback must stay on the archive pinned in quality_gate.release: the "
            "desktop gate requires that champion. Change the pin in a reviewed pull request first"
        )
    candidate = client.get_model_version(name, str(version))
    if candidate.tags.get("model_sha256") != sha256:
        raise ChampionError(f"{name} version {version} does not record this archive SHA-256")
    record = verify_version(client, channel, candidate, params)
    # The gate commit of the target, from its verified record: the workflow checks its CI run
    # and its merged pull request before any alias or Hosting change.
    gate_sha = candidate.tags.get("gate.git_sha", "")
    if not re.fullmatch(r"[0-9a-f]{40}", gate_sha):
        raise ChampionError(f"{name} version {version} does not record its gate commit")
    record["gate_git_sha"] = gate_sha
    if channel == "web":
        if repository is None or commit is None:
            raise ChampionError("A web rollback needs the code it stages the site from")
        if changed := browser_runtime_changes(repository, gate_sha, commit):
            raise ChampionError(
                f"The browser runtime changed since v{version} was gated ({', '.join(changed)}). "
                "Roll back with the code it was gated with, or gate it again"
            )
    fetch(record, out)
    return record | {"rollback_from": current}


def move(client, record: dict) -> int | None:
    """Move the alias for a prepared rollback, if the champion is still the one it replaces."""
    if current_alias(client, record["channel"]) == record["version"]:
        return record["version"]
    return _move(client, record["channel"], record["version"], record["rollback_from"])


# Keeping the live site and the web alias together

_SERVING = re.compile(rf"{WEB_MODEL} v([1-9][0-9]*)\b")
_REPLACES = re.compile(r"Replaces (sites/[a-z0-9-]+/versions/[A-Za-z0-9_-]+)")


def serving_version(live: dict | None) -> int | None:
    """The pii-student-web version a Hosting release names in its message, if any."""
    match = _SERVING.search((live or {}).get("message", ""))
    return int(match[1]) if match else None


def web_plan(live: dict | None, champion_version: int, target_version: int) -> dict:
    """What a web promotion or rollback does first, from the live release and the champion.

    deploy: the site serves the champion, release the target. finish: an earlier attempt
    released the target but did not move the alias, check the live site and move it.
    restore: the site serves another version, release the one it replaced first. refuse: the
    live release does not say what it serves or what it replaced.
    """
    serving = serving_version(live)
    if live and serving == champion_version:
        return {"action": "deploy", "previous": live["version"], "serving": serving}
    if live and serving == target_version:
        return {"action": "finish", "serving": serving}
    replaced = _REPLACES.search((live or {}).get("message", ""))
    if replaced:
        return {"action": "restore", "version": replaced[1], "serving": serving}
    return {
        "action": "refuse",
        "serving": serving,
        "reason": f"the site serves {serving or 'an unknown version'} and the champion is "
        f"v{champion_version}; release the champion's Hosting version by hand",
    }


def web_recovery(
    before: dict | None, now: dict | None, alias: int | None, target: int
) -> str | None:
    """The Hosting version to release again after a failed or cancelled web step, or None.

    When the alias reached the target, the site and the alias agree. Otherwise the site must
    not serve the target: if the live release changed during the job, the release from before
    the job is put back; if it was already the target's (a retry that could not finish), the
    release it replaced is.
    """
    if alias == target or not now:
        return None
    if before and now.get("version") != before.get("version"):
        return before["version"]
    if serving_version(now) == target and (replaced := _REPLACES.search(now.get("message", ""))):
        return replaced[1]
    return None


def check_offer(record: dict) -> None:
    """Check that the demo backend offers the desktop champion of the record."""
    from urllib.error import URLError

    from pii_pseudonymizer import demo_publish
    from pii_pseudonymizer.tracking import validate_tracking_uri

    origin = os.environ.get("DEMO_BACKEND_URL", "").rstrip("/")
    token = os.environ.get("DEMO_BACKEND_TOKEN", "")
    validate_tracking_uri(origin)
    if not token:
        raise ChampionError("Configure the demo backend token")
    try:
        demo_publish.check_offer(
            origin, token, record["version"], record["archive_sha256"], record["gate_run_id"]
        )
    except demo_publish.DemoError as exc:
        raise ChampionError(str(exc)) from None
    except URLError as exc:
        status = getattr(exc, "code", type(exc).__name__)
        raise ChampionError(f"Backend offer request failed ({status})") from None


# The command line


def _client():
    from pii_pseudonymizer import registry

    os.environ["MLFLOW_HTTP_REQUEST_MAX_RETRIES"] = "0"
    os.environ["MLFLOW_ALLOW_HTTP_REDIRECTS"] = "false"
    return registry._client()


def _append(variable: str, text: str) -> None:
    if target := os.environ.get(variable):
        with Path(target).open("a", encoding="utf-8") as handle:
            handle.write(text + "\n")


def _write(path: Path, record: dict) -> None:
    if path.exists():
        raise ChampionError(f"{path} exists")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _outputs(prefix: str, record: dict) -> None:
    _append(
        "GITHUB_OUTPUT",
        "\n".join(
            f"{prefix}{key}={record[key]}"
            for key in ("version", "archive_sha256", "archive_generation", "gate_run_id", "source")
            if key in record
        ),
    )


def _json(path: Path):
    return json.loads(path.read_bytes())


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    resolving = commands.add_parser("resolve", help="read and verify a channel's champion")
    resolving.add_argument("--channel", choices=CHANNELS, required=True)
    resolving.add_argument("--out", type=Path, required=True)
    fetching = commands.add_parser("fetch", help="download a record's exact archive")
    fetching.add_argument("--record", type=Path, required=True)
    fetching.add_argument("--out", type=Path, required=True)
    checking = commands.add_parser("check", help="refuse a gate scored against a stale champion")
    checking.add_argument("--channel", choices=CHANNELS, required=True)
    checking.add_argument("--gate-run-id", required=True)
    promoting = commands.add_parser("promote", help="move the alias after a PASS")
    promoting.add_argument("--channel", choices=CHANNELS, required=True)
    promoting.add_argument("--version", type=int, required=True)
    promoting.add_argument("--gate-run-id", required=True)
    rolling = commands.add_parser("rollback-check", help="verify a version to roll back to")
    rolling.add_argument("--channel", choices=CHANNELS, required=True)
    rolling.add_argument("--version", type=int, required=True)
    rolling.add_argument("--sha256", required=True)
    rolling.add_argument("--out", type=Path, required=True)
    rolling.add_argument("--record", type=Path, required=True)
    rolling.add_argument("--repository", type=Path, default=Path("."))
    rolling.add_argument("--commit", help="the commit the web site is staged from")
    moving = commands.add_parser("move", help="move the alias for a checked rollback")
    moving.add_argument("--record", type=Path, required=True)
    offering = commands.add_parser("check-offer", help="check the demo backend's desktop offer")
    offering.add_argument("--record", type=Path, required=True)
    planning = commands.add_parser("web-plan", help="what the web job does with the live site")
    planning.add_argument("--live", type=Path, required=True)
    planning.add_argument("--target", type=int, required=True)
    planning.add_argument("--out", type=Path, required=True)
    plan_from = planning.add_mutually_exclusive_group(required=True)
    plan_from.add_argument("--gate-run-id", help="publication: the champion this gate scored")
    plan_from.add_argument("--rollback", type=Path, help="rollback: its checked record")
    recovering = commands.add_parser("web-recover", help="the release to put back, if any")
    recovering.add_argument("--before", type=Path, required=True)
    recovering.add_argument("--now", type=Path, required=True)
    recovering.add_argument("--target", type=int, required=True)
    recovering.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        match args.command:
            case "resolve":
                bootstrap = bootstrap_sha256(args.channel)
                record = resolve(_client(), args.channel, bootstrap)
                _write(args.out, record)
                _outputs("", record)
                print(
                    f"{args.channel} champion: models:/{record['registered_model']}/"
                    f"{record['version']} ({record['source']}), {record['archive_sha256']}"
                )
            case "fetch":
                record = read_record(args.record)
                fetch(record, args.out)
                print(
                    f"Fetched {record['archive_sha256']} at generation "
                    f"{record['archive_generation']}"
                )
            case "check":
                current = check_current(_client(), args.channel, args.gate_run_id)
                print(
                    f"The {args.channel} champion is still the one this gate scored: "
                    f"v{current['scored']['version']} ({current['scored']['source']})"
                )
            case "promote":
                record = promote(_client(), args.channel, args.version, args.gate_run_id)
                previous = "none" if record["previous"] is None else f"v{record['previous']}"
                _append(
                    "GITHUB_STEP_SUMMARY",
                    f"- Champion alias of `{record['registered_model']}`: {previous} -> "
                    f"v{record['version']}" + (" (already moved)" if record["already"] else ""),
                )
                print(f"{record['registered_model']}@{ALIAS} -> {record['version']}")
            case "rollback-check":
                record = prepare_rollback(
                    _client(),
                    args.channel,
                    args.version,
                    args.sha256,
                    args.out,
                    repository=args.repository,
                    commit=args.commit,
                )
                _write(args.record, record)
                print(
                    f"Verified {record['registered_model']} v{record['version']} "
                    f"({record['archive_sha256']}), champion now v{record['rollback_from']}"
                )
            case "move":
                record = _json(args.record)
                read_record(args.record)
                previous = move(_client(), record)
                _append(
                    "GITHUB_STEP_SUMMARY",
                    "\n".join(
                        [
                            "## Rollback",
                            "",
                            f"- Channel: `{record['channel']}`",
                            f"- Champion alias of `{record['registered_model']}`: "
                            f"v{previous} -> v{record['version']}",
                            f"- Archive SHA-256: `{record['archive_sha256']}`",
                            f"- Archive generation: `{record['archive_generation']}`",
                            f"- Gate run of that version: `{record['gate_run_id']}`",
                        ]
                    ),
                )
                print(f"{record['registered_model']}@{ALIAS} -> {record['version']}")
            case "check-offer":
                record = read_record(args.record, "desktop")
                check_offer(record)
                _append(
                    "GITHUB_STEP_SUMMARY",
                    f"- The demo backend offers `models:/{DESKTOP_MODEL}/{record['version']}`.",
                )
                print(f"The demo backend offers version {record['version']}")
            case "web-plan":
                if args.rollback:
                    champion_version = _json(args.rollback)["rollback_from"]
                else:
                    champion_version = gate_champion(_client(), args.gate_run_id, "web")["version"]
                plan = web_plan(_json(args.live), champion_version, args.target)
                args.out.write_text(json.dumps(plan) + "\n", encoding="utf-8")
                print(f"Web plan: {plan['action']} (the site serves v{plan.get('serving')})")
                if plan["action"] == "refuse":
                    raise ChampionError(plan["reason"])
            case "web-recover":
                before = _json(args.before) if args.before.is_file() else None
                now = _json(args.now) if args.now.is_file() else None
                version = web_recovery(before, now, current_alias(_client(), "web"), args.target)
                args.out.write_text((version or "") + "\n", encoding="utf-8")
                print(f"Release to put back: {version or 'none'}")
    except ChampionError as exc:
        parser.exit(1, f"Champion {args.command} failed. {exc}\n")
    except Exception as exc:
        # Client and remote messages can carry URLs or tokens: log the type only.
        parser.exit(1, f"Champion {args.command} failed ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
