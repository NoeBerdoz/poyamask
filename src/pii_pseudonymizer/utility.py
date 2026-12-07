"""Run the O2 utility benchmark from the repository root."""

import argparse
import hashlib
import json
import urllib.request
from functools import partial
from http.client import HTTPException
from pathlib import Path
from uuid import uuid4

import yaml

from pii_pseudonymizer import backend, files, o2_checks
from pii_pseudonymizer.delivery import load_delivered_student

RUNS = 3
REQUIRED_PASSES = 2
FORMAT_VERSION = 3


def load_prompts(raw: bytes) -> list[dict]:
    prompts = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    if not prompts or len({prompt["id"] for prompt in prompts}) != len(prompts):
        raise ValueError("Expected a non-empty O2 manifest with unique IDs.")
    return prompts


def read_sources(prompt: dict, directory: Path) -> list[str]:
    texts = [prompt["prompt"]] if prompt["prompt"].strip() else []
    for name in prompt["files"]:
        path = directory / name
        text = files.read_text(path.name, path.read_bytes())
        if not text.strip():
            raise ValueError(f"{prompt['id']}: no text found in {name}.")
        texts.append(text)
    if not texts:
        raise ValueError(f"{prompt['id']}: write a prompt or attach a file.")
    return texts


def find_ollama_model(llm: dict, endpoint: str) -> dict | None:
    root = llm["base_url"].rstrip("/").removesuffix("/v1")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"{root}/api/{endpoint}", timeout=5) as response:
        models = json.load(response)["models"]
    return next(
        (
            model
            for model in models
            if model["name"] == llm["model"] and f"sha256:{model['digest']}" == llm["model_version"]
        ),
        None,
    )


def read_ollama_context(llm: dict) -> int:
    model = find_ollama_model(llm, "ps")
    context = model.get("context_length") if model else None
    if type(context) is not int or context < 1:
        raise ValueError("Ollama did not report the loaded model's context length.")
    return context


def record_ollama_context(llm: dict, attempt: dict, report: dict) -> None:
    attempt["ollama_context_length"] = None
    try:
        actual_context = read_ollama_context(llm)
    except (OSError, HTTPException, KeyError, TypeError, ValueError) as error:
        if attempt["answer"] is not None:
            report["context_error"] = f"Could not verify Ollama context ({type(error).__name__})."
        return
    attempt["ollama_context_length"] = actual_context
    report["llm"]["ollama_context_length"] = actual_context
    pinned_context = llm["ollama_context_length"]
    if actual_context != pinned_context:
        report["context_error"] = (
            f"Ollama is using {actual_context} context tokens. "
            f"The benchmark requires {pinned_context}."
        )


def load_frozen_baseline(
    path: Path, metadata: dict, inputs: list[tuple[dict, list[str], str]]
) -> list[dict]:
    try:
        baseline = json.loads(path.read_bytes())
        if baseline["condition"] != "baseline" or any(
            baseline[key] != value for key, value in metadata.items()
        ):
            raise ValueError("expected a baseline for the same prompts hash and LLM settings")
        pinned_context = metadata["llm"].get("ollama_context_length")
        for prior, (prompt, _, source_hash) in zip(baseline["prompts"], inputs, strict=True):
            if (prior["id"], prior["stress"], prior["sources_sha256"]) != (
                prompt["id"],
                prompt["stress"],
                source_hash,
            ):
                raise ValueError("prompt IDs, stress flags or input texts differ")
            if len(prior["attempts"]) != RUNS or any(
                not isinstance(attempt["answer"], str)
                or attempt["passed"] is not o2_checks.passes(attempt["answer"], prompt["check"])
                for attempt in prior["attempts"]
            ):
                raise ValueError("expected three answered and correctly scored attempts per prompt")
            if pinned_context is not None and any(
                attempt.get("ollama_context_length") != pinned_context
                for attempt in prior["attempts"]
            ):
                raise ValueError("expected the pinned Ollama context for every baseline attempt")
        if baseline["summary"] is None or baseline["errors"]:
            raise ValueError("expected a completed baseline with a score")
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Invalid frozen baseline at {path}: {error}") from error
    return baseline["prompts"]


def ask(texts: list[str], llm: dict) -> str:
    return backend.ask_llm(
        "\n\n".join(texts),
        base_url=llm["base_url"],
        model=llm["model"],
        settings=llm["settings"],
    )


def solved(prompts: list[dict], stress: bool) -> set[str]:
    return {
        prompt["id"]
        for prompt in prompts
        if prompt["stress"] == stress
        and sum(attempt["passed"] for attempt in prompt["attempts"]) >= REQUIRED_PASSES
    }


def counts(report: list[dict], frozen: list[dict] | None, stress: bool) -> dict:
    current = solved(report, stress)
    without = solved(frozen, stress) if frozen is not None else current
    both = len(current & without) if frozen is not None else None
    return {
        "total": sum(prompt["stress"] == stress for prompt in report),
        "solved_without": len(without),
        "solved_with": len(current) if frozen is not None else None,
        "solved_in_both": both,
        "utility": both / len(without) if both is not None and without else None,
    }


def save_report(path: Path, report: dict) -> None:
    # Replace the previous checkpoint only after the complete JSON is on disk.
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as result:
        json.dump(report, result, ensure_ascii=False, indent=2)
        result.write("\n")
    temporary.replace(path)


