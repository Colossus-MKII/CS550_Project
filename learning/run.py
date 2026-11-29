"""Run with: python -m learning.run --lesson all

Only local files and the local CPU/GPU are used. No SSH, dataset login, training,
automatic model downloads, or formal accuracy claims are part of this runner.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
# Avoid writing Ultralytics settings into the user's global profile.
os.environ["YOLO_CONFIG_DIR"] = str(ROOT / "outputs" / "learning" / ".ultralytics")
os.environ["YOLO_AUTOINSTALL"] = "false"
os.environ["YOLO_OFFLINE"] = "true"
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "outputs" / "learning" / ".matplotlib"))
# SAM's rotary attention uses complex operations that may need PyTorch's CPU
# fallback on MPS. Keep an explicit user override and record the setting below.
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true", help="Check local dependencies/GPU/resources without loading models")
    p.add_argument("--video", type=Path, default=ROOT / "data/pilot/videos/01_dog.mp4")
    p.add_argument("--lesson", choices=["all", "yolo", "sam2"], default="all")
    duration = p.add_mutually_exclusive_group()
    duration.add_argument("--max-frames", type=int, default=60,
                          help="Maximum consecutive frames (default: 60)")
    duration.add_argument("--full-video", action="store_true",
                          help="Process every remaining frame from --start-frame to the end")
    p.add_argument("--start-frame", type=int, default=0)
    p.add_argument("--max-side", type=int, default=640, help="Resize source frames, 128-1280; SAM encoder remains 1024")
    p.add_argument("--imgsz", type=int, default=640, help="YOLO inference size (multiple of 32)")
    p.add_argument("--device", choices=["auto", "cpu", "cuda", "mps"], default="auto",
                   help="auto prefers CUDA, then Apple Metal (MPS), then CPU")
    p.add_argument("--classes", default="person,dog,cat,horse,car", help="Comma-separated COCO class names, or all")
    p.add_argument("--conf", type=float, default=0.1, help="Low detection threshold preserves ByteTrack's low-score stage")
    p.add_argument("--max-objects", type=int, default=0,
                   help="SAM target budget; 0 tracks all accepted targets (default)")
    p.add_argument("--sam-mode", choices=["auto", "prompted"], default="auto",
                   help="auto discovers/refreshes targets with YOLO; prompted uses first-frame boxes only")
    p.add_argument("--sam-interval", type=int, default=5,
                   help="Run SAM detector discovery/refresh every N frames (default: 5)")
    p.add_argument("--sam-prompt-conf", type=float, default=0.25,
                   help="Minimum YOLO confidence for automatic SAM prompts (default: 0.25)")
    p.add_argument("--sam-match-iou", type=float, default=0.3,
                   help="Same-class box IoU threshold for automatic SAM association")
    p.add_argument("--sam-retention", type=int, default=30,
                   help="Retain a SAM target for N frames without a matched detection")
    p.add_argument("--sam-memory-frames", type=int, default=4,
                   help="Maximum correction frames attended by automatic SAM (default: 4, minimum: 2)")
    prompt = p.add_mutually_exclusive_group()
    prompt.add_argument("--box", nargs=4, type=float, metavar=("X1", "Y1", "X2", "Y2"), help="Manual box on resized first frame")
    prompt.add_argument("--pick-box", action="store_true", help="Drag a box in an OpenCV window; Enter confirms, Esc cancels")
    p.add_argument("--open", action="store_true", help="Open the local HTML report after completion")
    return p


def environment(device_choice):
    import torch
    cuda = torch.cuda.is_available()
    mps_backend = getattr(getattr(torch, "backends", None), "mps", None)
    mps_built = bool(mps_backend and mps_backend.is_built())
    mps = bool(mps_backend and mps_backend.is_available())
    if device_choice == "cuda" and not cuda:
        raise RuntimeError("CUDA requested, but PyTorch cannot access a local CUDA GPU. Run --check --device auto or choose --device cpu.")
    if device_choice == "mps" and not mps:
        raise RuntimeError("MPS requested, but PyTorch cannot access Apple Metal. Run --check --device auto or choose --device cpu.")
    if device_choice == "auto":
        device = "cuda:0" if cuda else "mps" if mps else "cpu"
    else:
        device = "cuda:0" if device_choice == "cuda" else device_choice
    versions = {}
    for name in ["torch", "torchvision", "ultralytics", "SAM-2", "opencv-python", "numpy", "lap", "hydra-core"]:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = "NOT INSTALLED"
    try:
        sam_source = json.loads(importlib.metadata.distribution("SAM-2").read_text("direct_url.json") or "null")
    except importlib.metadata.PackageNotFoundError:
        sam_source = None
    return {"python": sys.version, "versions": versions, "cuda_available": cuda,
            "mps_built": mps_built, "mps_available": mps,
            "mps_cpu_fallback_enabled": os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK") == "1",
            "torch_cuda_runtime": torch.version.cuda, "device": device,
            "device_name": (torch.cuda.get_device_name(0) if device.startswith("cuda")
                            else "Apple Metal (MPS)" if device == "mps" else "CPU"),
            "sam2_install_source": sam_source,
            "expected_sam2_source_commit": "2b90b9f5ceec907a1c18123530e92e794ad901a4"}


def checked_weight(name):
    from .common import sha256
    path = ROOT / "models" / "checkpoints" / name
    if not path.is_file():
        raise FileNotFoundError(f"Missing {path}. Run python tools/download_project_resources.py first.")
    manifest = json.loads((ROOT / "resources/downloaded-resources.json").read_text(encoding="utf-8-sig"))
    expected = next((row["SHA256"] for row in manifest if row["File"] == f"models/checkpoints/{name}"), None)
    digest = sha256(path)
    if not expected or digest.lower() != expected.lower():
        raise RuntimeError(f"Checkpoint SHA-256 mismatch or missing manifest entry: {name}. Do not load untrusted .pt files.")
    return path, digest


def execute(args):
    import cv2
    import torch
    from .common import VideoWriter, prepare_clip, read_frame, validate_box, write_json
    from .report import make_comparison, write_report

    env = environment(args.device)
    if args.check:
        print(json.dumps(env, indent=2))
        missing = [key for key, value in env["versions"].items() if value == "NOT INSTALLED"]
        print("Pilot videos:", len(list((ROOT / "data/pilot/videos").glob("*.mp4"))))
        for name in ["yolo11s-seg.pt", "sam2.1_hiera_tiny.pt"]:
            path, _ = checked_weight(name)
            print("Verified checkpoint:", path.name)
        if missing:
            raise RuntimeError(f"Missing dependencies: {missing}. See learning/README.md for platform-specific setup.")
        return 0
    if args.max_frames < 1 or args.max_objects < 0:
        raise ValueError("Use a positive --max-frames value or --full-video, and --max-objects >= 0.")
    if args.sam_interval < 1 or args.sam_retention < 1:
        raise ValueError("Use positive --sam-interval and --sam-retention values.")
    if args.sam_memory_frames < 2:
        raise ValueError("Use --sam-memory-frames >= 2.")
    if not 0 < args.sam_prompt_conf <= 1 or not 0 < args.sam_match_iou <= 1:
        raise ValueError("Use --sam-prompt-conf and --sam-match-iou values in (0, 1].")
    if not 128 <= args.max_side <= 1280 or not 32 <= args.imgsz <= 1280 or args.imgsz % 32:
        raise ValueError("Use max-side 128-1280 and imgsz 32-1280 in multiples of 32.")
    if args.start_frame < 0 or not 0 < args.conf < 1:
        raise ValueError("Use a nonnegative start frame and 0 < conf < 1.")
    source = args.video.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Local video not found: {source}")
    if args.lesson == "yolo" and (args.box or args.pick_box):
        raise ValueError("Box prompts are for --lesson sam2 or all, not the YOLO-only lesson.")
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    torch.manual_seed(550)
    Path(os.environ["YOLO_CONFIG_DIR"]).mkdir(parents=True, exist_ok=True)
    output = ROOT / "outputs/learning" / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    output.mkdir(parents=True, exist_ok=False)
    summary = {"status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
               "source": str(source), "purpose": "local educational inference, NOT benchmark", "environment": env,
               "arguments": {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()}}
    packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
    (output / "environment.txt").write_text("\n".join(packages) + "\n", encoding="utf-8")
    print(f"Output: {output}\nDevice: {env['device_name']}", flush=True)
    started = time.perf_counter()
    try:
        frame_limit = None if args.full_video else args.max_frames
        paths, clip = prepare_clip(source, output, frame_limit, args.max_side, args.start_frame)
        summary["clip"] = clip
        with VideoWriter(output / "source.mp4", tuple(clip["size"]), clip["fps"]) as writer:
            for path in paths:
                writer.write(read_frame(path))
        yolo_path = sam_path = None
        summary["checkpoint_sha256"] = {}
        if args.lesson != "sam2" or not (args.box or args.pick_box):
            yolo_path, digest = checked_weight("yolo11s-seg.pt")
            summary["checkpoint_sha256"][yolo_path.name] = digest
        if args.lesson != "yolo":
            sam_path, digest = checked_weight("sam2.1_hiera_tiny.pt")
            summary["checkpoint_sha256"][sam_path.name] = digest
        prompts = []
        if args.lesson in {"yolo", "all"}:
            from .yolo_lessons import run_yolo
            prompts, summary["yolo"] = run_yolo(paths, output, clip, args, env["device"], yolo_path)
        if args.lesson in {"sam2", "all"}:
            if args.sam_mode == "auto" and not (args.box or args.pick_box):
                from .yolo_lessons import collect_sam_observations
                from .sam_auto import run_sam2_auto
                observations = collect_sam_observations(paths, output, args, env["device"], yolo_path)
                print(f"SAM: detector-assisted discovery/refresh every {args.sam_interval} frames", flush=True)
                summary["sam2"] = {"mode": "detector-assisted", "status": "running",
                                   "discovery_interval": args.sam_interval, "max_objects": args.max_objects}
                summary["sam2"] = run_sam2_auto(
                    paths, output, clip, observations, env["device"], sam_path,
                    max_objects=args.max_objects, match_iou=args.sam_match_iou,
                    retention_frames=args.sam_retention, discovery_interval=args.sam_interval,
                    prompt_conf=args.sam_prompt_conf,
                    memory_frames=args.sam_memory_frames,
                )
            else:
                box = args.box
                if args.pick_box:
                    print("Drag a box on the first frame; Enter confirms, Esc cancels.", flush=True)
                    x, y, w, h = cv2.selectROI("SAM prompt: drag box, Enter to confirm", read_frame(paths[0]), showCrosshair=True)
                    cv2.destroyAllWindows()
                    if not w or not h:
                        raise ValueError("Manual prompt cancelled; no SAM inference was run.")
                    box = [x, y, x + w, y + h]
                if box is not None:
                    prompts = [{"object_id": 1, "label": "selected object", "box_xyxy": validate_box(box, *clip["size"]),
                                "frame": 0, "source": "manual learning prompt (NOT automatic evaluation)"}]
                elif args.lesson == "sam2":
                    from .yolo_lessons import discover_first_frame
                    prompts = discover_first_frame(paths[0], args, env["device"], yolo_path)
                if not prompts:
                    summary["sam2"] = {"status": "skipped", "mode": "prompted",
                                       "reason": "No target in the first frame; use --pick-box or --classes all."}
                    summary["status"] = "partial"
                    print(summary["sam2"]["reason"], flush=True)
                else:
                    from .sam2_lesson import run_sam2
                    summary["sam2"] = {"mode": "prompted", "status": "running"}
                    summary["sam2"] = run_sam2(paths, output, clip, prompts, env["device"], sam_path)
                    summary["sam2"]["mode"] = "prompted"
        make_comparison(output, clip)
        if summary["status"] == "running":
            summary["status"] = "completed"
    except Exception as error:
        summary["status"] = "failed"
        if summary.get("sam2", {}).get("status") == "running":
            summary["sam2"]["status"] = "failed"
        summary["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        summary["total_wall_seconds"] = time.perf_counter() - started
        write_json(output / "summary.json", summary)
        write_report(output, summary)
        print(f"Report: {output / 'index.html'}", flush=True)
        if summary["status"] in {"completed", "partial"}:
            for label, filename in (
                ("YOLO segmentation video", "02_masks.mp4"),
                ("YOLO + ByteTrack video", "03_bytetrack.mp4"),
                ("SAM 2.1 segmentation video", "04_sam2.mp4"),
                ("Combined comparison video", "comparison.mp4"),
            ):
                path = output / filename
                if path.is_file():
                    print(f"{label}: {path}", flush=True)
    if args.open:
        import webbrowser
        webbrowser.open((output / "index.html").as_uri())
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(execute(parser().parse_args()))
    except (ImportError, ValueError, RuntimeError, FileNotFoundError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
