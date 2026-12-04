"""Run or plan the frozen screen grid with bounded regional placement."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from types import SimpleNamespace

import yaml

from pii_anonymizer import cloud_training as cloud
from pii_anonymizer.student import file_sha256, student_submission_id


def carry_placement_failure(cell, carried, inputs, digests, *, plan):
    """Preserve a verified attempt 1 across a launcher-only revision."""
    original = carried["record"]
    if (
        original["status"] != "job_failed"
        or original["number"] != 1
        or original["submission_id"] != student_submission_id(carried["experiment"], cell.name, 1)
        or carried["staged_sha256"] != digests
    ):
        raise cloud.TrainingError(
            f"{cell.name} has no matching verified placement failure to carry"
        )
    if plan:
        return
    path = cell / "attempt-1" / "attempt.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    adopted = {
        **original,
        "origin_experiment": carried["experiment"],
        "origin_input_fingerprint": original["input_fingerprint"],
        "input_fingerprint": inputs,
    }
    with cloud.attempt_lock(path):
        if path.is_file():
            if json.loads(path.read_bytes()) != adopted:
                raise cloud.TrainingError(f"{cell.name} already has a different first attempt")
        else:
            cloud.write_attempt(path, adopted)


def read_recovery(path, profiles):
    if not path:
        return {}
    if cloud.is_holdout_path(path) or cloud.is_holdout_path(path.resolve()):
        raise cloud.TrainingError("Recovery receipt cannot use a holdout path")
    receipt = json.loads(path.read_bytes())
    if not re.fullmatch(r"[0-9a-f]{32}", receipt["experiment"]) or set(receipt["cells"]) != set(
        profiles
    ):
        raise cloud.TrainingError(
            "The recovery receipt must identify every screen in one experiment"
        )
    return {
        name: {**cell, "experiment": receipt["experiment"]}
        for name, cell in receipt["cells"].items()
    }


def screen_placements(values, per_region):
    ordered = []
    limits = {}
    for value in values or cloud.DEFAULT_SCREEN_PLACEMENTS:
        region, _, mode = value.partition(":")
        quota = cloud.check_student_placement(region, mode)
        limit = min(per_region or 1, quota)
        limits[region] = min(limits.get(region, limit), limit)
        if (region, mode) not in ordered:
            ordered.append((region, mode))
    return ordered, {region: BoundedSemaphore(limit) for region, limit in limits.items()}


def latest_attempt(cell):
    for number in (3, 2, 1):
        path = cell / f"attempt-{number}" / "attempt.json"
        if path.is_file():
            return json.loads(path.read_bytes())
    return None


def run_cell(args, revision, profile, settings, cell, carried, placements, slots):
    latest = latest_attempt(cell)
    if latest is None and carried:
        latest = carried["record"]
    elif latest is not None:
        carried = None
    if latest and "placement" not in latest:
        print(f"{profile} requires a verified recovery receipt on the new revision", flush=True)
        return False
    while True:
        status = latest["status"] if latest else None
        if status == "succeeded":
            return True
        if status == "training_failed":
            return False
        if status in {"staging", "pending", "submitted"}:
            placement = latest["placement"]
            region, mode = placement["region"], placement["mode"]
            number = latest["number"]
            wait = placement["max_wait_seconds"]
        else:
            number = latest["number"] + 1 if latest else 1
            last_region = latest["placement"]["region"] if latest else None
            alternative = next((item for item in placements if item[0] != last_region), None)
            if number > 3 or alternative is None:
                return False
            region, mode = alternative
            wait = (
                (
                    args.max_wait_seconds
                    if args.max_wait_seconds is not None
                    else cloud.FLEX_DEFAULT_WAIT_SECONDS
                )
                if mode == "flex"
                else None
            )
        if region not in slots:
            print(f"{profile} needs reattachment in its recorded region {region}", flush=True)
            return False
        options = SimpleNamespace(**vars(args))
        options.mode = "screen"
        options.run = options.id = profile
        options.machine = "l4"
        options.attempt = number
        options.region = region
        options.flex_start = mode == "flex"
        options.max_wait_seconds = wait
        options.student_init = args.student_init / f"{settings['init']}-{settings['vocabulary']}"
        with slots[region]:
            try:
                cloud.launch(options, revision=revision, carried=carried, plan=args.plan)
            except SystemExit as error:
                print(f"{profile} attempt {number}. {error}", flush=True)
                current = latest_attempt(cell)
                if not current or current["number"] != number or current["status"] != "job_failed":
                    return False
            else:
                return True
        carried = None
        latest = current


def run_grid(args):
    try:
        revision = cloud.check_git(require_pushed=not args.plan)
        config = yaml.safe_load(cloud.PARAMS.read_bytes())
        params_sha256 = file_sha256(cloud.PARAMS)
        profiles = {
            name: entry["student"]
            for name, entry in config["training"]["student_runs"].items()
            if entry["student"]["mode"] == "screen"
        }
        carried = read_recovery(args.carry_attempts, profiles)
        placements, slots = screen_placements(args.placement, args.per_region)
    except (ValueError, OSError, KeyError, cloud.TrainingError) as error:
        raise SystemExit(str(error)) from None
    with ThreadPoolExecutor(max_workers=len(profiles)) as pool:
        futures = {}
        for index, (profile, settings) in enumerate(profiles.items()):
            folder, _ = cloud.student_attempt_location(
                cloud.OUTPUT, revision, params_sha256, profile, 1
            )
            offset = index % len(placements)
            futures[profile] = pool.submit(
                run_cell,
                args,
                revision,
                profile,
                settings,
                folder.parent,
                carried.get(profile),
                placements[offset:] + placements[:offset],
                slots,
            )
        failed = [profile for profile, result in futures.items() if not result.result()]
    if failed:
        problem = "valid plan" if args.plan else "successful result"
        raise SystemExit(f"Screens without a {problem}. {', '.join(failed)}")
