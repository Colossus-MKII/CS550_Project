"""CPU fixtures only. No scientific video input, checkpoints, or model inference."""

import json

import pytest

from tracking_lab import PACKAGE_ROOT
from tracking_lab.aligned_events import SOURCES, event_configs, qualify
from tracking_lab.bytetrack import run_bytetrack
from tracking_lab.common import digest
from tracking_lab.dataset import VideoInput
from tracking_lab.recovery import assert_same_predictions
from tracking_lab.recovery_engines import ByteEngine, Correction, SamEngine
from tracking_lab.recovery_events import byte_state_available
from tracking_lab.runtime import check_aligned_device
from tracking_lab.sam_baseline import run_sam
from .test_pilot import CONFIG, FakeSAM, obj


PROFILE = PACKAGE_ROOT / "defaults/hr_lifecycle_30.json"
ALIGNED = json.loads(PROFILE.read_text())


def test_only_requested_settings_change_and_old_batches_are_preserved():
    assert ALIGNED == {
        **CONFIG,
        "sam_retention_steps": 30,
        "expire_before_association": True,
    }
    for split, date in (("evaluation", "20261122"), ("validation", "20261121")):
        folder = PACKAGE_ROOT.parent / "manifests"
        old = folder / f"{split}-baselines-{date}-v1.json"
        revised = json.loads(
            (folder / f"{split}-baselines-lifecycle30.json").read_text()
        )
        assert revised["video_ids"] == json.loads(old.read_text())["video_ids"]
        assert revised["source_selection_sha256"] == digest(old)
        assert revised["configuration_sha256"] == digest(PROFILE)
    with pytest.raises(ValueError, match="3080"):
        check_aligned_device(ALIGNED, {"device": "NVIDIA RTX A4000"})


@pytest.mark.parametrize("gap", [30, 31])
def test_association_at_boundary_after_a_low_score_observation(gap):
    frames = [[obj()], [obj(score=0.15)]] + [[] for _ in range(gap - 1)] + [[obj()]]
    baseline, traces = run_bytetrack(frames, (20, 20), ALIGNED)
    engine = ByteEngine(ALIGNED)
    for t, detections in enumerate(frames):
        if t == len(frames) - 1:
            assert engine.eligible(1) == (gap == 30)
            assert byte_state_available(traces[t - 1]["states"][0], t, ALIGNED) == (
                gap == 30
            )
        outputs, trace = engine.step(t, detections)
        assert_same_predictions(baseline[t], outputs)
        assert trace["exits"] == traces[t]["exits"]
    assert baseline[1][0].score == 0.15
    if gap == 30:
        assert baseline[-1][0].identity == 1
    else:
        assert baseline[-1] == []  # native new track still requires confirmation
        assert trace["exits"] == [
            {"id": 1, "reason": "timeout", "last_observation_step": 1}
        ]
        assert trace["states"][0]["id"] != 1


@pytest.mark.parametrize("reset", [False, True])
def test_one_correction_at_step_30_renews_and_expired_id_cannot_be_corrected(reset):
    engine = ByteEngine(ALIGNED)
    engine.step(0, [obj()])
    for t in range(1, 30):
        engine.step(t, [])
    expired = engine.fork()
    correction = Correction(1, "person", obj().box, 1.0, None, reset)
    _, trace = engine.step(30, [], correction)
    assert trace["intervention"]["correction_updates"] == 1
    assert trace["states"][0]["last_observation_step"] == 30
    for t in range(31, 61):
        engine.step(t, [])
    assert not engine.eligible(1)
    expired.step(30, [])
    with pytest.raises(ValueError):
        expired.step(31, [], correction)


def test_no_timeout_preserves_native_masks_ids_and_native_unconfirmed_exit():
    frames = [[obj()], [obj(score=0.15), obj(2, x=12)], [], [obj()]]
    original, _ = run_bytetrack(frames, (20, 20), CONFIG)
    aligned, traces = run_bytetrack(frames, (20, 20), ALIGNED)
    for orig, new in zip(original, aligned):
        assert_same_predictions(orig, new)
    assert [r["reason"] for r in traces[2]["exits"]] == ["unconfirmed"]


