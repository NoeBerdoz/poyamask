"""Draw the fixed SPY sample: 1,000 texts per domain with seed 42.

    python scripts/diagnostics/spy/sample.py <texts folder> <sample folder>
"""

import random
import sys
from pathlib import Path

source, target = Path(sys.argv[1]), Path(sys.argv[2])
target.mkdir(parents=True, exist_ok=True)
for domain in ("legal", "medical"):
    rows = (source / f"{domain}.jsonl").read_text().splitlines(keepends=True)
    pick = sorted(random.Random(42).sample(range(len(rows)), 1000))
    (target / f"{domain}.jsonl").write_text("".join(rows[i] for i in pick))
