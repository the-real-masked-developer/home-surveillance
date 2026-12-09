"""Motion detection based on a running-average background model."""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .config import MotionConfig

_WORK_WIDTH = 320  # frames are analysed at low resolution: fast and less noisy


@dataclass
class MotionResult:
    motion: bool          # motion confirmed (after min_frames)
    ratio: float          # fraction of the image that changed
    boxes: list = field(default_factory=list)  # bounding boxes in full-frame coordinates


class MotionDetector:
    def __init__(self, cfg: MotionConfig):
        self.cfg = cfg
        self._bg: np.ndarray | None = None
        self._streak = 0

    def reset(self) -> None:
        self._bg = None
        self._streak = 0

    def update(self, frame: np.ndarray) -> MotionResult:
        h, w = frame.shape[:2]
        scale = _WORK_WIDTH / w if w > _WORK_WIDTH else 1.0
        small = cv2.resize(frame, (int(w * scale), int(h * scale))) if scale != 1.0 else frame
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)

        if self._bg is None:
            self._bg = gray.astype("float32")
            return MotionResult(False, 0.0)

        diff = cv2.absdiff(gray, cv2.convertScaleAbs(self._bg))
        _, mask = cv2.threshold(diff, self.cfg.threshold, 255, cv2.THRESH_BINARY)
        mask = cv2.dilate(mask, None, iterations=2)
        ratio = float(np.count_nonzero(mask)) / mask.size

        # Slowly adapt the background (faster during global light changes).
        alpha = 0.5 if ratio > self.cfg.max_area else 0.05
        cv2.accumulateWeighted(gray, self._bg, alpha)

        moving = self.cfg.min_area <= ratio <= self.cfg.max_area
        self._streak = self._streak + 1 if moving else 0
        confirmed = self._streak >= self.cfg.min_frames

        boxes = []
        if moving:
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            min_px = self.cfg.min_area * mask.size / 4
            for c in contours:
                if cv2.contourArea(c) < min_px:
                    continue
                x, y, bw, bh = cv2.boundingRect(c)
                boxes.append((int(x / scale), int(y / scale), int(bw / scale), int(bh / scale)))
        return MotionResult(confirmed, ratio, boxes)
