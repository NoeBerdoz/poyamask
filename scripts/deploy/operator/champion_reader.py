"""The read-only MLflow login of the champion gates, for champion-reader.sh: create or delete it.

    python3 scripts/deploy/operator/champion_reader.py setup https://<tracking host>
    python3 scripts/deploy/operator/champion_reader.py undo https://<tracking host>

setup creates actions-champion-reader with READ on pii-student-demo, pii-student-web,
tsm-gates and tsm-training; undo deletes it. Same checks and confirmed absence as
mlflow_login.py, which does the work.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mlflow_login  # noqa: E402

LOGIN = "actions-champion-reader"
MODELS = ("pii-student-demo", "pii-student-web")

if __name__ == "__main__":
    sys.exit(mlflow_login.main(sys.argv[1:], login=LOGIN, models=MODELS))