@pytest.mark.parametrize("refresh", [False, True])
def test_sam_keeps_five_step_refresh_and_expires_before_propagating(tmp_path, refresh):
    frames = [[obj()]] + [[] for _ in range(31)]
    frames[1] = [obj()]  # ignored between refresh slots
    if refresh:
        frames[30] = [obj()]
    video = VideoInput(1, tuple(tmp_path / f"{t}.png" for t in range(32)), 20, 20)
    baseline, logs, _ = run_sam(FakeSAM(), video, frames, ALIGNED)
    engine = SamEngine(FakeSAM(), video, ALIGNED)
    for t, dets in enumerate(frames):
        outputs, trace = engine.step(t, dets)
        assert_same_predictions(baseline[t], outputs)
        assert trace["active_ids"] == logs[t]["active_ids"]
        assert logs[t]["detector_called"] == (t % 5 == 0)
    assert len(baseline[30]) == 1
    assert bool(baseline[31]) == refresh


def test_frozen_locations_and_branch_ceiling():
    groups = {name: list(event_configs(name)) for name in SOURCES}
    assert [len(rows) for rows in groups.values()] == [2, 16, 4, 2, 1, 6, 6]
    assert (
        sum(4 * len(c["conditions"]) for rows in groups.values() for c in rows) == 292
    )
    assert all(
        c["window"] == 30 and not c["sam_skip_next_refresh"]
        for rows in groups.values()
        for c in rows
    )


def test_fixed_location_can_change_label_but_cannot_fill_a_failure_only_stratum():
    row = dict(
        frame=8,
        gt_id=1,
        category="person",
        corrections={"yolo": {}},
        eligibility_reasons=[],
    )
    truth = [[obj()]] * 39
    cache = {"A0": truth, "B0": truth}
    qualify(row, "validation", truth, cache)
    assert set(row["new_labels"].values()) == {"maintenance"}
    assert not row["eligibility_reasons"]
    qualify(row, "natural", truth, cache)
    assert row["eligibility_reasons"]


def test_sam_paired_correction_renews_once_and_native_routing_can_diverge(tmp_path):
    from .test_recovery import fake_sam_state
    from tracking_lab.sam_baseline import Target

    video = VideoInput(1, tuple(tmp_path / f"{t}.png" for t in range(36)), 20, 20)
    shared = SamEngine(FakeSAM(), video, ALIGNED)
    shared.frame = 29
    shared.state.update(fake_sam_state())
    shared.state["images"] = shared.loader
    shared.state["boxes"] = {7: obj().box, 8: obj(x=14).box}
    shared.targets = {
        i: Target(i, "person", box, 0, 0.9) for i, box in shared.state["boxes"].items()
    }
    shared.next_id = 9
    received = []
    for reset in (False, True):
        branch = shared.fork()
        _, correction = branch.step(
            30, [obj(identity=21)], Correction(7, "person", obj().box, 0.9, 21, reset)
        )
        assert correction["intervention"]["correction_updates"] == 1
        assert branch.targets[7].last_detection == 30
        # Inject different *synthetic* propagated boxes into this CPU routing fixture.
        # Real inference supplies these from each branch's own SAM prediction.
        branch.state["boxes"][7] = obj(x=10 if reset else 2).box
        for t in range(31, 35):
            branch.step(t, [])
        _, trace = branch.step(35, [obj(identity=21), obj(identity=22, x=10)])
        received.append(
            [p["detector_index"] for p in trace["prompt_inputs"] if p["id"] == 7]
        )
    assert received == [[21], [22]]
    assert shared.targets[7].last_detection == 0


def test_cache_provenance_checks_inputs_weights_and_device(tmp_path):
    from tracking_lab.run import checked_cache_source
    from tracking_lab.common import CLASSES, write_json

    inputs = {"files": [{"file": "1/rgb/00000.png", "sha256": "fixture"}]}
    env = {"device": "NVIDIA GeForce RTX 3080", "versions": {"ultralytics": "8.3.221"}}
    write_json(tmp_path / "input-manifest.json", inputs)
    write_json(
        tmp_path / "summary.json",
        {
            "status": "completed",
            "environment": env,
            "classes": list(CLASSES),
            "configuration": CONFIG,
            "weights": {"YOLO": {"sha256": "weights"}},
            "source_files": {"detector.py": digest(PACKAGE_ROOT / "detector.py")},
        },
    )
    checked_cache_source(tmp_path, inputs, ALIGNED, "weights", env)
    with pytest.raises(ValueError, match="fingerprints"):
        checked_cache_source(
            tmp_path,
            {"files": [{"file": "1/rgb/00000.png", "sha256": "edited"}]},
            ALIGNED,
            "weights",
            env,
        )
    with pytest.raises(ValueError, match="provenance"):
        checked_cache_source(tmp_path, inputs, ALIGNED, "wrong", env)
    with pytest.raises(ValueError, match="provenance"):
        checked_cache_source(
            tmp_path, inputs, ALIGNED, "weights", {**env, "device": "other"}
        )


