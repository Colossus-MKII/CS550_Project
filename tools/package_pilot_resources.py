"""Package EXISTING development resources for teammate reuse; no model runs.

This is file packaging, not dataset selection, an evaluation, or a new experiment.
Only explicit roots are read. Original data/run files are never edited. ZIP64,
per-member SHA256 inventories, CRC verification and atomic final names are used.
The original dataset ZIP is copied byte-for-byte, not nested in another ZIP.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import zipfile


ROOT = Path(__file__).resolve().parents[1]
PREFIX = "cs550-resources/"
RAW_DATA = "data/raw/youtube_vis_2021_slotcurri/ytvis2021_resized.zip"
DATA_ROOT = "experiments/data/independent-dev-20261020"
RUN_ROOTS = (
    "experiments/runs/independent-baselines-20261020-3080",
    "experiments/runs/recovery-independent-20261020-3080",
    "experiments/runs/recovery-independent-20261020-3080-repeat",
    "experiments/runs/recovery-independent-20261020-analysis",
)
FORBIDDEN_PARTS = {".git", ".venv", ".local-private", "__pycache__", ".pytest_cache", "node_modules"}
FORBIDDEN_NAMES = ("history_check", "history-check-four", "history_pollution")
SECRET_PATTERNS = (
    re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(rb"(?i)password\s*=\s*[\x22\x27][^\x22\x27\r\n]{4,}[\x22\x27]"),
)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def sha256_file(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def safe_files(relative):
    """Allowlist a scientific resource root, never a whole working directory."""
    path = ROOT / relative
    if not path.exists():
        raise FileNotFoundError(path)
    candidates = [path] if path.is_file() else path.rglob("*")
    result = []
    for item in candidates:
        if not item.is_file():
            continue
        rel = item.relative_to(ROOT)
        if any(part in FORBIDDEN_PARTS or part.startswith(".env") for part in rel.parts):
            continue
        if item.is_symlink() or not item.resolve().is_relative_to(ROOT.resolve()):
            raise ValueError("Resource escapes project root: " + str(rel))
        if any(name in str(rel).lower() for name in FORBIDDEN_NAMES):
            raise ValueError("Deleted artificial-error resource must not be packaged")
        if item.suffix.lower() in {".pyc", ".pyo", ".pem", ".key", ".pfx", ".p12"}:
            raise ValueError("Unexpected private/cache file: " + str(rel))
        if item.suffix.lower() in {".py", ".txt", ".json", ".log", ".md", ".sh", ".ps1", ".toml"}:
            payload = item.read_bytes()
            if any(pattern.search(payload) for pattern in SECRET_PATTERNS):
                raise ValueError("Potential credential detected; not publishing: " + str(rel))
        result.append(item)
    return sorted(result)


README = """CS550: existing 128-branch development pilot resources

Purpose: teammate development reuse, NOT a coursework submission bundle.
No inference, training, new event selection, or evaluation was run to build these files.

Download only what you need:
1. pilot-data.zip: the exact lossless RGB/GT export used during the pilot's
   development screening (32 videos), preserving its complete original manifest.
2. model-checkpoints.zip: yolo11s-seg.pt and sam2.1_hiera_tiny.pt, with hashes.
3. pilot128-outputs.zip: all 128 primary H/R branches (16 events x two box sources
   x four groups), automatic screening baselines, the separate 16 verification
   branches, saved masks/IDs/boxes/scores/traces/videos, analysis, split/event
   manifests, and clean current experiment source/dependency references.
4. ytvis2021_resized.zip (OPTIONAL for pilot reuse): unchanged full upstream
   SlotCurri-distributed YouTube-VIS 2021 archive, 28,377,138,264 bytes. It contains
   more than the pilot and more than the selected 200 videos. Use this original
   archive plus the frozen split for later approved benchmark work.

