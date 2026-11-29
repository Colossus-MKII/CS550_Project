"""Scope guards only: no GPU, real inputs or model experiment in these tests."""

from copy import deepcopy
import json

import pytest

from tracking_lab.evaluation_recovery import REVIEWED_EVENTS, check_scope, prepare


def scope():
    return {
        "dataset_split": "evaluation",
        "repeat_event_id": "EF01",
        "proposed_main_branches": 48,
        "proposed_repeat_branches": 8,
        "events": [
            {
                "event_id": eid,
                "video_id": vid,
                "gt_id": gid,
                "frame": t,
                "category": category,
                "kind": kind,
                "labels": {"A0": a, "B0": b},
            }
            for eid, vid, gid, t, category, kind, a, b in REVIEWED_EVENTS
        ],
    }


def test_exact_reviewed_scope_is_accepted():
    check_scope(scope())


@pytest.mark.parametrize(
    "change", ["video", "time", "label", "kind", "extra", "repeat", "split", "count"]
)
def test_scope_changes_rejected(change):
    value = scope()
    if change == "video":
        value["events"][0]["video_id"] = 2981
    elif change == "time":
        value["events"][0]["frame"] += 1
    elif change == "label":
        value["events"][0]["labels"]["B0"] = "persistent_failure"
    elif change == "kind":
        value["events"][1]["kind"] = "failure"
    elif change == "extra":
        value["events"].append(deepcopy(value["events"][0]))
    elif change == "repeat":
        value["repeat_event_id"] = "EC03"
    elif change == "split":
        value["dataset_split"] = "validation"
    else:
        value["proposed_main_branches"] = 56
    with pytest.raises(ValueError):
        check_scope(value)


@pytest.mark.parametrize("change", ["window", "refresh", "groups", "unconfirmed"])
def test_invalid_intervention_rejected_before_branch_preparation(tmp_path, change):
    value = scope()
    value.update(
        main_branches=48,
        repeat_branches=8,
        status="second_stage_explicitly_confirmed_before_HR",
        window=30,
        report_windows=[8, 20, 30],
        mask_iou_threshold=0.5,
        streak_required=3,
        conditions=["yolo", "reference"],
        groups=["A-H", "A-R", "B-H", "B-R"],
    )
    if change == "window":
        value["window"] = 20
    elif change == "refresh":
        value["report_windows"] = [8, 20]
    elif change == "groups":
        value["groups"].append("additional_group")
    else:
        value["status"] = "pending_second_human_confirmation_NO_HR_execution"
    path = tmp_path / "scope.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    out = tmp_path / "new-output"
    with pytest.raises(ValueError):
        prepare(path, out)
    assert not out.exists()


def test_existing_archive_is_preserved(tmp_path):
    marker = tmp_path / "old.txt"
    marker.write_text("old evidence")
    with pytest.raises(FileExistsError):
        prepare("not-read.json", tmp_path)
    assert marker.read_text() == "old evidence"
