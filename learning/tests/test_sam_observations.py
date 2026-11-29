"""SAM receives periodic detector boxes independently of ByteTrack identities."""

import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

from learning import yolo_lessons


def arguments(**overrides):
    values = {"sam_interval": 3, "sam_prompt_conf": 0.25, "classes": "dog",
              "imgsz": 640, "conf": 0.1}
    values.update(overrides)
    return SimpleNamespace(**values)


def detection(score=0.8, name="dog", class_id=16):
    return {"class_id": class_id, "class_name": name, "confidence": score,
            "box_xyxy": [1, 2, 30, 40], "track_id": 777, "mask_pixels": 123}


def write_cache(output, frames, detections=None):
    rows = [{"frame": index, "detections": detections if detections is not None else [],
             "tracks": [detection(0.99, "person", 0)]} for index in frames]
    (output / "yolo_records.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8",
    )


def test_zero_object_limit_includes_every_detection_in_confidence_order():
    detections = [detection(score) for score in [0.4, 0.9, 0.8]]
    prompts = yolo_lessons.select_prompts(detections, 0)
    assert [row["confidence"] for row in prompts] == [0.9, 0.8, 0.4]
    assert [row["object_id"] for row in prompts] == [1, 2, 3]
    assert detections[0]["confidence"] == 0.4
    with pytest.raises(ValueError, match="nonnegative"):
        yolo_lessons.select_prompts(detections, -1)


def test_complete_current_run_cache_supplies_only_periodic_qualified_boxes(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "ultralytics", None)
    monkeypatch.setitem(sys.modules, "torch", None)
    paths = [tmp_path / f"{index:05d}.jpg" for index in range(8)]
    write_cache(tmp_path, range(8), [detection(0.25), detection(0.24), detection(0.9, "cat", 15)])

    observations = yolo_lessons.collect_sam_observations(
        paths, tmp_path, arguments(), "mps", Path("verified.pt"),
    )

    assert list(observations) == [0, 3, 6]
    assert observations == {index: [{"class_id": 16, "class_name": "dog", "confidence": 0.25,
                                   "box_xyxy": [1.0, 2.0, 30.0, 40.0]}] for index in [0, 3, 6]}
    snapshot = json.loads((tmp_path / "sam_detector_observations.json").read_text())
    assert snapshot["scheduled_frames"] == [0, 3, 6]
    assert snapshot["prepared_frame_count"] == 8
    assert "yolo_records.jsonl detections" in snapshot["source"]
    assert snapshot["frames"]["0"] == observations[0]


@pytest.mark.parametrize("frames", ([0, 1], [0, 2, 1], [0, 1, 1], [0, 1, 2, 3],
                                   [1, 2, 3], [0.0, 1, 2], [False, 1, 2]))
def test_cached_log_requires_exact_consecutive_complete_frame_coverage(tmp_path, frames):
    paths = [tmp_path / f"{index:05d}.jpg" for index in range(3)]
    write_cache(tmp_path, frames)
    with pytest.raises(ValueError, match="prepared frame"):
        yolo_lessons.collect_sam_observations(paths, tmp_path, arguments(), "cpu", "verified.pt")
    assert not (tmp_path / "sam_detector_observations.json").exists()


def test_cached_log_rejects_missing_detection_list(tmp_path):
    (tmp_path / "yolo_records.jsonl").write_text('{"frame":0,"tracks":[]}\n')
    with pytest.raises(ValueError, match="prepared frame"):
        yolo_lessons.collect_sam_observations([tmp_path / "00000.jpg"], tmp_path,
                                              arguments(), "cpu", "verified.pt")


def test_cached_box_validation_rejects_invalid_coordinates(tmp_path):
    row = detection()
    row["box_xyxy"] = [1, 2, float("nan"), 40]
    write_cache(tmp_path, [0], [row])
    with pytest.raises(ValueError, match="Invalid YOLO box observation"):
        yolo_lessons.collect_sam_observations([tmp_path / "00000.jpg"], tmp_path,
                                              arguments(), "cpu", "verified.pt")


def test_no_cache_predicts_only_scheduled_frames_without_reading_masks(monkeypatch, tmp_path):
    calls = []
    cleanup = []
    paths = [tmp_path / f"{index:05d}.jpg" for index in range(8)]
    monkeypatch.setattr(yolo_lessons, "read_frame", lambda path: path.name)

    def scalar(value):
        return SimpleNamespace(item=lambda: value)

    class Box:
        cls = scalar(16)
        conf = scalar(0.8)
        xyxy = [SimpleNamespace(tolist=lambda: [1, 2, 30, 40])]

    class Result:
        names = {16: "dog"}
        boxes = [Box()]

        @property
        def masks(self):
            raise AssertionError("YOLO masks must not become SAM inputs.")

    class Model:
        names = {0: "person", 16: "dog"}

        def __init__(self, checkpoint):
            assert checkpoint == "verified.pt"

        def predict(self, frame, **options):
            calls.append((frame, options))
            return [Result()]

    module = ModuleType("ultralytics")
    module.YOLO = Model
    monkeypatch.setitem(sys.modules, "ultralytics", module)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(
        mps=SimpleNamespace(empty_cache=lambda: cleanup.append("mps")),
    ))

    observations = yolo_lessons.collect_sam_observations(
        paths, tmp_path, arguments(), "mps", "verified.pt",
    )

    assert [frame for frame, _ in calls] == ["00000.jpg", "00003.jpg", "00006.jpg"]
    assert all(options == {"device": "mps", "imgsz": 640, "conf": 0.1, "classes": [16],
                           "half": False, "verbose": False, "retina_masks": True}
               for _, options in calls)
    assert list(observations) == [0, 3, 6]
    assert all(set(rows[0]) == {"class_id", "class_name", "confidence", "box_xyxy"}
               for rows in observations.values())
    assert cleanup == ["mps"]
    snapshot = json.loads((tmp_path / "sam_detector_observations.json").read_text())
    assert snapshot["source"].startswith("scheduled YOLO predict")


def test_all_classes_and_empty_detection_frames_remain_in_schedule(tmp_path):
    paths = [tmp_path / f"{index:05d}.jpg" for index in range(4)]
    write_cache(tmp_path, range(4), [detection(0.9, "cat", 15)])
    observations = yolo_lessons.collect_sam_observations(
        paths, tmp_path, arguments(classes="all"), "cpu", "verified.pt",
    )
    assert observations[0][0]["class_name"] == "cat"
    write_cache(tmp_path, range(4))
    assert yolo_lessons.collect_sam_observations(
        paths, tmp_path, arguments(classes="all"), "cpu", "verified.pt",
    ) == {0: [], 3: []}


@pytest.mark.parametrize("options", ({"sam_interval": 0}, {"sam_interval": -1},
                                    {"sam_prompt_conf": float("nan")}, {"sam_prompt_conf": 1.1}))
def test_invalid_schedules_and_confidence_fail_before_model_loading(tmp_path, options):
    with pytest.raises(ValueError):
        yolo_lessons.collect_sam_observations([tmp_path / "00000.jpg"], tmp_path,
                                              arguments(**options), "cpu", "verified.pt")
