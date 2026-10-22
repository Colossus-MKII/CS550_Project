"""Locate experiment sources without importing the scientific runtime."""

from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def resolve_experiment_root(repository_root=REPOSITORY_ROOT):
    """Support both the original workspace and its proposal-directory location."""
    repository_root = Path(repository_root).resolve()
    candidates = (
        repository_root / "experiments",
        repository_root / "docs/proposal/experiments",
    )
    for candidate in candidates:
        if (candidate / "pyproject.toml").is_file() and (candidate / "tracking_lab").is_dir():
            return candidate
    raise FileNotFoundError(
        "Experiment workspace not found: expected experiments/ or "
        f"docs/proposal/experiments/ under {repository_root}"
    )


EXPERIMENT_ROOT = resolve_experiment_root()
