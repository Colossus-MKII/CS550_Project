"""Shared logic for reconstructed statistics over the saved 39-video metrics."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np


EXPERIMENTS_DIR = Path(__file__).resolve().parents[2]
RUNS_DIR = EXPERIMENTS_DIR / "runs"
DEFAULT_METRICS = RUNS_DIR / "heldout-eval-kill-20261116-c" / "metrics.json"
DEFAULT_SELECTION = RUNS_DIR / "heldout-inputs" / "eval-selection-39.json"
SYSTEMS = ("A0", "B0")
EXPECTED_VIDEO_COUNT = 39
TRACK_EVAL_REVISION = "12c8791b303e0a0b50f753af204249e622d0281a"
AGGREGATION_DESCRIPTION = (
    "official combine_sequences within class, then equal weight across present classes"
)

if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from tracking_lab.evaluate import EVAL_REV, metric_objects  # noqa: E402


def load_inputs(
    metrics_path: Path, selection_path: Path
) -> tuple[
    dict[str, Any],
    list[str],
    list[str],
    dict[str, dict[str, dict[str, Any]]],
    Any,
]:
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    if not isinstance(metrics, dict) or set(metrics) != set(SYSTEMS):
        raise ValueError("Metrics file must contain exactly the A0 and B0 systems")

    selected_ids = selection.get("video_ids")
    if not isinstance(selected_ids, list):
        raise ValueError("Selection file must contain a video_ids list")
    video_ids = [str(video_id) for video_id in selected_ids]
    if len(video_ids) != EXPECTED_VIDEO_COUNT or len(set(video_ids)) != len(video_ids):
        raise ValueError(
            f"Expected {EXPECTED_VIDEO_COUNT} unique selected video IDs"
        )

    classes = list(metrics["A0"].get("per_class", {}))
    if not classes or set(metrics["B0"].get("per_class", {})) != set(classes):
        raise ValueError("A0 and B0 must have the same non-empty class set")

    raw_by_system: dict[str, dict[str, dict[str, Any]]] = {}
    for system in SYSTEMS:
        system_metrics = metrics[system]
        if system_metrics.get("trackeval_revision") != TRACK_EVAL_REVISION:
            raise ValueError(
                f"{system} metrics do not record TrackEval {TRACK_EVAL_REVISION}"
            )
        if system_metrics.get("aggregation") != AGGREGATION_DESCRIPTION:
            raise ValueError(f"{system} metrics use an unexpected aggregation")

        per_video = system_metrics.get("per_video")
        if not isinstance(per_video, dict) or set(per_video) != set(video_ids):
            raise ValueError(
                f"{system} per-video IDs do not match the 39-video selection"
            )

        raw_by_system[system] = {}
        for video_id in video_ids:
            video = per_video[video_id]
            missing_classes = set(classes) - set(video)
            if missing_classes:
                raise ValueError(
                    f"{system} video {video_id} lacks classes: "
                    f"{sorted(missing_classes)}"
                )
            raw_by_system[system][video_id] = {}
            for category in classes:
                raw_hota = video[category]["raw"]["HOTA"]
                raw_by_system[system][video_id][category] = {
                    key: np.asarray(value, dtype=float)
                    if isinstance(value, list)
                    else value
                    for key, value in raw_hota.items()
                }

    if EVAL_REV != TRACK_EVAL_REVISION:
        raise RuntimeError(
            f"Analysis code expects TrackEval {TRACK_EVAL_REVISION}, got {EVAL_REV}"
        )
    hota_metric = metric_objects()["HOTA"]
    return metrics, video_ids, classes, raw_by_system, hota_metric


def aggregate_hota(
    system: str,
    sample: list[str],
    classes: list[str],
    raw_by_system: dict[str, dict[str, dict[str, Any]]],
    hota_metric: Any,
    include_classes: set[str] | None = None,
) -> dict[str, Any]:
    per_class: dict[str, dict[str, Any]] = {}
    for category in classes:
        per_sequence = {
            f"{position}:{video_id}": raw_by_system[system][video_id][category]
            for position, video_id in enumerate(sample)
        }
        combined = hota_metric.combine_sequences(per_sequence)
        has_detections = np.any(
            combined["HOTA_TP"]
            + combined["HOTA_FN"]
            + combined["HOTA_FP"]
            > np.finfo(float).eps
        )
        if include_classes is not None:
            if category in include_classes:
                per_class[category] = combined
        elif has_detections:
            per_class[category] = combined

    if not per_class:
        raise ValueError(f"{system} sample has no non-empty classes")
    return hota_metric.combine_classes_class_averaged(per_class)


def paired_present_classes(
    video_id: str,
    classes: list[str],
    raw_by_system: dict[str, dict[str, dict[str, Any]]],
) -> set[str]:
    present = set()
    for category in classes:
        for system in SYSTEMS:
            raw = raw_by_system[system][video_id][category]
            has_detections = np.any(
                raw["HOTA_TP"] + raw["HOTA_FN"] + raw["HOTA_FP"]
                > np.finfo(float).eps
            )
            if has_detections:
                present.add(category)
                break
    return present


def metric_value(aggregated: dict[str, Any], name: str) -> float:
    return float(np.mean(aggregated[name]))


def verify_full_sample(
    metrics: dict[str, Any],
    video_ids: list[str],
    classes: list[str],
    raw_by_system: dict[str, dict[str, dict[str, Any]]],
    hota_metric: Any,
) -> dict[str, dict[str, float]]:
    checks: dict[str, dict[str, float]] = {}
    for system in SYSTEMS:
        recomputed = aggregate_hota(
            system, video_ids, classes, raw_by_system, hota_metric
        )
        checks[system] = {}
        for name in ("HOTA", "DetA", "AssA"):
            actual = metric_value(recomputed, name)
            saved = float(metrics[system]["macro"][name])
            error = abs(actual - saved)
            if not np.isclose(actual, saved, rtol=0.0, atol=1e-12):
                raise ValueError(
                    f"{system} {name} full-sample recomputation differs from "
                    f"saved macro metric: {actual} != {saved}"
                )
            checks[system][name] = error
    return checks


def add_input_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--metrics",
        type=Path,
        default=DEFAULT_METRICS,
        help=f"Saved A0/B0 metrics JSON (default: {DEFAULT_METRICS})",
    )
    parser.add_argument(
        "--selection",
        type=Path,
        default=DEFAULT_SELECTION,
        help=f"39-video selection JSON (default: {DEFAULT_SELECTION})",
    )
