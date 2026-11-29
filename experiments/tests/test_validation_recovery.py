"""Batch scope guards must reject changes before configs or models are created."""

import json

import pytest

from tracking_lab.common import digest
from tracking_lab.validation_recovery import REVIEWED_EVENTS, prepare


def reviewed_scope():
    return {
        "dataset_split": "validation",
        "window": 30,
        "conditions": ["yolo", "reference"],
        "repeat_event_id": "VH03",
        "events": [
            {
                "event_id": event_id,
                "video_id": video_id,
                "gt_id": gt_id,
                "frame": frame,
                "labels": {"A0": a, "B0": b},
            }
            for event_id, video_id, gt_id, frame, a, b in REVIEWED_EVENTS
        ],
    }


@pytest.mark.parametrize(
    "change", ["extra_event", "frame", "window", "repeat", "source"]
)
def test_changed_human_scope_rejected_before_preparation(tmp_path, change):
    scope = reviewed_scope()
    if change == "extra_event":
        scope["events"].append({**scope["events"][0], "event_id": "VS01"})
    elif change == "frame":
        scope["events"][0]["frame"] = 16
    elif change == "window":
        scope["window"] = 20
    elif change == "repeat":
        scope["repeat_event_id"] = "VC01"
    else:
        scope["conditions"] = ["reference"]
    path = tmp_path / "scope.json"
    path.write_text(json.dumps(scope), encoding="utf-8")
    destination = tmp_path / "new-run"
    with pytest.raises(ValueError):
        prepare(path, destination)
    assert not destination.exists()


def test_wrong_partition_rejected_before_data_or_config_creation(tmp_path):
    scope = reviewed_scope()
    split = tmp_path / "split.json"
    split.write_text(json.dumps({"splits": {"validation": []}}), encoding="utf-8")
    scope.update(split_path=str(split), split_sha256=digest(split))
    path = tmp_path / "scope.json"
    path.write_text(json.dumps(scope), encoding="utf-8")
    destination = tmp_path / "new-run"
    with pytest.raises(ValueError, match="belong to validation"):
        prepare(path, destination)
    assert not destination.exists()


def test_existing_results_are_preserved(tmp_path):
    marker = tmp_path / "saved.txt"
    marker.write_text("prior evidence", encoding="utf-8")
    with pytest.raises(FileExistsError):
        prepare("not-read.json", tmp_path)
    assert marker.read_text(encoding="utf-8") == "prior evidence"
