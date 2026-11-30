from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tracking_lab.sam_output import SamOutputGate, run_sam_with_output_gate, should_emit_sam_output


def test_refresh_gate_boundary_and_default():
    assert should_emit_sam_output(9, 0, 5, 2)
    assert not should_emit_sam_output(10, 0, 5, 2)
    assert should_emit_sam_output(10, 0, 5)
    with pytest.raises(ValueError):
        should_emit_sam_output(10, 0, 5, 0)


def test_gate_releases_same_live_id_on_refresh_and_preserves_native_events():
    # ID 7 receives a box at t=0, misses refreshes at 5 and 10, and matches again at 15.
    obj = SimpleNamespace(identity=7)
    frames = [[obj] for _ in range(16)]
    events = []
    for frame in range(16):
        actions = []
        if frame in (0, 15):
            actions = [{"action": "discover" if frame == 0 else "refresh", "id": 7}]
        events.append({"frame": frame, "actions": actions, "active_ids": [7], "output_ids": [7]})
    native_stats = {"detector_calls_used": 4}
    native = frames, events, native_stats
    config = {"discovery_interval": 5, "sam_output_missed_refreshes": 2}
    with patch("tracking_lab.sam_baseline.run_sam", return_value=native):
        published, gated_events, stats = run_sam_with_output_gate(None, None, None, config)
        left, right, metadata = run_sam_with_output_gate(None, None, None, {"discovery_interval": 5})
    assert left is frames and right is events and metadata is native_stats
    assert published == [[obj]] * 10 + [[]] * 5 + [[obj]]
    assert all(e["active_ids"] == e["native_output_ids"] == [7] for e in gated_events)
    assert [e["output_ids"] for e in gated_events] == [[7]] * 10 + [[]] * 5 + [[7]]
    assert all(e["output_ids"] == [7] and "native_output_ids" not in e for e in events)
    assert stats == {**native_stats, "sam_output_missed_refreshes": 2}


def test_gate_tracks_refreshes_of_live_ids_even_on_frames_without_public_masks():
    gate = SamOutputGate(5, 2)
    for t in range(16):
        if t == 0:
            actions = [{"action": "discover", "id": 1}, {"action": "discover", "id": 2}]
        elif t == 10:
            actions = [{"action": "refresh", "id": 1}, {"action": "suppress_duplicate"}]
        elif t == 15:
            actions = [{"action": "retire", "id": 2}]
        else:
            actions = []
        outputs = [] if t == 10 else ([1] if t == 15 else [1, 2])
        ids = gate.visible_ids({"frame": t, "actions": actions, "output_ids": outputs})
        if t > 10:
            assert ids == [1]
    assert gate.last_detection == {1: 10}
