"""Reconstructed paired video-level exact sign test for HOTA."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from _common import (
    SYSTEMS,
    add_input_arguments,
    aggregate_hota,
    load_inputs,
    metric_value,
    paired_present_classes,
    verify_full_sample,
)


def exact_two_sided_sign_p_value(wins: int, losses: int) -> float:
    tested = wins + losses
    if tested == 0:
        return 1.0
    lower_tail = sum(
        math.comb(tested, count) for count in range(min(wins, losses) + 1)
    ) / (2**tested)
    return min(1.0, 2.0 * lower_tail)


def run(metrics_path: Path, selection_path: Path) -> dict[str, Any]:
    metrics, video_ids, classes, raw_by_system, hota_metric = load_inputs(
        metrics_path, selection_path
    )
    full_sample_check = verify_full_sample(
        metrics, video_ids, classes, raw_by_system, hota_metric
    )

    video_results = []
    wins = losses = ties = 0
    for video_id in video_ids:
        paired_classes = paired_present_classes(video_id, classes, raw_by_system)
        scores = {
            system: metric_value(
                aggregate_hota(
                    system,
                    [video_id],
                    classes,
                    raw_by_system,
                    hota_metric,
                    include_classes=paired_classes,
                ),
                "HOTA",
            )
            for system in SYSTEMS
        }
        difference = scores["B0"] - scores["A0"]
        if difference > 0:
            outcome = "B0 win"
            wins += 1
        elif difference < 0:
            outcome = "B0 loss"
            losses += 1
        else:
            outcome = "tie"
            ties += 1
        video_results.append(
            {
                "video_id": video_id,
                "A0_hota": scores["A0"],
                "B0_hota": scores["B0"],
                "B0_minus_A0": difference,
                "outcome": outcome,
            }
        )

    return {
        "analysis": "paired video-level exact sign test on TrackEval class-macro HOTA",
        "comparison": "B0 versus A0",
        "class_policy": (
            "equal class weight over the per-video union of classes with GT or "
            "predicted detections in either system"
        ),
        "tie_rule": "exactly equal unrounded class-macro scores; no tolerance",
        "ties_excluded_from_test": ties,
        "wins": wins,
        "losses": losses,
        "tested_pairs": wins + losses,
        "two_sided_exact_binomial_p_value": exact_two_sided_sign_p_value(
            wins, losses
        ),
        "trackeval_revision": metrics["A0"]["trackeval_revision"],
        "full_sample_recomputation_absolute_errors": full_sample_check,
        "per_video": video_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_input_arguments(parser)
    args = parser.parse_args()
    result = run(args.metrics, args.selection)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