@pytest.mark.parametrize("missing", [[], [1]])
def test_cache_reuses_complete_frames_and_regenerates_only_missing_shards(
    tmp_path, missing
):
    from tracking_lab.common import save_predictions
    from tracking_lab.run import reuse_observations

    source = tmp_path / "source"
    frames = [[obj(x=2 + t)] for t in range(3)]
    save_predictions(source, frames, (20, 20))
    video = VideoInput(1, tuple(tmp_path / f"{i}.png" for i in range(3)), 20, 20)
    for t in missing:
        (source / f"{t:05d}.npz").unlink()
    calls = []

    def detect(subset):
        indices = [int(p.stem) for p in subset.rgb_paths]
        calls.extend(indices)
        return [frames[t] for t in indices], {}

    result, stats = reuse_observations(source, tmp_path / "copy", video, detect)
    assert calls == missing == stats["recomputed_steps"]
    for left, right in zip(frames, result):
        assert_same_predictions(left, right)


@pytest.mark.parametrize("r_prompt", [None, 5, 10])
def test_paired_report_scores_one_prediction_at_three_windows_and_flags_actual_prompts(
    tmp_path,
    r_prompt,
):
    from tracking_lab.common import write_json
    from tracking_lab.recovery_report import aligned_checkpoints

    frames = [[obj()]] * 32
    det = obj(identity=6)
    records, predictions = {}, {}
    event = {
        "frame": 1,
        "gt_id": 1,
        "sam_refresh_interval_steps": 5,
        "next_scheduled_refresh_offset": 4,
        "pre_correction_history": {
            "A0": {"anchor_to_correction_steps": 1},
            "B0": {"anchor_to_correction_steps": 1},
        },
        "labels_through_pre_correction": {},
        "new_labels": {},
    }
    config = {
        "window": 30,
        "report_windows": [8, 20, 30],
        "mask_iou_threshold": 0.5,
        "streak_required": 3,
    }
    for group in ("A-H", "A-R", "B-H", "B-R"):
        predictions[group] = frames
        records[group] = {"folder": group, "prediction_id": 1}
        trace = [
            {"frame": t, "states": [], "prompt_inputs": []} for t in range(len(frames))
        ]
        if group.startswith("B"):
            # A t0 prompt and a future prompt for another ID do not end the target's wait.
            prompt = {
                "id": 1,
                "source": "controlled_correction",
                "score": det.score,
                "box_xyxy": det.box.tolist(),
                "detector_index": 6,
            }
            trace[1]["prompt_inputs"].append(prompt)
            records[group]["correction"] = {"score": det.score, "box": det.box.tolist()}
            trace[5]["prompt_inputs"].append(
                {**prompt, "id": 2, "source": "native_refresh"}
            )
        if group == "B-H" or (group == "B-R" and r_prompt is not None):
            step = 5 if group == "B-H" else r_prompt
            trace[step]["prompt_inputs"].append(
                {
                    "id": 1,
                    "source": "native_refresh",
                    "score": det.score,
                    "box_xyxy": det.box.tolist(),
                    "detector_index": 6,
                }
            )
        write_json(tmp_path / group / "state-trace.json", trace)
    result = aligned_checkpoints(
        tmp_path,
        frames,
        event,
        records,
        predictions,
        {"A": frames, "B": frames},
        [[det]] * len(frames),
        config,
    )
    assert len(result["checkpoints"]) == 6
    for windows in result["checkpoints"].values():
        assert [s["correct_visible_steps"] for s in windows.values()] == [8, 20, 30]
    assert result["first_different_target_prompt_offset"] == (
        None if r_prompt == 5 else 4
    )
    assert result["first_actual_target_prompt_offset"] == {
        "B-H": 4,
        "B-R": None if r_prompt is None else r_prompt - 1,
    }
    assert result["next_scheduled_refresh_offset"] == 4
    assert result["pre_correction_history"] == event["pre_correction_history"]


