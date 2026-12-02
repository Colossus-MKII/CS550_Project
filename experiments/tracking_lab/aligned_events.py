"""Reuse only the approved old event coordinates. No inference or search for replacements."""

import argparse
import json
from pathlib import Path

from . import ROOT, PACKAGE_ROOT
from .common import digest, load_predictions, write_json
from .dataset import load_ground_truth, read_manifest
from .recovery_events import ALIGNED_CORRECTION_MIN_IOU, ALIGNED_CORRECTION_MIN_SCORE
from .runtime import resolve_data_root
from .natural_events import failure_label, fixed_id_curve, has_correct_run


SOURCES = {
    "rider_cat": PACKAGE_ROOT / "defaults/recovery_long_normal.json",
    "independent": ROOT / "manifests/independent-events-review-20261020-v3.json",
    "natural": ROOT / "runs/recovery-natural-20261021-3080/frozen-events.json",
    "reserve": ROOT / "runs/recovery-natural-reserves-20261021-3080/frozen-events.json",
    "reference": ROOT
    / "runs/recovery-natural-reference-20261021-3080/frozen-events.json",
    "validation": ROOT / "manifests/validation-hr-20261121-v1.json",
    "evaluation": ROOT / "manifests/evaluation-hr-20261122-v1.json",
}

REPLICATION = "development_replication_20261130"
REPLICATION_ROOT = ROOT / "runs/hr-replication-20261130-3080"
EVENT_SOURCES = {**SOURCES, REPLICATION: REPLICATION_ROOT / "frozen-events.json"}

def event_configs(cohort):
    """One paired run per original coordinate, in the historical file order."""
    source = EVENT_SOURCES[cohort]
    base = json.loads(SOURCES["rider_cat"].read_text(encoding="utf-8"))
    events = json.loads(source.read_text(encoding="utf-8"))["events"]
    for event in events:
        spec = {k: event[k] for k in ("video_id", "gt_id", "category", "frame")}
        spec["name"] = event.get("name") or event["event_id"]
        spec["old_labels"] = event.get("labels")
        spec["old_scene"] = event.get("scene")
        spec["old_visible_followup"] = event.get("visible_followup")
        yield {
            **base,
            "role": "aligned_lifecycle_reanalysis",
            "cohort": cohort,
            "correction_box_min_score": ALIGNED_CORRECTION_MIN_SCORE,
            "correction_box_min_iou": ALIGNED_CORRECTION_MIN_IOU,
            "event_source_sha256": digest(source),
            "events": [spec],
            "conditions": (
                ["reference"] if cohort == "reference" else ["yolo", "reference"]
            ),
        }


def qualify(row, cohort, gt, cache):
    """Apply native-history/visibility gates to one fixed location, before outcomes."""
    t = row["frame"]
    # Only GT visibility after t enters eligibility. The historical stable-control
    # stratum remains identifiable by its original scene and the new native scores.
    curves = {
        method: fixed_id_curve(
            gt[: t + 1], cache[method][: t + 1], row["gt_id"], row["category"]
        )[0]
        for method in ("A0", "B0")
    }
    labels = {method: failure_label(curve, t) for method, curve in curves.items()}
    row["new_labels"] = (
        labels  # Native N through t0; used by the original eligibility rule.
    )
    row["labels_through_pre_correction"] = {
        method: failure_label(curve, t - 1) for method, curve in curves.items()
    }
    row["recent_three_iou"] = {m: c[max(0, t - 2) : t + 1] for m, c in curves.items()}
    visible = sum(
        any(o.identity == row["gt_id"] for o in frame) for frame in gt[t + 1 : t + 31]
    )
    row["visible_followup"] = visible
    reasons = row["eligibility_reasons"]
    if (row["corrections"]["yolo"] is None) != (cohort == "reference"):
        reasons.append("original correction-source stratum unavailable")
    if cohort == "rider_cat":
        return
    if cohort == "independent":
        if any(
            sum(x is not None and x >= 0.5 for x in c[:t]) < 3 for c in curves.values()
        ):
            reasons.append("fewer than three qualified prefix observations")
        if visible != row["old_visible_followup"]:
            reasons.append("GT follow-up differs from reviewed coordinate")
        return
    if visible != 30:
        reasons.append("requires all 30 post-correction GT steps visible")
    if not all(has_correct_run(c[: max(0, t - 2)]) for c in curves.values()):
        reasons.append("missing earlier three-step correct prefix")
    if cohort == "reference":
        accepted = labels["B0"] == "persistent_failure"
    else:
        accepted = "persistent_failure" in labels.values()
        if cohort in {"validation", "evaluation", REPLICATION}:
            accepted = accepted or all(v == "maintenance" for v in labels.values())
    if not accepted:
        reasons.append("new prefix does not qualify for this cohort")


STAGES = {
    "development": ("rider_cat", "independent", "natural", "reserve", "reference"),
    "validation": ("validation",),
    "evaluation": ("evaluation",),
}


def review_stage(stage, baselines, output):
    """Review every fixed location in the stage using verified new N, before any H/R."""
    from .recovery_events import resolve_events

    expected_config = json.loads(
        (PACKAGE_ROOT / "defaults/hr_lifecycle_30.json").read_text()
    )
    sources = {}
    for source in baselines:
        summary = json.loads((source / "summary.json").read_text(encoding="utf-8"))
        proof = json.loads((source / "verification.json").read_text(encoding="utf-8"))
        if (
            summary["configuration"] != expected_config
            or proof["status"] != "passed"
            or summary["selection"].get("dataset_split", "development") != stage
        ):
            raise ValueError("Require verified aligned baselines from the same split")
        data = resolve_data_root(source, summary)
        for vid in summary["selection"]["video_ids"]:
            if vid in sources:
                raise ValueError(f"Ambiguous new baseline for video {vid}")
            sources[vid] = (source, data)
    rows = []
    for cohort in STAGES[stage]:
        for config in event_configs(cohort):
            spec = config["events"][0]
            vid = spec["video_id"]
            source, data = sources[vid]
            _, records, _ = read_manifest(data, [vid])
            key = str(vid)
            gt = {key: load_ground_truth(data, records[0])}
            cache = {
                key: {
                    m: load_predictions(source / key / m) for m in ("YOLO", "A0", "B0")
                }
            }
            event = resolve_events(config, expected_config, gt, cache, source)[0]
            rows.append(
                {
                    "cohort": cohort,
                    "event": event,
                    "config": config,
                    "baseline": str(source.resolve()),
                    "data_root": str(data),
                    "baseline_summary_sha256": digest(source / "summary.json"),
                }
            )
    output.mkdir(parents=True, exist_ok=False)
    repeat = None
    for row in rows:
        event = row["event"]
        cfg = row.pop("config")
        if not event["eligible_common_state"]:
            continue
        path = output / row["cohort"] / (event["name"] + ".json")
        write_json(path, cfg)
        row["config_path"] = str(path.resolve())
        row["config_sha256"] = digest(path)
        if repeat is None and len(cfg["conditions"]) == 2:
            repeat = row["config_path"]
    write_json(
        output / "review.json",
        {"stage": stage, "events": rows, "repeat_config": repeat},
    )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--baselines", type=Path, required=True, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    review_stage(args.stage, args.baselines, args.output)


if __name__ == "__main__":
    main()
