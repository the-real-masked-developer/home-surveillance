"""Surveillance engine: capture loop, motion detection, recording and alerts."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from datetime import datetime

import cv2

from . import storage
from .camera import draw_timestamp, open_source, rotate
from .config import Config
from .motion import MotionDetector, MotionResult
from .notifier import Notifier
from .recorder import Recording, find_ffmpeg

log = logging.getLogger(__name__)


class Engine:
    def __init__(self, cfg: Config, notifier: Notifier | None = None):
        self.cfg = cfg
        self.notifier = notifier or Notifier(cfg.notify, cfg.web.public_url)
        self.detector = MotionDetector(cfg.motion)
        self.ffmpeg = find_ffmpeg()
        self.recordings_dir = cfg.recordings_dir
        self.recordings_dir.mkdir(parents=True, exist_ok=True)
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        self._state_file = cfg.data_dir / "state.json"

        self._running = False
        self._thread: threading.Thread | None = None
        self._cond = threading.Condition()
        self._frame = None
        self._frame_id = 0
        self._boxes: list = []
        self._jpeg_cache: tuple[int, bytes] | None = None
        self._jpeg_lock = threading.Lock()

        self._prebuffer: deque = deque(maxlen=max(1, int(cfg.recording.pre_seconds * cfg.camera.fps)))
        self._recording: Recording | None = None
        self._armed = self._load_armed()
        self._armed_at = time.monotonic()

        # status
        self.camera_ok = False
        self.fps = float(cfg.camera.fps)
        self.motion_ratio = 0.0
        self.last_motion: datetime | None = None
        self.started_at = datetime.now()

    # -- armed state (persisted) ------------------------------------------

    def _load_armed(self) -> bool:
        try:
            return bool(json.loads(self._state_file.read_text())["armed"])
        except (OSError, ValueError, KeyError):
            return self.cfg.system.armed_on_start

    @property
    def armed(self) -> bool:
        return self._armed

    def set_armed(self, armed: bool) -> None:
        if armed and not self._armed:
            self.detector.reset()
            self._armed_at = time.monotonic()
        self._armed = armed
        try:
            self._state_file.write_text(json.dumps({"armed": armed}))
        except OSError as exc:
            log.warning("Impossible d'enregistrer l'état : %s", exc)
        log.info("Surveillance %s", "ACTIVÉE" if armed else "désactivée")

    @property
    def recording(self) -> bool:
        return self._recording is not None

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="engine", daemon=True)
        self._thread.start()
        threading.Thread(target=self._cleanup_loop, name="cleanup", daemon=True).start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=10)
        self._finish_recording(sync=True)

    # -- frames for the web UI ---------------------------------------------

    def wait_frame(self, last_id: int, timeout: float = 5.0) -> int:
        """Block until a frame newer than `last_id` is available. Returns its id."""
        with self._cond:
            self._cond.wait_for(lambda: self._frame_id != last_id or not self._running, timeout)
            return self._frame_id

    def jpeg(self, quality: int | None = None) -> bytes | None:
        """JPEG of the latest frame (cached, shared between all viewers)."""
        with self._cond:
            frame, fid, boxes = self._frame, self._frame_id, list(self._boxes)
        if frame is None:
            return None
        with self._jpeg_lock:
            if self._jpeg_cache and self._jpeg_cache[0] == fid:
                return self._jpeg_cache[1]
            img = frame
            if boxes and self._armed:
                img = frame.copy()
                for x, y, w, h in boxes:
                    cv2.rectangle(img, (x, y), (x + w, y + h), (0, 0, 255), 2)
            q = quality or self.cfg.web.stream_quality
            ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
            if not ok:
                return None
            data = buf.tobytes()
            self._jpeg_cache = (fid, data)
            return data

    # -- main loop -----------------------------------------------------------

    def _loop(self) -> None:
        cam = self.cfg.camera
        source = None
        failures = 0
        last_ts = time.monotonic()
        while self._running:
            if source is None:
                source = open_source(cam)
                if source is None:
                    if self.camera_ok or failures == 0:
                        log.error("Caméra indisponible (%s), nouvelle tentative dans 5 s", cam.source)
                    self.camera_ok = False
                    failures += 1
                    time.sleep(5)
                    continue
                self.camera_ok = True
                failures = 0
                self.detector.reset()
                self._armed_at = time.monotonic()

            ok, frame = source.read()
            if not ok or frame is None:
                failures += 1
                if failures > 20:
                    log.warning("La caméra ne répond plus, réouverture…")
                    source.release()
                    source = None
                    self.camera_ok = False
                    self._finish_recording()
                else:
                    time.sleep(0.05)
                continue
            failures = 0

            now = time.monotonic()
            dt = now - last_ts
            last_ts = now
            if 0 < dt < 2:
                self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt)

            if cam.rotate:
                frame = rotate(frame, cam.rotate)
            wall = datetime.now()
            # Analyse BEFORE drawing the clock, otherwise the ticking digits look like motion.
            result = self.detector.update(frame) if self._armed else None
            if cam.timestamp_overlay:
                draw_timestamp(frame, wall.strftime("%d/%m/%Y %H:%M:%S"))

            self._process(frame, result, wall, now)

            with self._cond:
                self._frame = frame
                self._frame_id += 1
                self._cond.notify_all()

        if source is not None:
            source.release()

    def _process(self, frame, result: MotionResult | None, wall: datetime, now: float) -> None:
        rec_cfg = self.cfg.recording
        self._prebuffer.append((wall, frame))

        if result is None:  # disarmed
            self._boxes = []
            self.motion_ratio = 0.0
            self._finish_recording()
            return

        self.motion_ratio = result.ratio
        self._boxes = result.boxes
        if now - self._armed_at < self.cfg.motion.warmup_seconds:
            return

        if result.motion:
            new_event = self.last_motion is None or (
                (wall - self.last_motion).total_seconds() > rec_cfg.post_seconds
            )
            self.last_motion = wall
            if new_event:
                self._on_motion_start(frame, result.boxes, wall)
            elif self._recording is None and rec_cfg.enabled:
                # Motion still going on after a clip reached max_clip_seconds.
                self._start_recording(frame, frame, wall)

        rec = self._recording
        if rec is not None:
            rec.write(frame)
            rec.peak_ratio = max(rec.peak_ratio, result.ratio)
            idle = (wall - self.last_motion).total_seconds() if self.last_motion else 1e9
            too_long = (wall - rec.start).total_seconds() > rec_cfg.max_clip_seconds
            if idle > rec_cfg.post_seconds or too_long:
                self._finish_recording()

    def _on_motion_start(self, frame, boxes, wall: datetime) -> None:
        log.info("Mouvement détecté (%.1f %% de l'image)", self.motion_ratio * 100)
        annotated = frame.copy()
        for x, y, w, h in boxes:
            cv2.rectangle(annotated, (x, y), (x + w, y + h), (0, 0, 255), 3)

        clip_url = None
        if self.cfg.recording.enabled and self._recording is None:
            clip_url = self._start_recording(frame, annotated, wall)

        if self.notifier.enabled:
            snap = None
            ok, buf = cv2.imencode(".jpg", _downscale(annotated, 960), [cv2.IMWRITE_JPEG_QUALITY, 75])
            if ok:
                snap = buf.tobytes()
            self.notifier.motion(storage.now_label(wall), snap, clip_url)

    def _start_recording(self, frame, thumbnail, wall: datetime) -> str | None:
        buffered = list(self._prebuffer)
        start = buffered[0][0] if buffered else wall
        try:
            rec = Recording(self.recordings_dir, start, frame, self.fps, self.ffmpeg)
            rec.set_thumbnail(thumbnail)
            for _, f in buffered[:-1]:  # the current frame is written by the caller
                rec.write(f)
        except Exception as exc:  # noqa: BLE001
            log.error("Impossible de démarrer l'enregistrement : %s", exc)
            return None
        self._recording = rec
        return f"{self.cfg.web.public_url}/recordings?day={start:%Y-%m-%d}#c-{start:%H-%M-%S}"

    def _finish_recording(self, sync: bool = False) -> None:
        rec, self._recording = self._recording, None
        if rec is None:
            return
        end = datetime.now()
        if sync:
            rec.finish(end)
        else:
            # Closing ffmpeg can take a moment: never block the capture loop.
            threading.Thread(target=rec.finish, args=(end,), name="clip-finish", daemon=True).start()

    def _cleanup_loop(self) -> None:
        while self._running:
            try:
                storage.cleanup(
                    self.recordings_dir, self.cfg.recording.retention_days, self.cfg.recording.max_disk_gb
                )
            except Exception as exc:  # noqa: BLE001
                log.warning("Nettoyage impossible : %s", exc)
            for _ in range(3600):
                if not self._running:
                    return
                time.sleep(1)


def _downscale(frame, max_width: int):
    h, w = frame.shape[:2]
    if w <= max_width:
        return frame
    return cv2.resize(frame, (max_width, int(h * max_width / w)))
