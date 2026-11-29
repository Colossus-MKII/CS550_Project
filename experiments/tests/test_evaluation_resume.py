"""The approved resource exception stays explicit; ordinary SAM stays at32."""

from contextlib import nullcontext

import pytest

from tracking_lab import sam_baseline
from tracking_lab.evaluation_resume import validate_failed_source


def test_budget_default_and_explicit_override(monkeypatch):
    monkeypatch.setattr(sam_baseline, "synchronized_sam_offload", lambda p: nullcontext())
    budgets = []
    monkeypatch.setattr(sam_baseline, "_run_sam", lambda *a, target_budget: budgets.append(target_budget))
    sam_baseline.run_sam(None, None, None, {})
    sam_baseline.run_sam(None, None, None, {}, target_budget=64)
    assert budgets == [32, 64]


@pytest.mark.parametrize("budget", [0, -1, 3.5, True])
def test_invalid_budget_rejected_before_initialization(budget):
    with pytest.raises(ValueError, match="positive integer"):
        sam_baseline.run_sam(None, None, None, {}, target_budget=budget)
