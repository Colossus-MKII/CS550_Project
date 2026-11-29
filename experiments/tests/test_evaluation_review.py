"""Held-out selection must use prefixes, deterministic rules and no H/R output."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from tracking_lab import evaluation_review as review


def event(
    vid, frame, gid=1, a="persistent_failure", b="maintenance", category="person"
):
    return {
        "video_id": vid,
        "frame": frame,
        "gt_id": gid,
        "category": category,
        "labels": {"A0": a, "B0": b},
    }


def test_failure_priority_is_B_then_time_then_target_not_outcome():
    rows = [
        event(1, 6),
        event(1, 9, b="persistent_failure"),
        event(1, 8, 2, b="persistent_failure"),
        event(1, 8, 1, b="persistent_failure"),
        event(2, 7),
        event(2, 6),
    ]
    chosen, repeat = review.choose_review_events(rows, [])
    assert [(e["video_id"], e["frame"], e["gt_id"]) for e in chosen] == [
        (1, 8, 1),
        (2, 6, 1),
    ]
    assert repeat == chosen[0]["event_id"]
    assert rows[0].get("event_id") is None  # Do not mutate the native audit.


def test_controls_distinct_videos_one_per_class_exclude_failure_videos():
    failures = [event(1, 8)]
    controls = [
        event(1, 5),
        event(2, 5),
        event(2, 6, category="dog"),
        event(3, 8, category="dog"),
        event(4, 5, category="dog"),
    ]
    chosen, repeat = review.choose_review_events(failures, controls)
    assert [(e["video_id"], e["category"]) for e in chosen] == [
        (1, "person"),
        (2, "person"),
        (3, "dog"),
    ]
    assert repeat == chosen[0]["event_id"]
    assert review.choose_review_events([], []) == ([], None)


def test_prompt_quality_does_not_rank_or_filter_review():
    a, b = event(1, 6), event(1, 7)
    a["prompt_diagnostics"] = {"YOLO_mask_target_iou": 0.0}
    b["prompt_diagnostics"] = {"YOLO_mask_target_iou": 1.0}
    chosen, _ = review.choose_review_events([b, a], [])
    assert chosen[0]["frame"] == 6


def test_inspection_passes_only_native_prefix_and_audits_late_triggers(monkeypatch):
    # Correct prefix 0..2, failure 3..5; 30 visible steps after t5.
    values = [0.9] * 3 + [0.0] * 33
    monkeypatch.setattr(review, "fixed_id_curve", lambda *a: (values, 1, 0))
    calls = []

    def inspect(gt, predictions, trace, log, config, row):
        t = row["frame"]
        assert len(gt) == len(trace) == len(log) == t + 1
        assert all(len(p) == t + 1 for p in predictions.values())
        calls.append(t)
        return {
            **row,
            "eligible_common_state": True,
            "eligibility_reasons": [],
            "yolo_correction": {"detector_index": 1},
            "B0_future_target_actions": [],
        }

    monkeypatch.setattr(review, "inspect_event", inspect)
    gt = [[SimpleNamespace(identity=1, category="person")] for _ in values]
    predictions = {m: [[] for _ in values] for m in ("YOLO", "A0", "B0")}
    failures, controls, audit = review.inspect_target(
        gt, predictions, [{}] * len(gt), [{}] * len(gt), {}, 10, 1, "person"
    )
    assert [r["frame"] for r in failures] == [5]
    assert not controls
    assert "B0_future_target_actions" not in failures[0]
    assert audit["A0"]["eligible_steps"] == 1
    assert audit["A0"]["overlapping_rejections"]["fewer_than_30_post_steps"] == 30
    assert max(calls) == 35  # Do not hide late failures by stopping at len-30.


def test_no_reference_only_or_invisible_followup_sneaks_into_main(monkeypatch):
    values = [0.9] * 3 + [0.0] * 33
    monkeypatch.setattr(review, "fixed_id_curve", lambda *a: (values, 1, 0))
    monkeypatch.setattr(
        review,
        "inspect_event",
        lambda *a: {
            **a[-1],
            "eligible_common_state": True,
            "eligibility_reasons": [],
            "yolo_correction": None,
        },
    )
    gt = [[SimpleNamespace(identity=1, category="person")] for _ in values]
    gt[10] = []
    pred = {m: [[] for _ in values] for m in ("YOLO", "A0", "B0")}
    failures, _, audits = review.inspect_target(
        gt, pred, [{}] * 36, [{}] * 36, {}, 1, 1, "person"
    )
    assert not failures
    reasons = audits["B0"]["overlapping_rejections"]
    assert reasons["no_eligible_current_YOLO_box"] > 0
    assert reasons["GT_not_visible_through_all_30_post_steps"] == 1


def test_deleted_state_is_excluded_and_counted(monkeypatch):
    values = [0.9] * 3 + [0.0] * 33
    monkeypatch.setattr(review, "fixed_id_curve", lambda *a: (values, 1, 0))
    monkeypatch.setattr(
        review,
        "inspect_event",
        lambda *a: {
            **a[-1],
            "eligible_common_state": False,
            "eligibility_reasons": ["B0: designated state already deleted"],
            "yolo_correction": {"detector_index": 1},
        },
    )
    gt = [[SimpleNamespace(identity=1, category="person")] for _ in values]
    predictions = {m: [[] for _ in values] for m in ("YOLO", "A0", "B0")}
    failures, controls, audit = review.inspect_target(
        gt, predictions, [{}] * 36, [{}] * 36, {}, 1, 1, "person"
    )
    assert not failures and not controls
    assert audit["B0"]["eligible_steps"] == 0
    assert (
        audit["B0"]["state_detail_rejections"]["B0: designated state already deleted"]
        == 31
    )


def test_frozen_rules_may_not_be_changed(tmp_path):
    changed = deepcopy(review.RULES)
    changed["window"] = 20
    path = tmp_path / "protocol.json"
    import json

    path.write_text(json.dumps({"dataset_split": "evaluation", "rules": changed}))
    with pytest.raises(ValueError, match="scope changed"):
        review.validate_protocol(path)
