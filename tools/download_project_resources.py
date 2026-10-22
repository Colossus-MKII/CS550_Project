#!/usr/bin/env python3
"""Fetch hash-verified local-demo assets using only the Python standard library.

By default: YOLO11s-seg, SAM 2.1 Hiera Tiny, and the dog demo video.
The checked-in manifest is read as the trust source and is never rewritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "resources/downloaded-resources.json"
DEFAULT_FILES = (
    "models/checkpoints/yolo11s-seg.pt",
    "models/checkpoints/sam2.1_hiera_tiny.pt",
    "data/pilot/videos/01_dog.mp4",
)
CHUNK_BYTES = 1024 * 1024


def selected_resources(manifest: Path = MANIFEST, *, all_videos: bool = False) -> list[dict]:
    rows = json.loads(manifest.read_text(encoding="utf-8-sig"))
    names = [row["File"] for row in rows]
    if len(set(names)) != len(names):
        raise ValueError("The resource manifest contains duplicate paths.")
    missing = set(DEFAULT_FILES) - set(names)
    if missing:
        raise ValueError(f"Required resource entries are missing: {sorted(missing)}")
    chosen = [
        row for row in rows
        if row["File"] in DEFAULT_FILES
        or (all_videos and row["File"].startswith("data/pilot/videos/"))
    ]
    for row in chosen:
        if not isinstance(row["Bytes"], int) or row["Bytes"] <= 0:
            raise ValueError(f"Invalid expected byte count: {row['File']}")
        digest = row["SHA256"].lower()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError(f"Invalid expected SHA-256: {row['File']}")
        if not row["Source"].startswith("https://"):
            raise ValueError(f"Expected an HTTPS resource source: {row['File']}")
    return chosen


def verified(path: Path, resource: dict) -> bool:
    if not path.is_file() or path.stat().st_size != resource["Bytes"]:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest() == resource["SHA256"].lower()


def prepare_resource(resource: dict, root: Path = ROOT, *, check_only: bool = False,
                     replace_corrupt: bool = False) -> None:
    relative = Path(resource["File"])
    destination = root / relative
    if relative.is_absolute() or not destination.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Resource path escapes the project: {relative}")
    if destination.exists():
        if verified(destination, resource):
            print(f"Verified: {relative}")
            return
        if check_only or not replace_corrupt:
            raise ValueError(
                f"Existing file failed byte-count/SHA-256 validation: {relative}. "
                "Move it aside or explicitly use --replace-corrupt to replace it."
            )
        if not destination.is_file():
            raise ValueError(f"Resource destination is not a regular file: {relative}")
    elif check_only:
        raise FileNotFoundError(f"Missing resource: {relative}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    partial: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{destination.name}.", suffix=".part",
            dir=destination.parent, delete=False,
        ) as handle:
            partial = Path(handle.name)
            request = Request(resource["Source"], headers={"User-Agent": "CS550-resource-downloader/1.0"})
            print(f"Downloading: {relative} ({resource['Bytes']:,} bytes)")
            with urlopen(request, timeout=60) as response:
                received = 0
                for chunk in iter(lambda: response.read(CHUNK_BYTES), b""):
                    received += len(chunk)
                    if received > resource["Bytes"]:
                        raise ValueError(f"Download exceeds expected byte count: {relative}")
                    handle.write(chunk)
            handle.flush()
            os.fsync(handle.fileno())
        if not verified(partial, resource):
            raise ValueError(f"Downloaded bytes failed byte-count/SHA-256 validation: {relative}")
        # Recheck after the network request; never silently replace an unexpected
        # file that appeared while downloading. The final rename is on one volume.
        if destination.exists():
            if verified(destination, resource):
                print(f"Verified existing file: {relative}")
                return
            if not replace_corrupt or not destination.is_file():
                raise ValueError(f"Destination changed during download: {relative}")
        os.replace(partial, destination)
        print(f"Saved and verified: {relative}")
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-videos", action="store_true",
                        help="Download all five pilot videos, plus the two required checkpoints")
    parser.add_argument("--check", action="store_true", help="Verify selected local resources without downloading")
    parser.add_argument("--replace-corrupt", action="store_true",
                        help="Explicitly replace invalid existing files after validating the new download")
    args = parser.parse_args(argv)
    if args.check and args.replace_corrupt:
        parser.error("--check cannot be combined with --replace-corrupt")
    try:
        resources = selected_resources(all_videos=args.all_videos)
        for resource in resources:
            prepare_resource(resource, check_only=args.check, replace_corrupt=args.replace_corrupt)
    except (OSError, URLError, ValueError, KeyError, TypeError) as error:
        print(f"Resource preparation failed: {error}", file=sys.stderr)
        return 1
    print(f"Ready: {len(resources)} verified resources.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
