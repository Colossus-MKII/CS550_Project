"""Score the two-missed-refresh output rule on the M4 pilot and validation videos.

Run with the project Python: .venv/bin/python experiments/scripts/evaluate_sam_output_gate.py
The read-only source run supplies its original mask predictions, action logs and
TrackEval pooling code. No live detector, GPU, or new model weights are needed.
"""

import argparse
import json
import math
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
                 "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS"):
    os.environ[variable] = "1"

from tracking_lab.common import digest, load_predictions
from tracking_lab.dataset import load_ground_truth
from tracking_lab.evaluate import EVAL_REV, evaluate_all, metric_objects
from tracking_lab.sam_output import SamOutputGate


EXPERIMENTS = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = EXPERIMENTS / "runs/proposal-full-mps-20261129-db654e5"
DEFAULT_OUTPUT = EXPERIMENTS / "runs/sam-output-gate-20261129"
PLAN = EXPERIMENTS / "results/sam-output-gate-20261129/plan.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as tmp:
        json.dump(result, tmp, indent=2, allow_nan=False)
        tmp.write("\n")
    Path(tmp.name).replace(path)


def replay(predictions, events, interval, missed):
    """Reproduce only the emission decision; matching and propagation ran unmodified."""
    filtered = []
    gate = SamOutputGate(interval, missed)
    waiting_to_reappear = set()
    withheld_count = resumed_count = 0
    for frame, (objects, event) in enumerate(zip(predictions, events, strict=True)):
        if event["frame"] != frame or event["detector_called"] != (frame % interval == 0):
            raise ValueError(f"Unexpected observation schedule at frame {frame}")
        visible = set(gate.visible_ids(event))
        if set(gate.last_detection) != set(event["active_ids"]):
            raise ValueError(f"Active IDs diverged at frame {frame}")
        if [obj.identity for obj in objects] != event["output_ids"]:
            raise ValueError(f"Source prediction IDs diverged from the action log at frame {frame}")
        kept = []
        for obj in objects:
            identity = obj.identity
            if identity in visible:
                kept.append(obj)
                if identity in waiting_to_reappear:
                    resumed_count += 1
                    waiting_to_reappear.remove(identity)
            else:
                withheld_count += 1
                waiting_to_reappear.add(identity)
        filtered.append(kept)
    return filtered, withheld_count, resumed_count


def check_scores(actual, expected, label):
    if actual.keys() != expected.keys():
        raise ValueError(f"Score fields differ for {label}")
    for name, value in actual.items():
        if not math.isclose(expected[name], value, abs_tol=1e-11, rel_tol=1e-11):
            raise ValueError(f"Baseline reproduction failed for {label}: {name} {value} vs {expected[name]}")


def score_group(ids, split, source, data, records, interval, missed, metrics, pool_tracking):
    per_video = {}
    original_records = {}
    gated_records = {}
    for video_id in ids:
        key = str(video_id)
        record = records[video_id]
        if record["frozen_split"] != split:
            raise ValueError(f"Video {video_id} is not in {split}")
        folder = source / split / key / "B0"
        predicted = load_predictions(folder)
        filtered, suppressed, resumed = replay(predicted, read(folder / "event-log.json"), interval, missed)
        truth = load_ground_truth(data, record)
        native = evaluate_all({key: (truth, predicted)}, metrics)
        check_scores(native["macro"], read(folder / "metrics.json")["macro"], key)
        gated = evaluate_all({key: (truth, filtered)}, metrics) if suppressed else native
        original_records[video_id] = native["per_video"][key]
        gated_records[video_id] = gated["per_video"][key]
        per_video[key] = {
            "frames": len(predicted), "baseline": native["macro"], "gated": gated["macro"],
            "suppressed_object_steps": suppressed, "same_id_output_resumptions": resumed,
        }

    baseline = pool_tracking(original_records, metrics)
    candidate = pool_tracking(gated_records, metrics)
    return {
        "video_ids": ids, "frames": sum(row["frames"] for row in per_video.values()),
        "baseline": baseline["macro"], "gated": candidate["macro"],
        "delta": {k: v - baseline["macro"][k] for k, v in candidate["macro"].items()},
        "by_class": {method: {category: row["scores"] for category, row in summary["per_class"].items()}
                     for method, summary in (("baseline", baseline), ("gated", candidate))},
        "suppressed_object_steps": sum(row["suppressed_object_steps"] for row in per_video.values()),
        "same_id_output_resumptions": sum(row["same_id_output_resumptions"] for row in per_video.values()),
        "per_video": per_video,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--data", type=Path, default=EXPERIMENTS / "data/frozen-200-20261129")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    if output.is_relative_to(source):
        parser.error("Choose a separate output directory outside the baseline run")
    sys.path.insert(0, str(source / "code"))
    from pool_tracking import pool_tracking  # Use this exact run's pooling implementation.

    split_path = EXPERIMENTS / "manifests/ytvis2021-200-seed550-v1.json"
    split_manifest = read(split_path)
    plan = read(PLAN)
    if plan["source_run"] != source.name or plan["use_held_out_evaluation"]:
        raise ValueError("Unexpected study source or evaluation selection")
    missed = plan["missed_updates"]
    configuration = read(source / "configuration.json")["baseline_config"]
    interval = configuration["discovery_interval"]
    if interval != plan["detector_interval_steps"] or configuration["sam_retention_steps"] != 15:
        raise ValueError("This preregistered gate expects the 5-step discovery and 15-step retention baseline")
    metrics = metric_objects(EXPERIMENTS / "external/TrackEval")
    records = {int(record["id"]): record for record in read(args.data / "manifest.json")["samples"]}
    pilot_path = source / "development/five-pilot-results.json"
    pilot = read(pilot_path)
    if not (split_manifest["old_development_videos"] == pilot["videos"] == plan["development_videos"]):
        raise ValueError("Pilot IDs differ from the selection manifest")
    validation_ids = [row["video_id"] for row in split_manifest["splits"]["validation"]]
    if set(pilot["videos"]).intersection(validation_ids) or len(set(validation_ids)) != 40:
        raise ValueError("Validation must contain all 40 independent validation videos")
    groups = [
        ("pilot", "development", pilot["videos"], pilot_path, "B0"),
        ("validation", "validation", validation_ids, source / "validation/b0-metrics.json", "macro"),
    ]
    for name, split, ids, reference_file, reference_key in groups:
        result = score_group(ids, split, source, args.data, records, interval, missed, metrics, pool_tracking)
        check_scores(result["baseline"], read(reference_file)[reference_key], name)
        result.update(
            split=split, source_run=source.name, trackeval_revision=EVAL_REV,
            split_manifest_sha256=digest(split_path), baseline_reference_sha256=digest(reference_file),
            plan_sha256=digest(PLAN), missed_refreshes=missed, discovery_interval=interval, retention_steps=15,
            metric_units="HOTA, DetA, AssA and IDF1 are fractions; TP, FP, FN and IDSW are counts.",
            resumption_definition="A saved nonempty output returns under the same ID after being suppressed. Counts episodes, not GT-verified recoveries.",
        )
        save(output / f"{name}.json", result)
        print(f"{name}: {len(ids)} videos, baseline {result['baseline']}, gated {result['gated']}", flush=True)


if __name__ == "__main__":
    main()
