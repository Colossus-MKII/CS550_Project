from unittest.mock import patch

import numpy as np
import pytest

from tracking_lab.common import Instance, mask_box
from tracking_lab.sam_relink import SamRelinker, run_sam_with_relink


def obj(key, category="cat", x=0):
    mask = np.zeros((4, 12), dtype=bool)
    mask[:, x:x + 4] = True
    return Instance(key, category, mask_box(mask), mask, 0.8)


def event(frame, actions, live, objects):
    return {"frame": frame, "actions": [{"action": kind, "id": key} for kind, key in actions],
            "active_ids": live, "output_ids": [o.identity for o in objects]}


def step(tracker, frame, actions, live, objects):
    return tracker.step(objects, event(frame, actions, live, objects))


def test_same_step_retirement_then_repeated_relink_and_no_live_id_theft():
    tracker = SamRelinker()
    first, second, third, fourth = map(obj, (1, 2, 3, 4))
    step(tracker, 0, [("discover", 1)], [1], [first])
    joined, links = step(tracker, 1, [("retire", 1), ("discover", 2)], [2], [second])
    assert links == [{"frame": 1, "native_id": 2, "retired_id": 1, "public_id": 1,
                      "last_output_frame": 0, "retired_frame": 1, "box_iou": 1.0}]
    assert joined[0].identity == 1 and second.identity == 2
    assert joined[0].mask is second.mask and joined[0].box is second.box
    # Native ID 2 temporarily lacks an output but still owns public ID 1.
    joined, links = step(tracker, 2, [("discover", 3)], [2, 3], [third])
    assert [o.identity for o in joined] == [3] and not links
    joined, links = step(tracker, 3, [("retire", 2), ("discover", 4)], [3, 4], [third, fourth])
    assert [o.identity for o in joined] == [3, 1]
    assert [(r["retired_id"], r["public_id"]) for r in links] == [(2, 1)]


@pytest.mark.parametrize(("old", "new"), [([1], [2, 3]), ([1, 2], [3])])
def test_rejects_ambiguous_candidate_graph_in_both_directions(old, new):
    tracker = SamRelinker()
    step(tracker, 0, [("discover", k) for k in old], old, list(map(obj, old)))
    actions = [("retire", k) for k in old] + [("discover", k) for k in new]
    joined, links = step(tracker, 1, actions, new, list(map(obj, new)))
    assert [o.identity for o in joined] == new and not links


@pytest.mark.parametrize(("gap", "expected_id"), [(15, 1), (16, 2)])
def test_last_mask_age_inclusive_independently_of_retirement_age(gap, expected_id):
    tracker = SamRelinker()
    step(tracker, 0, [("discover", 1)], [1], [obj(1)])
    for t in range(1, gap - 1):
        step(tracker, t, [], [1], [])
    step(tracker, gap - 1, [("retire", 1)], [], [])
    joined, _ = step(tracker, gap, [("discover", 2)], [2], [obj(2)])
    assert joined[0].identity == expected_id


def test_class_overlap_and_discovery_mask_required():
    tracker = SamRelinker()
    step(tracker, 0, [("discover", 1)], [1], [obj(1)])
    joined, links = step(tracker, 1, [("retire", 1), ("discover", 2),
                                      ("discover", 3), ("discover", 4)],
                         [2, 3, 4], [obj(2, "dog"), obj(3, x=7)])
    assert [o.identity for o in joined] == [2, 3] and not links
    # ID 4 had no mask when created and cannot receive a retroactive assignment.
    joined, links = step(tracker, 2, [], [2, 3, 4], [obj(4)])
    assert joined[0].identity == 4 and not links


def test_opt_in_wrapper_preserves_native_logs_and_keeps_default_identical():
    frames = [[obj(1)], [obj(2)]]
    events = [event(0, [("discover", 1)], [1], frames[0]),
              event(1, [("retire", 1), ("discover", 2)], [2], frames[1])]
    native_stats = {}
    with patch("tracking_lab.sam_baseline.run_sam", return_value=(frames, events, native_stats)):
        untouched = run_sam_with_relink(None, None, None, {})
        modified, logs, stats = run_sam_with_relink(None, None, None, {"sam_relink_retired_ids": True})
    assert untouched[0] is frames and untouched[1] is events and untouched[2] is native_stats
    assert modified[1][0].identity == 1 and frames[1][0].identity == 2
    assert logs[1]["native_output_ids"] == [2] and logs[1]["output_ids"] == [1]
    assert logs[1]["public_id_links"][0]["retired_id"] == 1 and events[1]["output_ids"] == [2]
    assert stats["sam_relink_retired_ids"] and not native_stats
