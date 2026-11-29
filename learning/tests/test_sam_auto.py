"""Exercise detector-assisted SAM lifecycle without model weights or video encoding."""

from contextlib import nullcontext
import json
import sys
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def auto_harness(monkeypatch, tmp_path):
    from learning import sam_auto

    calls = []
    scripted_masks = {}
    writers = []
    frame_size = (20, 20)

    def record(name):
        def callback(*args, **kwargs):
            calls.append((name, args, kwargs))
        return callback

    torch = SimpleNamespace(
        inference_mode=nullcontext,
        autocast=lambda *args, **kwargs: nullcontext(),
        bfloat16="bfloat16",
        cuda=SimpleNamespace(
            synchronize=record("cuda_sync"),
            reset_peak_memory_stats=record("cuda_peak"),
            max_memory_allocated=lambda: 0,
            empty_cache=record("cuda_cleanup"),
        ),
        mps=SimpleNamespace(
            synchronize=record("mps_sync"), empty_cache=record("mps_cleanup"),
        ),
    )
    monkeypatch.setitem(sys.modules, "torch", torch)

    class Logits:
        def __init__(self, masks):
            self.masks = masks

        def __gt__(self, threshold):
            assert threshold == 0.0
            return self

        def cpu(self):
            return self

        def numpy(self):
            return self.masks[:, None]

    class Predictor:
        def __init__(self):
            self.boxes = {}

        def float(self):
            calls.append(("float32", (), {}))
            return self

        def _run_single_frame_inference(self, *args, **kwargs):
            return None

        def init_state(self, path, **kwargs):
            calls.append(("init_state", (path,), kwargs))
            self.memory_window_at_init = getattr(self, "max_cond_frames_in_attn", None)
            return {"obj_ids": []}

        def output(self, state, frame):
            masks = []
            for object_id in state["obj_ids"]:
                box = scripted_masks.get((frame, object_id), self.boxes[object_id])
                mask = np.zeros(frame_size, dtype=bool)
                if box is not None:
                    x1, y1, x2, y2 = map(int, box)
                    mask[y1:y2, x1:x2] = True
                masks.append(mask)
            return frame, list(state["obj_ids"]), Logits(np.asarray(masks))

        def add_new_points_or_box(self, state, *, frame_idx, obj_id, box):
            calls.append(("prompt", (frame_idx, obj_id), {"box": list(box)}))
            if obj_id not in state["obj_ids"]:
                state["obj_ids"].append(obj_id)
            self.boxes[obj_id] = list(box)
            # A fresh prompt recovers a mask even if propagation was empty.
            previous = scripted_masks.pop((frame_idx, obj_id), None)
            result = self.output(state, frame_idx)
            if previous is not None:
                scripted_masks[(frame_idx, obj_id)] = previous
            return result

        def propagate_in_video(self, state, **kwargs):
            calls.append(("propagate", (), kwargs))
            try:
                yield self.output(state, kwargs["start_frame_idx"])
            finally:
                calls.append(("close_propagation", (), {}))

        def propagate_in_video_preflight(self, state):
            calls.append(("preflight", (), {}))

        def remove_object(self, state, obj_id, **kwargs):
            calls.append(("remove", (obj_id,), kwargs))
            state["obj_ids"].remove(obj_id)
            self.boxes.pop(obj_id)
            return list(state["obj_ids"]), []

    predictor = Predictor()
    build_module = ModuleType("sam2.build_sam")

    def build(*args, **kwargs):
        calls.append(("build", args, kwargs))
        return predictor

    build_module.build_sam2_video_predictor = build
    monkeypatch.setitem(sys.modules, "sam2", ModuleType("sam2"))
    monkeypatch.setitem(sys.modules, "sam2.build_sam", build_module)

    class Writer:
        def __init__(self, *args):
            self.frames = []
            writers.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def write(self, frame):
            self.frames.append(frame.copy())

    monkeypatch.setattr(sam_auto, "VideoWriter", Writer)
    monkeypatch.setattr(sam_auto, "read_frame", lambda path: np.zeros((*frame_size, 3), dtype=np.uint8))
    monkeypatch.setattr(sam_auto, "overlay_mask", lambda frame, *args: frame)
    monkeypatch.setattr(sam_auto, "label_frame", lambda frame, *args: frame)
    monkeypatch.setattr(sam_auto.cv2, "imwrite", lambda *args, **kwargs: True)

    def run(observations, *, frames=3, device="cpu", **kwargs):
        paths = [tmp_path / "frames" / f"{index:05d}.jpg" for index in range(frames)]
        stats = sam_auto.run_sam2_auto(
            paths, tmp_path, {"size": list(frame_size), "fps": 10, "frames": frames},
            observations, device, "test-checkpoint.pt", discovery_interval=1, **kwargs,
        )
        records = [json.loads(line) for line in (tmp_path / "sam2_records.jsonl").read_text().splitlines()]
        events = [json.loads(line) for line in (tmp_path / "sam2_events.jsonl").read_text().splitlines()]
        return stats, records, events

    return SimpleNamespace(run=run, calls=calls, scripted_masks=scripted_masks,
                           writers=writers, predictor=predictor)


