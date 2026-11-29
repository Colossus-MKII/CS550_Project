"""Frozen inputs and model entry points for the three approved 3080 supplements."""
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np
import torch

from tracking_lab import PACKAGE_ROOT, ROOT, configure_runtime
from tracking_lab.common import CLASSES, COCO, Instance, digest, write_json
from tracking_lab.dataset import read_manifest
from tracking_lab.runtime import checked_weight, environment, resolve_data_root

ALIGNED = ROOT / "runs/hr-aligned-20261129-3080"
BASE = ALIGNED / "baseline/evaluation"
OUT = ROOT / "runs/supplement-aligned-20261129-3080"

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def context():
    configure_runtime()
    summary = read(BASE/"summary.json")
    assert read(BASE/"verification.json")["status"] == "passed"
    assert read(ALIGNED/"comparison/final-verification.json")["status"] == "passed"
    config = read(PACKAGE_ROOT/"defaults/hr_lifecycle_30.json")
    env = environment(seed=config["seed"])
    assert env == summary["environment"] and env["device"] == "NVIDIA GeForce RTX 3080"
    assert config == summary["configuration"]
    data = resolve_data_root(BASE, summary)
    selection = summary["selection"]
    assert selection["dataset_split"] == "evaluation"
    assert digest(selection["split_manifest"]) == selection["split_sha256"]
    assert selection["video_ids"] == [r["video_id"] for r in read(selection["split_manifest"])["splits"]["evaluation"]]
    videos, records, _ = read_manifest(data, selection["video_ids"])
    assert len(videos) == 40 and sum(len(v.rgb_paths) for v in videos) == 1425
    for filename, expected in summary["source_files"].items():
        assert digest(PACKAGE_ROOT/filename) == expected, filename
    return env, config, data, videos, records

def model_path(key):
    expected = read(BASE/"summary.json")["weights"][key]
    path, fingerprint = checked_weight(expected["file"])
    assert fingerprint == expected["sha256"]
    return path

def make_yolo():
    from ultralytics import YOLO
    return YOLO(str(model_path("YOLO")))

def make_sam():
    from sam2.build_sam import build_sam2_video_predictor
    model = build_sam2_video_predictor("configs/sam2.1/sam2.1_hiera_t.yaml",
        str(model_path("SAM")), device="cuda:0", apply_postprocessing=True)
    model.fill_hole_area = 0
    model.add_all_frames_to_correct_as_cond = True
    return model

def detect_frame(model, video, t, config, conf):
    image = cv2.imread(str(video.rgb_paths[t]))
    assert image is not None and image.shape[:2] == (video.height,video.width)
    with torch.autocast("cuda",enabled=False):
        result = model.predict(image, device="cuda:0", imgsz=config["imgsz"], conf=conf,
            iou=config["detector_nms_iou"], classes=list(COCO.values()), retina_masks=True,
            half=False, batch=1, max_det=300, verbose=False)[0]
    assert not model.predictor.model.fp16
    if len(result.boxes) == 0:
        return []
    masks = (result.masks.data > 0.5).cpu().numpy()
    assert len(result.boxes) == len(masks) and masks.shape[1:] == image.shape[:2]
    objects = []
    for idx,(box,mask) in enumerate(zip(result.boxes,masks)):
        category = result.names[int(box.cls.item())]
        assert category in CLASSES
        objects.append(Instance(idx,category,box.xyxy[0].cpu().numpy().astype(np.float32),mask,float(box.conf.item())))
    return objects

def gpu_snapshot():
    return subprocess.check_output(["nvidia-smi","--query-gpu=name,driver_version,utilization.gpu,memory.used,memory.total",
        "--format=csv,noheader"],text=True).strip()

def record_env(folder, env):
    write_json(folder/"environment.json",dict(environment=env, gpu=gpu_snapshot(),
        baseline_sha256=digest(BASE/"summary.json"), weights=read(BASE/"summary.json")["weights"],
        source_sha256={p.name:digest(p) for p in Path(__file__).parent.glob("*.py")}))

