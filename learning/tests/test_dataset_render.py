"""Exercise cold image decoding and stale paint callbacks without a browser/model."""

from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.parametrize("language", ["zh", "en"])
def test_dataset_frame_commits_are_atomic(language):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is optional in source-only Python installations")
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [node, str(root / "tests/check_dataset_render.cjs"), str(root / "web/dataset.js"), language],
        capture_output=True, text=True, encoding="utf-8", timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