def detection(label="car", box=(2, 2, 8, 8), *, track_id=900, confidence=0.95):
    return {"class_name": label, "box_xyxy": list(box), "confidence": confidence,
            "track_id": track_id, "mask": "detector masks must not seed SAM"}


def actions(events, frame, action):
    return [row for row in events[frame]["actions"] if row["action"] == action]


@pytest.mark.parametrize("device", ("cpu", "mps", "cuda:0"))
def test_late_birth_after_empty_first_frame_uses_independent_sam_id(auto_harness, device):
    stats, records, events = auto_harness.run({1: [detection(track_id=423)]}, device=device)

    assert [row["frame"] for row in records] == [0, 1, 2]
    assert records[0]["objects"] == []
    assert [[obj["object_id"] for obj in row["objects"]] for row in records[1:]] == [[1], [1]]
    assert actions(events, 0, "discover") == []
    assert actions(events, 1, "discover")[0]["object_id"] == 1
    assert actions(events, 1, "discover")[0]["detector_index"] == 0
    assert records[1]["objects"][0]["empty_mask"] is False
    assert stats["mode"] == "detector-assisted"
    assert stats["frames"] == 3 and stats["objects"] == 1
    assert len(auto_harness.writers[0].frames) == 3

    options = next(kwargs for name, _, kwargs in auto_harness.calls if name == "init_state")
    assert options == {"offload_video_to_cpu": True, "offload_state_to_cpu": device != "mps",
                       "async_loading_frames": False}
    propagation = [kwargs for name, _, kwargs in auto_harness.calls if name == "propagate"]
    assert [kwargs["start_frame_idx"] for kwargs in propagation] == [2]
    assert all(kwargs["max_frame_num_to_track"] == 0 and kwargs["reverse"] is False
               for kwargs in propagation)
    assert sum(name == "close_propagation" for name, _, _ in auto_harness.calls) == len(propagation)


def test_clip_without_any_detections_still_records_and_renders_every_frame(auto_harness):
    stats, records, events = auto_harness.run({})

    assert stats["frames"] == 3 and stats["objects"] == 0
    assert [row["objects"] for row in records] == [[], [], []]
    assert [row["frame"] for row in events] == [0, 1, 2]
    assert [row["actions"] for row in events] == [[], [], []]
    assert len(auto_harness.writers[0].frames) == 3
    assert not any(name == "propagate" for name, _, _ in auto_harness.calls)


@pytest.mark.parametrize("options,expected", (({}, 4), ({"memory_frames": 6}, 6)))
def test_conditioning_memory_window_is_applied_to_predictor_and_reported(auto_harness, options, expected):
    stats, _, _ = auto_harness.run({}, **options)

    assert auto_harness.predictor.max_cond_frames_in_attn == expected
    assert auto_harness.predictor.memory_window_at_init == expected
    assert stats["max_cond_frames_in_attn"] == expected


@pytest.mark.parametrize("memory_frames", (True, False, -1, 0, 1, 2.0, 2.5, "6", None, float("nan")))
def test_invalid_conditioning_memory_window_fails_before_model_build(auto_harness, memory_frames):
    with pytest.raises(ValueError):
        auto_harness.run({}, memory_frames=memory_frames)

    assert not any(name in {"build", "init_state"} for name, _, _ in auto_harness.calls)


