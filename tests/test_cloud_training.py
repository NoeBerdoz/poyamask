import hashlib
import json
import subprocess
from pathlib import Path

import pytest
import yaml

from pii_pseudonymizer import cloud_training
from pii_pseudonymizer.cloud_training import (
    TrainingError,
    build_job,
    cap_seconds,
    check_data,
    download_outputs,
    parse_args,
    settings_for,
    staged_paths,
    submission_fingerprint,
    submission_id,
)
from pii_pseudonymizer.training_settings import MODES

PARAMS = yaml.safe_load(Path("params.yaml").read_bytes())
SHA = "0" * 40
URI = "https://mlflow.example"


def test_every_mode_shares_the_training_values():
    assert MODES == ("ci", "trial", "full", "screen")
    ci, trial, full = (settings_for(PARAMS, mode) for mode in MODES[:3])
    assert "modes" not in ci
    assert full["rows"] is None and trial["rows"] == 2000 and ci["rows"] == 1000
    assert ci["epochs"] == trial["epochs"] == full["epochs"] == 2
    assert ci["data"] == full["data"]


def test_run_profiles_and_screen_settings():
    settings = {name: settings_for(PARAMS, "screen", name) for name in PARAMS["training"]["runs"]}
    assert set(settings) == {"v1-legacy", "v1-fixed", "v2-aug", "v3-aug", "lora", "low-lr"}
    for profile, run in settings.items():
        assert (run["rows"], run["epochs"], run["checkpoint_rows"]) == (50_000, 1, 10_000)
        assert run["run_profile"] == profile
        expected = (
            f"data/train/teacher-{profile}.jsonl.dvc"
            if profile in ("v2-aug", "v3-aug")
            else PARAMS["training"]["data"]
        )
        assert run["data"] == expected
        assert run["supervision"] == ("all_targets" if profile == "v1-legacy" else "source")
    assert [settings["low-lr"][key] for key in ("encoder_lr", "task_lr")] == [3e-6, 3e-5]
    assert settings["lora"]["lora"]["lr"] == 1e-4
    assert settings["lora"]["task_lr"] == 5e-4
    assert settings_for(PARAMS, "full", "lora")["epochs"] == 2


def test_ci_ignores_named_profiles_and_screen_settings():
    config = yaml.safe_load(Path("params.yaml").read_bytes())
    config["training"]["runs"] = {"lora": {}}
    config["training"]["machines"]["l4"] = {}
    config["training"]["modes"]["screen"] = {"rows": -5}
    assert settings_for(config, "ci") == settings_for(PARAMS, "ci")
    assert "machines" not in settings_for(config, "ci")
    assert settings_for(config, "ci")["supervision"] == "source"
    stage = yaml.safe_load(Path("dvc.yaml").read_bytes())["stages"]["train"]
    assert [path for path in stage["params"] if path.startswith("training.modes")] == [
        "training.modes.ci"
    ]
    assert [path for path in stage["params"] if path.startswith("training.machines")] == [
        "training.machines.t4"
    ]
    assert not any(path.startswith("training.runs") for path in stage["params"])


def test_required_run_settings_fail_clearly():
    config = yaml.safe_load(Path("params.yaml").read_bytes())
    config["training"]["runs"]["lora"]["lora"].pop("r")
    with pytest.raises(ValueError, match=r"Missing training.runs.lora.lora.r"):
        settings_for(config, "full", "lora")
    with pytest.raises(ValueError, match="Unknown training run profile"):
        settings_for(config, "screen", "missing")
    config["training"]["modes"]["screen"].update(rows=200, epochs=3, checkpoint_rows=None)
    screen = settings_for(config, "screen", "low-lr")
    assert (screen["rows"], screen["epochs"], screen["checkpoint_rows"]) == (200, 3, None)


def strip(run: dict) -> dict:
    return {key: value for key, value in run.items() if key not in ("data", "run_profile")}


def test_a_run_profile_can_choose_its_data_file():
    config = yaml.safe_load(Path("params.yaml").read_bytes())
    recipe = dict(config["training"]["runs"]["low-lr"])

    with_data = settings_for(config, "screen", "v2-aug")
    assert with_data["data"] == "data/train/teacher-v2-aug.jsonl.dvc"

    without = settings_for(config, "screen", "v1-fixed")
    assert without["data"] == config["training"]["data"] == "data/train/teacher-v1.jsonl.dvc"

    config["training"]["runs"]["custom"] = {**recipe, "data": "data/train/other.jsonl.dvc"}
    assert settings_for(config, "screen", "custom")["data"] == "data/train/other.jsonl.dvc"

    for wrong in ("data/train/other.json", "data/test/other.jsonl.dvc", "train/other.jsonl.dvc", 5):
        config["training"]["runs"]["bad"] = {**recipe, "data": wrong}
        with pytest.raises(ValueError, match=r"training\.runs\.bad\.data"):
            settings_for(config, "screen", "bad")


