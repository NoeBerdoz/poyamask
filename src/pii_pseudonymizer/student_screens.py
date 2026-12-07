"""Run or plan the frozen screen grid with bounded regional placement."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import BoundedSemaphore
from types import SimpleNamespace

import yaml
from filelock import Timeout

from pii_pseudonymizer import cloud_training as cloud
from pii_pseudonymizer.student import file_sha256, student_submission_id
from pii_pseudonymizer.student_attempts import (
    CUTOFF_STATUSES,
    DEADLINE_PROFILE,
    FROZEN_DEADLINE,
    OUTSTANDING,
    QAT_COST_BASELINE,
    QAT_COST_REFUSAL,
    QAT_COST_RESERVATION,
    QAT_SPEND_CEILING,
    budget_exhaustion,
    qat_amount,
    qat_cost_projection,
    read_attempts,
)
from pii_pseudonymizer.student_continuation import PLAN_URI, WORKER_REVISION, Continuation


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


def next_placement(placements, latest, *, restart_after=None):
    if latest and (restart_after is None or latest["submission_id"] != restart_after):
        last = latest["placement"]
        previous = (last["region"], last["mode"])
        if previous in placements:
            return placements[(placements.index(previous) + 1) % len(placements)]
    return placements[0]


def placement_wait_seconds(mode, requested):
    if mode == "flex":
        return cloud.FLEX_DEFAULT_WAIT_SECONDS if requested is None else requested
    return None


def run_cell(args, revision, profile, settings, cell, carried, placements, slots):
    if (args.verified_continuation or profile == cloud.QAT_PROFILE) and not args.plan:
        history = read_attempts(cell, profile)
        if history and history[-1]["status"] == "succeeded":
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


def reserve_qat_cost(args, cell, history, number):
    baseline_path = cell / QAT_COST_BASELINE
    baseline = args.qat_accrued_usd
    if baseline_path.is_file():
        baseline = json.loads(baseline_path.read_bytes())["pre_qat_usd"]
    elif history:
        first = json.loads((cell / "attempt-1" / QAT_COST_RESERVATION).read_bytes())
        baseline = first["accrued_usd"]

    projection = qat_cost_projection(cell, history, baseline, args.qat_attempt_usd)
    if not args.plan and not baseline_path.is_file():
        cloud.write_attempt(baseline_path, {"pre_qat_usd": projection["pre_qat_usd"]})
    if qat_amount(projection["projected_usd"]) > QAT_SPEND_CEILING:
        print(
            f"{cloud.QAT_PROFILE} would exceed the shared USD {QAT_SPEND_CEILING} ceiling.",
            flush=True,
        )
        if not args.plan:
            path = cell / QAT_COST_REFUSAL
            cloud.write_attempt(path, projection)
            print(f"QAT spend refusal recorded in {path}", flush=True)
        return False
    if not args.plan:
        folder = cell / f"attempt-{number}"
        folder.mkdir(exist_ok=True)
        cloud.write_attempt(
            folder / QAT_COST_RESERVATION,
            {
                "ceiling_usd": projection["ceiling_usd"],
                "pre_qat_usd": projection["pre_qat_usd"],
                "per_worker_ceiling_usd": projection["proposed_worker_ceiling_usd"],
                "projected_usd": projection["projected_usd"],
            },
        )
    return True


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
        if status == "succeeded":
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
        if status in OUTSTANDING and not assumed_cancel:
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
            if reason := budget_exhaustion(counted, profile):
                detail = f" ({reason})" if profile == cloud.QAT_PROFILE else ""
                print(f"{profile} exhausted its student attempt budget{detail}.", flush=True)
                return False
            if args.plan and cloud.cutoff_reached(args.placement_deadline):
                print(f"{profile} is missing at the placement deadline.", flush=True)
                return False
            number = latest["number"] + 1 if latest else 1
            if profile == cloud.QAT_PROFILE and args.qat_attempt_usd is not None:
                if not reserve_qat_cost(args, cell, counted, number):
                    return False
            region, mode = next_placement(
                placements, latest, restart_after=args.restart_placement_after
            )
            wait = placement_wait_seconds(mode, args.max_wait_seconds)
        options = SimpleNamespace(**vars(args))
        options.mode = settings["mode"]
        options.run = options.id = profile
        options.machine = "l4"
        options.attempt = number
        options.region = region
        options.flex_start = mode == "flex"
        options.placement_mode = mode
        options.max_wait_seconds = wait
        options.previous_attempt = latest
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
                    not history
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
        max_wait_seconds=placement_wait_seconds(mode, args.max_wait_seconds),
        spot=mode == "spot",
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
            experiment = cloud.student_experiment_id(revision, params_sha256, args.run)
            root = cloud.OUTPUT / "student" / experiment
        if args.reconcile_log_failure:
            return cloud.reconcile_pinned_log_failure(root / args.reconcile_log_failure)
        placements, slots = screen_placements(args.placement, args.per_region)
        if args.plan:
            print(
                "Placement order: " + ", ".join(f"{region}:{mode}" for region, mode in placements)
            )
            if args.placement_deadline:
                print(f"Placement deadline: {args.placement_deadline.isoformat()}")
        if args.mode == "full":
            if not args.student_selection and args.run != cloud.QAT_PROFILE:
                return plan_full_before_selection(args, config, screens, placements)
            profiles = {args.run: profiles[args.run]}
        else:
            profiles = screens
        carried = read_recovery(args.carry_attempts, profiles)
        histories = {name: read_attempts(root / name, name) for name in profiles}
        if args.run == cloud.QAT_PROFILE and not histories[cloud.QAT_PROFILE]:
            if placements[0] != ("us-central1", "spot"):
                raise ValueError("The first QAT placement must be us-central1:spot")
        if args.restart_placement_after and not any(
            attempt["submission_id"] == args.restart_placement_after
            for history in histories.values()
            for attempt in history
        ):
            raise ValueError("--restart-placement-after must name a recorded submission")
        if args.plan_after_cancel and not any(
            history
            and history[-1]["status"] == "submitted"
            and history[-1].get("job") == args.plan_after_cancel
            for history in histories.values()
        ):
            raise ValueError("--plan-after-cancel must name a recorded, submitted job")
        for history in histories.values():
            if history and history[-1]["status"] in OUTSTANDING and "placement" in history[-1]:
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
