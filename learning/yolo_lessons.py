"""Lessons 1-3: one frame's boxes/masks, then cross-frame ByteTrack identities."""
from contextlib import ExitStack
import json
import math
from pathlib import Path
import time

from .common import VideoWriter, label_frame, read_frame, write_json


def serialize_result(result, with_ids=False):
    rows = []
    if result.boxes is None:
        return rows
    for i, box in enumerate(result.boxes):
        class_id = int(box.cls.item())
        rows.append({"class_id": class_id, "class_name": result.names[class_id],
                     "confidence": float(box.conf.item()), "box_xyxy": box.xyxy[0].tolist(),
                     "track_id": int(box.id.item()) if with_ids and box.id is not None else None,
                     "mask_pixels": int((result.masks.data[i] > 0.5).sum().item()) if result.masks is not None else None})
    return rows


def select_prompts(detections, max_objects):
    """Top-scoring first-frame boxes only; class labels come from YOLO, never SAM."""
    if max_objects < 0:
        raise ValueError("max_objects must be nonnegative; 0 includes all detected objects.")
    candidates = sorted(detections, key=lambda row: row["confidence"], reverse=True)
    if max_objects:
        candidates = candidates[:max_objects]
    return [{"object_id": i + 1, "label": row["class_name"], "box_xyxy": row["box_xyxy"],
             "confidence": row["confidence"], "frame": 0, "source": "YOLO first-frame box"}
            for i, row in enumerate(candidates)]


def _sam_detections(detections, confidence, requested_classes):
    """Copy detector box observations; tracker IDs and masks never enter SAM."""
    observations = []
    for row in detections:
        try:
            class_id, class_name = row["class_id"], row["class_name"]
            score = float(row["confidence"])
            box = [float(value) for value in row["box_xyxy"]]
            if (type(class_id) is not int or class_id < 0
                    or not isinstance(class_name, str) or not class_name
                    or not math.isfinite(score) or not 0 <= score <= 1
                    or len(box) != 4 or not all(math.isfinite(value) for value in box)
                    or not (box[0] < box[2] and box[1] < box[3])):
                raise ValueError
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise ValueError("Invalid YOLO box observation for SAM.") from error
        if score >= confidence and (requested_classes is None or class_name in requested_classes):
            observations.append({"class_id": class_id, "class_name": class_name,
                                 "confidence": score, "box_xyxy": box})
    return observations


def collect_sam_observations(paths, output, args, device, checkpoint):
    """Collect periodic detector boxes, reusing this run's complete YOLO log.

    SAM owns its identities and masks. This function supplies only detector
    classes, confidence scores and box prompts at prepared-clip frame indexes.
    Heavy model imports are needed only when no current-run detector log exists.
    """
    interval = getattr(args, "sam_interval", 5)
    confidence = getattr(args, "sam_prompt_conf", 0.25)
    if type(interval) is not int or interval < 1:
        raise ValueError("SAM detector interval must be a positive integer.")
    if not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError("SAM prompt confidence must be between 0 and 1.")
    requested = None if args.classes == "all" else {
        name.strip() for name in args.classes.split(",")
    }
    output = Path(output)
    scheduled = range(0, len(paths), interval)
    observations = {}
    cached = output / "yolo_records.jsonl"
    if cached.is_file():
        frame_count = 0
        with cached.open(encoding="utf-8") as handle:
            for index, line in enumerate(handle):
                try:
                    record = json.loads(line)
                    if (not isinstance(record, dict) or type(record.get("frame")) is not int
                            or record["frame"] != index or index >= len(paths)
                            or not isinstance(record.get("detections"), list)):
                        raise ValueError
                except (TypeError, ValueError) as error:
                    raise ValueError(
                        "The current run's YOLO log must cover every prepared frame once, in order."
                    ) from error
                if index % interval == 0:
                    observations[index] = _sam_detections(record["detections"], confidence, requested)
                frame_count += 1
        if frame_count != len(paths):
            raise ValueError("The current run's YOLO log does not cover every prepared frame.")
        source = "current-run yolo_records.jsonl detections (ByteTrack identities excluded)"
    else:
        from ultralytics import YOLO
        import torch

        model = YOLO(str(checkpoint))
        try:
            names = {name: int(index) for index, name in model.names.items()}
            if requested is not None and requested - names.keys():
                raise ValueError(f"Unknown YOLO class names: {sorted(requested - names.keys())}")
            classes = None if requested is None else [names[name] for name in sorted(requested)]
            for index in scheduled:
                result = model.predict(
                    read_frame(paths[index]), device=device, imgsz=args.imgsz, conf=args.conf,
                    classes=classes, half=False, verbose=False, retina_masks=True,
                )[0]
                boxes = [] if result.boxes is None else [
                    {"class_id": int(box.cls.item()), "class_name": result.names[int(box.cls.item())],
                     "confidence": float(box.conf.item()), "box_xyxy": box.xyxy[0].tolist()}
                    for box in result.boxes
                ]
                observations[index] = _sam_detections(boxes, confidence, requested)
                del result
        finally:
            del model
            if device.startswith("cuda"):
                torch.cuda.empty_cache()
            elif device == "mps":
                torch.mps.empty_cache()
        source = "scheduled YOLO predict on prepared JPEG frames (no tracker or YOLO mask prompts)"
    write_json(output / "sam_detector_observations.json", {
        "source": source, "detector_checkpoint": str(checkpoint),
        "interval": interval, "prompt_confidence": confidence, "classes": args.classes,
        "prepared_frame_count": len(paths), "scheduled_frames": list(scheduled),
        "frames": observations,
    })
    return observations