@pytest.mark.parametrize("profile", ["v2-aug", "v3-aug"])
def test_augmented_profiles_use_the_v1_fixed_recipe(profile):
    fixed = settings_for(PARAMS, "screen", "v1-fixed")
    augmented = settings_for(PARAMS, "screen", profile)
    assert augmented["data"] == f"data/train/teacher-{profile}.jsonl.dvc"
    assert strip(augmented) == strip(fixed)


def test_the_ci_cap_fits_the_runner():
    cap_seconds(settings_for(PARAMS, "ci")["max_hours"])


def test_laptop_caps_skip_the_runner_budget():
    assert cap_seconds(4, runner=False) == 4 * 3600
    with pytest.raises(TrainingError, match="Actions runner budget"):
        cap_seconds(4)


def test_laptop_submissions_differ_by_name_mode_profile_and_machine():
    ids = {
        submission_id(mode, name, run, machine=machine)
        for name in ("a", "b")
        for mode in ("screen", "full")
        for run in ("lora", "low-lr")
        for machine in ("t4", "l4")
    }
    assert len(ids) == 16
    legacy = hashlib.sha256(b"teacher:trial:a").hexdigest()[:32]
    assert submission_id("trial", "a") == submission_id("trial", "a", machine="t4") == legacy


def test_arguments():
    defaults = parse_args([])
    assert defaults.mode == "ci"
    assert (defaults.machine, defaults.max_wait_seconds) == ("t4", None)
    assert parse_args(["--full", "--id", "x"]).mode == "full"
    assert parse_args(["--screen", "--run", "lora", "--id", "x"]).run == "lora"
    for wrong in (
        ["--trial"],
        ["--id", "x"],
        ["--trial", "--full", "--id", "x"],
        ["--screen", "--id", "x"],
        ["--run", "lora"],
        ["--trial", "--id", "x", "--run", "lora"],
    ):
        with pytest.raises(SystemExit):
            parse_args(wrong)


@pytest.mark.parametrize("machine", [[], ["--machine", "t4"]])
def test_flex_start_requires_l4(machine, capsys):
    with pytest.raises(SystemExit, match="2"):
        parse_args([*machine, "--flex-start"])
    assert "--flex-start requires --machine l4" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ([], "--max-wait-seconds requires --flex-start"),
        (["--flex-start"], "--max-wait-seconds must be non-negative"),
    ],
)
def test_rejects_invalid_max_wait(options, message, capsys):
    with pytest.raises(SystemExit, match="2"):
        parse_args(["--machine", "l4", *options, "--max-wait-seconds", "-1"])
    assert message in capsys.readouterr().err


def test_default_t4_job_json_matches_the_original():
    job = build_job("abc", "trial", SHA, URI, 1224)
    spec = job["jobSpec"]
    pool = spec["workerPoolSpecs"][0]
    assert pool["machineSpec"] == {
        "machineType": "n1-standard-4",
        "acceleratorType": "NVIDIA_TESLA_T4",
        "acceleratorCount": 1,
    }
    assert "env" not in pool["containerSpec"]
    args = pool["containerSpec"]["args"]
    assert args[2:] == [SHA, URI, "trial"]
    assert args[0].endswith("/pipeline/inputs/abc") and args[1].endswith("/pipeline/outputs/abc")
    assert spec["scheduling"] == {"timeout": "1224s", "disableRetries": True}
    assert job["labels"]["submission_id"] == "abc"
    # Snapshot of the complete serialized request at 31cad6c.
    assert hashlib.sha256(json.dumps(job).encode()).hexdigest() == (
        "c713ef2158f435ba5be317429ce765b01ac14595932a191b5338d38469c956f3"
    )


@pytest.mark.parametrize(
    ("options", "expected_wait"),
    [
        ([], None),
        (["--flex-start"], 86400),
        (["--flex-start", "--max-wait-seconds", "600"], 600),
        (["--flex-start", "--max-wait-seconds", "0"], 0),
    ],
)
def test_l4_job(options, expected_wait):
    args = parse_args(["--machine", "l4", *options])
    assert args.max_wait_seconds == expected_wait
    spec = build_job(
        "abc", "ci", SHA, URI, 1800, machine=args.machine, max_wait_seconds=args.max_wait_seconds
    )["jobSpec"]

    scheduling = {"timeout": "1800s", "disableRetries": True}
    if expected_wait is not None:
        scheduling.update(strategy="FLEX_START", maxWaitDuration=f"{expected_wait}s")
    assert spec["scheduling"] == scheduling

    (pool,) = spec["workerPoolSpecs"]
    assert pool["replicaCount"] == 1
    assert pool["machineSpec"] == {
        "machineType": "g2-standard-8",
        "acceleratorType": "NVIDIA_L4",
        "acceleratorCount": 1,
    }
    assert {env["name"]: env["value"] for env in pool["containerSpec"]["env"]} == {
        "TRAINING_MACHINE": "l4",
        "TRAINING_SCHEDULING_STRATEGY": scheduling.get("strategy", "STANDARD"),
    }


