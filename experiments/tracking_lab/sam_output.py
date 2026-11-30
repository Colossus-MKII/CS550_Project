"""Optional public-output filter for detector-assisted SAM. All times are exported steps."""


def should_emit_sam_output(frame, last_detection, discovery_interval, missed_refreshes=None):
    """Native SAM only discovers or refreshes IDs on scheduled detector steps."""
    if missed_refreshes is None:
        return True
    if not isinstance(missed_refreshes, int) or isinstance(missed_refreshes, bool) or missed_refreshes < 1:
        raise ValueError("missed_refreshes must be a positive integer or None")
    if discovery_interval < 1:
        raise ValueError("discovery_interval must be positive")
    return frame - last_detection < discovery_interval * missed_refreshes


class SamOutputGate:
    """Feed one video's native SAM events in forward order, starting at frame zero."""

    def __init__(self, discovery_interval, missed_refreshes=None):
        self.discovery_interval = discovery_interval
        self.missed_refreshes = missed_refreshes
        self.last_detection = {}

    def visible_ids(self, event):
        """Return publishable mask IDs after consuming this frame's association decisions."""
        if self.missed_refreshes is None:
            return event["output_ids"]
        frame = event["frame"]
        for action in event["actions"]:
            kind = action["action"]
            if kind in ("discover", "refresh"):
                self.last_detection[action["id"]] = frame
            elif kind == "retire":
                del self.last_detection[action["id"]]
        return [
            key for key in event["output_ids"]
            if should_emit_sam_output(frame, self.last_detection[key], self.discovery_interval,
                                      self.missed_refreshes)
        ]


def run_sam_with_output_gate(predictor, video, detections, config):
    """Run the native tracker and apply its causal output filter to the recorded frames."""
    from .sam_baseline import run_sam

    frames, events, stats = run_sam(predictor, video, detections, config)
    missed = config.get("sam_output_missed_refreshes")
    if missed is None:
        return frames, events, stats
    gate = SamOutputGate(config["discovery_interval"], missed)
    published = []
    logs = []
    for objects, event in zip(frames, events, strict=True):
        ids = gate.visible_ids(event)
        visible = set(ids)
        published.append([obj for obj in objects if obj.identity in visible])
        logs.append({**event, "native_output_ids": event["output_ids"], "output_ids": ids})
    return published, logs, {**stats, "sam_output_missed_refreshes": missed}
