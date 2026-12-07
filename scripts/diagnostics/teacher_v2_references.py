"""Score the CPU references and WiSE-FT fallback grid on the two validation sets."""

import argparse
import os
from collections.abc import Sequence
from pathlib import Path
from unittest.mock import patch

from pii_pseudonymizer import baselines
from pii_pseudonymizer.benchmark import THREADS, set_thread_variables
from pii_pseudonymizer.candidate_report import (
    DEFAULT_DATASET,
    FROZEN_FLOORS,
    PUBLIC_DATASET,
    PUBLISHED,
    TEACHER,
    Candidate,
    ValidationSets,
    choose,
    predict_at_thresholds,
    score_candidates,
    verdict_lines,
    write_report,
)
from pii_pseudonymizer.teacher_labels import TARGETS

FRACTIONS = (0.7, 0.8, 0.9)
THRESHOLDS = (0.40, 0.50)
UNION = list(dict.fromkeys([*baselines.GLINER2_LABELS, *TARGETS]))
REFERENCES = (
    Candidate(PUBLISHED, "gliner2", "card"),
    Candidate("gliner2-targets", "gliner2", "targets"),
    Candidate(TEACHER, "teacher-v1", "targets"),
    Candidate("teacher-v1-epoch-1", "teacher-v1-epoch-1", "targets"),
)


def tensor_signature(weights):
    signature = {}
    for key in weights.keys():
        tensor = weights.get_slice(key)
        signature[key] = (tuple(tensor.get_shape()), tensor.get_dtype())
    return signature


def score_blends(sets: ValidationSets):
    import torch
    from safetensors import safe_open

    detector = baselines.load_gliner2()
    published_path = next(path for path in detector.files if path.name == "model.safetensors")
    teacher_path = Path(os.environ["TEACHER_V1_DIR"]) / "model.safetensors"
    tensors = detector.model.state_dict()
    with (
        safe_open(published_path, framework="pt", device="cpu") as published,
        safe_open(teacher_path, framework="pt", device="cpu") as teacher,
    ):
        signature = tensor_signature(published)
        if signature != tensor_signature(teacher) or signature.keys() != tensors.keys():
            raise ValueError("published and teacher checkpoints have incompatible tensors")
        for fraction in FRACTIONS:
            with torch.no_grad():
                for key, tensor in tensors.items():
                    torch.lerp(
                        published.get_tensor(key), teacher.get_tensor(key), fraction, out=tensor
                    )
            for prompt, labels in (("targets", TARGETS), ("union", UNION)):
                name = f"lambda-{fraction}-{prompt}"
                print(f"Scoring {name} with {len(labels)} labels", flush=True)
                t2 = predict_at_thresholds(detector, sets.t2, labels, THRESHOLDS)
                if fraction == FRACTIONS[0] and prompt == "union":
                    direct = [detector.detect_at(row.text, labels, 0.50) for row in sets.t2]
                    if t2[0.50] != direct:
                        raise ValueError("threshold replay differs from direct T2-val inference")
                    print(
                        f"Replay matched direct spans on all {len(direct)} T2-val rows", flush=True
                    )
                public = predict_at_thresholds(detector, sets.public, labels, THRESHOLDS)
                for threshold in THRESHOLDS:
                    yield sets.measure(
                        name, labels, threshold, detector.runtime, t2[threshold], public[threshold]
                    )


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=THREADS)
    args = parser.parse_args(argv)
    if args.threads < 1:
        parser.error("--threads must be positive")
    if os.environ.get("HF_HUB_OFFLINE") != "1":
        parser.error("set HF_HUB_OFFLINE=1")
    for variable in ("TEACHER_V1_DIR", "TEACHER_V1_EPOCH_1_DIR"):
        if not os.environ.get(variable):
            parser.error(f"set {variable} to the unpacked checkpoint folder")

    set_thread_variables(args.threads)
    baselines.disable_hf_telemetry()
    set_benchmark_threads = baselines.set_torch_threads

    def set_threads(torch):
        set_benchmark_threads(torch)
        torch.set_num_threads(args.threads)

    sets = ValidationSets(DEFAULT_DATASET, PUBLIC_DATASET)
    with patch.object(baselines, "set_torch_threads", set_threads):
        refs, _, _ = score_candidates(sets, REFERENCES)
        blends = list(score_blends(sets))
    published, teacher = refs[PUBLISHED], refs[TEACHER]
    floors = FROZEN_FLOORS
    verdict = choose(blends, [], floors, require_fixed=False)
    write_report(
        args.out_dir,
        sets,
        [*refs.values(), *blends],
        published,
        teacher,
        verdict,
        floors,
        sweep_available=False,
    )
    for line in verdict_lines(verdict, floors, sweep_available=False):
        print(line)


if __name__ == "__main__":
    main()