Extract packages 1-3 into the SAME EMPTY directory. They share the top-level
cs550-resources/ folder and will not overwrite a separate repository checkout.
The upstream dataset archive retains its own original layout; extract it
separately if needed. Do not try to combine it as a prepared PNG export.

Model/runtime versions recorded by the actual pilot:
YOLO11s-seg; SAM 2.1 Hiera Tiny; SAM source revision
2b90b9f5ceec907a1c18123530e92e794ad901a4; Ultralytics 8.3.221;
Python 3.12.14; PyTorch 2.7.1+cu128; torchvision 0.22.1+cu128;
local RTX 3080 10 GB, BF16 SAM inference, CPU offload with synchronization guard.
MODEL_VERSIONS.json contains the recorded software versions and configurations.

Reuse notes:
- These are DEVELOPMENT results, not held-out final-evaluation results.
- The 200-video seed-550 development/validation/evaluation split is already frozen
  (120/40/40). Preserve it; the 32 prepared videos are not the complete benchmark.
- The primary pilot uses 16 events. Its extra 16 repeat branches verify numerical
  repeatability; they are NOT additional samples. Boundary video 2967 was never
  run as an H/R event. A screening-only automatic baseline for it is retained.
- Original run metadata contains source-machine paths for provenance. Those
  records are intentionally unchanged. Do NOT run their absolute paths blindly.
  Read predictions via tracking_lab.common.load_predictions(new_local_folder).
  A whole saved-run verifier may require path-aware relocation of a COPY;
  preserve the original records and do not claim rewritten JSON has old hashes.
- Source snapshots in each run/code directory identify historical inference
  code. The top-level experiment source is the clean CURRENT reference, not a
  claim that all current files are byte-identical to historical snapshots.
- Install an appropriate Python/CUDA environment from the included requirements
  and scripts; the sender's Windows .venv is deliberately NOT included. Do not
  copy a Windows environment to Linux. No job or model command runs on extraction.
- Model thresholds, actual later prompt acceptance, fixed target IDs, visibility,
  lifecycle deletion, and exported-step time units remain important. Read the
  recovery cohort guide before interpreting counts as stable recovery.
- No passwords, SSH notes, private keys, .git history, or artificial-error/history
  pollution branches are included. Do not restore deleted artificial experiments.
- New scientific branches or material protocol changes require explicit human
  confirmation. Respect AGENTS.md and do not submit coursework automatically.

Integrity:
Each newly built ZIP contains a PACKAGE_MANIFEST_*.json with per-member SHA256.
The website provides package byte sizes and SHA256 in manifest.json and
SHA256SUMS.txt. Original files were read only. Do not rename weights as different
models. Compare hashes after download, especially for large/resumed transfers.

