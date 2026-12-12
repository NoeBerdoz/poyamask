"""Check the web champion with this checkout's runtime, without publishing a model.

The web gate writes only the decision and its sanitized inputs. The deploy job checks
that evidence against fetch-current and repeats the decision before staging the site.
"""

import argparse
import json
import os
import subprocess
from pathlib import Path

from pii_pseudonymizer import champion, demo_publish, engine
from pii_pseudonymizer import web_delivery as web
from pii_pseudonymizer.spans import Span

EVIDENCE = web.EVIDENCE / "web-runtime.json"
WORKER = web.WORK / "worker.json"
PROMPT = "short-en"
IDENTITY = ("registered_model", "version", "archive_generation", "archive_sha256", "gate_run_id")


def prepare() -> None:
    """Use the verified generation for the challenger too. No checkpoint or export."""
    from google.cloud import storage

    current = champion.read_record(web.CHAMPION_RECORD, "web")
    digest = current["archive_sha256"]
    demo_publish.fetch_input(storage.Client().bucket(demo_publish.INPUT_BUCKET), web.T2_DEV)
    web.score(web.CHAMPION_ARCHIVE, digest)
    web.parity_reference(web.CHAMPION_ARCHIVE, digest, web.NATIVE_REFERENCE)


def worker_result(digest: str) -> dict:
    """Replay the single invented chunk's native predictions through Python masking."""
    reference = json.loads(web.NATIVE_REFERENCE.read_bytes())
    worker = json.loads(WORKER.read_bytes())
    if reference["archive_sha256"] != digest or worker["archive_sha256"] != digest:
        raise web.WebDeliveryError("The worker or native reference used another archive")
    if worker["id"] != PROMPT:
        raise web.WebDeliveryError("The worker used another prompt")
    item = next(t for t in reference["texts"] if t["set"] == "invented" and t["id"] == PROMPT)
    (chunk,) = item["chunks"]

    def predict(text):
        if text != item["text"] or chunk["start"] != 0 or chunk["length"] != len(text):
            raise web.WebDeliveryError("The worker prompt must be one complete native chunk")
        return [Span(start, end, label) for start, end, label, _ in chunk["spans"]]

    with engine.use_installed_model(predict):
        native = engine.mask([item["text"]])
    matched = worker["masked"] == native.texts[0] and worker["masked"] != item["text"]
    return {"archive_sha256": digest, "id": PROMPT, "matched": matched}


def decision(evidence: dict) -> tuple[str, list[dict]]:
    verdict, checks = web.decide(
        evidence["score"],
        evidence["champion_score"],
        evidence["parity"],
        evidence["champion"]["archive_sha256"],
        evidence["champion"],
    )
    passed = evidence.get("worker") == {
        "archive_sha256": evidence["champion"]["archive_sha256"],
        "id": PROMPT,
        "matched": True,
    }
    checks.append({"name": "staged worker", "passed": passed, "detail": f"{PROMPT} native mask"})
    return (verdict if passed else "FAIL"), checks


def record(commit: str, run_id: str) -> dict:
    current = champion.read_record(web.CHAMPION_RECORD, "web")
    if web.sha256_file(web.CHAMPION_ARCHIVE) != current["archive_sha256"]:
        raise web.WebDeliveryError("The champion changed during the web runtime check")
    evidence = {
        "git_sha": commit,
        "run_id": run_id,
        "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "params_sha256": web.sha256_file(web.PARAMS),
        "champion": {key: current[key] for key in IDENTITY},
        "score": json.loads(web.SCORE_RECORD.read_bytes()),
        "champion_score": json.loads(web.CHAMPION_SCORE.read_bytes()),
        "parity": json.loads(web.BROWSER_PARITY.read_bytes()),
        "worker": worker_result(current["archive_sha256"]),
    }
    verdict, checks = decision(evidence)
    evidence.update(verdict=verdict, checks=checks)
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    with EVIDENCE.open("x") as out:
        json.dump(evidence, out, indent=2)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        print(f"## Web runtime gate — {verdict}\n", file=summary)
        print(f"Web champion v{current['version']} at `{commit}`\n", file=summary)
        print(f"Archive SHA-256 `{current['archive_sha256']}`\n", file=summary)
        for check in checks:
            status = "PASS" if check["passed"] else "FAIL"
            print(f"- {check['name']} {status} — {check['detail']}", file=summary)
    return evidence


def verify(evidence: dict, publication: dict, commit: str, run_id: str, run_attempt: str) -> str:
    """Accept only this run's PASS for the exact served version and checkout."""
    if (
        evidence["git_sha"] != commit
        or evidence["run_id"] != run_id
        or evidence["run_attempt"] != run_attempt
        or evidence["params_sha256"] != web.sha256_file(web.PARAMS)
        or evidence["champion"] != {key: publication[key] for key in IDENTITY}
    ):
        raise web.WebDeliveryError("Web gate evidence differs from the deploy or served champion")
    verdict, checks = decision(evidence)
    if verdict != "PASS" or evidence["verdict"] != verdict or evidence["checks"] != checks:
        raise web.WebDeliveryError("No verified web runtime PASS for the served champion")
    return evidence["git_sha"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare")
    commands.add_parser("record")
    check = commands.add_parser("verify")
    check.add_argument("evidence", type=Path)
    check.add_argument("publication", type=Path)
    check.add_argument("run_id")
    check.add_argument("run_attempt")
    args = parser.parse_args()
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        if args.command == "prepare":
            prepare()
        elif args.command == "record":
            if record(commit, os.environ["GITHUB_RUN_ID"])["verdict"] != "PASS":
                raise web.WebDeliveryError("The web runtime gate recorded FAIL. See the Summary")
        else:
            print(
                verify(
                    json.loads(args.evidence.read_bytes()),
                    json.loads(args.publication.read_bytes()),
                    commit,
                    args.run_id,
                    args.run_attempt,
                )
            )
    except web.WebDeliveryError as exc:
        parser.exit(1, f"Web runtime gate refused. {exc}\n")
    except Exception as exc:
        # Remote errors and evaluation errors may contain credentials or T2-dev text.
        parser.exit(1, f"Web runtime gate {args.command} failed ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