def test_empty_propagated_mask_retains_box_for_same_frame_refresh(auto_harness):
    auto_harness.scripted_masks[(1, 1)] = None
    stats, records, events = auto_harness.run({0: [detection()], 1: [detection(track_id=12)]})

    assert stats["objects"] == 1
    assert [row["object_id"] for row in actions(events, 1, "refresh")] == [1]
    assert not actions(events, 1, "discover")
    assert len(records[1]["objects"]) == 1
    assert records[1]["objects"][0]["mask_pixels"] > 0
    assert records[1]["objects"][0]["empty_mask"] is False
    assert [(args[0], args[1]) for name, args, _ in auto_harness.calls if name == "prompt"] == [(0, 1), (1, 1)]


def test_refresh_matches_current_sam_mask_box_after_motion(auto_harness):
    moved_box = (11, 11, 17, 17)
    auto_harness.scripted_masks[(1, 1)] = moved_box
    stats, records, events = auto_harness.run({
        0: [detection()], 1: [detection(box=moved_box)],
    })

    assert stats["objects"] == 1 and stats["refreshes"] == 1
    assert [row["object_id"] for row in actions(events, 1, "refresh")] == [1]
    assert not actions(events, 1, "discover")
    assert [row["object_id"] for row in records[1]["objects"]] == [1]
    prompt = next(kwargs for name, args, kwargs in auto_harness.calls
                  if name == "prompt" and args == (1, 1))
    assert prompt["box"] == list(moved_box)


def test_below_threshold_confidence_cannot_birth_or_refresh(auto_harness):
    low_car = detection(confidence=0.55)
    low_dog = detection("dog", (11, 11, 17, 17), confidence=0.55)
    stats, records, events = auto_harness.run({
        0: [low_dog, detection()], 1: [low_car, low_dog],
    }, prompt_conf=0.6, retention_frames=1)

    assert stats["objects"] == 1 and stats["refreshes"] == 0
    assert actions(events, 0, "discover")[0]["detector_index"] == 1
    assert events[1]["accepted_observations"] == 0
    assert events[1]["actions"] == []
    assert [row["object_id"] for row in actions(events, 2, "retire")] == [1]
    assert records[2]["objects"] == []
    assert [(args[0], args[1]) for name, args, _ in auto_harness.calls if name == "prompt"] == [(0, 1)]


def test_association_is_one_to_one_and_category_gated(auto_harness):
    stats, records, events = auto_harness.run({
        0: [detection(box=(2, 2, 8, 8)), detection(box=(11, 2, 17, 8))],
        1: [detection(box=(2, 2, 8, 8)), detection(box=(2, 2, 8, 8)),
            detection("dog", box=(11, 2, 17, 8))],
    })

    assert [row["object_id"] for row in actions(events, 1, "refresh")] == [1]
    assert [row["detector_index"] for row in actions(events, 1, "suppress_duplicate")] == [1]
    assert [row["object_id"] for row in actions(events, 1, "discover")] == [3]
    assert stats["objects"] == 3
    assert {row["object_id"] for row in records[1]["objects"]} == {1, 2, 3}


def test_duplicate_sam_masks_are_removed_after_prompts_before_frame_output(auto_harness):
    # The detector boxes are disjoint, but the final SAM prompt outputs coincide.
    auto_harness.scripted_masks[(0, 1)] = (11, 2, 17, 8)
    stats, records, events = auto_harness.run({
        0: [detection(box=(2, 2, 8, 8)), detection(box=(11, 2, 17, 8))],
    })

    assert len(actions(events, 0, "discover")) == 2
    assert stats["duplicate_suppressions"] == 0
    assert stats["duplicate_mask_retirements"] == 1
    assert stats["mask_duplicate_iou"] == 0.8
    duplicate = actions(events, 0, "retire_duplicate_mask")
    assert len(duplicate) == 1
    assert duplicate[0]["object_id"] == 2 and duplicate[0]["kept_object_id"] == 1
    assert duplicate[0]["mask_iou"] == pytest.approx(1.0)
    assert events[0]["active_ids"] == events[0]["output_ids"] == [1]
    assert [row["object_id"] for row in records[0]["objects"]] == [1]
    assert [(args, kwargs) for name, args, kwargs in auto_harness.calls if name == "remove"] == [
        ((2,), {"strict": True, "need_output": False}),
    ]


