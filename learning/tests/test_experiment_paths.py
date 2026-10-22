"""Keep website source references usable in both repository layouts."""

import pytest

from learning.experiment_paths import resolve_experiment_root


@pytest.mark.parametrize("relative", ("experiments", "docs/proposal/experiments"))
def test_finds_experiment_workspace_in_either_location(tmp_path, relative):
    workspace = tmp_path / relative
    (workspace / "tracking_lab").mkdir(parents=True)
    (workspace / "pyproject.toml").write_text("", encoding="utf-8")
    assert resolve_experiment_root(tmp_path) == workspace


def test_empty_original_directory_does_not_hide_relocated_workspace(tmp_path):
    (tmp_path / "experiments").mkdir()
    workspace = tmp_path / "docs/proposal/experiments"
    (workspace / "tracking_lab").mkdir(parents=True)
    (workspace / "pyproject.toml").write_text("", encoding="utf-8")
    assert resolve_experiment_root(tmp_path) == workspace


def test_missing_sources_explain_supported_locations(tmp_path):
    with pytest.raises(FileNotFoundError, match="experiments/ or docs/proposal/experiments/"):
        resolve_experiment_root(tmp_path)
