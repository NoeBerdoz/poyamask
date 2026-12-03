"""Run or plan the frozen screen grid with bounded regional placement."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import BoundedSemaphore
from types import SimpleNamespace

import yaml
from filelock import Timeout

from pii_anonymizer import cloud_training as cloud
from pii_anonymizer.student import file_sha256, student_submission_id
from pii_anonymizer.student_attempts import (
    CUTOFF_STATUSES,
    DEADLINE_PROFILE,
    FROZEN_DEADLINE,
    OUTSTANDING,
    budget_available,
    read_attempts,
)
from pii_anonymizer.student_continuation import PLAN_URI, WORKER_REVISION, Continuation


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


def next_placement(placements, latest):
    if latest:
        last = latest["placement"]
        previous = (last["region"], last["mode"])
        if previous in placements:
            return placements[(placements.index(previous) + 1) % len(placements)]
    return placements[0]


def run_cell(args, revision, profile, settings, cell, carried, placements, slots):
    if (args.verified_continuation or args.reconcile_log_failure) and not args.plan:
        history = read_attempts(cell, profile)
        if history and history[-1]["status"] == "succeeded" and not args.reconcile_log_failure:
            return True
        cell.mkdir(parents=True, exist_ok=True)
        try:
            with cloud.attempt_lock(cell / "launcher.json").acquire(timeout=0):
                return drive_cell(
                    args, revision, profile, settings, cell, carried, placements, slots
                )
        except Timeout:
            print(f"{profile} already has an active launcher.", flush=True)
            return False
    return drive_cell(args, revision, profile, settings, cell, carried, placements, slots)


def bind_deadline(args, profile, cell):
    if not args.verified_continuation or profile != DEADLINE_PROFILE:
        return args
    deadline = cloud.utc_deadline(FROZEN_DEADLINE)
    if args.placement_deadline and args.placement_deadline != deadline:
        raise ValueError(f"{profile} requires placement deadline {FROZEN_DEADLINE}")
    path = cell / "placement-deadline.json"
    binding = {"placement_deadline": FROZEN_DEADLINE}
    if path.is_file():
        if json.loads(path.read_bytes()) != binding:
            raise ValueError(f"{profile}: persisted placement deadline differs from the amendment")
    elif not args.plan:
        with cloud.attempt_lock(cell / "history.json"):
            cloud.write_attempt(path, binding)
    return SimpleNamespace(**{**vars(args), "placement_deadline": deadline})


def drive_cell(args, revision, profile, settings, cell, carried, placements, slots):
    args = bind_deadline(args, profile, cell)
    history = read_attempts(cell, profile)
    if not history and carried:
        history = [carried["record"]]
    elif history:
        carried = None
    while True:
        latest = history[-1] if history else None
        status = latest["status"] if latest else None
        reconcile_state = None
        if args.reconcile_log_failure:
            if latest:
                reconcile_state = cloud.legacy_log_failure_state(latest, args.placement_deadline)
            if not reconcile_state or "placement" not in latest:
                raise cloud.TrainingError(f"{profile} has no terminal log failure to reconcile")
        elif status == "succeeded":
            return True
        elif latest and latest.get("evidence", {}).get("placement_deadline"):
            print(f"{profile} is missing at the placement deadline.", flush=True)
            return False
        elif status == "training_failed" or status in CUTOFF_STATUSES:
            return False
        if latest and "placement" not in latest:
            print(f"{profile} requires a verified recovery receipt on the new revision", flush=True)
            return False
        assumed_cancel = (
            args.plan_after_cancel
            and status == "submitted"
            and latest.get("job") == args.plan_after_cancel
        )
        if reconcile_state or (status in OUTSTANDING and not assumed_cancel):
            placement = latest["placement"]
            region, mode = placement["region"], placement["mode"]
            number = latest["number"]
            wait = placement["max_wait_seconds"]
            if args.plan:
                print(f"{profile} reattaches to attempt {number}.", flush=True)
        else:
            counted = history
            if assumed_cancel:
                ended = {
                    **latest,
                    "status": "job_failed",
                    "worker_started": False,
                    "evidence": {
                        "state": "JOB_STATE_CANCELLED",
                        "provisioning_logs": ["Job cancelled."],
                        "training_outputs": [],
                    },
                }
                counted = [*history[:-1], ended]
                print(
                    f"{profile} assumes attempt {latest['number']} ends before a worker starts.",
                    flush=True,
                )
            if not budget_available(counted):
                print(f"{profile} exhausted its student attempt budget.", flush=True)
                return False
            if args.plan and cloud.cutoff_reached(args.placement_deadline):
                print(f"{profile} is missing at the placement deadline.", flush=True)
                return False
            number = latest["number"] + 1 if latest else 1
            region, mode = next_placement(placements, latest)
            wait = None
            if mode == "flex":
                wait = args.max_wait_seconds
                if wait is None:
                    wait = cloud.FLEX_DEFAULT_WAIT_SECONDS
        options = SimpleNamespace(**vars(args))
        options.mode = settings["mode"]
        options.run = options.id = profile
        options.machine = "l4"
        options.attempt = number
        options.region = region
        options.flex_start = mode == "flex"
        options.max_wait_seconds = wait
        options.previous_attempt = latest
        options.reconcile_state = reconcile_state
        if options.mode == "screen":
            checkpoint = f"{settings['init']}-{settings['vocabulary']}"
            options.student_init = args.student_init / checkpoint
        with slots[region]:
            try:
                cloud.launch(options, revision=revision, carried=carried, plan=args.plan)
            except SystemExit as error:
                print(f"{profile} attempt {number}. {error}", flush=True)
                history = read_attempts(cell, profile)
                if (
                    reconcile_state
                    or not history
                    or history[-1]["number"] != number
                    or history[-1]["status"] != "job_failed"
                ):
                    return False
            else:
                return True
        carried = None


def plan_full_before_selection(args, config, profiles, placements):
    """Verify all possible initial inputs without selecting or using any scores."""
    continuation = args.verified_continuation
    full_settings = cloud.settings_for(config, "full", args.run)
    pointer = Path(full_settings["data"])
    data, resolved = cloud.check_data(pointer)
    common = {path.name: path for path in cloud.staged_paths(pointer)}
    common.update({pointer.stem: data, pointer.name: resolved})
    for profile, settings in profiles.items():
        options = SimpleNamespace(**vars(args))
        options.machine = "l4"
        options.student_init = args.student_init / f"{settings['init']}-{settings['vocabulary']}"
        paths, _ = cloud.stage_student(
            options, settings, WORKER_REVISION, continuation.specs["params.yaml"]
        )
        paths.update(common)
        digests = {name: file_sha256(path) for name, path in paths.items()}
        continuation.verify_inputs(profile, paths, digests)
    region, mode = placements[0]
    identifier = student_submission_id(continuation.experiment, args.run, 1)
    job = cloud.build_job(
        identifier,
        "full",
        WORKER_REVISION,
        PLAN_URI,
        cloud.cap_seconds(full_settings["max_hours"], runner=False),
        args.run,
        machine="l4",
        config=config,
    )
    # The actual selection and init digests are bound and verified at launch.
    binding = {"initial_sha256": "plan", "selection_sha256": None, "cache_sha256": None}
    cloud.bind_student_job(job, identifier, args.run, binding)
    continuation.verify_job(
        job, identifier, full_settings, {"student-init/student_export.json": "plan"}
    )
    print(
        f"{args.run} attempt 1 in {region} ({mode}), conditional on a locked screen selection.",
        flush=True,
    )
    print("Verified staged inputs for all candidates. The actual selection is bound at launch.")


def run_grid(args):
    try:
        # A clean local launcher can submit a pinned, already published worker revision.
        revision = cloud.check_git(require_pushed=not (args.plan or args.continue_experiment))
        config = yaml.safe_load(cloud.PARAMS.read_bytes())
        params_sha256 = file_sha256(cloud.PARAMS)
        profiles = {
            name: entry["student"] for name, entry in config["training"]["student_runs"].items()
        }
        screens = {
            name: settings for name, settings in profiles.items() if settings["mode"] == "screen"
        }
        args.verified_continuation = None
        if args.continue_experiment:
            args.verified_continuation = Continuation(
                revision,
                args.continue_experiment,
                args.continuation_receipt,
                cloud.JOB_DIR,
                cloud.PARAMS,
                screens,
            )
            revision = WORKER_REVISION
            root = args.verified_continuation.root
            if args.mode == "screens":
                deadline = cloud.utc_deadline(FROZEN_DEADLINE)
                if args.placement_deadline and args.placement_deadline != deadline:
                    raise ValueError(
                        f"The frozen grid requires placement deadline {FROZEN_DEADLINE}"
                    )
                args.placement_deadline = deadline
            print(f"Verified worker revision {revision} for experiment {root.name}.", flush=True)
        else:
            root = cloud.OUTPUT / "student" / cloud.experiment_id(revision, params_sha256)
        placements, slots = screen_placements(args.placement, args.per_region)
        if args.plan:
            print(
                "Placement order: " + ", ".join(f"{region}:{mode}" for region, mode in placements)
            )
            if args.placement_deadline:
                print(f"Placement deadline: {args.placement_deadline.isoformat()}")
        if args.mode == "full":
            if not args.student_selection:
                return plan_full_before_selection(args, config, screens, placements)
            profiles = {args.run: profiles[args.run]}
        else:
            profiles = screens
        if name := args.reconcile_log_failure:
            if name not in profiles:
                raise ValueError(f"{name} is not a profile in this placement driver")
            profiles = {name: profiles[name]}
        carried = read_recovery(args.carry_attempts, profiles)
        histories = {name: read_attempts(root / name, name) for name in profiles}
        if args.plan_after_cancel and not any(
            history
            and history[-1]["status"] == "submitted"
            and history[-1].get("job") == args.plan_after_cancel
            for history in histories.values()
        ):
            raise ValueError("--plan-after-cancel must name a recorded, submitted job")
        for history in histories.values():
            if (
                history
                and (history[-1]["status"] in OUTSTANDING or args.reconcile_log_failure)
                and "placement" in history[-1]
            ):
                region = history[-1]["placement"]["region"]
                if region not in slots:
                    quota = cloud.check_student_placement(region, history[-1]["placement"]["mode"])
                    slots[region] = BoundedSemaphore(min(args.per_region or 1, quota))
        with ThreadPoolExecutor(max_workers=len(profiles)) as pool:
            futures = {}
            for index, (profile, settings) in enumerate(profiles.items()):
                # Spread new grid cells across regions. Existing cells use the supplied order.
                order = placements
                if not histories[profile] and profile not in carried and args.mode == "screens":
                    offset = index % len(placements)
                    order = placements[offset:] + placements[:offset]
                futures[profile] = pool.submit(
                    run_cell,
                    args,
                    revision,
                    profile,
                    settings,
                    root / profile,
                    carried.get(profile),
                    order,
                    slots,
                )
            failed = [profile for profile, result in futures.items() if not result.result()]
    except (ValueError, OSError, KeyError, cloud.TrainingError) as error:
        raise SystemExit(str(error)) from None
    if failed:
        problem = "valid plan" if args.plan else "successful result"
        raise SystemExit(f"Student runs without a {problem}. {', '.join(failed)}")