def test_the_job_copies_every_staged_file(tmp_path):
    inputs = tmp_path / "inputs"
    work = tmp_path / "work"
    inputs.mkdir()
    work.mkdir()
    command = yaml.safe_load(Path("scripts/training/job.yaml").read_bytes())
    script = command["workerPoolSpecs"][0]["containerSpec"]["command"][2]
    paths = staged_paths(Path("another/directory/alternate.jsonl.dvc"))
    for path in paths:
        (inputs / path.name).touch()
    copy = script[script.index('cp "$inputs"') : script.index("curl -fsSL")]
    subprocess.run(
        ["bash", "-eu", "-c", f"inputs=$1; work=$2\n{copy}", "copy", inputs, work], check=True
    )
    assert {file.name for file in work.iterdir()} == {path.name for path in paths}


def test_job_forwards_profile_to_the_worker():
    job = build_job("abc", "screen", SHA, URI, 3600, "lora")
    args = job["jobSpec"]["workerPoolSpecs"][0]["containerSpec"]["args"]
    assert args[2:] == [SHA, URI, "screen", "lora"]
    assert "screen-lora" in job["displayName"]


@pytest.mark.parametrize("all_checkpoints", [True, False])
def test_download_verifies_checkpoints_and_preserves_ci_outputs(tmp_path, all_checkpoints):
    import types

    data = b"archive"
    digest = hashlib.sha256(data).hexdigest()
    archives = ["rows-10000.tar.gz", "epoch-1.tar.gz", "model.tar.gz"]
    metadata = {
        "git_sha": SHA,
        "run_id": "run",
        "model_sha256": digest,
        "checkpoints": {archive: {"sha256": digest, "step": 1} for archive in archives},
    }

    def blob(_):
        return types.SimpleNamespace(
            download_as_text=lambda **_: json.dumps(metadata),
            download_to_filename=lambda path, **_: path.write_bytes(data),
        )

    download_outputs(
        types.SimpleNamespace(blob=blob),
        "abc",
        SHA,
        "job",
        tmp_path,
        all_checkpoints=all_checkpoints,
    )
    assert {path.name for path in tmp_path.iterdir()} == {
        "training.json",
        *(archives if all_checkpoints else ["model.tar.gz"]),
    }


def test_fingerprint_changes_with_the_files(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("1")
    b.write_text("2")
    job = build_job("abc", "trial", SHA, URI, 1224)
    assert submission_fingerprint(job, (a,)) != submission_fingerprint(job, (b,))
    assert submission_fingerprint(job, (a,)) == submission_fingerprint(job, (a,))


def test_check_data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    data = Path("data/train/rows.jsonl")
    data.parent.mkdir(parents=True)
    data.write_bytes(b"x\n")
    pointer = data.with_suffix(".jsonl.dvc")
    pointer.write_text("outs:\n- md5: 401b30e3b8b5d629635a5c613cdb7919\n  path: rows.jsonl\n")
    assert check_data(pointer) == (data.resolve(), pointer.resolve())
    data.write_bytes(b"y\n")
    with pytest.raises(TrainingError, match="does not match"):
        check_data(pointer)
    data.unlink()
    with pytest.raises(TrainingError, match="missing"):
        check_data(pointer)


def test_training_pointer_cannot_traverse_outside_train(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pointer = Path("data/train/../test/rows.jsonl.dvc")
    Path("data/train").mkdir(parents=True)
    pointer.parent.mkdir()
    pointer.touch()
    pointer.with_suffix("").touch()
    config = yaml.safe_load(yaml.safe_dump(PARAMS))
    config["training"]["runs"]["v2-aug"]["data"] = str(pointer)
    with pytest.raises(ValueError, match=r"training\.runs\.v2-aug\.data"):
        settings_for(config, "screen", "v2-aug")
    with pytest.raises(TrainingError, match="must resolve under data/train/"):
        check_data(pointer)


@pytest.mark.parametrize("input_name", ["rows.jsonl", "rows.jsonl.dvc"])
@pytest.mark.parametrize("link", ["symlink", "hardlink"])
def test_training_inputs_refuse_holdout_aliases_before_reading(
    tmp_path, monkeypatch, input_name, link
):
    monkeypatch.chdir(tmp_path)
    train = Path("data/train")
    train.mkdir(parents=True)
    holdout = Path("data/test/t2-dev.jsonl")
    holdout.parent.mkdir()
    holdout.touch()
    for path in (train / "rows.jsonl", train / "rows.jsonl.dvc"):
        if path.name != input_name:
            path.touch()
        elif link == "symlink":
            path.symlink_to(holdout.absolute())
        else:
            path.hardlink_to(holdout)

    def unexpected_open(*args, **kwargs):
        pytest.fail("No training input should be opened before both paths are checked")

    monkeypatch.setattr(Path, "open", unexpected_open)
    with pytest.raises(TrainingError, match="must resolve under data/train/|protected holdout"):
        check_data(train / "rows.jsonl.dvc")


def test_a_dirty_tree_is_refused(monkeypatch):
    monkeypatch.setattr(cloud_training.subprocess, "check_output", lambda *a, **k: " M params.yaml")
    with pytest.raises(TrainingError, match="Commit"):
        cloud_training.check_git()
