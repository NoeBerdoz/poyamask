"""Resolve the same training settings on the launcher and the job worker."""

import math
import re

MODES = ("ci", "trial", "full", "screen")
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
    if recipe not in ("full", "lora", "student"):
        raise ValueError(f"{path}.recipe must be full, lora or student")
    for key in ("encoder_lr", "task_lr"):
        positive_rate(profile, key, path)
    if required(profile, "supervision", path) not in ("source", "all_targets"):
        raise ValueError(f"{path}.supervision must be source or all_targets")
    effective = {key: profile[key] for key in DEFAULT_RECIPE}
    if recipe == "student":
        # The student's loss masks the gold span term to the source's labels (docs/distillation.md).
        if profile["supervision"] != "source":
            raise ValueError(f"{path}.supervision must be source for a student")
        alpha = required(profile, "alpha", path)
        if type(alpha) not in (int, float) or not 0 <= alpha <= 1:
            raise ValueError(f"{path}.alpha must be between 0 and 1")
        student = required(profile, "student_sha256", path)
        if not isinstance(student, str) or not re.fullmatch(r"[0-9a-f]{64}", student):
            raise ValueError(f"{path}.student_sha256 must be a SHA-256 hex digest")
        effective.update(alpha=alpha, student_sha256=student)
        # A student is faster than the teacher, so a tighter cap bounds the cost of a stuck job.
        if "max_hours" in profile:
            positive_rate(profile, "max_hours", path)
            effective["max_hours"] = profile["max_hours"]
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
    profile = DEFAULT_RECIPE if run is None else run_profile(runs, run)
    return {**effective, **profile, "run_profile": run}
