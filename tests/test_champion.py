"""The champion/challenger rules, the alias moves and the workflows that run them."""

import json
import subprocess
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
            "gate.git_sha": "a" * 40,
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


def gate_pass(channel="desktop", version="4", digest=CHAMPION_SHA, source="bootstrap", **changes):
    return {
        "gate_status": "PASS",
        "gate_rule": champion.RULE,
        "gate_channel": channel,
        "champion.registered_model": champion.CHANNELS[channel],
        "champion.version": version,
        "champion.archive_sha256": digest,
        "champion.source": source,
    } | changes


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(champion, "verify_version", verified)
    pins = {"desktop": CHAMPION_SHA, "web": "e" * 64}
    monkeypatch.setattr(champion, "bootstrap_sha256", lambda channel, params=None: pins[channel])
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


def test_bootstraps_are_the_release_pin_and_the_served_web_archive():
    assert (
        champion.bootstrap_sha256("desktop", ROOT / "params.yaml")
        == RELEASE["champion_archive_sha256"]
    )
    assert champion.bootstrap_sha256("web").startswith("de0e0f83")


GATE = "5" * 32


def test_a_publication_starts_only_while_the_scored_champion_is_current(registry):
    registry.add("pii-student-demo", 5, CHAMPION_SHA, GATE, **gate_pass())
    del registry.versions["pii-student-demo", 5]
    assert champion.check_current(registry, "desktop", GATE)["version"] == 4
    # A rollback or another promotion moved the champion: the stale PASS stops here.
    registry.aliases["pii-student-demo"]["champion"] = "3"
    with pytest.raises(champion.ChampionError, match="this gate scored v4"):
        champion.check_current(registry, "desktop", GATE)


def test_a_retried_publication_may_finish_what_its_first_attempt_registered(registry):
    registry.add("pii-student-demo", 5, CHAMPION_SHA, GATE, **gate_pass())
    # The first attempt registered v5. Without its own registration the champion is still v4.
    assert champion.check_current(registry, "desktop", GATE)["version"] == 4
    registry.add("pii-student-demo", 6, CHAMPION_SHA, "6" * 32, **gate_pass())
    with pytest.raises(champion.ChampionError, match="Run the gate again"):
        champion.check_current(registry, "desktop", GATE)


@pytest.mark.parametrize(
    "gate",
    [
        gate_pass(gate_status="FAIL"),
        gate_pass(gate_rule=None),
        gate_pass(gate_channel="web"),
        gate_pass(source=None),
        gate_pass(version="x"),
    ],
)
def test_a_gate_without_a_champion_pass_cannot_start_a_publication(registry, gate):
    registry.add("pii-student-demo", 5, CHAMPION_SHA, GATE, **gate)
    with pytest.raises(champion.ChampionError, match="did not record a champion/challenger PASS"):
        champion.check_current(registry, "desktop", GATE)


def test_alias_moves_by_compare_and_set_after_a_pass(registry):
    registry.add("pii-student-demo", 5, CHAMPION_SHA, GATE, **gate_pass())
    moved = champion.promote(registry, "desktop", 5, GATE)
    assert (moved["previous"], moved["already"]) == (None, False)
    assert registry.moves == [("pii-student-demo", 5)]
    # A retry after the move does not move it again.
    assert champion.promote(registry, "desktop", 5, GATE)["already"]
    assert registry.moves == [("pii-student-demo", 5)]
    current = champion.resolve(registry, "desktop", CHAMPION_SHA)
    assert (current["version"], current["source"]) == (5, "alias")
    registry.add(
        "pii-student-demo", 6, CHAMPION_SHA, "6" * 32, **gate_pass("desktop", "5", source="alias")
    )
    assert champion.promote(registry, "desktop", 6, "6" * 32)["previous"] == 5


@pytest.mark.parametrize(
    "gate",
    [
        gate_pass(gate_status="FAIL"),
        gate_pass(gate_rule=None),
        gate_pass(gate_channel="web"),
        gate_pass(digest="not-a-digest"),
    ],
)
def test_alias_does_not_move_without_a_champion_pass(registry, gate):
    registry.add("pii-student-demo", 5, CHAMPION_SHA, GATE, **gate)
    with pytest.raises(champion.ChampionError, match="did not record a champion/challenger PASS"):
        champion.promote(registry, "desktop", 5, GATE)
    assert registry.moves == []