Data source: YouTube-VIS 2021, preprocessed release distributed by SlotCurri.
Dataset distribution route: https://github.com/wjun0830/SlotCurri
Use subject to upstream data and model terms. This site is an existing public,
read-only HTTP preview with no authentication or HTTPS. Treat it as a file mirror,
not a secure storage service. Downloads can be large; resumable HTTP ranges work.
"""


def build_zip(output, name, files, label, extra=None):
    destination = output / name
    partial = destination.with_suffix(".zip.partial")
    if destination.exists() or partial.exists():
        raise FileExistsError("Never overwrite a resource archive")
    inventory = []
    started = time.perf_counter()
    with zipfile.ZipFile(partial, "x", allowZip64=True) as archive:
        for index, path in enumerate(files, 1):
            before = path.stat()
            relative = path.relative_to(ROOT).as_posix()
            info = zipfile.ZipInfo.from_file(path, PREFIX + relative)
            info.compress_type = (zipfile.ZIP_STORED if path.suffix.lower() in
                                  {".png", ".jpg", ".npz", ".mp4", ".pt", ".zip"} else zipfile.ZIP_DEFLATED)
            info._compresslevel = 1
            digest = hashlib.sha256()
            with path.open("rb") as source, archive.open(info, "w", force_zip64=True) as target:
                for chunk in iter(lambda: source.read(2 * 1024 * 1024), b""):
                    target.write(chunk)
                    digest.update(chunk)
            after = path.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise RuntimeError("Source changed while packaging: " + relative)
            inventory.append({"path": PREFIX + relative, "bytes": before.st_size, "sha256": digest.hexdigest()})
            if index % 3000 == 0:
                print(name, index, "/", len(files), "files", flush=True)
        archive.writestr(PREFIX + "README_" + label.upper() + ".txt", README)
        for filename, payload in (extra or {}).items():
            archive.writestr(PREFIX + filename, payload)
        archive.writestr(PREFIX + "PACKAGE_MANIFEST_" + label.upper() + ".json",
                         json_bytes({"role": "existing_development_resources", "members": inventory}))
    with zipfile.ZipFile(partial) as archive:
        damaged = archive.testzip()
        if damaged is not None:
            raise ValueError("ZIP CRC verification failed: " + damaged)
        count = len(archive.infolist())
    checksum = sha256_file(partial)
    os.replace(partial, destination)
    print(name, "complete", destination.stat().st_size, "bytes; CRC passed", flush=True)
    return {"name": name, "kind": label, "bytes": destination.stat().st_size, "sha256": checksum,
            "entries": count, "crc_verified": True, "seconds": round(time.perf_counter()-started, 2)}


def copy_original_dataset(output, expected):
    source = ROOT / RAW_DATA
    destination = output / source.name
    partial = output / (source.name + ".partial")
    if destination.exists() or partial.exists():
        raise FileExistsError("Never overwrite an upstream dataset copy")
    before = source.stat()
    digest, copied, next_report = hashlib.sha256(), 0, 2 * 1024**3
    with source.open("rb") as reader, partial.open("xb") as writer:
        for chunk in iter(lambda: reader.read(16 * 1024 * 1024), b""):
            writer.write(chunk)
            digest.update(chunk)
            copied += len(chunk)
            if copied >= next_report:
                print("Original dataset copy:", round(copied/1024**3, 1), "GiB", flush=True)
                next_report += 2 * 1024**3
    after = source.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise RuntimeError("Original dataset changed during copy")
    if digest.hexdigest() != expected or partial.stat().st_size != before.st_size:
        raise ValueError("Copied upstream dataset differs from the audited SHA256")
    # Independently read the copy, not just the input stream, before publishing.
    if sha256_file(partial) != expected:
        raise ValueError("Destination dataset hash differs")
    with zipfile.ZipFile(partial) as archive:
        members = len(archive.infolist())
    os.replace(partial, destination)
    print("Upstream dataset ZIP complete; independent destination SHA256 passed", flush=True)
    return {"name": destination.name, "kind": "upstream_dataset", "bytes": before.st_size,
            "sha256": expected, "entries": members, "upstream_byte_identical": True}


def build(output):
    output = Path(output).resolve()
    site_root = (ROOT / "outputs/learning/20261011-095748-9d89fd").resolve()
    if not output.is_relative_to(site_root / "downloads"):
        raise ValueError("Publish only inside the existing site's downloads directory")
    if output.exists():
        raise FileExistsError("Choose a new resource directory")
    cohort = read_json(ROOT / RUN_ROOTS[1] / "cohort.json")
    analysis = read_json(ROOT / RUN_ROOTS[3] / "results.json")
    repeat = read_json(ROOT / RUN_ROOTS[2] / "verification.json")
    if cohort["status"] != "completed" or cohort["actual_branches"] != 128 or analysis["branches"] != 128:
        raise ValueError("Require the original complete 128-branch development pilot")
    if repeat["status"] != "passed" or sum(e["branches"] for e in repeat["events"]) != 16:
        raise ValueError("Require separate 16-branch repeat verification")
    example = read_json(Path(cohort["events"][0]["folder"]) / "summary.json")
    checkpoints = read_json(ROOT / "experiments/tracking_lab/defaults/checkpoints.json")
    weights = []
    for record in checkpoints:
        path = ROOT / "experiments/checkpoints" / record["File"]
        if path.stat().st_size != record["Bytes"] or sha256_file(path) != record["SHA256"].lower():
            raise ValueError("Checkpoint differs from the pilot pin: " + path.name)
        weights += safe_files(path.relative_to(ROOT))
    data_files = safe_files(DATA_ROOT)
    output_files = []
    for relative in (*RUN_ROOTS, "experiments/tracking_lab", "experiments/scripts", "experiments/manifests"):
        output_files += safe_files(relative)
    for relative in ("AGENTS.md", "experiments/pyproject.toml", "experiments/README.md",
                     "experiments/CODE_GUIDE.md", "experiments/RECOVERY_GUIDE.md",
                     "experiments/RECOVERY_COHORT_GUIDE.txt", "data/README.md",
                     "data/raw/youtube_vis_2021_slotcurri/audit/audit.json"):
        output_files += safe_files(relative)
    for path in sorted((ROOT / "experiments").glob("requirements*.txt")):
        output_files += safe_files(path.relative_to(ROOT))
    # Only the original pilot source/reference resources are added; no new
    # natural-failure run archives, held-out predictions, or proposal PDFs.
    output_files = sorted(set(output_files))
    versions = {"models": checkpoints, "runtime": {k: example["environment"][k] for k in
                ("python", "versions", "torch_cuda", "sam_revision", "tf32", "seed")},
                "baseline_configuration": example["baseline_configuration"],
                "example_event_configuration": example["configuration"],
                "state": "recorded_development_pilot_not_final_benchmark"}
    audit = read_json(ROOT / "data/raw/youtube_vis_2021_slotcurri/audit/audit.json")
    total = (ROOT / RAW_DATA).stat().st_size + sum(p.stat().st_size for p in weights+data_files+output_files)
    if shutil.disk_usage(output.parent if output.parent.exists() else site_root).free < total + 2*1024**3:
        raise RuntimeError("Insufficient free disk for resource copies and ZIP overhead")
    output.mkdir(parents=True)
    print("Packaging existing files only; no inference; no source modification", flush=True)
    files = [
        build_zip(output, "model-checkpoints.zip", weights, "checkpoints",
                  {"MODEL_VERSIONS.json": json_bytes(versions)}),
        build_zip(output, "pilot-data.zip", data_files, "pilot_data"),
        build_zip(output, "pilot128-outputs.zip", output_files, "pilot_outputs"),
    ]
    files.append(copy_original_dataset(output, audit["archive_sha256"]))
    (output / "README.txt").write_text(README, encoding="utf-8")
    (output / "MODEL_VERSIONS.json").write_bytes(json_bytes(versions))
    (output / "SHA256SUMS.txt").write_text("".join(f"{f['sha256']}  {f['name']}\n" for f in files), encoding="ascii")
    manifest = {"status": "ready", "purpose": "existing_development_resources_for_teammate_reuse",
                "created_utc": datetime.now(timezone.utc).isoformat(), "files": files,
                "primary_pilot_branches": 128, "repeat_only_branches": 16,
                "prepared_video_count": 32, "history_pollution_included": False,
                "new_experiment_runs": 0, "source_files_modified": False,
                "original_data_sha256": audit["archive_sha256"],
                "cohort_sha256": sha256_file(ROOT / RUN_ROOTS[1] / "cohort.json"),
                "git_head_reference": subprocess.check_output(["git", "rev-parse", "HEAD"],cwd=ROOT,text=True).strip(),
                "packaging_source_sha256": sha256_file(__file__)}
    (output / "manifest.json").write_bytes(json_bytes(manifest))
    print(json.dumps({"status": "ready", "output": str(output), "files": files}, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args().output)
