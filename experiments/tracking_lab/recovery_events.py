"""Freeze diagnostic event routing BEFORE inspecting any H/R outcomes.

GT is deliberately used here for target routing and the reference-box condition.
This is a controlled mechanism study, NOT an automatic re-identification claim.
The fixed prediction ID is first anchored in the PREFIX, never reselected later.
"""

import json
from .common import box_iou, mask_iou


ALIGNED_CORRECTION_MIN_SCORE = 0.25
ALIGNED_CORRECTION_MIN_IOU = 0.30


def select_correction_detection(truth, observations, min_score, min_iou):
    """Prefer highest box IoU, then score; exact ties retain original cache order."""
    if truth is None:
        return None
    best = None
    best_rank = None
    for det in observations:
        if det.category != truth.category or not det.score >= min_score:
            continue
        overlap = box_iou(det.box, truth.box)
        rank = (overlap, det.score)
        if overlap >= min_iou and (best_rank is None or rank > best_rank):
            best, best_rank = det, rank
    return best


def anchor_identity(gt, predictions, gt_id, category, stop, threshold):
    for t in range(stop):
        truth = next((x for x in gt[t] if x.identity == gt_id), None)
        if truth is None:
            continue
        candidates = [
            (mask_iou(truth.mask, x.mask), x.identity)
            for x in predictions[t]
            if x.category == category
        ]
        if candidates:
            quality, identity = max(candidates)
            if quality >= threshold:
                return {
                    "prediction_id": identity,
                    "anchor_frame": t,
                    "anchor_iou": quality,
                }
    return None


def byte_state_available(state, step, config):
    if not state or not state["activated"]:
        return False
    if config.get("expire_before_association"):
        return (
            step - state["last_observation_step"] <= config["bytetrack"]["track_buffer"]
        )
    return True


def resolve_events(config, videos, ground_truth, cache, source):
    if config.get("role") == "aligned_lifecycle_reanalysis" or videos.get(
        "expire_before_association"
    ):
        from .aligned_events import EVENT_SOURCES, event_configs, qualify

        if (
            not videos.get("expire_before_association")
            or config.get("cohort") not in EVENT_SOURCES
            or config not in event_configs(config["cohort"])
        ):
            raise ValueError(
                "Aligned recovery requires a new baseline and an approved fixed event"
            )
    events = []
    for spec in config["events"]:
        key, t = str(spec["video_id"]), spec["frame"]
        gt = ground_truth[key]
        row = {
            **spec,
            "window": config["window"],
            "anchors": {},
            "eligibility_reasons": [],
        }
        if t < 1 or t + config["window"] >= len(gt):
            row["eligibility_reasons"].append("insufficient prefix or future window")
        truth = next((x for x in gt[t] if x.identity == spec["gt_id"]), None)
        if truth is None or truth.category != spec["category"]:
            row["eligibility_reasons"].append(
                "designated GT not visible with specified class at correction"
            )
        aligned = videos.get("expire_before_association", False)
        if aligned:
            interval = videos["discovery_interval"]
            row["sam_refresh_interval_steps"] = interval
            row["next_scheduled_refresh_offset"] = interval - t % interval
            row["pre_correction_history"] = {}
        for method in ("A0", "B0"):
            anchor = anchor_identity(
                gt,
                cache[key][method],
                spec["gt_id"],
                spec["category"],
                t,
                config["anchor_mask_iou"],
            )
            row["anchors"][method] = anchor
            if aligned:
                anchor_step = anchor["anchor_frame"] if anchor else None
                history = {
                    "anchor_step": anchor_step,
                    "anchor_to_correction_steps": t - anchor_step if anchor else None,
                    "last_observation_step": None,
                    "last_observation_to_correction_steps": None,
                }
                row["pre_correction_history"][method] = history
            if anchor is None:
                row["eligibility_reasons"].append(
                    method + ": no prefix identity anchor"
                )
                continue
            identity = anchor["prediction_id"]
            if method == "A0":
                trace = json.loads(
                    (source / key / "A0/state-trace.json").read_text(encoding="utf-8")
                )
                state = next(
                    (s for s in trace[t - 1]["states"] if s["id"] == identity), None
                )
                if aligned:
                    # Retired IDs may no longer be present in the last prefix frame.
                    last = next(
                        (
                            r["last_observation_step"]
                            for entry in reversed(trace[:t])
                            for pool in ("states", "exits")
                            for r in entry.get(pool, [])
                            if r["id"] == identity
                        ),
                        None,
                    )
                if not byte_state_available(state, t, videos):
                    row["eligibility_reasons"].append(
                        "A0: no initialized retained state"
                    )
            else:
                log = json.loads(
                    (source / key / "B0/event-log.json").read_text(encoding="utf-8")
                )
                if identity not in log[t - 1]["active_ids"]:
                    row["eligibility_reasons"].append(
                        "B0: designated state already deleted"
                    )
                accepted = [
                    e["frame"]
                    for e in log[:t]
                    for a in e["actions"]
                    if a.get("id") == identity
                    and a["action"] in {"refresh", "discover"}
                ]
                last = max(accepted, default=None)
                if last is None or t - last > videos["sam_retention_steps"]:
                    row["eligibility_reasons"].append(
                        "B0: designated state expires before correction"
                    )
            if aligned and last is not None:
                history["last_observation_step"] = last
                history["last_observation_to_correction_steps"] = t - last
        min_score = (
            config["correction_box_min_score"] if aligned else videos["sam_prompt_conf"]
        )
        detection = select_correction_detection(
            truth, cache[key]["YOLO"][t], min_score, config["correction_box_min_iou"]
        )
        row["corrections"] = {
            "yolo": (
                {
                    "box": detection.box.tolist(),
                    "score": detection.score,
                    "detector_index": detection.identity,
                }
                if detection
                else None
            ),
            "reference": (
                {
                    "box": truth.box.tolist(),
                    "score": 1.0,
                    "detector_index": detection.identity if detection else None,
                }
                if truth
                else None
            ),
        }
        if videos.get("expire_before_association"):
            qualify(row, config["cohort"], gt, cache[key])
        row["eligible_common_state"] = not row["eligibility_reasons"]
        row["condition_eligibility"] = {
            condition: row["eligible_common_state"]
            and row["corrections"][condition] is not None
            for condition in config["conditions"]
        }
        row["routing_policy"] = (
            "first prefix IoU-qualified identity; explicit diagnostic correction routing; fixed ID scored thereafter"
        )
        events.append(row)
    return events
