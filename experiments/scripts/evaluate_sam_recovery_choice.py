"""Compare a fixed history decision with both existing single-correction SAM branches.

Run from the project environment: .venv/bin/python experiments/scripts/evaluate_sam_recovery_choice.py
"""

import csv
import json
from pathlib import Path
from statistics import mean

from evaluate_sam_output_gate import EXPERIMENTS, DEFAULT_OUTPUT, read, save
from tracking_lab.common import digest


PLAN = EXPERIMENTS / "results/sam-output-gate-20261129/recovery-choice-plan.json"
SPLITS = ("development", "validation")
ARMS = {("uncorrected", "B0"): "uncorrected", ("yolo", "B-H"): "retain", ("yolo", "B-R"): "reset"}


def prefix_decisions(source, split, threshold):
    folder = source / "recovery" / split
    choices = {}
    skipped = []
    for path in sorted(folder.glob("*/verified.json")):
        selection_file = path.with_name("selection.json")
        if digest(selection_file) != read(path)["selection_sha256"]:
            raise ValueError(f"Frozen event selection does not match {path}")
        event = read(selection_file)["selected"]
        if not event["condition_eligibility"]["yolo"]:
            skipped.append(event["name"])
            continue
        video_id = event["video_id"]
        key = event["anchors"]["B0"]["prediction_id"]
        step = event["frame"]
        log = read(source / split / str(video_id) / "B0/event-log.json")
        last = None
        for t, row in enumerate(log[:step]):
            if row["frame"] != t:
                raise ValueError(f"Out-of-order baseline for {video_id}")
            for action in row["actions"]:
                if action.get("id") != key:
                    continue
                if action["action"] in ("discover", "refresh"):
                    last = t
                elif action["action"] == "retire":
                    last = None
        if last is None or key not in log[step - 1]["active_ids"]:
            raise ValueError(f"No surviving native prefix for {event['name']}")
        age = step - last
        choices[event["name"]] = {
            "video_id": video_id, "fixed_SAM_id": key, "t0": step, "last_pre_t0_observation": last,
            "age_steps": age, "selected_arm": "reset" if age >= threshold else "retain",
        }
    return choices, skipped


def score_choices(source, split, choices, skipped):
    results_folder = source / "recovery" / f"{split}-analysis"
    window_path = results_folder / "event-windows.csv"
    with window_path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            arm = ARMS.get((row["source"], row["group"]))
            key = row["event"]
            if key not in choices or not arm or row["window"] != "30":
                continue
            event = choices[key]
            visible = int(row["visible_steps"])
            correct = int(row["correct_visible_steps"])
            if (int(row["video_id"]) != event["video_id"] or arm in event
                    or visible != event.get("visible_steps", visible) or not 0 <= correct <= visible <= 30):
                raise ValueError(f"Inconsistent window data for {key}, {arm}")
            event[arm] = correct
            event["visible_steps"] = visible
    for event in choices.values():
        if not set(ARMS.values()).issubset(event):
            raise ValueError(f"Missing outcomes for video {event['video_id']}")
        event["selected"] = event[event["selected_arm"]]
    coverage = read(results_folder / "coverage.json")
    if len(choices) + len(skipped) != coverage["verified_events"]:
        raise ValueError(f"Incomplete event coverage in {split}")
    return {
        "verified_events": coverage["verified_events"], "eligible_yolo_events": len(choices),
        "reference_only_excluded": skipped,
        "reset_triggers": sum(e["selected_arm"] == "reset" for e in choices.values()),
        "visible_steps": sum(e["visible_steps"] for e in choices.values()),
        "correct_visible_steps": {arm: sum(e[arm] for e in choices.values())
                                  for arm in (*ARMS.values(), "selected")},
        "mean_event_correct_visible_fraction": {
            arm: mean(e[arm] / e["visible_steps"] for e in choices.values())
            for arm in (*ARMS.values(), "selected")
        },
        "source_readouts_sha256": digest(window_path), "events": choices,
    }


def main():
    plan = read(PLAN)
    base_plan = read(PLAN.with_name(plan["reference_plan"]))
    source = EXPERIMENTS / "runs" / plan["source_run"]
    if (base_plan["source_run"] != source.name or plan["use_held_out_evaluation"]
            or base_plan["detector_interval_steps"] != read(source / "configuration.json")["baseline_config"]["discovery_interval"]):
        raise ValueError("The fixed source, split and refresh schedule must match")
    threshold = base_plan["missed_updates"] * base_plan["detector_interval_steps"]
    # Decide both splits from the designated target and its prefix before opening readouts.
    decisions = {split: prefix_decisions(source, split, threshold) for split in SPLITS}
    report = {split: score_choices(source, split, *decisions[split]) for split in SPLITS}
    report.update(
        protocol_sha256=digest(PLAN), source=source.name, reset_at_age_steps=threshold,
        endpoint="Same fixed external ID and category with visible-mask IoU >= 0.5 in 30 steps after t0. Correction step excluded.",
        scope="Given the benchmark-supplied event, target ID and YOLO correction box. Selection is a single diagnostic intervention, not autonomous tracking.",
    )
    save(DEFAULT_OUTPUT / "recovery-choice.json", report)
    for split in SPLITS:
        summary = report[split]
        print(split, summary["eligible_yolo_events"], summary["reset_triggers"],
              summary["visible_steps"], summary["correct_visible_steps"])


if __name__ == "__main__":
    main()