@pytest.mark.parametrize("priority", ("freshest", "confidence", "lower_id"))
def test_duplicate_propagated_masks_keep_target_by_priority(auto_harness, priority):
    first_box, second_box = (2, 2, 8, 8), (11, 2, 17, 8)
    if priority == "freshest":
        observations = {
            0: [detection(box=first_box), detection(box=second_box, confidence=0.7)],
            1: [detection(box=second_box, confidence=0.7)],
        }
        duplicate_frame, kept, retired = 2, 2, 1
    elif priority == "confidence":
        observations = {
            0: [detection(box=first_box, confidence=0.7)],
            1: [detection(box=first_box, confidence=0.7), detection(box=second_box)],
        }
        duplicate_frame, kept, retired = 2, 2, 1
    else:
        observations = {0: [detection(box=first_box), detection(box=second_box)]}
        duplicate_frame, kept, retired = 1, 1, 2
    auto_harness.scripted_masks[(duplicate_frame, 1)] = first_box
    auto_harness.scripted_masks[(duplicate_frame, 2)] = first_box

    stats, records, events = auto_harness.run(observations)

    assert stats["objects"] == 2 and stats["duplicate_mask_retirements"] == 1
    assert stats["retirements"] == 0
    duplicate = actions(events, duplicate_frame, "retire_duplicate_mask")
    assert len(duplicate) == 1
    assert duplicate[0]["object_id"] == retired
    assert duplicate[0]["kept_object_id"] == kept
    assert duplicate[0]["mask_iou"] == pytest.approx(1.0)
    for record, event in zip(records[duplicate_frame:], events[duplicate_frame:]):
        assert [row["object_id"] for row in record["objects"]] == [kept]
        assert event["active_ids"] == event["output_ids"] == [kept]
    assert [(args, kwargs) for name, args, kwargs in auto_harness.calls if name == "remove"] == [
        ((retired,), {"strict": True, "need_output": False}),
    ]


@pytest.mark.parametrize("second_class,second_mask", (
    ("dog", (2, 2, 8, 8)),
    ("car", (11, 2, 17, 8)),
    ("car", None),
))
def test_mask_cleanup_preserves_other_classes_distinct_masks_and_empty_targets(
        auto_harness, second_class, second_mask):
    auto_harness.scripted_masks[(1, 2)] = second_mask
    stats, records, events = auto_harness.run({
        0: [detection(), detection(second_class, (11, 2, 17, 8))],
    })

    assert stats["duplicate_mask_retirements"] == 0
    assert events[1]["active_ids"] == [1, 2]
    assert [row["object_id"] for row in records[1]["objects"]] == [1, 2]
    assert events[1]["output_ids"] == ([1] if second_mask is None else [1, 2])
    assert not any(name == "remove" for name, _, _ in auto_harness.calls)


def test_retired_duplicate_does_not_suppress_a_distinct_surviving_mask(auto_harness):
    # Adjacent masks overlap 9/11; the first and third overlap only 8/12.
    for object_id in (1, 2, 3):
        auto_harness.scripted_masks[(1, object_id)] = (object_id, 2, object_id + 10, 8)
    stats, records, events = auto_harness.run({
        0: [detection(box=(1, 1, 5, 5)), detection(box=(7, 1, 11, 5)),
            detection(box=(13, 1, 17, 5))],
    })

    duplicate = actions(events, 1, "retire_duplicate_mask")
    assert len(duplicate) == 1
    assert duplicate[0]["object_id"] == 2 and duplicate[0]["kept_object_id"] == 1
    assert duplicate[0]["mask_iou"] == pytest.approx(9 / 11)
    assert stats["duplicate_mask_retirements"] == 1
    assert events[1]["active_ids"] == events[1]["output_ids"] == [1, 3]
    assert [row["object_id"] for row in records[1]["objects"]] == [1, 3]


def test_retirement_frees_budget_without_reusing_sam_or_detector_identity(auto_harness):
    stats, records, events = auto_harness.run({
        0: [detection(track_id=42)],
        1: [detection("dog", (11, 11, 17, 17), track_id=42)],
        2: [detection("dog", (11, 11, 17, 17), track_id=42)],
    }, max_objects=1, retention_frames=1)

    assert actions(events, 1, "skip_budget")[0]["detector_index"] == 0
    assert [row["object_id"] for row in actions(events, 2, "retire")] == [1]
    assert [row["object_id"] for row in actions(events, 2, "discover")] == [2]
    assert [row["object_id"] for row in records[2]["objects"]] == [2]
    assert stats["objects"] == 2 and stats["target_budget_skips"] == 1
    assert [args[0] for name, args, _ in auto_harness.calls if name == "remove"] == [1]
