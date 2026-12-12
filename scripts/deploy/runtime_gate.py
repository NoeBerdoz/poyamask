"""Check the web champion with this checkout's runtime, without publishing a model.

The web gate writes only the decision and its sanitized inputs. The deploy job checks
that evidence against fetch-current and repeats the decision before staging the site.
"""

import argparse
import json
import os
import subprocess
from pathlib import Path

from pii_pseudonymizer import champion, demo_publish
from pii_pseudonymizer import web_delivery as web

EVIDENCE = web.EVIDENCE / "web-runtime.json"
IDENTITY = ("registered_model", "version", "archive_generation", "archive_sha256", "gate_run_id")


def prepare() -> None:
    """Use the verified generation for the challenger too. No checkpoint or export."""
    from google.cloud import storage

    current = champion.read_record(web.CHAMPION_RECORD, "web")
    digest = current["archive_sha256"]
    demo_publish.fetch_input(storage.Client().bucket(demo_publish.INPUT_BUCKET), web.T2_DEV)
    web.score(web.CHAMPION_ARCHIVE, digest)
    web.parity_reference(web.CHAMPION_ARCHIVE, digest, web.NATIVE_REFERENCE)


def decision(evidence: dict) -> tuple[str, list[dict]]:
    return web.decide(
        evidence["score"],
        evidence["champion_score"],
        evidence["parity"],
        evidence["champion"]["archive_sha256"],
        evidence["champion"],
    )


def record(commit: str, run_id: str) -> dict:
    current = champion.read_record(web.CHAMPION_RECORD, "web")
    if web.sha256_file(web.CHAMPION_ARCHIVE) != current["archive_sha256"]:
        raise web.WebDeliveryError("The champion changed during the web runtime check")
    evidence = {
        "git_sha": commit,
        "run_id": run_id,
        "params_sha256": web.sha256_file(web.PARAMS),
        "champion": {key: current[key] for key in IDENTITY},
        "score": json.loads(web.SCORE_RECORD.read_bytes()),
        "champion_score": json.loads(web.CHAMPION_SCORE.read_bytes()),
        "parity": json.loads(web.BROWSER_PARITY.read_bytes()),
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


def verify(evidence: dict, publication: dict, commit: str, run_id: str) -> str:
    """Accept only this run's PASS for the exact served version and checkout."""
    if (
        evidence["git_sha"] != commit
        or evidence["run_id"] != run_id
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
                )
            )
    except web.WebDeliveryError as exc:
        parser.exit(1, f"Web runtime gate refused. {exc}\n")
    except Exception as exc:
        # Remote errors and evaluation errors may contain credentials or T2-dev text.
        parser.exit(1, f"Web runtime gate {args.command} failed ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
