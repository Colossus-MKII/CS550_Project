"""Run the six human-confirmed validation events with the existing H/R engine.

Read prepare() first. It checks the exact reviewed membership, frozen video
partition, native labels, identities, boxes and observation window before any
output configs are written. execute() reuses the established event loop,
reset audits, videos and preselected repeat. No new event selection occurs here.
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil

from . import PACKAGE_ROOT
from .common import digest, load_predictions, write_json
from .dataset import load_ground_truth, read_manifest
from .natural_events import failure_label, fixed_id_curve, has_correct_run, read_json
from .recovery_cohort import INFERENCE_FILES
from .recovery_events import resolve_events


# This task's confirmed scope. Short-window review candidates are excluded.
REVIEWED_EVENTS = (
    ("VH01", 2783, 1, 21, "persistent_failure", "maintenance"),
    ("VH02", 2806, 2, 14, "persistent_failure", "maintenance"),
    ("VH03", 2939, 2, 20, "maintenance", "persistent_failure"),
    ("VH04", 2959, 3, 11, "persistent_failure", "recently_unstable"),
    ("VC01", 2704, 1, 5, "maintenance", "maintenance"),
    ("VC02", 2733, 1, 5, "maintenance", "maintenance"),
)


def prepare(frozen_path, output):
    """Validate all six events before preparing their unchanged H/R configs."""
    frozen_path, output = Path(frozen_path), Path(output)
    if output.exists():
        raise FileExistsError("Use a new batch folder; preserve all existing results")
    frozen = read_json(frozen_path)
    actual = tuple(
        (
            e["event_id"],
            e["video_id"],
            e["gt_id"],
            e["frame"],
            e["labels"]["A0"],
            e["labels"]["B0"],
        )
        for e in frozen["events"]
    )
    if actual != REVIEWED_EVENTS:
        raise ValueError("Expected exactly the six human-confirmed validation events")
    if (
        frozen["dataset_split"] != "validation"
        or frozen["window"] != 30
        or frozen["conditions"] != ["yolo", "reference"]
        or frozen["repeat_event_id"] != "VH03"
    ):
        raise ValueError("Confirmed split, window, sources or repeat event changed")
    split_path = Path(frozen["split_path"])
    if digest(split_path) != frozen["split_sha256"]:
        raise ValueError("Frozen video partition changed")
    split = read_json(split_path)
    validation_ids = {r["video_id"] for r in split["splits"]["validation"]}
    if not {e["video_id"] for e in frozen["events"]} <= validation_ids:
        raise ValueError("All reviewed events must belong to validation")
    data_root = Path(frozen["data_root"])
    if digest(data_root / "manifest.json") != frozen["data_manifest_sha256"]:
        raise ValueError("Reviewed input manifest changed")
    if digest(frozen["review_audit_path"]) != frozen["review_audit_sha256"]:
        raise ValueError("Candidate review evidence changed")

    base = read_json(PACKAGE_ROOT / "defaults/recovery_long_normal.json")
    if (
        base["window"] != 30
        or base["report_windows"] != [8, 20, 30]
        or base["mask_iou_threshold"] != 0.5
        or base["streak_required"] != 3
        or base["sam_skip_next_refresh"]
    ):
        raise ValueError("Reviewed recovery protocol changed")
    records = []
    for selected in frozen["events"]:
        source = Path(selected["baseline_folder"])
        previous = read_json(source / "summary.json")
        if digest(source / "summary.json") != selected["baseline_summary_sha256"]:
            raise ValueError("Native baseline changed since screening")
        if (
            previous["status"] != "completed"
            or previous["selection"].get("dataset_split") != "validation"
        ):
            raise ValueError("Require the completed validation baseline")
        if (
            digest(source / "verification.json")
            != frozen["baseline_verification_sha256"]
            or read_json(source / "verification.json")["status"] != "passed"
        ):
            raise ValueError("Require the reviewed independent baseline verification")
        if "3080" not in previous["environment"]["device"]:
            raise ValueError("Require the local RTX3080 baseline")
        spec = {
            k: selected[k] for k in ("name", "video_id", "gt_id", "category", "frame")
        }
        config = {
            **base,
            "role": "confirmed_validation_six_events_30_steps",
            "frozen_selection_sha256": digest(frozen_path),
            "events": [spec],
        }
        videos, rows, _ = read_manifest(data_root, [selected["video_id"]])
        key = str(selected["video_id"])
        truth = load_ground_truth(data_root, rows[0])
        cache = {
            key: {m: load_predictions(source / key / m) for m in ("YOLO", "A0", "B0")}
        }
        resolved = resolve_events(
            config, previous["configuration"], {key: truth}, cache, source
        )[0]
        if not resolved["eligible_common_state"] or not all(
            resolved["condition_eligibility"].values()
        ):
            raise ValueError("Reviewed target state or correction source unavailable")
        if resolved["anchors"] != selected["anchors"]:
            raise ValueError("Reviewed fixed target IDs changed")
        yolo = selected["yolo_correction"]
        if resolved["corrections"]["yolo"] != {
            k: yolo[k] for k in ("box", "score", "detector_index")
        }:
            raise ValueError("Reviewed YOLO correction changed")
        if (
            resolved["corrections"]["reference"]["box"]
            != selected["reference_correction"]["box"]
        ):
            raise ValueError("Reviewed reference box changed")
        t = selected["frame"]
        for model in ("A0", "B0"):
            curve, _, _ = fixed_id_curve(
                truth, cache[key][model], selected["gt_id"], selected["category"]
            )
            if (
                curve[t - 2 : t + 1] != selected["recent_three_iou"][model]
                or failure_label(curve, t) != selected["labels"][model]
                or not has_correct_run(curve[: t - 2])
            ):
                raise ValueError("Reviewed native prefix label changed")
        if not all(
            any(o.identity == selected["gt_id"] for o in frame)
            for frame in truth[t + 1 : t + 31]
        ):
            raise ValueError("Require thirty visible post-correction GT steps")
        records.append(
            {
                "event_id": selected["event_id"],
                "name": selected["name"],
                "video_id": selected["video_id"],
                "scene": selected["scene"],
                "labels": selected["labels"],
                "baseline": str(source.resolve()),
                "baseline_summary_sha256": selected["baseline_summary_sha256"],
                "config": config,
                "status": "prepared",
            }
        )

    output.mkdir(parents=True)
    shutil.copyfile(frozen_path, output / "frozen-events.json")
    for row in records:
        path = output / "configs" / (row["name"] + ".json")
        write_json(path, row.pop("config"))
        row["config_file"], row["config_sha256"] = str(path.resolve()), digest(path)
    plan = {
        "status": "prepared",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_split": "validation",
        "events": records,
        "data_root": str(data_root.resolve()),
        "expected_branches": 48,
        "conditions": ["yolo", "reference"],
        "groups": ["A-H", "A-R", "B-H", "B-R"],
        "window": 30,
        "report_windows": [8, 20, 30],
        "repeat_event_id": "VH03",
        "split_sha256": frozen["split_sha256"],
        "frozen_selection_sha256": digest(frozen_path),
        "inference_source_sha256": {
            n: digest(PACKAGE_ROOT / n)
            for n in (*INFERENCE_FILES, "natural_recovery.py", "validation_recovery.py")
        },
    }
    write_json(output / "cohort.json", plan)
    return plan


def execute(frozen_path, output):
    """Reuse native replay, fork, correction, reset checks and VH03 repeat."""
    from .natural_recovery import execute as run_batch

    return run_batch(frozen_path, output, plan_builder=prepare)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    execute(args.frozen, args.output)


if __name__ == "__main__":
    main()
