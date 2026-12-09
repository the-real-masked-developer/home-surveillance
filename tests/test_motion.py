import numpy as np

from homesurv.config import MotionConfig
from homesurv.motion import MotionDetector


def _bg():
    rng = np.random.default_rng(0)
    return rng.integers(60, 70, size=(360, 640, 3), dtype=np.uint8)


def test_static_scene_has_no_motion():
    det = MotionDetector(MotionConfig(min_frames=2))
    bg = _bg()
    assert not any(det.update(bg.copy()).motion for _ in range(20))


def test_moving_object_is_detected_after_min_frames():
    det = MotionDetector(MotionConfig(min_frames=3))
    bg = _bg()
    for _ in range(5):
        det.update(bg.copy())
    results = []
    for i in range(4):
        f = bg.copy()
        f[100:200, 100 + i * 20:200 + i * 20] = 250
        results.append(det.update(f))
    assert [r.motion for r in results] == [False, False, True, True]
    assert results[-1].boxes


def test_global_lighting_change_is_ignored():
    det = MotionDetector(MotionConfig(min_frames=1))
    bg = _bg()
    for _ in range(5):
        det.update(bg.copy())
    bright = np.clip(bg.astype(int) + 120, 0, 255).astype(np.uint8)
    r = det.update(bright)
    assert not r.motion and r.ratio > 0.85