def test_correction_gate_is_inclusive_and_preserves_native_cache_order_on_exact_ties():
    from types import SimpleNamespace
    from tracking_lab.recovery_events import select_correction_detection

    def det(idx, width, score, category="person"):
        return SimpleNamespace(
            identity=idx, category=category, score=score, box=[0, 0, width, 10]
        )

    gt = det(1, 10, 1)
    boundary = det(12, 3, 0.25)
    rejected = [det(1, 10, 0.24999), det(2, 2.999, 1), det(3, 10, 1, "cat")]
    select = lambda candidates: select_correction_detection(gt, candidates, 0.25, 0.30)
    assert select(rejected) is None
    assert select([*rejected, boundary]) is boundary
    higher_iou = det(20, 4, 0.25)
    higher_score = det(9, 4, 0.35)
    assert select([boundary, higher_iou]) is higher_iou
    assert select([higher_iou, higher_score, det(4, 4, 0.35)]) is higher_score


@pytest.mark.parametrize("config_index,expected_wait", [(0, 1), (1, 5)])
def test_resolved_event_records_only_pre_fork_observations_and_uses_independent_gate(
    tmp_path, config_index, expected_wait
):
    from tracking_lab.common import write_json
    from tracking_lab.recovery_events import resolve_events
    from tracking_lab.selection_preflight import inspect_event

    cfg = list(event_configs("rider_cat"))[config_index]
    assert (cfg["correction_box_min_score"], cfg["correction_box_min_iou"]) == (
        0.25,
        0.30,
    )
    spec = cfg["events"][0]
    t, key = spec["frame"], str(spec["video_id"])
    obj_args = {"category": spec["category"]}
    gt = [[obj(spec["gt_id"], **obj_args)] for _ in range(t + 31)]
    frame_count = len(gt)
    pred = {
        "A0": [[obj(7, **obj_args)] if 2 <= i < t else [] for i in range(frame_count)],
        "B0": [[obj(9, **obj_args)] if 5 <= i < t else [] for i in range(frame_count)],
        "YOLO": [[obj(13, score=0.25, **obj_args)] for _ in range(frame_count)],
    }
    trace = [
        {
            "frame": i,
            "states": (
                [
                    {
                        "id": 7,
                        "activated": True,
                        "last_observation_step": min(i, t - 2) if i < t else i,
                    }
                ]
                if i >= 2
                else []
            ),
        }
        for i in range(frame_count)
    ]
    log = [
        {
            "frame": i,
            "active_ids": [9] if i >= 5 else [],
            "actions": (
                [{"id": 9, "action": "discover" if i == 5 else "refresh"}]
                if i in {5, 10, t}
                else []
            ),
        }
        for i in range(frame_count)
    ]
    write_json(tmp_path / key / "A0/state-trace.json", trace)
    write_json(tmp_path / key / "B0/event-log.json", log)
    base = {**ALIGNED, "sam_prompt_conf": 0.99}
    (event,) = resolve_events(cfg, base, {key: gt}, {key: pred}, tmp_path)
    preflight = inspect_event(gt, pred, trace, log, base, spec)
    assert (
        event["corrections"]["yolo"]["detector_index"]
        == preflight["yolo_correction"]["detector_index"]
        == 13
    )
    assert (
        event["eligible_common_state"]
        and event["next_scheduled_refresh_offset"] == expected_wait
    )
    assert event["sam_refresh_interval_steps"] == 5
    assert event["pre_correction_history"] == {
        "A0": {
            "anchor_step": 2,
            "anchor_to_correction_steps": t - 2,
            "last_observation_step": t - 2,
            "last_observation_to_correction_steps": 2,
        },
        "B0": {
            "anchor_step": 5,
            "anchor_to_correction_steps": t - 5,
            "last_observation_step": 10,
            "last_observation_to_correction_steps": t - 10,
        },
    }
    assert set(event["labels_through_pre_correction"].values()) == {"maintenance"}
    assert set(event["new_labels"].values()) == {"transient_failure"}
