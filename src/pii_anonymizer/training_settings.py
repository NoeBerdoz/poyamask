"""Resolve the same training settings on the launcher and the job worker."""

import math
from pathlib import Path

MODES = ("ci", "trial", "full", "screen")
TRAINING_DATA_DIR = Path("data/train")
DEFAULT_MACHINE = "t4"
STANDARD_SCHEDULING = "STANDARD"

# The DVC CI run and laptop runs without a named profile keep the original
# GLiNER2 learning rates and the source-aware label conversion.
DEFAULT_RECIPE = {
    "recipe": "full",
    "encoder_lr": 1e-5,
    "task_lr": 5e-4,
    "supervision": "source",
}


def required(settings: dict, key: str, path: str):
    if key not in settings:
        raise ValueError(f"Missing {path}.{key}")
    return settings[key]


def positive_rate(settings: dict, key: str, path: str) -> None:
    value = required(settings, key, path)
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{path}.{key} must be a positive, finite number")


def run_profile(runs: dict, name: str) -> dict:
    path = f"training.runs.{name}"
    if not isinstance(runs, dict):
        raise ValueError("training.runs must be a mapping")
    if name not in runs:
        raise ValueError(f"Unknown training run profile {name!r}")
    profile = runs[name]
    if not isinstance(profile, dict):
        raise ValueError(f"{path} must be a mapping")
    recipe = required(profile, "recipe", path)
    if recipe not in ("full", "lora"):
        raise ValueError(f"{path}.recipe must be full or lora")
    for key in ("encoder_lr", "task_lr"):
        positive_rate(profile, key, path)
    if required(profile, "supervision", path) not in ("source", "all_targets"):
        raise ValueError(f"{path}.supervision must be source or all_targets")
    effective = {key: profile[key] for key in DEFAULT_RECIPE}
    if "data" in profile:
        effective["data"] = profile["data"]
    if recipe == "lora":
        config = required(profile, "lora", path)
        path += ".lora"
        if not isinstance(config, dict):
            raise ValueError(f"{path} must be a mapping")
        rank = required(config, "r", path)
        if type(rank) is not int or rank <= 0:
            raise ValueError(f"{path}.r must be a positive integer")
        for key in ("alpha", "lr"):
            positive_rate(config, key, path)
        dropout = required(config, "dropout", path)
        if type(dropout) not in (int, float) or not 0 <= dropout < 1:
            raise ValueError(f"{path}.dropout must be between 0 (inclusive) and 1 (exclusive)")
        targets = required(config, "target_modules", path)
        if (
            not isinstance(targets, list)
            or not targets
            or any(
                not isinstance(target, str)
                or not target.startswith("encoder.")
                or target == "encoder."
                for target in targets
            )
        ):
            raise ValueError(f"{path}.target_modules must list encoder attention selectors")
        effective["lora"] = {
            key: config[key] for key in ("r", "alpha", "dropout", "lr", "target_modules")
        }
    return effective


def settings_for(params: dict, mode: str, run: str | None = None) -> dict:
    """Return the shared, mode and recipe settings for one job."""
    if mode not in MODES:
        raise ValueError(f"Unknown training mode {mode!r}")
    if mode == "screen" and run is None:
        raise ValueError("Screen mode needs a training run profile")
    if run is not None and mode not in ("screen", "full"):
        raise ValueError("Training run profiles are available in screen and full mode")

    shared = dict(params["training"])
    runs = shared.pop("runs", {})
    student_runs = shared.pop("student_runs", {})
    shared.pop("machines", None)
    mode_settings = shared.pop("modes")[mode]
    effective = {**shared, **mode_settings, "checkpoint_rows": mode_settings.get("checkpoint_rows")}
    path = f"training.modes.{mode}"
    rows = required(effective, "rows", path)
    epochs = required(effective, "epochs", path)
    checkpoint = effective["checkpoint_rows"]
    if rows is not None and (type(rows) is not int or rows <= 0):
        raise ValueError(f"{path}.rows must be null or a positive integer")
    if type(epochs) is not int or epochs <= 0:
        raise ValueError(f"{path}.epochs must be a positive integer")
    if checkpoint is not None and (type(checkpoint) is not int or checkpoint <= 0):
        raise ValueError(f"{path}.checkpoint_rows must be null or a positive integer")
    if run in student_runs:
        profile = {**DEFAULT_RECIPE, "student": student_runs[run]["student"]}
    else:
        profile = DEFAULT_RECIPE if run is None else run_profile(runs, run)
    settings = {**effective, **profile, "run_profile": run}
    if student := settings.get("student"):
        screen = mode == "screen"
        if student["mode"] != mode:
            raise ValueError(f"{run} requires --{student['mode']}")
        settings.update(
            seed=1,
            epochs=1 if screen else 2,
            rows=50_000,
            holdout_rows=0,
            batch_size=4,
            gradient_accumulation_steps=2,
            max_hours=5,
            checkpoint_rows=None,
            data="data/train/teacher-v2-aug.jsonl.dvc",
            recipe="full",
            encoder_lr=1e-5,
            task_lr=5e-4,
            supervision="source",
        )
        if student.get("role") == "qat":
            settings.update(epochs=1, encoder_lr=1e-6, task_lr=5e-5)
    data = settings.get("data")
    if (
        not isinstance(data, str)
        or not data.startswith(f"{TRAINING_DATA_DIR}/")
        or not data.endswith(".jsonl.dvc")
        or ".." in Path(data).parts
    ):
        key = f"training.runs.{run}.data" if "data" in profile else "training.data"
        raise ValueError(
            f"{key} must be a DVC pointer under {TRAINING_DATA_DIR}/ ending in .jsonl.dvc"
        )
    return settings
