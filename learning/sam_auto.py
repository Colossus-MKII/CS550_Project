"""Detector-assisted SAM demo with periodic box prompts and explicit lifecycle.

This teaching pipeline consumes detector boxes and labels only. SAM identities
are assigned here, independently of ByteTrack; no detector masks or annotations
are supplied to SAM. It does not replace the scientific experiment protocol.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
import json
import math
from pathlib import Path
import time
from unittest.mock import patch

import cv2
import numpy as np

from .common import VideoWriter, label_frame, mask_iou, overlay_mask, read_frame, validate_box, write_json


@dataclass
class Target:
    object_id: int
    class_name: str
    box: np.ndarray
    last_detection: int
    confidence: float


def box_iou(first, second):
    first, second = np.asarray(first), np.asarray(second)
    low, high = np.maximum(first[:2], second[:2]), np.minimum(first[2:], second[2:])
    intersection = float(np.maximum(high - low, 0).prod())
    union = float((first[2:] - first[:2]).prod() + (second[2:] - second[:2]).prod()) - intersection
    return intersection / union if union > 0 else 0.0


def mask_box(mask):
    ys, xs = np.where(mask)
    return np.asarray([xs.min(), ys.min(), xs.max() + 1, ys.max() + 1], dtype=np.float32)


def associate(targets, detections, threshold):
    """Find one-to-one matches after applying both category and IoU gates."""
    if not targets or not detections:
        return [], list(range(len(detections)))
    from scipy.optimize import linear_sum_assignment

    costs = np.full((len(targets), len(detections)), 1e6, dtype=np.float64)
    for ti, target in enumerate(targets):
        for di, detection in enumerate(detections):
            if target.class_name == detection["class_name"]:
                overlap = box_iou(target.box, detection["box_xyxy"])
                if overlap >= threshold:
                    costs[ti, di] = 1 - overlap
    rows, columns = linear_sum_assignment(costs)
    matches = [(int(ti), int(di)) for ti, di in zip(rows, columns) if costs[ti, di] < 1e6]
    used = {di for _, di in matches}
    return matches, [di for di in range(len(detections)) if di not in used]


@contextmanager
def synchronized_offload(predictor, synchronize, enabled):
    """Fence CUDA copies before upstream consolidates CPU-offloaded masks."""
    if not enabled:
        yield
        return
    original = predictor._run_single_frame_inference

    def fenced(*args, **kwargs):
        result = original(*args, **kwargs)
        synchronize()
        return result

    with patch.object(predictor, "_run_single_frame_inference", fenced):
        yield


def masks_from_output(result, expected_frame, synchronize):
    frame, identities, logits = result
    if frame != expected_frame:
        raise RuntimeError("SAM frame order does not match the prepared clip.")
    synchronize()
    masks = (logits > 0).cpu()
    synchronize()
    masks = masks.numpy()[:, 0]
    if len(identities) != len(masks):
        raise RuntimeError("SAM object IDs do not match its mask outputs.")
    return {int(key): mask for key, mask in zip(identities, masks)}


def propagate_one(predictor, state, frame, synchronize):
    if not state["obj_ids"]:
        return {}
    generator = predictor.propagate_in_video(
        state, start_frame_idx=frame, max_frame_num_to_track=0, reverse=False
    )
    try:
        return masks_from_output(next(generator), frame, synchronize)
    finally:
        generator.close()


def retire_duplicate_masks(predictor, state, targets, masks):
    """Keep the strongest current same-class target for overlapping SAM masks."""
    kept, actions = [], []
    priority = sorted(targets.values(), key=lambda target: (
        -target.last_detection, -target.confidence, target.object_id,
    ))
    for target in priority:
        key = target.object_id
        mask = masks.get(key)
        if mask is None or not mask.any():
            continue
        for kept_key in kept:
            if targets[kept_key].class_name != target.class_name:
                continue
            overlap = mask_iou(mask, masks[kept_key])
            if overlap >= .8:
                predictor.remove_object(state, key, strict=True, need_output=False)
                del targets[key]
                del masks[key]
                actions.append({
                    "action": "retire_duplicate_mask", "object_id": key,
                    "kept_object_id": kept_key, "class_name": target.class_name,
                    "mask_iou": overlap,
                })
                break
        else:
            kept.append(key)
    return actions


def initial_prompt_artifacts(output, first_path, prompts):
    write_json(output / "sam2_prompts.json", prompts)
    image = read_frame(first_path)
    for prompt in prompts:
        x1, y1, x2, y2 = map(int, prompt["box_xyxy"])
        cv2.rectangle(image, (x1, y1), (x2, y2), (70, 210, 110), 2)
        cv2.putText(image, f"ID {prompt['object_id']}: {prompt['label']}", (x1, max(20, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (70, 210, 110), 2)
    cv2.imwrite(str(output / "sam2_prompt.jpg"), image)


def run_sam2_auto(paths, output, clip, observations, device, checkpoint, *, max_objects=0,
                  match_iou=.3, retention_frames=30, discovery_interval=5, prompt_conf=.25,
                  memory_frames=4):
    """Discover, refresh and retire SAM targets using periodic detector boxes.

    ``max_objects=0`` allows every nonduplicate target; a positive active-target
    budget records every rejected birth. Frame indexes refer to the prepared
    clip, including when its source video started at a later frame.
    """
    import torch
    from sam2.build_sam import build_sam2_video_predictor

    paths, output = [Path(path) for path in paths], Path(output)
    if not paths:
        raise ValueError("SAM requires at least one prepared frame.")
    if isinstance(memory_frames, bool) or not isinstance(memory_frames, int) or memory_frames < 2:
        raise ValueError("SAM memory_frames must be an integer >= 2.")
    if max_objects < 0 or retention_frames < 0 or discovery_interval < 1:
        raise ValueError("Use max_objects >= 0, retention_frames >= 0 and discovery_interval >= 1.")
    if not 0 <= match_iou <= 1 or not 0 <= prompt_conf <= 1:
        raise ValueError("SAM IoU and prompt confidence thresholds must be between 0 and 1.")
    if any(path.parent != paths[0].parent or path.suffix.lower() not in {".jpg", ".jpeg"}
           or not path.stem.isdecimal() or int(path.stem) != index
           for index, path in enumerate(paths)):
        raise ValueError("SAM input must be consecutive numeric JPEG frames in one directory.")
    width, height = clip["size"]
    is_cuda, is_mps = device.startswith("cuda"), device == "mps"
    synchronize = (torch.cuda.synchronize if is_cuda
                   else torch.mps.synchronize if is_mps else lambda: None)
    predictor = build_sam2_video_predictor(
        "configs/sam2.1/sam2.1_hiera_t.yaml", str(checkpoint), device=device,
        apply_postprocessing=True,
    )
    if is_mps:
        predictor.float()
    predictor.fill_hole_area = 0
    predictor.add_all_frames_to_correct_as_cond = True
    # Periodic corrections remain conditioning frames, but attending to every
    # correction makes long videos increasingly expensive. Use upstream's
    # temporal selection to bound conditioning attention on every device.
    predictor.max_cond_frames_in_attn = memory_frames
    offload_state_to_cpu = not is_mps
    amp = torch.autocast("cuda", dtype=torch.bfloat16) if is_cuda else nullcontext()
    if is_cuda:
        torch.cuda.reset_peak_memory_stats()
    synchronize()
    targets, next_id = {}, 1
    births = refreshes = retired = duplicates = budget_skips = detector_calls = 0
    duplicate_mask_retirements = 0
    peak_active = empty_frames = 0
    tracking_seconds = 0.0
    initial_prompts = []
    state = None
    try:
        with torch.inference_mode(), amp, synchronized_offload(predictor, synchronize, is_cuda):
            start = time.perf_counter()
            state = predictor.init_state(
                str(paths[0].parent), offload_video_to_cpu=True,
                offload_state_to_cpu=offload_state_to_cpu, async_loading_frames=False,
            )
            synchronize()
            initialization_seconds = time.perf_counter() - start
            with VideoWriter(output / "04_sam2.mp4", (width, height + 48), clip["fps"]) as writer, \
                    (output / "sam2_records.jsonl").open("w", encoding="utf-8") as records, \
                    (output / "sam2_events.jsonl").open("w", encoding="utf-8") as events:
                for frame, path in enumerate(paths):
                    start = time.perf_counter()
                    actions = []
                    for key, target in list(targets.items()):
                        if frame - target.last_detection > retention_frames:
                            predictor.remove_object(state, key, strict=True, need_output=False)
                            del targets[key]
                            retired += 1
                            actions.append({"action": "retire", "object_id": key,
                                            "class_name": target.class_name,
                                            "last_detection_frame": target.last_detection})
                    masks = propagate_one(predictor, state, frame, synchronize)
                    for key, mask in masks.items():
                        if key in targets and mask.any():
                            targets[key].box = mask_box(mask)
                    scheduled = frame % discovery_interval == 0
                    detections = []
                    if scheduled:
                        detector_calls += frame in observations
                        for detector_index, raw in enumerate(observations.get(frame, [])):
                            confidence = float(raw["confidence"])
                            if not math.isfinite(confidence) or not 0 <= confidence <= 1:
                                raise ValueError("Detector confidence must be finite and between 0 and 1.")
                            if confidence < prompt_conf:
                                continue
                            category = raw["class_name"]
                            if not isinstance(category, str) or not category.strip():
                                raise ValueError("Each detector observation needs a class name.")
                            detections.append({
                                "class_name": category, "confidence": confidence,
                                "box_xyxy": validate_box(raw["box_xyxy"], width, height),
                                "detector_index": detector_index,
                            })
                        detections.sort(key=lambda item: -item["confidence"])
                        current = list(targets.values())
                        matches, unmatched = associate(current, detections, match_iou)
                        prompts = []
                        for ti, di in matches:
                            target, detection = current[ti], detections[di]
                            target.box = np.asarray(detection["box_xyxy"], dtype=np.float32)
                            target.last_detection = frame
                            target.confidence = detection["confidence"]
                            prompts.append((target.object_id, detection))
                            refreshes += 1
                            actions.append({"action": "refresh", "object_id": target.object_id, **detection})
                        for di in unmatched:
                            detection = detections[di]
                            if any(target.class_name == detection["class_name"]
                                   and box_iou(target.box, detection["box_xyxy"]) >= .7
                                   for target in targets.values()):
                                duplicates += 1
                                actions.append({"action": "suppress_duplicate", **detection})
                                continue
                            if max_objects and len(targets) >= max_objects:
                                budget_skips += 1
                                actions.append({"action": "skip_budget", "max_objects": max_objects, **detection})
                                continue
                            key, next_id = next_id, next_id + 1
                            targets[key] = Target(key, detection["class_name"],
                                                  np.asarray(detection["box_xyxy"], dtype=np.float32),
                                                  frame, detection["confidence"])
                            prompts.append((key, detection))
                            births += 1
                            actions.append({"action": "discover", "object_id": key, **detection})
                        if prompts:
                            for key, detection in prompts:
                                result = predictor.add_new_points_or_box(
                                    state, frame_idx=frame, obj_id=key,
                                    box=np.asarray(detection["box_xyxy"], dtype=np.float32),
                                )
                                if frame == 0:
                                    initial_prompts.append({
                                        "object_id": key, "label": detection["class_name"],
                                        "box_xyxy": detection["box_xyxy"], "confidence": detection["confidence"],
                                        "frame": 0, "source": "YOLO first-frame box",
                                    })
                            masks = masks_from_output(result, frame, synchronize)
                            # Commit corrected conditioning outputs to memory for
                            # later frames without rerunning a scored past frame.
                            predictor.propagate_in_video_preflight(state)
                            synchronize()
                    duplicate_actions = retire_duplicate_masks(predictor, state, targets, masks)
                    duplicate_mask_retirements += len(duplicate_actions)
                    actions.extend(duplicate_actions)
                    tracking_seconds += time.perf_counter() - start
                    if frame == 0:
                        initial_prompt_artifacts(output, path, initial_prompts)
                    image, rows, output_ids = read_frame(path), [], []
                    for key, target in targets.items():
                        mask = masks.get(key, np.zeros((height, width), dtype=bool))
                        if mask.shape != (height, width):
                            raise RuntimeError("SAM mask dimensions do not match the prepared frame.")
                        nonempty = bool(mask.any())
                        if nonempty:
                            image = overlay_mask(image, mask, key, target.class_name)
                            output_ids.append(key)
                        rows.append({"object_id": key, "label_from_prompt": target.class_name,
                                     "mask_pixels": int(mask.sum()), "empty_mask": not nonempty})
                        if frame in {0, len(paths) // 2, len(paths) - 1}:
                            cv2.imwrite(str(output / f"sam2_mask_f{frame:05d}_id{key}.png"),
                                        mask.astype(np.uint8) * 255)
                    peak_active = max(peak_active, len(targets))
                    empty_frames += not output_ids
                    image = label_frame(image, "4. SAM 2.1: periodic detector boxes + masks", frame)
                    writer.write(image)
                    records.write(json.dumps({"frame": frame, "objects": rows}) + "\n")
                    events.write(json.dumps({
                        "frame": frame, "detector_called": scheduled and frame in observations,
                        "accepted_observations": len(detections), "actions": actions,
                        "active_ids": list(targets), "output_ids": output_ids,
                    }) + "\n")
                    if frame == len(paths) // 2:
                        cv2.imwrite(str(output / "04_sam2.jpg"), image)
                    if frame % 20 == 0:
                        print(f"SAM detector-assisted: {frame + 1}/{len(paths)}, {len(targets)} active", flush=True)
            stats = {
                "mode": "detector-assisted", "frames": len(paths), "objects": births,
                "first_frame_objects": len(initial_prompts), "peak_active_objects": peak_active,
                "active_objects_at_end": len(targets), "refreshes": refreshes, "retirements": retired,
                "duplicate_suppressions": duplicates, "target_budget_skips": budget_skips,
                "duplicate_mask_retirements": duplicate_mask_retirements,
                "max_objects": max_objects, "empty_output_frames": empty_frames,
                "discovery_interval": discovery_interval, "prompt_confidence": prompt_conf,
                "match_iou": match_iou, "duplicate_iou": .7, "mask_duplicate_iou": .8,
                "retention_frames": retention_frames,
                "detector_frames_used": detector_calls, "initialization_seconds": initialization_seconds,
                "propagation_seconds": tracking_seconds, "mask_logit_threshold": 0.0,
                "cuda_peak_allocated_mib": torch.cuda.max_memory_allocated() / 2**20 if is_cuda else None,
                "precision": "bfloat16 autocast" if is_cuda else "float32",
                "memory_feature_storage_dtype": "bfloat16 (upstream default)",
                "offload_video_to_cpu": True, "offload_state_to_cpu": offload_state_to_cpu,
                "async_loading_frames": False, "add_all_frames_to_correct_as_cond": True,
                "max_cond_frames_in_attn": memory_frames,
                "postprocessing": "custom CUDA connected-components cleanup disabled",
                "builder_apply_postprocessing": True, "fill_hole_area": 0,
                "cpu_offload_guard": "CUDA fence before CPU prompt-mask consolidation" if is_cuda else "not required",
                "timing_note": f"Cold-start diagnostic with conditioning attention bounded to {memory_frames} frames; tracking includes association, box prompts and CPU mask transfer, excludes detector inference, rendering and video encoding. Not benchmark FPS.",
                "limitation": f"Conditioning attention uses at most {memory_frames} frames selected by upstream temporal selection; this does not delete the saved prompt history. IoU association has no appearance re-identification. Missed or incorrect detector boxes and long absences can still cause failure; this demo is not an accuracy benchmark.",
            }
    finally:
        del state, predictor
        if is_cuda:
            torch.cuda.empty_cache()
        elif is_mps:
            torch.mps.empty_cache()
    return stats
