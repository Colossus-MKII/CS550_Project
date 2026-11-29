"""Viewer timing checks use saved fixtures and never load a model."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.parametrize("viewer", ["results", "tutorial", "project-video"])
@pytest.mark.parametrize("language", ["zh", "en"])
def test_decoded_frames_and_records_commit_together(viewer, language):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is optional in source-only Python installations")
    result = subprocess.run(
        [node, str(Path(__file__).with_name("check_frame_viewers.cjs")), viewer, language],
        capture_output=True, text=True, encoding="utf-8", timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize('language', ['zh', 'en'])
def test_current_hr_keeps_media_curves_and_original_step_aligned(language):
    node=shutil.which('node')
    if not node:
        pytest.skip('Node is optional in source-only installations')
    result=subprocess.run([node,str(Path(__file__).with_name('check_current_hr.cjs')),language],capture_output=True,text=True,encoding='utf-8',timeout=15)
    assert result.returncode==0,result.stdout+result.stderr
