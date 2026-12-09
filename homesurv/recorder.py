"""Motion clip recording to H.264 MP4 (playable in Safari on iPhone)."""

from __future__ import annotations

import json
import logging
import queue
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

import cv2

log = logging.getLogger(__name__)


def find_ffmpeg() -> str | None:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - optional dependency
        return shutil.which("ffmpeg")


class ClipWriter:
    """Writes frames to an MP4 file from a background thread."""

    def __init__(self, path: Path, width: int, height: int, fps: float, ffmpeg: str | None):
        self.path = path
        self.tmp_path = path.with_suffix(".mp4.part")
        self._queue: queue.Queue = queue.Queue(maxsize=int(fps * 10) + 30)
        self._proc = None
        self._cv_writer = None
        self.frames = 0
        self.dropped = 0

        fps = max(1.0, min(fps, 60.0))
        if ffmpeg:
            cmd = [
                ffmpeg, "-y", "-loglevel", "error",
                "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}",
                "-r", f"{fps:.3f}", "-i", "-",
                "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                "-f", "mp4", str(self.tmp_path),
            ]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags
            )
        else:
            log.warning("ffmpeg introuvable : enregistrement via OpenCV (lecture iPhone non garantie)")
            for fourcc in ("avc1", "mp4v"):
                w = cv2.VideoWriter(str(self.tmp_path), cv2.VideoWriter_fourcc(*fourcc), fps, (width, height))
                if w.isOpened():
                    self._cv_writer = w
                    break
            if self._cv_writer is None:
                raise RuntimeError("Impossible de créer un fichier vidéo")

        self._thread = threading.Thread(target=self._run, name="clip-writer", daemon=True)
        self._thread.start()

    def write(self, frame) -> None:
        try:
            self._queue.put_nowait(frame)
        except queue.Full:
            self.dropped += 1

    def _run(self) -> None:
        while True:
            frame = self._queue.get()
            if frame is None:
                break
            try:
                if self._proc:
                    self._proc.stdin.write(frame.tobytes())
                else:
                    self._cv_writer.write(frame)
                self.frames += 1
            except (BrokenPipeError, OSError) as exc:
                log.error("Erreur d'écriture vidéo : %s", exc)
                break

    def close(self) -> bool:
        self._queue.put(None)
        self._thread.join(timeout=30)
        ok = True
        if self._proc:
            try:
                self._proc.stdin.close()
            except OSError:
                pass
            try:
                _, err = self._proc.communicate(timeout=60)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                err = b"timeout"
            if self._proc.returncode != 0:
                ok = False
                log.error("ffmpeg a échoué : %s", (err or b"").decode(errors="replace").strip())
        elif self._cv_writer:
            self._cv_writer.release()
        if ok and self.tmp_path.exists() and self.frames > 0:
            self.tmp_path.replace(self.path)
            return True
        self.tmp_path.unlink(missing_ok=True)
        return False


class Recording:
    """One motion event: a clip, a thumbnail and a small JSON sidecar."""

    def __init__(self, root: Path, start: datetime, first_frame, fps: float, ffmpeg: str | None):
        day_dir = root / start.strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)
        stem = start.strftime("%H-%M-%S")
        self.start = start
        self.video_path = day_dir / f"{stem}.mp4"
        self.thumb_path = day_dir / f"{stem}.jpg"
        self.meta_path = day_dir / f"{stem}.json"
        self.peak_ratio = 0.0
        h, w = first_frame.shape[:2]
        self.writer = ClipWriter(self.video_path, w, h, fps, ffmpeg)

    def set_thumbnail(self, frame) -> None:
        cv2.imwrite(str(self.thumb_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 80])

    def write(self, frame) -> None:
        self.writer.write(frame)

    def finish(self, end: datetime) -> None:
        ok = self.writer.close()
        if not ok:
            log.error("Enregistrement perdu : %s", self.video_path)
            self.thumb_path.unlink(missing_ok=True)
            return
        meta = {
            "start": self.start.isoformat(timespec="seconds"),
            "end": end.isoformat(timespec="seconds"),
            "duration": round((end - self.start).total_seconds(), 1),
            "frames": self.writer.frames,
            "dropped_frames": self.writer.dropped,
            "peak_motion": round(self.peak_ratio, 4),
        }
        self.meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        log.info("Enregistrement terminé : %s (%.0f s)", self.video_path.name, meta["duration"])
