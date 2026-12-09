"""Listing and cleanup of recorded clips (recordings/YYYY-MM-DD/HH-MM-SS.mp4)."""

from __future__ import annotations

import json
import logging
import re
import shutil
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLIP_RE = re.compile(r"^\d{2}-\d{2}-\d{2}$")


@dataclass
class Clip:
    day: str
    stem: str
    video: Path
    thumb: Path | None
    duration: float | None
    size: int

    @property
    def time_label(self) -> str:
        return self.stem.replace("-", ":")


def is_valid_day(day: str) -> bool:
    if not DAY_RE.match(day or ""):
        return False
    try:
        date.fromisoformat(day)
        return True
    except ValueError:
        return False


def is_valid_stem(stem: str) -> bool:
    return bool(CLIP_RE.match(stem or ""))


def list_days(root: Path) -> list[tuple[str, int]]:
    """Return [(day, number_of_clips)] most recent first."""
    if not root.exists():
        return []
    days = []
    for d in root.iterdir():
        if d.is_dir() and is_valid_day(d.name):
            n = sum(1 for _ in d.glob("*.mp4"))
            if n:
                days.append((d.name, n))
    return sorted(days, reverse=True)


def list_clips(root: Path, day: str) -> list[Clip]:
    if not is_valid_day(day):
        return []
    d = root / day
    clips = []
    for video in sorted(d.glob("*.mp4"), reverse=True):
        stem = video.stem
        if not is_valid_stem(stem):
            continue
        thumb = d / f"{stem}.jpg"
        duration = None
        meta = d / f"{stem}.json"
        if meta.exists():
            try:
                duration = json.loads(meta.read_text(encoding="utf-8")).get("duration")
            except (OSError, ValueError):
                pass
        clips.append(
            Clip(day, stem, video, thumb if thumb.exists() else None, duration, video.stat().st_size)
        )
    return clips


def delete_clip(root: Path, day: str, stem: str) -> bool:
    if not (is_valid_day(day) and is_valid_stem(stem)):
        return False
    d = root / day
    removed = False
    for ext in (".mp4", ".jpg", ".json"):
        f = d / f"{stem}{ext}"
        if f.exists():
            f.unlink()
            removed = True
    if d.exists() and not any(d.iterdir()):
        d.rmdir()
    return removed


def _all_clips_oldest_first(root: Path) -> list[Path]:
    vids = [v for v in root.glob("*/*.mp4") if is_valid_day(v.parent.name) and is_valid_stem(v.stem)]
    return sorted(vids, key=lambda p: (p.parent.name, p.stem))


def disk_usage(root: Path) -> int:
    if not root.exists():
        return 0
    return sum(f.stat().st_size for f in root.glob("*/*") if f.is_file())


def cleanup(root: Path, retention_days: int, max_disk_gb: float, today: date | None = None) -> int:
    """Delete old clips. Returns the number of clips removed."""
    if not root.exists():
        return 0
    removed = 0
    today = today or date.today()

    if retention_days > 0:
        limit = today - timedelta(days=retention_days)
        for d in root.iterdir():
            if d.is_dir() and is_valid_day(d.name) and date.fromisoformat(d.name) < limit:
                removed += sum(1 for _ in d.glob("*.mp4"))
                shutil.rmtree(d, ignore_errors=True)

    if max_disk_gb > 0:
        budget = int(max_disk_gb * 1024**3)
        usage = disk_usage(root)
        for video in _all_clips_oldest_first(root):
            if usage <= budget:
                break
            size = sum(
                (video.parent / f"{video.stem}{ext}").stat().st_size
                for ext in (".mp4", ".jpg", ".json")
                if (video.parent / f"{video.stem}{ext}").exists()
            )
            delete_clip(root, video.parent.name, video.stem)
            usage -= size
            removed += 1

    if removed:
        log.info("Nettoyage : %d enregistrement(s) supprimé(s)", removed)
    return removed


def now_label(dt: datetime | None = None) -> str:
    dt = dt or datetime.now()
    return dt.strftime("%d/%m/%Y %H:%M:%S")
