"""The champion/challenger rules, the alias moves and the workflows that run them."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from pii_pseudonymizer import champion

ROOT = Path(__file__).resolve().parents[1]
DATASET = "d" * 64
CHAMPION_SHA = "a" * 64
CANDIDATE_SHA = "c" * 64
RELEASE = yaml.safe_load((ROOT / "params.yaml").read_text())["quality_gate"]["release"]
INT8 = {
    "precision": "int8",
    "quantized_engine": "onednn",
    "activation_range": "reduced",
    "float_activation_layers": "()",
    "torch_version": "2.15.0+cpu",
}


def row(model, protected, correct=12063, predicted=12754, **changes):
    values = {
        "model": model,
        "dataset": "t2-dev",
        "dataset_sha256": DATASET,
        "cpu": "AMD EPYC",
        "threads": "4",
        "n_protected": str(protected),
        "n_entities": "1080",
        "correct_chars": str(correct),
        "predicted_chars": str(predicted),
        "size_bytes": "154172538",
        "model_sha256": CANDIDATE_SHA,
    }
    return values | changes


def latency(p95):
    return {
        "latency_inputs": "30",
        "latency_calls": "300",
        "latency_ids_sha256": "e" * 64,
        "latency_p95_ms_raw": str(p95),
    }


def job(recall=956, champion_recall=956, *, teacher_recall=1000, swiss=(99, 100), **changes):
    rows = [
        row("checkpoint", recall, **latency(100)) | changes.pop("candidate", {}),
        row("champion", champion_recall, model_sha256=CHAMPION_SHA) | changes.pop("champion", {}),
        row(
            "teacher",
            teacher_recall,
            size_bytes="1244444426",
            model_sha256="t" * 64,
            **latency(150),
        )
        | changes.pop("teacher", {}),
    ]
    found, total = swiss
    per_type = [
        {
            "model": "regex+checkpoint",
            "label": label,
            "n_protected": str(found if label == "AVS" else 10),
            "n_entities": str(total if label == "AVS" else 10),
            "dataset_sha256": DATASET,
            "model_sha256": CANDIDATE_SHA,
        }
        for label in ("AVS", "IBAN", "PHONE")
    ]
    runtime = {"models": {"checkpoint": dict(INT8), "champion": dict(INT8)}}
    runtime["models"] |= changes.pop("runtime", {})
    record = {"archive_sha256": CHAMPION_SHA, "version": 4}
    release = RELEASE | {"champion_archive_sha256": CHAMPION_SHA} | changes.pop("release", {})
    assert not changes
    return rows, per_type, runtime, record, release


def decide(*args, **kwargs):
    rows, per_type, runtime, record, release = job(*args, **kwargs)
    return champion.decide_desktop(rows, per_type, runtime, record, release, DATASET)


def failed(checks):
    return [check["name"] for check in checks if not check["passed"]]


# The desktop rule


def test_desktop_equal_scores_pass():
    verdict, checks = decide()
    assert verdict == "PASS"
    assert checks[0] == {
        "name": "champion recall",
        "passed": True,
        "detail": "challenger 956/1080 >= champion 956/1080",
    }
    assert champion.fractions(checks) == {
        "champion recall": {"challenger": "956/1080", "champion": "956/1080"},
        "champion character precision": {"challenger": "12063/12754", "champion": "12063/12754"},
    }


def test_desktop_one_entity_less_than_the_champion_fails():
    verdict, checks = decide(recall=955)
    assert verdict == "FAIL"
    assert failed(checks) == ["champion recall"]
    assert checks[0]["detail"] == "challenger 955/1080 < champion 956/1080"


def test_desktop_better_recall_passes_and_the_control_fails():
    assert decide(recall=957)[0] == "PASS"
    verdict, checks = decide(recall=895)
    assert verdict == "FAIL" and "champion recall" in failed(checks)


@pytest.mark.parametrize(
    ("correct", "predicted", "verdict"),
    [(12063, 12754, "PASS"), (12062, 12754, "FAIL"), (12064, 12755, "PASS"), (0, 0, "FAIL")],
)
def test_desktop_character_precision_tie_passes(correct, predicted, verdict):
    result, checks = decide(
        candidate={"correct_chars": str(correct), "predicted_chars": str(predicted)}
    )
    assert result == verdict
    assert failed(checks) == ([] if verdict == "PASS" else ["champion character precision"])


@pytest.mark.parametrize(("teacher", "verdict"), [(1000, "PASS"), (1001, "FAIL")])
def test_desktop_teacher_recall_ratio_is_exact(teacher, verdict):
    # 950/1000 is exactly 95/100 and passes; 950/1001 is below it.
    assert decide(recall=950, champion_recall=950, teacher_recall=teacher)[0] == verdict


def test_desktop_swiss_recall_fraction():
    _, checks = decide(swiss=(100, 100))
    swiss = next(check for check in checks if check["name"] == "Swiss recall")
    assert swiss == {"name": "Swiss recall", "passed": True, "detail": "120/120 >= 99/100"}
    _, checks = decide(swiss=(98, 100))
    swiss = next(check for check in checks if check["name"] == "Swiss recall")
    assert swiss["detail"] == "118/120 < 99/100" and not swiss["passed"]


@pytest.mark.parametrize(("size", "verdict"), [(155555553, "PASS"), (155555554, "FAIL")])
def test_desktop_size_is_at_most_an_eighth_of_the_teacher(size, verdict):
    assert decide(candidate={"size_bytes": str(size)})[0] == verdict


@pytest.mark.parametrize(("p95", "verdict"), [(100, "PASS"), (100.0001, "FAIL")])
def test_desktop_p95_is_at_most_two_thirds_of_the_teacher(p95, verdict):
    assert decide(candidate={"latency_p95_ms_raw": str(p95)})[0] == verdict


@pytest.mark.parametrize(
    ("changes", "check"),
    [
        ({"champion": {"model_sha256": "f" * 64}}, "champion recall"),
        ({"champion": {"cpu": "Other CPU"}}, "champion recall"),
        ({"champion": {"dataset_sha256": "f" * 64}}, "champion recall"),
        ({"champion": {"n_entities": "1079"}}, "champion recall"),
        ({"runtime": {"champion": dict(INT8, activation_range="full")}}, "champion recall"),
        ({"runtime": {"champion": {"precision": "fp32"}}}, "champion recall"),
        ({"teacher": {"latency_ids_sha256": "0" * 64}}, "p95 latency"),
        ({"candidate": {"latency_calls": "90"}, "teacher": {"latency_calls": "90"}}, "p95 latency"),
        ({"candidate": {"latency_calls": "1"}, "teacher": {"latency_calls": "1"}}, "p95 latency"),
        (
            {"candidate": {"latency_inputs": "29"}, "teacher": {"latency_inputs": "29"}},
            "p95 latency",
        ),
        ({"release": {"champion_archive_sha256": "b" * 64}}, "champion release pins"),
    ],
)
def test_desktop_inconsistent_evidence_fails(changes, check):
    verdict, checks = decide(**changes)
    assert verdict == "FAIL"
    assert check in failed(checks)


def test_desktop_fp32_challenger_is_compared_with_the_int8_champion():
    runtime = {"checkpoint": {"precision": "fp32", "torch_version": "2.15.0+cpu"}}
    verdict, checks = decide(recall=806, runtime=runtime)
    assert verdict == "FAIL"
    assert checks[0]["detail"] == "challenger 806/1080 < champion 956/1080"


def test_desktop_without_an_evaluation_fails_with_one_check():
    rows, per_type, runtime, record, release = job()
    verdict, checks = champion.decide_desktop([], [], {}, record, release, DATASET)
    assert verdict == "FAIL"
    assert checks == [
        {
            "name": "T2-dev evaluation",
            "passed": False,
            "detail": "no T2-dev evaluation results for checkpoint in this job",
        }
    ]


# The web rule

VERSIONS = {
    "graph_optimization": "basic",
    "native_ort": "1.32.0",
    "ort_web": "1.31.1",
    "parity_invented": 5,
    "parity_t2_dev": 100,
}
WEB_RUNTIME = "onnxruntime 1.32.0 CPUExecutionProvider intra_op_threads=4 graph_optimization=basic"


def score(sha256, protected=952, correct=12019, predicted=12688, **changes):
    return {
        "archive_sha256": sha256,
        "dataset_sha256": DATASET,
        "graph_optimization": "basic",
        "counts": {
            "n_protected": protected,
            "n_entities": 1080,
            "correct_chars": correct,
            "predicted_chars": predicted,
        },
        "runtime": f"{WEB_RUNTIME} onnx@{sha256}",
        "cpu": "AMD EPYC",
        "machine": "x86_64",
        "size_bytes": 154729303,
    } | changes


def parity(matched=105, **changes):
    return {
        "archive_sha256": CANDIDATE_SHA,
        "t2_dev_sha256": DATASET,
        "native_ort": {"version": "1.32.0", "graph_optimization": "basic"},
        "ort_web": {"version": "1.31.1", "execution_provider": "wasm"},
        "text_ids": {"invented": ["i"] * 5, "t2_dev": ["t"] * 100},
        "span_agreement": {"matched": matched, "total": 105},
    } | changes


def web(candidate=None, champion_score=None, parity_record=None, champion_sha=CHAMPION_SHA):
    return champion.decide_web(
        candidate or score(CANDIDATE_SHA),
        champion_score or score(champion_sha),
        parity_record or parity(),
        CANDIDATE_SHA,
        {"archive_sha256": champion_sha, "version": 1},
        RELEASE,
        DATASET,
        VERSIONS,
    )


def test_web_equal_scores_pass_even_for_another_export_of_the_same_model():
    verdict, checks = web()
    assert verdict == "PASS"
    assert [check["name"] for check in checks] == [
        "web champion recall",
        "web champion character precision",
        "model size",
        "browser parity",
    ]
    assert checks[0]["detail"] == "challenger 952/1080 >= champion 952/1080"


def test_web_republishing_the_champion_bytes_passes():
    same = score(CANDIDATE_SHA)
    assert web(same, same, champion_sha=CANDIDATE_SHA)[0] == "PASS"


@pytest.mark.parametrize(
    ("candidate", "failed_check"),
    [
        (score(CANDIDATE_SHA, protected=951), "web champion recall"),
        (score(CANDIDATE_SHA, correct=12018), "web champion character precision"),
        (score(CANDIDATE_SHA, size_bytes=155555554), "model size"),
    ],
)
def test_web_one_entity_or_character_less_fails(candidate, failed_check):
    verdict, checks = web(candidate)
    assert verdict == "FAIL"
    assert failed(checks) == [failed_check]


def test_web_precision_tie_at_another_scale_passes():
    candidate = score(CANDIDATE_SHA, correct=24038, predicted=25376)
    assert web(candidate)[0] == "PASS"


@pytest.mark.parametrize(
    "champion_score",
    [
        score(CHAMPION_SHA, cpu="Other CPU"),
        score(CHAMPION_SHA, runtime=f"onnxruntime 1.31.0 onnx@{CHAMPION_SHA}"),
        score(CHAMPION_SHA, graph_optimization="all"),
        score(CHAMPION_SHA, dataset_sha256="f" * 64),
        score("b" * 64),
    ],
)
def test_web_champion_scored_elsewhere_is_missing_evidence(champion_score):
    verdict, checks = web(champion_score=champion_score)
    assert verdict == "FAIL"
    assert failed(checks) == ["web champion recall", "web champion character precision"]
    assert checks[0]["detail"].startswith("missing evidence")


def test_web_without_a_champion_fails():
    verdict, checks = champion.decide_web(
        score(CANDIDATE_SHA),
        {},
        parity(),
        CANDIDATE_SHA,
        {"archive_sha256": None, "version": None},
        RELEASE,
        DATASET,
        VERSIONS,
    )
    assert verdict == "FAIL"
    assert "no web champion" in checks[0]["detail"]


@pytest.mark.parametrize(
    "parity_record",
    [parity(matched=104), parity(archive_sha256=CHAMPION_SHA), parity(t2_dev_sha256="f" * 64)],
)
def test_web_browser_parity_is_still_required(parity_record):
    verdict, checks = web(parity_record=parity_record)
    assert verdict == "FAIL"
    assert failed(checks) == ["browser parity"]


# The alias


class Registry:
    """The registry calls champion.py makes, with the gate runs of each version."""

    def __init__(self):
        self.aliases = {"pii-student-demo": {}, "pii-student-web": {}}
        self.versions = {}
        self.runs = {}
        self.moves = []

    def add(self, name, number, digest, gate_run_id, **gate):
        tags = {
            "model_sha256": digest,
            "archive_generation": str(100 + number),
            "gate_run_id": gate_run_id,
        }
        self.versions[name, number] = SimpleNamespace(
            name=name, version=str(number), status="READY", current_stage="None", tags=tags
        )
        self.runs[gate_run_id] = SimpleNamespace(data=SimpleNamespace(params=gate))

    def get_registered_model(self, name):
        return SimpleNamespace(name=name, aliases=dict(self.aliases[name]))

    def get_model_version(self, name, version):
        return self.versions[name, int(version)]

    def get_run(self, run_id):
        return self.runs[run_id]

    def set_registered_model_alias(self, name, alias, version):
        assert alias == champion.ALIAS
        self.moves.append((name, int(version)))
        self.aliases[name][alias] = version

    def search_model_versions(self, filter_string, *, order_by, page_token):
        name = filter_string.split("'")[1]
        found = [self.versions[key] for key in sorted(self.versions) if key[0] == name]

        class Page(list):
            token = None

        return Page(found)


def verified(client, channel, version, params=None):
    if version.tags.get("broken"):
        raise champion.ChampionError("does not verify")
    return {
        "channel": channel,
        "registered_model": version.name,
        "version": int(version.version),
        "archive_sha256": version.tags["model_sha256"],
        "archive_uri": f"gs://bucket/{version.tags['model_sha256']}/model.tar.gz",
        "archive_generation": version.tags["archive_generation"],
        "gate_run_id": version.tags["gate_run_id"],
    }


def gate_pass(channel="desktop", version="4", digest=CHAMPION_SHA, **changes):
    return {
        "gate_status": "PASS",
        "gate_rule": champion.RULE,
        "gate_channel": channel,
        "champion.registered_model": champion.CHANNELS[channel],
        "champion.version": version,
        "champion.archive_sha256": digest,
    } | changes


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(champion, "verify_version", verified)
    client = Registry()
    name = "pii-student-demo"
    for number in (1, 3, 4):
        client.add(name, number, CHAMPION_SHA, f"{number:032x}", gate_status="PASS")
    client.add(name, 2, "b" * 64, f"{2:032x}", gate_status="PASS")
    return client


def test_bootstrap_uses_the_newest_version_of_the_pinned_archive_until_an_alias_exists(registry):
    record = champion.resolve(registry, "desktop", CHAMPION_SHA)
    assert (record["version"], record["source"]) == (4, "bootstrap")
    registry.aliases["pii-student-demo"]["champion"] = "3"
    record = champion.resolve(registry, "desktop", CHAMPION_SHA)
    assert (record["version"], record["source"]) == (3, "alias")


def test_bootstrap_skips_versions_that_do_not_verify_and_needs_a_pin(registry):
    registry.versions["pii-student-demo", 4].tags["broken"] = "yes"
    assert champion.resolve(registry, "desktop", CHAMPION_SHA)["version"] == 3
    with pytest.raises(champion.ChampionError, match="no champion alias and no bootstrap"):
        champion.resolve(registry, "desktop", None)
    with pytest.raises(champion.ChampionError, match="no verified version"):
        champion.resolve(registry, "desktop", "9" * 64)


def test_desktop_bootstrap_is_the_release_pin():
    assert (
        champion.bootstrap_sha256("desktop", ROOT / "params.yaml")
        == RELEASE["champion_archive_sha256"]
    )


def promote(registry, version, gate_run_id, record):
    return champion.promote(registry, "desktop", version, gate_run_id, record)


def test_alias_moves_only_after_a_pass_against_the_current_champion(registry):
    bootstrap = champion.resolve(registry, "desktop", CHAMPION_SHA)
    registry.add("pii-student-demo", 5, CHAMPION_SHA, "5" * 32, **gate_pass())
    moved = promote(registry, 5, "5" * 32, bootstrap)
    assert moved["previous"] is None
    assert registry.moves == [("pii-student-demo", 5)]
    current = champion.resolve(registry, "desktop", CHAMPION_SHA)
    assert (current["version"], current["source"]) == (5, "alias")
    registry.add("pii-student-demo", 6, CHAMPION_SHA, "6" * 32, **gate_pass(version="5"))
    assert promote(registry, 6, "6" * 32, current)["previous"] == 5


@pytest.mark.parametrize(
    "gate",
    [
        gate_pass(gate_status="FAIL"),
        gate_pass(gate_rule=None),
        gate_pass(gate_channel="web"),
        gate_pass(version="3"),
        gate_pass(digest="b" * 64),
    ],
)
def test_alias_does_not_move_without_a_champion_pass(registry, gate):
    bootstrap = champion.resolve(registry, "desktop", CHAMPION_SHA)
    registry.add("pii-student-demo", 5, CHAMPION_SHA, "5" * 32, **gate)
    with pytest.raises(champion.ChampionError, match="did not record a champion/challenger PASS"):
        promote(registry, 5, "5" * 32, bootstrap)
    assert registry.moves == []


def test_alias_does_not_move_when_the_champion_changed_or_the_gate_differs(registry):
    bootstrap = champion.resolve(registry, "desktop", CHAMPION_SHA)
    registry.add("pii-student-demo", 5, CHAMPION_SHA, "5" * 32, **gate_pass())
    with pytest.raises(champion.ChampionError, match="not published from this gate run"):
        promote(registry, 5, "6" * 32, bootstrap)
    registry.aliases["pii-student-demo"]["champion"] = "3"
    with pytest.raises(champion.ChampionError, match="changed since it was read"):
        promote(registry, 5, "5" * 32, bootstrap)
    assert registry.moves == []


@pytest.fixture
def downloads(monkeypatch):
    fetched = []

    def fetch(record, out):
        if record["version"] == 2:
            raise champion.ChampionError("The stored archive SHA-256 differs from the registry")
        fetched.append((record["version"], out))

    monkeypatch.setattr(champion, "fetch", fetch)
    return fetched


def test_rollback_moves_the_alias_to_a_verified_earlier_version(registry, downloads, tmp_path):
    registry.aliases["pii-student-demo"]["champion"] = "4"
    record = champion.prepare_rollback(registry, "desktop", 3, CHAMPION_SHA, tmp_path / "a")
    assert downloads == [(3, tmp_path / "a")]
    assert (record["version"], record["rollback_from"]) == (3, 4)
    assert registry.moves == []
    assert champion.move(registry, record) == 4
    assert registry.aliases["pii-student-demo"]["champion"] == "3"


@pytest.mark.parametrize(
    ("version", "digest", "message"),
    [
        (2, "b" * 64, "SHA-256 differs"),
        (3, "b" * 64, "does not record this archive"),
        (4, CHAMPION_SHA, "before the champion"),
        (5, CHAMPION_SHA, "before the champion"),
        (3, "not-a-digest", "archive SHA-256"),
    ],
)
def test_rollback_refuses_what_does_not_verify(
    registry, downloads, tmp_path, version, digest, message
):
    registry.aliases["pii-student-demo"]["champion"] = "4"
    with pytest.raises(champion.ChampionError, match=message):
        champion.prepare_rollback(registry, "desktop", version, digest, tmp_path / "a")
    assert registry.moves == []


def test_rollback_refuses_a_version_that_fails_its_gate_checks(registry, downloads, tmp_path):
    registry.aliases["pii-student-demo"]["champion"] = "4"
    registry.versions["pii-student-demo", 3].tags["broken"] = "yes"
    with pytest.raises(champion.ChampionError, match="does not verify"):
        champion.prepare_rollback(registry, "desktop", 3, CHAMPION_SHA, tmp_path / "a")
    assert downloads == []


def test_rollback_needs_a_champion_and_an_unchanged_one(registry, downloads, tmp_path):
    with pytest.raises(champion.ChampionError, match="no champion alias to roll back from"):
        champion.prepare_rollback(registry, "desktop", 3, CHAMPION_SHA, tmp_path / "a")
    registry.aliases["pii-student-demo"]["champion"] = "4"
    record = champion.prepare_rollback(registry, "desktop", 3, CHAMPION_SHA, tmp_path / "b")
    registry.aliases["pii-student-demo"]["champion"] = "1"
    with pytest.raises(champion.ChampionError, match="changed since it was read"):
        champion.move(registry, record)


def test_records_are_checked_before_use(tmp_path):
    version = SimpleNamespace(
        name="pii-student-demo",
        version="4",
        tags={"model_sha256": CHAMPION_SHA, "archive_generation": "7", "gate_run_id": "1" * 32},
    )
    good = verified(None, "desktop", version)
    path = tmp_path / "record.json"
    path.write_text(json.dumps(good | {"source": "alias"}))
    assert champion.read_record(path, "desktop")["version"] == 4
    with pytest.raises(champion.ChampionError):
        champion.read_record(path, "web")
    path.write_text(json.dumps(good | {"archive_sha256": "x"}))
    with pytest.raises(champion.ChampionError):
        champion.read_record(path)


# The workflows


def load(name):
    return yaml.load((ROOT / ".github/workflows" / name).read_bytes(), Loader=yaml.BaseLoader)


def test_demo_workflow_publishes_each_channel_on_its_own_pass_without_a_reviewer():
    jobs = load("demo-publish.yml")["jobs"]
    assert jobs["desktop-champion"]["needs"] == "revision"
    assert jobs["web-champion"]["needs"] == "revision"
    assert jobs["gate"]["needs"] == ["revision", "desktop-champion"]
    assert jobs["web-gate"]["needs"] == ["revision", "web-champion"]
    # The channels are independent: the web gate does not wait for the desktop gate.
    assert "gate" not in jobs["web-gate"]["needs"]
    assert "needs.gate" not in jobs["web-gate"]["if"]
    assert jobs["publish"]["needs"] == ["revision", "desktop-champion", "gate"]
    assert jobs["publish-web"]["needs"] == ["revision", "web-champion", "web-gate"]
    assert "needs.gate.outputs.verdict == 'PASS'" in jobs["publish"]["if"]
    assert "needs.gate.result == 'success'" in jobs["publish"]["if"]
    assert "needs.web-gate.outputs.web_verdict == 'PASS'" in jobs["publish-web"]["if"]
    assert "web-gate" not in jobs["publish"]["needs"]
    for name in ("publish", "publish-web"):
        runs = "\n".join(step.get("run", "") for step in jobs[name]["steps"])
        assert "pii_pseudonymizer.champion promote" in runs
    for name in ("gate", "web-gate"):
        assert jobs[name]["environment"] == "training-gate"
    for name in ("desktop-champion", "web-champion", "publish", "publish-web"):
        assert jobs[name]["environment"] == "demo-publish"
    gate_runs = "\n".join(step.get("run", "") for step in jobs["web-gate"]["steps"])
    assert "web_delivery score --champion" in gate_runs
    assert "--pytorch-gate-run-id" not in gate_runs


def test_promotion_moves_the_alias_after_publication_and_the_web_site_first():
    jobs = load("demo-publish.yml")["jobs"]
    steps = [step.get("run", "") for step in jobs["publish"]["steps"]]
    order = [
        next(i for i, run in enumerate(steps) if marker in run)
        for marker in ("pii_pseudonymizer.registry", "champion promote", "verify-publication")
    ]
    assert order == sorted(order)
    steps = [step.get("run", "") for step in jobs["publish-web"]["steps"]]
    order = [
        next(i for i, run in enumerate(steps) if marker in run)
        for marker in (
            "web_delivery publish",
            "deploy-hosting.mjs --publication",
            "champion promote",
        )
    ]
    assert order == sorted(order)


def test_rollback_workflow_checks_before_it_moves_and_redeploys_the_web_site():
    workflow = load("rollback.yml")
    assert workflow["concurrency"]["group"] == load("demo-publish.yml")["concurrency"]["group"]
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    assert inputs["channel"]["options"] == ["desktop", "web"]
    jobs = workflow["jobs"]
    for name in ("rollback-desktop", "rollback-web"):
        assert jobs[name]["environment"] == "demo-publish"
        steps = [step.get("run", "") for step in jobs[name]["steps"]]
        check = next(i for i, run in enumerate(steps) if "champion rollback-check" in run)
        move = next(i for i, run in enumerate(steps) if "champion move" in run)
        assert check <= move
    web_steps = [step.get("run", "") for step in jobs["rollback-web"]["steps"]]
    deploy = next(
        i
        for i, run in enumerate(web_steps)
        if "deploy-hosting.mjs --publication .rollback" in run and "--dry-run" not in run
    )
    move = next(i for i, run in enumerate(web_steps) if "champion move" in run)
    assert deploy < move
    assert any("stage-hosting.mjs" in run for run in web_steps)
    desktop = jobs["rollback-desktop"]["steps"]
    assert any("champion check-offer" in step.get("run", "") for step in desktop)
    # Inputs reach the shell through the environment only.
    text = (ROOT / ".github/workflows/rollback.yml").read_text()
    assert "${{ inputs.version }}" not in text.split("env:", 1)[1].split("jobs:", 1)[1]