def test_alias_does_not_move_when_the_champion_changed_or_the_gate_differs(registry):
    registry.add("pii-student-demo", 5, CHAMPION_SHA, GATE, **gate_pass())
    with pytest.raises(champion.ChampionError, match="not published from this gate run"):
        champion.promote(registry, "desktop", 5, "6" * 32)
    registry.aliases["pii-student-demo"]["champion"] = "3"
    with pytest.raises(champion.ChampionError, match="changed since it was read"):
        champion.promote(registry, "desktop", 5, GATE)
    registry.add(
        "pii-student-demo", 6, CHAMPION_SHA, "6" * 32, **gate_pass(version="4", source="alias")
    )
    with pytest.raises(champion.ChampionError, match="changed since it was read"):
        champion.promote(registry, "desktop", 6, "6" * 32)
    assert registry.moves == []


@pytest.fixture
def downloads(monkeypatch):
    fetched = []

    def fetch(record, out):
        if (record["channel"], record["version"]) == ("desktop", 1):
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
    # A retried move after it succeeded changes nothing.
    assert champion.move(registry, record) == 3
    assert registry.moves == [("pii-student-demo", 3)]


@pytest.mark.parametrize(
    ("version", "digest", "message"),
    [
        (1, CHAMPION_SHA, "SHA-256 differs"),
        (2, CHAMPION_SHA, "does not record this archive"),
        (2, "b" * 64, "pinned in quality_gate.release"),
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


def test_rollback_records_the_target_gate_commit_and_needs_it(registry, downloads, tmp_path):
    registry.aliases["pii-student-demo"]["champion"] = "4"
    record = champion.prepare_rollback(registry, "desktop", 3, CHAMPION_SHA, tmp_path / "a")
    assert record["gate_git_sha"] == "a" * 40
    registry.versions["pii-student-demo", 1].tags["gate.git_sha"] = ""
    with pytest.raises(champion.ChampionError, match="does not record its gate commit"):
        champion.prepare_rollback(registry, "desktop", 1, CHAMPION_SHA, tmp_path / "b")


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


def git(repository, *args):
    return subprocess.run(
        ["git", "-C", str(repository), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repository(tmp_path):
    folder = tmp_path / "repo"
    folder.mkdir()
    git(folder, "init", "-q")
    git(folder, "config", "user.email", "test@example.invalid")
    git(folder, "config", "user.name", "Test")
    (folder / "web/browser/src").mkdir(parents=True)
    (folder / "web/browser/src/engine.js").write_text("one")
    (folder / "README.md").write_text("one")
    git(folder, "add", ".")
    git(folder, "commit", "-q", "-m", "gated")
    return folder


def test_web_gate_outside_checkout_is_fetched_by_sha_without_moving_refs(repository, tmp_path):
    # The registry keeps the gate SHA even after its branch disappears from a checkout.
    checkout = tmp_path / "checkout"
    git(tmp_path, "clone", "--quiet", "--no-local", str(repository), str(checkout))
    head = git(checkout, "rev-parse", "HEAD")
    refs = git(checkout, "show-ref")
    (repository / "web/browser/src/engine.js").write_text("other runtime")
    git(repository, "commit", "-q", "-am", "other runtime")
    gate = git(repository, "rev-parse", "HEAD")
    git(repository, "tag", "release", gate)

    assert champion.browser_runtime_changes(checkout, gate, head) == ["web/browser/src/engine.js"]
    assert git(checkout, "show-ref") == refs
    assert git(checkout, "rev-parse", "HEAD") == head
    assert git(checkout, "status", "--porcelain") == ""
    git(checkout, "remote", "remove", "origin")
    champion.ensure_web_gate_commit(checkout, gate)


@pytest.mark.parametrize("bad", ["main", "--all", "a" * 40])
def test_unverifiable_web_gate_stops_the_comparison(repository, bad):
    with pytest.raises(champion.ChampionError, match="gate commit"):
        champion.ensure_web_gate_commit(repository, bad)


def test_web_rollback_refuses_a_target_gated_with_another_browser_runtime(
    registry, downloads, tmp_path, repository
):
    gated = git(repository, "rev-parse", "HEAD")
    (repository / "README.md").write_text("two")
    git(repository, "commit", "-q", "-am", "docs")
    same = git(repository, "rev-parse", "HEAD")
    (repository / "web/browser/src/engine.js").write_text("two")
    git(repository, "commit", "-q", "-am", "runtime")
    changed = git(repository, "rev-parse", "HEAD")
    assert champion.browser_runtime_changes(repository, gated, same) == []
    assert champion.browser_runtime_changes(repository, gated, changed) == [
        "web/browser/src/engine.js"
    ]
    web = "pii-student-web"
    registry.add(web, 1, "e" * 64, "a" * 32, gate_status="PASS")
    registry.add(web, 2, "e" * 64, "b" * 32, gate_status="PASS")
    registry.versions[web, 1].tags["gate.git_sha"] = gated
    registry.aliases[web]["champion"] = "2"
    record = champion.prepare_rollback(
        registry, "web", 1, "e" * 64, tmp_path / "w", repository=repository, commit=same
    )
    assert record["gate_git_sha"] == gated
    with pytest.raises(champion.ChampionError, match="browser runtime changed since v1"):
        champion.prepare_rollback(
            registry, "web", 1, "e" * 64, tmp_path / "x", repository=repository, commit=changed
        )


# The live site and the web alias


def live(version, *, replaces=None, hosting="sites/poyamask/versions/h"):
    message = f"pii-student-web v{version}, archive {'d' * 64}, gate {'1' * 32}. Actions run x"
    if replaces:
        message += f". Replaces {replaces}"
    return {
        "name": "sites/poyamask/releases/r",
        "version": f"{hosting}{version}",
        "message": message,
    }


def test_web_plan_deploys_when_the_site_serves_the_champion():
    assert champion.web_plan(live(1), 1, 2) == {
        "action": "deploy",
        "previous": "sites/poyamask/versions/h1",
        "serving": 1,
    }


def test_web_plan_finishes_an_interrupted_promotion():
    plan = champion.web_plan(live(2, replaces="sites/poyamask/versions/h1"), 1, 2)
    assert plan["action"] == "finish"


def test_web_plan_restores_the_replaced_release_when_the_site_serves_another_version():
    plan = champion.web_plan(live(3, replaces="sites/poyamask/versions/h1"), 1, 2)
    assert plan == {"action": "restore", "version": "sites/poyamask/versions/h1", "serving": 3}


@pytest.mark.parametrize("record", [None, {"name": "n", "version": "v", "message": "commit x"}])
def test_web_plan_refuses_a_live_release_it_cannot_read(record):
    assert champion.web_plan(record, 1, 2)["action"] == "refuse"


@pytest.mark.parametrize(
    ("before", "now", "alias", "expected"),
    [
        (live(1), live(2), 1, "sites/poyamask/versions/h1"),  # released, alias not moved
        (live(1), live(2), 2, None),  # promotion complete
        (live(1), live(1), 1, None),  # failed before the release
        (None, live(1), 1, None),  # nothing recorded before, the champion is live
        # A retry found the target live, then could not finish: the replaced release goes back.
        (
            live(2, replaces="sites/poyamask/versions/h1"),
            live(2, replaces="sites/poyamask/versions/h1"),
            1,
            "sites/poyamask/versions/h1",
        ),
    ],
)
def test_web_recovery_puts_back_the_release_only_when_the_alias_did_not_move(
    before, now, alias, expected
):
    assert champion.web_recovery(before, now, alias, 2) == expected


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


def runs(job):
    return [step.get("run", "") for step in job["steps"]]


def index(steps, marker, *, exclude=None):
    return next(
        i for i, run in enumerate(steps) if marker in run and not (exclude and exclude in run)
    )


def test_demo_workflow_publishes_each_channel_on_its_own_pass_without_a_reviewer():
    jobs = load("demo-publish.yml")["jobs"]
    assert set(jobs) == {"refuse-ref", "revision", "gate", "web-gate", "publish", "publish-web"}
    assert jobs["gate"]["needs"] == "revision"
    assert jobs["web-gate"]["needs"] == "revision"
    assert "needs.gate" not in jobs["web-gate"]["if"]
    assert jobs["publish"]["needs"] == ["revision", "gate"]
    assert jobs["publish-web"]["needs"] == ["revision", "web-gate"]
    assert "needs.gate.outputs.verdict == 'PASS'" in jobs["publish"]["if"]
    assert "needs.gate.result == 'success'" in jobs["publish"]["if"]
    assert "needs.web-gate.outputs.web_verdict == 'PASS'" in jobs["publish-web"]["if"]
    # Only the publish jobs enter model-publish; the gates resolve with the read-only login.
    # No job of the new workflows names demo-publish: it keeps its reviewer for older runs.
    for workflow in ("demo-publish.yml", "rollback.yml"):
        for job in load(workflow)["jobs"].values():
            assert job.get("environment") != "demo-publish"
    for name in ("revision", "gate", "web-gate"):
        assert jobs[name]["environment"] == "training-gate"
    for name in ("publish", "publish-web"):
        assert jobs[name]["environment"] == "model-publish"
    for name in ("gate", "web-gate"):
        text = json.dumps(jobs[name])
        assert "PUBLISH" not in text and "READER_LOGIN" in text
        assert any("champion resolve" in run for run in runs(jobs[name]))
    assert "web_delivery score --champion" in "\n".join(runs(jobs["web-gate"]))


def test_publish_jobs_check_the_champion_before_any_side_effect():
    jobs = load("demo-publish.yml")["jobs"]
    steps = runs(jobs["publish"])
    order = [
        index(steps, "champion check"),
        index(steps, "pii_pseudonymizer.registry"),
        index(steps, "champion promote"),
        index(steps, "verify-publication"),
    ]
    assert order == sorted(order)
    steps = runs(jobs["publish-web"])
    order = [
        index(steps, "champion check"),
        index(steps, "web_delivery publish"),
        index(steps, "champion web-plan"),
        index(steps, "deploy-hosting.mjs --publication", exclude="--dry-run"),
        index(steps, "champion promote"),
        index(steps, "champion web-recover"),
    ]
    assert order == sorted(order)


@pytest.mark.parametrize(
    ("workflow", "job"), [("demo-publish.yml", "publish-web"), ("rollback.yml", "rollback-web")]
)
def test_hosting_writers_share_one_lock_and_put_the_release_back_on_failure(workflow, job):
    definition = load(workflow)["jobs"][job]
    assert definition["concurrency"]["group"] == "hosting-poyamask"
    recover = next(step for step in definition["steps"] if "web-recover" in step.get("run", ""))
    assert recover["if"] == "(failure() || cancelled()) && steps.plan.outcome == 'success'"
    plan = next(step for step in definition["steps"] if step.get("id") == "plan")
    assert "deploy-hosting.mjs --live-out" in plan["run"]
    assert "deploy-hosting.mjs --release-version" in plan["run"]
    deploy = next(step for step in definition["steps"] if "deploy-site" in step.get("uses", ""))
    assert deploy["uses"] == "./approved/.github/actions/deploy-site"
    assert deploy["if"] == "steps.plan.outputs.action == 'deploy'"
    # The parsed part of the release message is in the note, which is never cut.
    assert deploy["with"]["note"].startswith("pii-student-web v")
    assert "Replaces ${{ steps.plan.outputs.previous }}" in deploy["with"]["note"]
    assert deploy["with"]["expect-release"] == "${{ steps.plan.outputs.release }}"


def test_rollback_workflow_checks_before_it_moves_and_redeploys_the_web_site():
    workflow = load("rollback.yml")
    assert workflow["concurrency"]["group"] == "demo-model-publish"
    assert load("demo-publish.yml")["concurrency"]["group"] == (
        "${{ inputs.scenario == 'check-web-runtime' && 'check-web-runtime' "
        "|| 'demo-model-publish' }}"
    )
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    assert inputs["channel"]["options"] == ["desktop", "web"]
    jobs = workflow["jobs"]
    for name in ("rollback-desktop", "rollback-web"):
        assert jobs[name]["environment"] == "model-publish"
        steps = runs(jobs[name])
        assert index(steps, "champion rollback-check") <= index(steps, "champion move")
    web_steps = runs(jobs["rollback-web"])
    assert index(web_steps, '--commit "$(git rev-parse HEAD)"') == index(
        web_steps, "rollback-check"
    )
    uses = [step.get("uses", "") for step in jobs["rollback-web"]["steps"]]
    assert uses.index("./approved/.github/actions/deploy-site") < index(web_steps, "champion move")
    assert jobs["rollback-web"]["steps"][0]["with"]["fetch-depth"] == "0"
    assert any("champion check-offer" in run for run in runs(jobs["rollback-desktop"]))
    # Inputs reach the shell through the environment only.
    for job in jobs.values():
        for run in runs(job):
            assert "${{ inputs." not in run


def test_web_plan_command_writes_the_plan_and_refuses_an_unreadable_site(tmp_path):
    record = tmp_path / "rollback.json"
    record.write_text(json.dumps({"rollback_from": 1}))
    live_file = tmp_path / "live.json"
    live_file.write_text(json.dumps(live(1)))
    out = tmp_path / "plan.json"
    args = ["web-plan", "--live", str(live_file), "--target", "2", "--rollback", str(record)]
    champion.main([*args, "--out", str(out)])
    assert json.loads(out.read_text())["action"] == "deploy"
    live_file.write_text("null")
    with pytest.raises(SystemExit) as stopped:
        champion.main([*args, "--out", str(out)])
    assert stopped.value.code == 1
    assert json.loads(out.read_text())["action"] == "refuse"


def test_check_offer_needs_the_backend_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("DEMO_BACKEND_URL", raising=False)
    path = tmp_path / "record.json"
    path.write_text(
        json.dumps(
            {
                "channel": "desktop",
                "registered_model": "pii-student-demo",
                "version": 4,
                "archive_sha256": CHAMPION_SHA,
                "archive_generation": "7",
                "gate_run_id": "1" * 32,
            }
        )
    )
    with pytest.raises(SystemExit) as stopped:
        champion.main(["check-offer", "--record", str(path)])
    assert stopped.value.code == 1


def test_check_offer_shares_the_retry_and_reports_the_status(tmp_path, monkeypatch, capsys):
    from io import BytesIO
    from urllib.error import HTTPError

    from pii_pseudonymizer import demo_publish

    record = {
        "channel": "desktop",
        "registered_model": "pii-student-demo",
        "version": 4,
        "archive_sha256": CHAMPION_SHA,
        "archive_generation": "7",
        "gate_run_id": "1" * 32,
    }
    path = tmp_path / "record.json"
    path.write_text(json.dumps(record))
    offer = {"channel": "demo", "model": "pii-student-demo", "version": 4}
    offer |= {"sha256": CHAMPION_SHA, "gate_run_id": "1" * 32}

    class Backend:
        def __init__(self, replies):
            self.replies = replies

        def open(self, request, timeout):
            reply = self.replies.pop(0)
            if reply == 503:
                raise HTTPError(request.full_url, 503, "unavailable", {}, None)
            return BytesIO(json.dumps(reply).encode())

    monkeypatch.setenv("DEMO_BACKEND_URL", "https://demo.example")
    monkeypatch.setenv("DEMO_BACKEND_TOKEN", "tok3n")
    monkeypatch.setattr(demo_publish.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(demo_publish, "build_opener", lambda *h: Backend([503, offer]))
    champion.main(["check-offer", "--record", str(path)])
    assert "offers version 4" in capsys.readouterr().out

    monkeypatch.setattr(demo_publish, "build_opener", lambda *h: Backend([503] * 6))
    with pytest.raises(SystemExit) as stopped:
        champion.main(["check-offer", "--record", str(path)])
    assert stopped.value.code == 1
    err = capsys.readouterr().err
    assert "Backend offer request failed (503)" in err and "tok3n" not in err