def run_yolo(paths, output, clip, args, device, checkpoint):
    from ultralytics import YOLO
    import torch

    # Separate model instances prevent the tracker's persistent state altering predict().
    detector, tracker = YOLO(str(checkpoint)), YOLO(str(checkpoint))
    names = {name: int(idx) for idx, name in detector.names.items()}
    if args.classes == "all":
        classes = None
    else:
        requested = [name.strip() for name in args.classes.split(",")]
        missing = set(requested) - names.keys()
        if missing:
            raise ValueError(f"Unknown YOLO class names: {sorted(missing)}")
        classes = [names[name] for name in requested]
    options = dict(device=device, imgsz=args.imgsz, conf=args.conf, classes=classes, half=False,
                   verbose=False, retina_masks=True)
    synchronize = (torch.cuda.synchronize if device.startswith("cuda")
                   else torch.mps.synchronize if device == "mps" else lambda: None)
    timers = {"yolo_predict_seconds": 0.0, "yolo_plus_bytetrack_seconds": 0.0}
    first_detections = None
    seen_ids = set()
    if device.startswith("cuda"):
        torch.cuda.reset_peak_memory_stats()
    with ExitStack() as stack:
        render_size = (clip["size"][0], clip["size"][1] + 48)
        writers = {name: stack.enter_context(VideoWriter(output / f"{name}.mp4", render_size, clip["fps"]))
                   for name in ("01_boxes", "02_masks", "03_bytetrack")}
        records = stack.enter_context((output / "yolo_records.jsonl").open("w", encoding="utf-8"))
        for index, path in enumerate(paths):
            frame = read_frame(path)
            synchronize()
            start = time.perf_counter()
            prediction = detector.predict(frame, **options)[0]
            synchronize()
            timers["yolo_predict_seconds"] += time.perf_counter() - start
            start = time.perf_counter()
            # persist=True associates THIS frame with earlier frames; not training.
            tracked = tracker.track(frame, persist=True, tracker="bytetrack.yaml", **options)[0]
            synchronize()
            timers["yolo_plus_bytetrack_seconds"] += time.perf_counter() - start
            detections, tracks = serialize_result(prediction), serialize_result(tracked, with_ids=True)
            if first_detections is None:
                first_detections = detections
            seen_ids.update(row["track_id"] for row in tracks if row["track_id"] is not None)
            records.write(json.dumps({"frame": index, "detections": detections, "tracks": tracks}) + "\n")
            # These are two displays of the SAME segmentation-model prediction,
            # not two separately trained detection/segmentation architectures.
            views = {"01_boxes": (prediction.plot(masks=False, line_width=2, font_size=12), "1. YOLO: boxes + class, no identity"),
                     "02_masks": (prediction.plot(boxes=False, masks=True), "2. YOLO: pixel masks, no identity"),
                     "03_bytetrack": (tracked.plot(line_width=2, font_size=12, color_mode="instance"), "3. YOLO + ByteTrack: masks + IDs")}
            for key, (view, title) in views.items():
                painted = label_frame(view, title, index)
                writers[key].write(painted)
                if index == len(paths) // 2:
                    import cv2
                    cv2.imwrite(str(output / f"{key}.jpg"), painted)
            if index % 20 == 0:
                print(f"YOLO / ByteTrack: {index + 1}/{len(paths)}", flush=True)
    stats = {**timers, "unique_track_ids": sorted(seen_ids), "first_frame_objects": len(first_detections or []),
             "timing_note": "Cold-start diagnostic, includes preprocessing/inference/postprocess. Excludes model loading, rendering and encoding; NOT benchmark FPS.",
             "cuda_peak_allocated_mib": torch.cuda.max_memory_allocated() / 2**20 if device.startswith("cuda") else None,
             "classes": args.classes, "confidence_threshold": args.conf}
    del detector, tracker
    if device.startswith("cuda"):
        torch.cuda.empty_cache()
    elif device == "mps":
        torch.mps.empty_cache()
    return select_prompts(first_detections or [], args.max_objects), stats


def discover_first_frame(path, args, device, checkpoint):
    """Used when running just the SAM lesson with automatic initialization."""
    from ultralytics import YOLO
    import torch
    model = YOLO(str(checkpoint))
    names = {name: int(idx) for idx, name in model.names.items()}
    requested = [name.strip() for name in args.classes.split(",")]
    if args.classes != "all" and any(name not in names for name in requested):
        raise ValueError("Unknown --classes; use COCO names or 'all'.")
    classes = None if args.classes == "all" else [names[name] for name in requested]
    result = model.predict(read_frame(path), device=device, imgsz=args.imgsz, conf=args.conf, half=False,
                           classes=classes, verbose=False, retina_masks=True)[0]
    prompts = select_prompts(serialize_result(result), args.max_objects)
    del model, result
    if device.startswith("cuda"):
        torch.cuda.empty_cache()
    elif device == "mps":
        torch.mps.empty_cache()
    return prompts
