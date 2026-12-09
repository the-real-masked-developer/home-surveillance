"""Video sources: real webcam (OpenCV) or a synthetic test pattern."""

from __future__ import annotations

import logging
import math
import sys
import time

import cv2
import numpy as np

from .config import CameraConfig

log = logging.getLogger(__name__)

_BACKENDS = {
    "auto": cv2.CAP_ANY,
    "dshow": cv2.CAP_DSHOW,
    "msmf": cv2.CAP_MSMF,
    "avfoundation": cv2.CAP_AVFOUNDATION,
    "v4l2": cv2.CAP_V4L2,
    "ffmpeg": cv2.CAP_FFMPEG,
}

_ROTATIONS = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


class SyntheticSource:
    """Moving square on a static background. Motion every few seconds."""

    def __init__(self, width: int, height: int, fps: int):
        self.width, self.height, self.fps = width, height, fps
        self._t0 = time.monotonic()
        self._next = self._t0
        rng = np.random.default_rng(42)
        self._bg = rng.integers(40, 90, size=(height, width, 3), dtype=np.uint8)
        self._bg = cv2.GaussianBlur(self._bg, (31, 31), 0)

    def read(self):
        # Pace the source like a real camera.
        now = time.monotonic()
        if now < self._next:
            time.sleep(self._next - now)
        self._next = max(self._next + 1.0 / self.fps, time.monotonic())
        t = time.monotonic() - self._t0
        frame = self._bg.copy()
        # 6 s of motion every 20 s
        if (t % 20) < 6:
            x = int((self.width - 120) * (0.5 + 0.5 * math.sin(t * 1.3)))
            y = int((self.height - 120) * (0.5 + 0.5 * math.cos(t * 0.9)))
            cv2.rectangle(frame, (x, y), (x + 120, y + 120), (40, 200, 240), -1)
        return True, frame

    def release(self):
        pass


def open_source(cfg: CameraConfig):
    if isinstance(cfg.source, str) and cfg.source.lower() == "test":
        return SyntheticSource(cfg.width, cfg.height, cfg.fps)

    source = cfg.source
    if isinstance(source, str) and source.isdigit():
        source = int(source)

    backend = _BACKENDS.get(cfg.backend.lower(), cv2.CAP_ANY)
    if backend == cv2.CAP_ANY and isinstance(source, int) and sys.platform == "win32":
        # DirectShow opens built-in webcams much faster than MSMF on Windows.
        backend = cv2.CAP_DSHOW

    cap = cv2.VideoCapture(source, backend)
    if not cap.isOpened():
        cap.release()
        return None
    if isinstance(source, int):
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.height)
        cap.set(cv2.CAP_PROP_FPS, cfg.fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    log.info(
        "Caméra ouverte : %sx%s",
        int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
    )
    return cap


def rotate(frame, degrees: int):
    code = _ROTATIONS.get(degrees % 360)
    return cv2.rotate(frame, code) if code is not None else frame


def draw_timestamp(frame, text: str):
    h = frame.shape[0]
    scale = max(0.5, h / 720 * 0.8)
    thickness = max(1, int(scale * 2))
    org = (10, int(30 * scale) + 5)
    cv2.putText(frame, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thickness + 3, cv2.LINE_AA)
    cv2.putText(frame, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), thickness, cv2.LINE_AA)
    return frame
