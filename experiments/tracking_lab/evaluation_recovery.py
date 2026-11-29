"""Second approval: six fixed held-out events, 48 branches + eight EF01 repeats.

freeze_review() records the user's second-stage confirmation separately from
the historical first-stage review. prepare() validates ALL six routes before
writing any execution configs. execute() reuses the existing native replay,
four-group intervention, independent scorer and preselected repeat runner.
No new selection, short windows, artificial errors, training or publication.
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil

from . import PACKAGE_ROOT
from .common import digest, load_predictions, write_json
from .dataset import load_ground_truth, read_manifest
from .evaluation_review import validate_protocol
from .natural_events import failure_label, fixed_id_curve, has_correct_run, read_json
from .recovery_cohort import INFERENCE_FILES
from .recovery_events import resolve_events


# The concrete review immediately preceding "做第二阶段吧". No new selection.
REVIEWED_EVENTS = (
    ("EF01", 2896, 1, 22, "person", "failure", "persistent_failure", "maintenance"),
    ("EC02", 2695, 1, 5, "person", "stable_control", "maintenance", "maintenance"),
    ("EC03", 2838, 3, 5, "dog", "stable_control", "maintenance", "maintenance"),
    ("EC04", 2934, 1, 6, "cat", "stable_control", "maintenance", "maintenance"),
    ("EC05", 2927, 2, 5, "horse", "stable_control", "maintenance", "maintenance"),
    ("EC06", 2979, 1, 5, "car", "stable_control", "maintenance", "maintenance"),
)


def check_scope(review):
    actual = tuple(
        (
            e["event_id"],
            e["video_id"],
            e["gt_id"],
            e["frame"],
            e["category"],
            e["kind"],
            e["labels"]["A0"],
            e["labels"]["B0"],
        )
        for e in review["events"]
    )
    if actual != REVIEWED_EVENTS:
        raise ValueError("Expected exactly the six reviewed evaluation events")
    if (
        review["dataset_split"] != "evaluation"
        or review["repeat_event_id"] != "EF01"
        or review["proposed_main_branches"] != 48
        or review["proposed_repeat_branches"] != 8
    ):
        raise ValueError("Reviewed evaluation partition, count or repeat changed")


def freeze_review(review_path, output):
    """Only called after the user confirmed this exact second-stage scope."""
    review_path, output = Path(review_path).resolve(), Path(output)
    if output.exists():
        raise FileExistsError("Preserve prior execution manifests")
    review = read_json(review_path)
    check_scope(review)
    protocol = validate_protocol(review["protocol_path"])
    if digest(review["protocol_path"]) != review["protocol_sha256"]:
        raise ValueError("The pre-evaluation protocol changed")
    proof = read_json(review_path.parent / "review-verification.json")
    if proof["status"] != "passed" or proof["event_review_sha256"] != digest(
        review_path
    ):
        raise ValueError("Require the independently checked reviewed routes")
    frozen = {
        "schema": 1,
        "status": "second_stage_explicitly_confirmed_before_HR",
        "confirmed_request": "做第二阶段吧",
        "confirmed_context": "the reviewed six events: 48 main branches and eight EF01 repeats; local RTX3080; preserve old runs",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "review_path": str(review_path),
        "review_sha256": digest(review_path),
        "review_verification_sha256": digest(
            review_path.parent / "review-verification.json"
        ),
        "protocol_path": review["protocol_path"],
        "protocol_sha256": review["protocol_sha256"],
        "dataset_split": "evaluation",
        "window": 30,
        "report_windows": [8, 20, 30],
        "mask_iou_threshold": 0.5,
        "streak_required": 3,
        "conditions": ["yolo", "reference"],
        "groups": ["A-H", "A-R", "B-H", "B-R"],
        "main_branches": 48,
        "repeat_branches": 8,
        "repeat_event_id": "EF01",
        "split_path": protocol["split_manifest"],
        "split_sha256": protocol["split_sha256"],
        "data_root": protocol["data_root"],
        "data_manifest_sha256": review["data_manifest_sha256"],
        "baseline_verification_sha256": review["baseline_verification_sha256"],
        "events": [
            {**e, "scene": "heldout_" + e["kind"], "reused_video_from_16": False}
            for e in review["events"]
        ],
        "limitations": [
            "Held-out event cohort: one A persistent failure, five stable controls, no eligible B persistent failure.",
            "Do not claim held-out confirmation of SAM recovery after persistent failure.",
            "GT used for explicit diagnostic identity routing and reference boxes, not automatic re-identification.",
            "YOLO/reference are prompt sources, not guaranteed ordered quality levels.",
            "Historical reliability is observed, not artificially manipulated; future accepted SAM prompts may diverge in the closed loop.",
            "Thirty visible exported steps required; exclusions and coverage stay in the first-stage review.",
            "No short-window extensions, training, automatic policy or artificial-history conditions.",
        ],
    }
    write_json(output, frozen)
    return frozen


def prepare(frozen_path, output):
    """Check approved membership/provenance before creating any branch config."""
    frozen_path, output = Path(frozen_path), Path(output)
    if output.exists():
        raise FileExistsError("Use a new cohort folder; preserve prior results")
    frozen = read_json(frozen_path)
    check_scope(
        {
            **frozen,
            "proposed_main_branches": frozen["main_branches"],
            "proposed_repeat_branches": frozen["repeat_branches"],
        }
    )
    if (
        frozen["status"] != "second_stage_explicitly_confirmed_before_HR"
        or frozen["window"] != 30
        or frozen["report_windows"] != [8, 20, 30]
        or frozen["mask_iou_threshold"] != 0.5
        or frozen["streak_required"] != 3
        or frozen["conditions"] != ["yolo", "reference"]
        or frozen["groups"] != ["A-H", "A-R", "B-H", "B-R"]
    ):
        raise ValueError("Frozen approved intervention/scoring scope changed")
    if (
        digest(frozen["review_path"]) != frozen["review_sha256"]
        or digest(Path(frozen["review_path"]).parent / "review-verification.json")
        != frozen["review_verification_sha256"]
    ):
        raise ValueError("Original reviewed evidence changed")
    protocol = validate_protocol(frozen["protocol_path"])
    if digest(frozen["protocol_path"]) != frozen["protocol_sha256"]:
        raise ValueError("Pre-evaluation protocol changed")
    if digest(frozen["split_path"]) != frozen["split_sha256"]:
        raise ValueError("Frozen split changed")
    if not {e["video_id"] for e in frozen["events"]} <= set(protocol["video_ids"]):
        raise ValueError("Require reviewed held-out partition membership")
    data_root = Path(frozen["data_root"])
    if digest(data_root / "manifest.json") != frozen["data_manifest_sha256"]:
        raise ValueError("Reviewed input export changed")
    base = read_json(PACKAGE_ROOT / "defaults/recovery_long_normal.json")
    if (
        base["window"] != 30
        or base["report_windows"] != [8, 20, 30]
        or base["mask_iou_threshold"] != 0.5
        or base["streak_required"] != 3
        or base["anchor_mask_iou"] != 0.5
        or base["correction_box_min_iou"] != 0.3
        or base["sam_skip_next_refresh"]
    ):
        raise ValueError("Existing recovery settings differ from the approved protocol")
    records = []
    for e in frozen["events"]:
        source = Path(e["baseline_folder"])
        previous = read_json(source / "summary.json")
        if (
            digest(source / "summary.json") != e["baseline_summary_sha256"]
            or previous["status"] != "completed"
            or previous["selection"]["dataset_split"] != "evaluation"
            or previous["configuration"] != protocol["configuration"]
            or digest(source / "verification.json")
            != frozen["baseline_verification_sha256"]
            or read_json(source / "verification.json")["status"] != "passed"
            or "3080" not in previous["environment"]["device"]
        ):
            raise ValueError(
                "Require the exact independently verified evaluation baselines"
            )
        config = {
            **base,
            "role": "confirmed_heldout_six_events_30_steps",
            "frozen_selection_sha256": digest(frozen_path),
            "events": [
                {k: e[k] for k in ("name", "video_id", "gt_id", "category", "frame")}
            ],
        }
        _, rows, _ = read_manifest(data_root, [e["video_id"]])
        key = str(e["video_id"])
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
            raise ValueError(
                "Reviewed retained state or corrective observation unavailable"
            )
        if resolved["anchors"] != e["anchors"]:
            raise ValueError("Fixed prefix identity changed")
        if resolved["corrections"]["yolo"] != {
            k: e["yolo_correction"][k] for k in ("box", "score", "detector_index")
        }:
            raise ValueError("Reviewed YOLO box changed")
        if (
            resolved["corrections"]["reference"]["box"]
            != e["reference_correction"]["box"]
        ):
            raise ValueError("Reviewed reference box changed")
        t = e["frame"]
        for model in ("A0", "B0"):
            values, _, _ = fixed_id_curve(
                truth, cache[key][model], e["gt_id"], e["category"]
            )
            if (
                values[t - 2 : t + 1] != e["recent_three_iou"][model]
                or failure_label(values, t) != e["labels"][model]
                or not has_correct_run(values[: t - 2])
            ):
                raise ValueError("Reviewed native prefix label changed")
        if len(truth[t + 1 : t + 31]) != 30 or not all(
            any(o.identity == e["gt_id"] for o in frame)
            for frame in truth[t + 1 : t + 31]
        ):
            raise ValueError("Require all thirty visible follow-up steps")
        records.append(
            {
                "event_id": e["event_id"],
                "name": e["name"],
                "video_id": e["video_id"],
                "scene": e["scene"],
                "labels": e["labels"],
                "baseline": str(source.resolve()),
                "baseline_summary_sha256": e["baseline_summary_sha256"],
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
        "dataset_split": "evaluation",
        "events": records,
        "data_root": str(data_root.resolve()),
        "expected_branches": 48,
        "conditions": ["yolo", "reference"],
        "groups": ["A-H", "A-R", "B-H", "B-R"],
        "window": 30,
        "report_windows": [8, 20, 30],
        "repeat_event_id": "EF01",
        "split_sha256": frozen["split_sha256"],
        "frozen_selection_sha256": digest(frozen_path),
        "inference_source_sha256": {
            n: digest(PACKAGE_ROOT / n)
            for n in (*INFERENCE_FILES, "natural_recovery.py", "evaluation_recovery.py")
        },
    }
    write_json(output / "cohort.json", plan)
    return plan


def execute(frozen_path, output):
    from .natural_recovery import execute as run_batch

    return run_batch(frozen_path, output, plan_builder=prepare)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--review", required=True, type=Path)
    f.add_argument("--output", required=True, type=Path)
    r = sub.add_parser("run")
    r.add_argument("--frozen", required=True, type=Path)
    r.add_argument("--output", required=True, type=Path)
    a = p.parse_args(argv)
    if a.command == "freeze":
        freeze_review(a.review, a.output)
        print(
            "Frozen: six events, 48 main + 8 EF01 repeats. Historical review unchanged.",
            flush=True,
        )
    else:
        execute(a.frozen, a.output)


if __name__ == "__main__":
    main()
