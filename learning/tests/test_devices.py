"""Teaching demos select an available accelerator without requiring GPU tests."""

import sys
from contextlib import nullcontext
from types import ModuleType, SimpleNamespace

import pytest

from learning import run


def fake_torch(monkeypatch, cuda=False, mps=False, mps_built=True):
    def cuda_name(index):
        assert cuda and index == 0
        return "Test CUDA GPU"

    torch = SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: cuda, get_device_name=cuda_name),
        backends=SimpleNamespace(mps=SimpleNamespace(
            is_built=lambda: mps_built, is_available=lambda: mps,
        )),
        version=SimpleNamespace(cuda="test" if cuda else None),
    )
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setattr(run.importlib.metadata, "version", lambda name: "test")
    monkeypatch.setattr(run.importlib.metadata, "distribution", lambda name: SimpleNamespace(
        read_text=lambda filename: None,
    ))
    return torch


@pytest.mark.parametrize("choice,cuda,mps,expected", (
    ("auto", True, True, "cuda:0"),
    ("auto", True, False, "cuda:0"),
    ("auto", False, True, "mps"),
    ("auto", False, False, "cpu"),
    ("cpu", True, True, "cpu"),
    ("cuda", True, True, "cuda:0"),
    ("mps", True, True, "mps"),
))
def test_device_preference_and_explicit_choice(monkeypatch, choice, cuda, mps, expected):
    fake_torch(monkeypatch, cuda=cuda, mps=mps)
    env = run.environment(choice)
    assert env["device"] == expected
    assert env["cuda_available"] == cuda
    assert env["mps_available"] == mps
    if expected == "mps":
        assert env["device_name"] == "Apple Metal (MPS)" and env["mps_built"]


@pytest.mark.parametrize("choice,message", (("cuda", "CUDA requested"), ("mps", "MPS requested")))
def test_explicit_unavailable_accelerator_fails_clearly(monkeypatch, choice, message):
    fake_torch(monkeypatch)
    with pytest.raises(RuntimeError, match=message):
        run.environment(choice)


def test_cpu_fallback_supports_torch_without_mps_backend(monkeypatch):
    torch = fake_torch(monkeypatch)
    del torch.backends.mps
    env = run.environment("auto")
    assert env["device"] == "cpu"
    assert not env["mps_built"] and not env["mps_available"]


def test_cli_accepts_explicit_mps():
    assert run.parser().parse_args(["--device", "mps"]).device == "mps"


@pytest.mark.parametrize("device", ("cpu", "mps", "cuda:0"))
def test_sam_uses_device_specific_precision_offload_and_cleanup(monkeypatch, tmp_path, device):
    import numpy as np
    from learning import sam2_lesson

    calls = []

    def record(name):
        return lambda *args, **kwargs: calls.append((name, args, kwargs))

    def autocast(backend, dtype):
        assert device == "cuda:0" and backend == "cuda" and dtype == "bfloat16"
        calls.append(("autocast", (), {}))
        return nullcontext()

    torch = SimpleNamespace(
        inference_mode=nullcontext, autocast=autocast, bfloat16="bfloat16",
        cuda=SimpleNamespace(
            synchronize=record("cuda_sync"), reset_peak_memory_stats=record("cuda_peak"),
            max_memory_allocated=lambda: 0, empty_cache=record("cuda_cleanup"),
        ),
        mps=SimpleNamespace(synchronize=record("mps_sync"), empty_cache=record("mps_cleanup")),
    )
    monkeypatch.setitem(sys.modules, "torch", torch)

    class Logits:
        def __gt__(self, threshold):
            assert threshold == 0.0
            return self

        def cpu(self):
            return self

        def numpy(self):
            return np.ones((1, 1, 2, 3), dtype=bool)

    class Predictor:
        def float(self):
            calls.append(("float32", (), {}))
            return self

        def init_state(self, path, **kwargs):
            calls.append(("init_state", (), kwargs))
            return {}

        def add_new_points_or_box(self, *args, **kwargs):
            pass

        def propagate_in_video(self, *args, **kwargs):
            for index in range(2):
                yield index, [1], Logits()

    build_module = ModuleType("sam2.build_sam")
    build_module.build_sam2_video_predictor = lambda *args, **kwargs: Predictor()
    monkeypatch.setitem(sys.modules, "sam2", ModuleType("sam2"))
    monkeypatch.setitem(sys.modules, "sam2.build_sam", build_module)

    class Writer:
        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def write(self, frame):
            pass

    monkeypatch.setattr(sam2_lesson, "VideoWriter", Writer)
    monkeypatch.setattr(sam2_lesson, "read_frame", lambda path: np.zeros((2, 3, 3), dtype=np.uint8))
    monkeypatch.setattr(sam2_lesson, "overlay_mask", lambda frame, *args: frame)
    monkeypatch.setattr(sam2_lesson, "label_frame", lambda frame, *args: frame)
    paths = [tmp_path / "frames" / f"{index:05d}.jpg" for index in range(2)]
    stats = sam2_lesson.run_sam2(
        paths, tmp_path, {"size": [3, 2], "fps": 10},
        [{"object_id": 1, "label": "dog", "box_xyxy": [0, 0, 2, 1]}], device, "checkpoint.pt",
    )
    names = [name for name, _, _ in calls]
    init_options = next(kwargs for name, _, kwargs in calls if name == "init_state")
    assert init_options == {
        "offload_video_to_cpu": True,
        "offload_state_to_cpu": device != "mps",
        "async_loading_frames": False,
    }
    assert stats["frames"] == 2 and stats["fill_hole_area"] == 0
    assert ("autocast" in names) == (device == "cuda:0")
    assert ("float32" in names) == (device == "mps")
    assert ("cuda_sync" in names) == (device == "cuda:0")
    assert ("cuda_cleanup" in names) == (device == "cuda:0")
    assert ("mps_sync" in names) == (device == "mps")
    assert ("mps_cleanup" in names) == (device == "mps")
