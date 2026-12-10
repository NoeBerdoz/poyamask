"""The browser's masking gives the same placeholders as engine.py.

Kept out of tests/test_engine.py: scripts/onnx/engine_cases.py runs that file to write the
engine-cases.json that this test reads.
"""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_the_browser_engine_gives_the_same_placeholders_when_node_is_available():
    """web/test/engine.test.mjs replays the mask() calls of tests/test_engine.py."""
    node = shutil.which("node")
    if not node:
        pytest.skip("needs node")
    # The browser engine's regular expressions use lookbehind and Unicode property escapes
    # with the u flag, which very old Node versions lack.
    probe = subprocess.run([node, "-e", r"/(?<!\p{L})a/giu"], capture_output=True)
    if probe.returncode:
        pytest.skip("needs a Node version with RegExp lookbehind and Unicode property escapes")
    test = Path(__file__).resolve().parents[1] / "web/test/engine.test.mjs"
    result = subprocess.run(
        [node, "--test", str(test)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
