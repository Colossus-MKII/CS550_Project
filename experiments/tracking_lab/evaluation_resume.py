"""Human-confirmed exception: resume ONLY evaluation video 2981 B0, guard 64.

Keep the failed 40-A/39-B archive untouched. Copy its saved observations and
predictions into a new archive, infer this one missing B0 sequence, then score
all forty videos. No detector inference, H/R, policy, training or other rerun.
The original sources remain the provenance of the original saved sequences;
resume-code records the source override for 2981 B0 only.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import time
import traceback

from . import PACKAGE_ROOT, configure_runtime
from .common import digest, load_predictions, save_predictions, write_json
from .dataset import input_provenance, load_ground_truth, read_manifest
from .evaluation_review import validate_protocol
from .runtime import checked_weight, environment


def validate_failed_source(source, protocol_path):
    source = Path(source)
    protocol = validate_protocol(protocol_path)
    s = json.loads((source / "summary.json").read_text())
    if (s["status"] != "failed" or "Pilot target budget exceeded" not in s.get("error", "")
            or s["selection"]["video_ids"] != protocol["video_ids"]
            or s["selection"]["dataset_split"] != "evaluation"
            or s["configuration"] != protocol["configuration"]
            or s["selection"]["protocol_sha256"] != digest(protocol_path)):
        raise ValueError("Only the approved failed forty-video evaluation run may be resumed")
    missing = [vid for vid in protocol["video_ids"] if not (source / str(vid) / "B0/predictions.json").is_file()]
    if missing != [2981] or len(s["videos"]) != 40:
        raise ValueError("Exactly 2981 B0 must be missing; no other model reruns allowed")
    for name, expected in s["source_files"].items():
        if digest(source / "code" / (name + ".txt")) != expected:
            raise ValueError("Original source snapshots changed")
    if digest(Path(protocol["data_root"]) / "manifest.json") != s["sample_manifest_sha256"]:
        raise ValueError("Input data manifest differs")
    return s, protocol


def execute(source, protocol_path, output):
    source, protocol_path, output = Path(source).resolve(), Path(protocol_path).resolve(), Path(output).resolve()
    if output.exists():
        raise FileExistsError("Preserve all previous baseline archives")
    previous, protocol = validate_failed_source(source, protocol_path)
    configure_runtime()
    import torch
    from .diagnose import diagnose
    from .evaluate import evaluate_all, metric_objects
    from .sam_baseline import run_sam

    env = environment("cuda:0", previous["configuration"]["seed"])
    if "3080" not in env["device"] or env["versions"] != previous["environment"]["versions"]:
        raise ValueError("Use the same local RTX3080 environment")
    weight, fingerprint = checked_weight("sam2.1_hiera_tiny.pt")
    if fingerprint != previous["weights"]["SAM"]["sha256"]:
        raise ValueError("Keep the original SAM checkpoint")
    approval = {
        "status": "explicit_single_video_resource_exception",
        "confirmed_answer": "仅将2981的SAM目标保护上限由32改为64，保留39段，只补跑2981；本地3080；不运行H/R",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "video_id": 2981, "method": "B0", "target_budget": 64,
        "protocol_path": str(protocol_path), "protocol_sha256": digest(protocol_path),
        "failed_source": str(source), "failed_summary_sha256": digest(source / "summary.json"),
        "configuration_sha256": previous["selection"]["configuration_sha256"],
        "change": "Resource fail-fast ceiling only. No truncation, changed lifecycle, refresh, matching, precision or weights.",
        "source_sha256": {name: digest(PACKAGE_ROOT / name) for name in ("evaluation_resume.py", "sam_baseline.py")},
    }
    shutil.copytree(source, output)
    shutil.copy2(source / "summary.json", output / "initial-failed-summary.json")
    write_json(output / "resume-approval.json", approval)
    for name in approval["source_sha256"]:
        folder = output / "resume-code"
        folder.mkdir(exist_ok=True)
        shutil.copy2(PACKAGE_ROOT / name, folder / (name + ".txt"))
    summary = {**previous, "status": "resuming_2981_B0_only", "environment_resume": env,
               "resumed_from": str(source), "resume_approval_sha256": digest(output / "resume-approval.json"),
               "resume_source_files": approval["source_sha256"],
               "source_override_scope": {"video_id": 2981, "method": "B0", "folder": "resume-code", "target_budget": 64},
               "data_root_relative_to_run": Path(os.path.relpath(protocol["data_root"], output)).as_posix()}
    summary.pop("error", None)
    summary["limitations"] += [
        "Initial 32-active-target resource guard stopped at video 2981. Human confirmed guard64 for this B0 sequence only; original 39 B0 and 40 YOLO/A0 sequences copied unchanged.",
        "SAM peak memory covers the single-video resumption only; the failed process did not save its whole-batch peak. No complete-batch peak or formal FPS claim.",
    ]
    write_json(output / "summary.json", summary)
    started = time.perf_counter()
    try:
        videos, rows, _ = read_manifest(Path(protocol["data_root"]), [2981])
        video = videos[0]
        observations = load_predictions(output / "2981/YOLO")
        from sam2.build_sam import build_sam2_video_predictor
        predictor = build_sam2_video_predictor("configs/sam2.1/sam2.1_hiera_t.yaml", str(weight), device="cuda:0", apply_postprocessing=True)
        predictor.fill_hole_area = 0
        predictor.add_all_frames_to_correct_as_cond = True
        torch.cuda.reset_peak_memory_stats()
        torch.cuda.synchronize()
        b_started = time.perf_counter()
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            b, events, stats = run_sam(predictor, video, observations, summary["configuration"], target_budget=64)
        torch.cuda.synchronize()
        stats["diagnostic_seconds"] = time.perf_counter() - b_started
        stats["target_budget"] = 64
        save_predictions(output / "2981/B0", b, (video.height, video.width))
        write_json(output / "2981/B0/event-log.json", events)
        write_json(output / "2981/B0/run-stats.json", stats)
        summary["videos"]["2981"]["B0"] = stats
        summary["sam_peak_allocated_mib"] = torch.cuda.max_memory_allocated() / 2**20
        summary["sam_peak_complete_batch"] = False
        del predictor
        torch.cuda.empty_cache()
        print("Completed ONLY 2981 B0. Scoring forty saved videos.", flush=True)
        videos, records, manifest = read_manifest(Path(protocol["data_root"]), protocol["video_ids"])
        evaluation = {"A0": {}, "B0": {}}
        for video, record in zip(videos, records):
            gt = load_ground_truth(Path(protocol["data_root"]), record)
            observations = load_predictions(output / str(video.video_id) / "YOLO")
            for method in evaluation:
                pred = load_predictions(output / str(video.video_id) / method)
                evaluation[method][str(video.video_id)] = (gt, pred)
                curves, diagnostic = diagnose(gt, pred, observations)
                write_json(output / str(video.video_id) / method / "diagnostics.json", {"summary": diagnostic, "frames": curves})
        scores = {m: evaluate_all(v, metric_objects()) for m, v in evaluation.items()}
        write_json(output / "metrics.json", scores)
        # Prove every previously completed prediction/mask/trace file stayed exact.
        preserved = 0
        for old in source.rglob("*"):
            if old.is_file() and old.relative_to(source).parts[0].isdigit():
                relative = old.relative_to(source)
                if digest(old) != digest(output / relative):
                    raise AssertionError("Copied native output changed: " + str(relative))
                preserved += 1
        if digest(source / "summary.json") != approval["failed_summary_sha256"]:
            raise AssertionError("Failed archive changed")
        summary.update(status="inference_and_scoring_completed", resume_wall_seconds=time.perf_counter()-started,
                       preserved_native_files=preserved, wall_seconds_inference_scoring=None)
        write_json(output / "summary.json", summary)
        print("Scores:", json.dumps({m:v["macro"] for m,v in scores.items()}), flush=True)
        return output
    except Exception:
        summary["status"] = "failed_single_video_resumption"
        summary["error"] = traceback.format_exc()
        write_json(output / "summary.json", summary)
        raise


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "protocol", "output"):
        p.add_argument("--"+name, required=True, type=Path)
    a = p.parse_args(argv)
    execute(a.source, a.protocol, a.output)


if __name__ == "__main__":
    main()