def run(
    manifest: Path,
    model_dir: Path | None,
    output: Path,
    *,
    baseline: bool,
    params: Path,
    checkpoint: bool = False,
) -> tuple[Path, dict]:
    raw = manifest.read_bytes()
    llm = yaml.safe_load(params.read_bytes())["o2"]
    prompts_hash = hashlib.sha256(raw).hexdigest()
    metadata = {
        "format_version": FORMAT_VERSION,
        "prompts_sha256": prompts_hash,
        "llm": {**llm, "system_prompt": backend.ANSWER_PROMPT},
    }
    frozen_path = output / f"baseline-{prompts_hash}.json"
    if not baseline and not frozen_path.is_file():
        raise ValueError(f"Missing frozen baseline at {frozen_path}.")
    inputs = []
    for prompt in load_prompts(raw):
        texts = read_sources(prompt, manifest.parent)
        source_hash = hashlib.sha256(json.dumps(texts).encode()).hexdigest()
        inputs.append((prompt, texts, source_hash))
    frozen = None if baseline else load_frozen_baseline(frozen_path, metadata, inputs)
    model_mode = None
    if not baseline:
        from pii_pseudonymizer import engine

        if checkpoint:
            if model_dir is None or not model_dir.is_dir():
                raise ValueError("Provide the local detection model directory for --checkpoint.")
            if engine.MODEL_DIR != str(model_dir):
                engine.MODEL_DIR = str(model_dir)
                engine._model.cache_clear()
            pseudonymize = engine.pseudonymize
            model_mode = "checkpoint"
        else:
            pseudonymize = partial(engine.pseudonymize, model=load_delivered_student(model_dir))
            model_mode = "delivered-student"
    pinned_context = llm.get("ollama_context_length")
    if pinned_context is not None and find_ollama_model(llm, "tags") is None:
        raise ValueError(f"Ollama must have {llm['model']} at {llm['model_version']}.")

    condition = "baseline" if baseline else "pseudonymized"
    results = []
    report = {
        **metadata,
        "llm": dict(metadata["llm"]),
        "condition": condition,
        "model_dir": str(model_dir) if not baseline and model_dir is not None else None,
        "model_mode": model_mode,
        "errors": 0,
        "prompts": results,
        "summary": None,
    }
    if pinned_context is not None:
        report["llm"]["ollama_context_length"] = None
    output.mkdir(parents=True, exist_ok=True)
    prefix = "baseline-candidate" if baseline else condition
    path = output / f"{prefix}-{uuid4().hex}.json"
    for prompt, sources, source_hash in inputs:
        attempts = []
        results.append(
            {
                "id": prompt["id"],
                "stress": prompt["stress"],
                "sources_sha256": source_hash,
                "attempts": attempts,
            }
        )
        for _ in range(RUNS):
            texts, mapping = (sources, {}) if baseline else pseudonymize(sources)
            try:
                answer = ask(texts, llm)
            except (OSError, HTTPException, ValueError, backend.ContentTooLong) as error:
                report["errors"] += 1
                attempt = {"answer": None, "passed": False, "error": type(error).__name__}
            else:
                if not baseline:
                    answer, _ = engine.restore(answer, mapping, texts)
                attempt = {"answer": answer, "passed": o2_checks.passes(answer, prompt["check"])}
            attempts.append(attempt)
            try:
                if pinned_context is not None:
                    record_ollama_context(llm, attempt, report)
            finally:
                save_report(path, report)
            if "context_error" in report:
                return path, report

    if not report["errors"]:
        report["summary"] = {
            "test": counts(results, frozen, False),
            "stress": counts(results, frozen, True),
        }
    save_report(path, report)
    return path, report


def print_summary(report: dict) -> None:
    if "context_error" in report:
        print(report["context_error"])
        print("This run cannot be scored.")
        return
    if report["errors"]:
        print(f"{report['errors']} requests failed. This run cannot be scored.")
        return
    for name, summary in report["summary"].items():
        print(f"{name.capitalize()} prompts ({summary['total']})")
        print(f"  Solved without: {summary['solved_without']}")
        if report["condition"] == "baseline":
            print("  Solved in both: pending")
            print("  Utility: pending")
            continue
        print(f"  Solved with: {summary['solved_with']}")
        print(f"  Solved in both: {summary['solved_in_both']}")
        utility = summary["utility"]
        print(f"  Utility: {utility:.1%}" if utility is not None else "  Utility: undefined")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompts", type=Path)
    parser.add_argument("model_dir", type=Path, nargs="?", help="Local model directory")
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--baseline", action="store_true", help="Run without pseudonymization")
    mode.add_argument("--checkpoint", action="store_true", help="Use an explicit comparison model")
    parser.add_argument("--params", type=Path, default=Path("params.yaml"))
    args = parser.parse_args()
    try:
        path, report = run(
            args.prompts,
            args.model_dir,
            args.output,
            baseline=args.baseline,
            params=args.params,
            checkpoint=args.checkpoint,
        )
    except (OSError, HTTPException, ValueError, KeyError, yaml.YAMLError) as error:
        parser.exit(1, f"{error}\n")
    print_summary(report)
    print(f"Results: {path}")
    if report["summary"] is None:
        parser.exit(1)


if __name__ == "__main__":
    main()
