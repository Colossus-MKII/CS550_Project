"""Reattach retired public identities without altering native SAM state or masks."""

from collections import Counter
from dataclasses import dataclass, replace

import numpy as np

from .common import box_iou


@dataclass(frozen=True)
class LastOutput:
    frame: int
    category: str
    box: np.ndarray


@dataclass(frozen=True)
class RetiredTrack:
    frame: int
    public_id: int
    last: LastOutput


class SamRelinker:
    """Consume one video's native events in frame order and return public predictions."""

    def __init__(self, max_gap=15, min_iou=0.5):
        if not isinstance(max_gap, int) or isinstance(max_gap, bool) or max_gap < 0:
            raise ValueError("max_gap must be a nonnegative number of steps")
        if not 0 < min_iou <= 1:
            raise ValueError("min_iou must be in (0, 1]")
        self.max_gap = max_gap
        self.min_iou = min_iou
        self.next_frame = 0
        self.public_ids = {}
        self.last_outputs = {}
        self.retired = {}

    def step(self, objects, event):
        """Only a new ID's first, nonempty native mask can start a link."""
        frame = event["frame"]
        if frame != self.next_frame:
            raise ValueError(f"Expected frame {self.next_frame}, received {frame}")
        if [obj.identity for obj in objects] != event["output_ids"]:
            raise ValueError(f"Native outputs differ from the SAM log at frame {frame}")
        new_ids = set()
        for action in event["actions"]:
            if action["action"] == "retire":
                key = action["id"]
                public = self.public_ids.pop(key)
                last = self.last_outputs.pop(key, None)
                if last is not None:
                    self.retired[key] = RetiredTrack(frame, public, last)
            elif action["action"] == "discover":
                key = action["id"]
                self.public_ids[key] = key
                new_ids.add(key)
        if set(self.public_ids) != set(event["active_ids"]):
            raise ValueError(f"Native active IDs differ from the SAM log at frame {frame}")

        self.retired = {
            key: track for key, track in self.retired.items()
            if frame - track.frame <= self.max_gap and frame - track.last.frame <= self.max_gap
        }
        occupied = set(self.public_ids.values())
        edges = {}
        counts = Counter()
        for obj in objects:
            if obj.identity not in new_ids or not obj.mask.any():
                continue
            matches = []
            for key, track in self.retired.items():
                if track.public_id in occupied or track.last.category != obj.category:
                    continue
                overlap = box_iou(track.last.box, obj.box)
                if overlap >= self.min_iou:
                    matches.append((key, overlap))
                    counts[key] += 1
            edges[obj.identity] = matches

        links = []
        for identity, matches in edges.items():
            if len(matches) != 1:
                continue
            key, overlap = matches[0]
            if counts[key] != 1:
                continue
            track = self.retired.pop(key)
            self.public_ids[identity] = track.public_id
            links.append(dict(frame=frame, native_id=identity, retired_id=key,
                              public_id=track.public_id, last_output_frame=track.last.frame,
                              retired_frame=track.frame, box_iou=overlap))

        published = []
        for obj in objects:
            if obj.mask.any():
                self.last_outputs[obj.identity] = LastOutput(frame, obj.category, obj.box.copy())
            public = self.public_ids[obj.identity]
            published.append(obj if public == obj.identity else replace(obj, identity=public))
        if len(set(self.public_ids.values())) != len(self.public_ids):
            raise ValueError(f"Duplicate live public ID at frame {frame}")
        self.next_frame += 1
        return published, links


def run_sam_with_relink(predictor, video, detections, config):
    """Opt-in native SAM run followed by the same causal public-ID mapping as replay."""
    from .sam_baseline import run_sam

    frames, events, stats = run_sam(predictor, video, detections, config)
    if not config.get("sam_relink_retired_ids", False):
        return frames, events, stats
    relinker = SamRelinker()
    published, logs = [], []
    for objects, event in zip(frames, events, strict=True):
        visible, links = relinker.step(objects, event)
        published.append(visible)
        logs.append({**event, "native_output_ids": event["output_ids"],
                     "output_ids": [obj.identity for obj in visible], "public_id_links": links})
    return published, logs, {
        **stats, "sam_relink_retired_ids": True,
        "event_id_namespaces": {
            "actions": "native", "active_ids": "native", "native_output_ids": "native",
            "output_ids": "public", "public_id_links": "explicit native and public fields",
        },
    }
