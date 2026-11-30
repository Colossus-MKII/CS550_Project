"""Reconstructed paired bootstrap analysis for the saved held-out metrics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from _common import (
    SYSTEMS,
    add_input_arguments,
    aggregate_hota,
    load_inputs,
    metric_value,
    verify_full_sample,
)


RESAMPLES = 5_000
SEED = 550
METRICS = ("HOTA", "DetA", "AssA")


def run(metrics_path: Path, selection_path: Path) -> dict[str, Any]:
    metrics, video_ids, classes, raw_by_system, hota_metric = load_inputs(
        metrics_path, selection_path
    )
    full_sample_check = verify_full_sample(
        metrics, video_ids, classes, raw_by_system, hota_metric
    )

    rng = np.random.default_rng(SEED)
    sample_indices = rng.integers(
        0, len(video_ids), size=(RESAMPLES, len(video_ids))
    )
    differences = {name: np.empty(RESAMPLES, dtype=float) for name in METRICS}

    for replicate, indices in enumerate(sample_indices):
        sample = [video_ids[int(index)] for index in indices]
        system_results = {
            system: aggregate_hota(
                system, sample, classes, raw_by_system, hota_metric
            )
            for system in SYSTEMS
        }
        for name in METRICS:
            differences[name][replicate] = (
                metric_value(system_results["B0"], name)
                - metric_value(system_results["A0"], name)
            )

    full_sample_difference = {}
    for name in METRICS:
        full_sample_difference[name] = (
            float(metrics["B0"]["macro"][name])
            - float(metrics["A0"]["macro"][name])
        )

    results = {}
    for name, values in differences.items():
        lower, upper = np.quantile(values, [0.025, 0.975], method="linear")
        results[name] = {
            "bootstrap_mean": float(np.mean(values)),
            "ci_95_percentile": [float(lower), float(upper)],
            "full_sample_difference": full_sample_difference[name],
        }

    return {
        "analysis": "paired video bootstrap of TrackEval class-macro metrics",
        "comparison": "B0 minus A0",
        "video_count": len(video_ids),
        "resamples": RESAMPLES,
        "seed": SEED,
        "random_generator": "NumPy default_rng (PCG64)",
        "confidence_interval": "95% percentile interval; linear quantiles",
        "resampling_unit": "video, sampled with replacement; paired across A0/B0",
        "trackeval_revision": metrics["A0"]["trackeval_revision"],
        "full_sample_recomputation_absolute_errors": full_sample_check,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_input_arguments(parser)
    args = parser.parse_args()
    result = run(args.metrics, args.selection)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
