"""Replay the frozen public-ID relinking rule on the M4 development and validation runs."""

import argparse
from collections import Counter
import math
from pathlib import Path
import sys

# Import the existing CPU experiment utilities before NumPy or TrackEval. They
# configure numerical-library thread counts and verify the pinned evaluation code.
from evaluate_sam_output_gate import (
    DEFAULT_OUTPUT, DEFAULT_SOURCE, EXPERIMENTS, check_scores, read, save,
)

import numpy as np

from tracking_lab.common import digest, load_predictions
from tracking_lab.dataset import load_ground_truth
from tracking_lab.evaluate import EVAL_REV, evaluate_all, metric_objects
from tracking_lab.sam_relink import SamRelinker


PLAN = EXPERIMENTS / "results/sam-output-gate-20261129/relink-plan.json"
SPLITS = EXPERIMENTS / "manifests/ytvis2021-200-seed550-v1.json"


def replay(predictions, events, plan):
    relinker = SamRelinker(max_gap=plan["max_gap_steps"], min_iou=plan["min_box_iou"])
    relinked = []
    decisions = []
    renamed_steps = 0
    for t, (native, event) in enumerate(zip(predictions, events, strict=True)):
        old_ids = [obj.identity for obj in native]
        if event["frame"] != t or old_ids != event["output_ids"]:
            raise ValueError(f"Native event log disagrees with saved predictions at frame {t}")
        public, links = relinker.step(native, event)
        if [obj.identity for obj in native] != old_ids:
            raise ValueError(f"Relinker changed a native ID at frame {t}")
        if len({obj.identity for obj in public}) != len(public):
            raise ValueError(f"Duplicate public ID at frame {t}")
        for original, published in zip(native, public, strict=True):
            if (original.category != published.category or original.score != published.score
                    or not np.array_equal(original.box, published.box)
                    or not np.array_equal(original.mask, published.mask)):
                raise ValueError(f"Relinking changed non-ID outputs at frame {t}")
            renamed_steps += int(published.identity != original.identity)
        relinked.append(public)
        decisions.extend(links)
    return relinked, decisions, renamed_steps


def score_video(folder, record, data, plan, metrics):
    predictions = load_predictions(folder)
    public, links, renamed = replay(predictions, read(folder / "event-log.json"), plan)
    # The rule has already finished processing the video before GT is loaded.
    key = str(record["id"])
    truth = load_ground_truth(data, record)
    original = evaluate_all({key: (truth, predictions)}, metrics)
    check_scores(original["macro"], read(folder / "metrics.json")["macro"], key)
    candidate = evaluate_all({key: (truth, public)}, metrics) if renamed else original
    row = {
        "frames": len(predictions), "baseline": original["macro"], "relinked": candidate["macro"],
        "delta": {name: value - original["macro"][name] for name, value in candidate["macro"].items()},
        "links": links, "renamed_object_steps": renamed,
    }
    return row, original["per_video"][key], candidate["per_video"][key]


def performance_counts(rows, metrics):
    counts = {}
    for name in metrics:
        outcomes = Counter()
        for row in rows.values():
            delta = row["delta"][name]
            if math.isclose(delta, 0, abs_tol=1e-12):
                outcomes["tied"] += 1
            elif (delta < 0 if name in ("FP", "FN", "IDSW") else delta > 0):
                outcomes["improved"] += 1
            else:
                outcomes["regressed"] += 1
        counts[name] = {label: outcomes[label] for label in ("improved", "regressed", "tied")}
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--data", type=Path, default=EXPERIMENTS / "data/frozen-200-20261129")
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    if output.is_relative_to(source):
        parser.error("Choose a separate output directory outside the baseline run")
    sys.path.insert(0, str(source / "code"))
    from pool_tracking import pool_tracking

    plan = read(PLAN)
    if plan["source_run"] != source.name or plan["use_held_out_evaluation"]:
        raise ValueError("Source and splits must match the registered plan")
    manifest = read(SPLITS)
    pilot = manifest["old_development_videos"]
    pilot_file = source / "development/five-pilot-results.json"
    if pilot != read(pilot_file)["videos"]:
        raise ValueError("The five pilot videos must match the source run")
    development = [s["video_id"] for s in manifest["splits"]["development"]]
    remainder = [v for v in development if v not in pilot]
    validation = [s["video_id"] for s in manifest["splits"]["validation"]]
    if ([len(pilot), len(remainder), len(validation)] != [5, 115, 40]
            or len(set(pilot + remainder + validation)) != 160 or set(pilot) - set(development)):
        raise ValueError("Unexpected pilot, remaining development or validation split")
    records = {int(row["id"]): row for row in read(args.data / "manifest.json")["samples"]}
    metrics = metric_objects(EXPERIMENTS / "external/TrackEval")
    development_baseline = {}
    for label, split, ids in [
        ("pilot", "development", pilot), ("development115", "development", remainder),
        ("validation", "validation", validation),
    ]:
        rows, native, relinked, references = {}, {}, {}, {}
        for video_id in ids:
            if records[video_id]["frozen_split"] != split:
                raise ValueError(f"Split mismatch for {video_id}")
            folder = source / split / str(video_id) / "B0"
            rows[video_id], native[video_id], relinked[video_id] = score_video(
                folder, records[video_id], args.data, plan, metrics,
            )
            references[video_id] = folder / "metrics.json"
        baseline = pool_tracking(native, metrics)
        variant = pool_tracking(relinked, metrics)
        check_scores(baseline["macro"], pool_tracking(references, metrics)["macro"], label)
        if label == "pilot":
            check_scores(baseline["macro"], read(pilot_file)["B0"], label)
            development_baseline.update(native)
        elif label == "development115":
            development_baseline.update(native)
            check_scores(pool_tracking(development_baseline, metrics)["macro"],
                         read(source / "development/b0-metrics.json")["macro"], "entire development set")
            development_baseline.clear()
        else:
            check_scores(baseline["macro"], read(source / "validation/b0-metrics.json")["macro"], label)
        result = {
            "source_run": source.name, "split": split, "group": label, "video_ids": ids,
            "frames": sum(row["frames"] for row in rows.values()),
            "plan_sha256": digest(PLAN), "split_manifest_sha256": digest(SPLITS),
            "trackeval_revision": EVAL_REV, "max_gap_steps": plan["max_gap_steps"],
            "min_box_iou": plan["min_box_iou"], "baseline": baseline["macro"], "relinked": variant["macro"],
            "delta": {name: value - baseline["macro"][name] for name, value in variant["macro"].items()},
            "links": sum(len(row["links"]) for row in rows.values()),
            "triggered_videos": sum(bool(row["links"]) for row in rows.values()),
            "renamed_object_steps": sum(row["renamed_object_steps"] for row in rows.values()),
            "per_metric_video_counts": performance_counts(rows, plan["metrics"]),
            "by_class": {method: {name: entry["scores"] for name, entry in score["per_class"].items()}
                         for method, score in (("baseline", baseline), ("relinked", variant))},
            "per_video": rows,
            "metric_units": "HOTA, IDF1, DetA and AssA are fractions. TP, FP, FN and IDSW are counts.",
        }
        save(output / f"relink-{label}.json", result)
        print(f"{label}: {result['links']} links across {result['triggered_videos']}/{len(ids)} videos, "
              f"delta {result['delta']}", flush=True)


if __name__ == "__main__":
    main()
