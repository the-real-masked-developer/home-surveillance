"""Configuration loading (config.toml) with sane defaults."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any


@dataclass
class CameraConfig:
    # Webcam index (0 = built-in webcam), a video file path, an RTSP/HTTP URL,
    # or "test" for a synthetic source (useful to try the app without a webcam).
    source: Any = 0
    # "auto", "dshow" / "msmf" (Windows), "avfoundation" (macOS), "v4l2" (Linux)
    backend: str = "auto"
    width: int = 1280
    height: int = 720
    fps: int = 15
    rotate: int = 0  # 0, 90, 180 or 270
    timestamp_overlay: bool = True


@dataclass
class MotionConfig:
    # Pixel intensity difference considered as "changed" (0-255). Lower = more sensitive.
    threshold: int = 25
    # Minimum fraction of the image that must change to count as motion (0.005 = 0.5 %).
    min_area: float = 0.005
    # If more than this fraction changes at once, it is treated as a lighting change
    # (lamp switched on, sun through clouds...) and ignored.
    max_area: float = 0.85
    # Number of consecutive frames with motion required before triggering.
    min_frames: int = 3
    # Seconds ignored after startup while the camera adjusts its exposure.
    warmup_seconds: float = 5.0


@dataclass
class RecordingConfig:
    enabled: bool = True
    directory: str = "recordings"
    pre_seconds: float = 3.0      # seconds kept BEFORE motion starts
    post_seconds: float = 8.0     # keep recording this long after the last motion
    max_clip_seconds: float = 300.0
    retention_days: int = 14      # clips older than this are deleted (0 = keep forever)
    max_disk_gb: float = 20.0     # oldest clips deleted above this size (0 = unlimited)


@dataclass
class NtfyConfig:
    enabled: bool = True
    server: str = "https://ntfy.sh"
    topic: str = ""
    token: str = ""               # optional access token (protected topics / self-hosted)
    attach_snapshot: bool = True  # send a picture of the motion with the notification
    priority: int = 4             # 1..5 (5 = urgent)


@dataclass
class TelegramConfig:
    enabled: bool = False
    bot_token: str = ""
    chat_id: str = ""


@dataclass
class NotifyConfig:
    # Minimum delay between two notifications, in seconds.
    cooldown_seconds: float = 60.0
    ntfy: NtfyConfig = field(default_factory=NtfyConfig)
    telegram: TelegramConfig = field(default_factory=TelegramConfig)


@dataclass
class WebConfig:
    host: str = "0.0.0.0"
    port: int = 8000
    # URL used from your phone to reach this computer (e.g. Tailscale address).
    # It is the link opened when you tap a notification.
    public_url: str = "http://localhost:8000"
    username: str = "admin"
    # Generate it with:  python -m homesurv hash-password
    password_hash: str = ""
    stream_fps: int = 10
    stream_quality: int = 70


@dataclass
class SystemConfig:
    # Prevent the computer from going to sleep while the app runs.
    prevent_sleep: bool = True
    # Start in armed mode (motion detection + recording + notifications).
    armed_on_start: bool = True
    data_dir: str = "data"


@dataclass
class Config:
    camera: CameraConfig = field(default_factory=CameraConfig)
    motion: MotionConfig = field(default_factory=MotionConfig)
    recording: RecordingConfig = field(default_factory=RecordingConfig)
    notify: NotifyConfig = field(default_factory=NotifyConfig)
    web: WebConfig = field(default_factory=WebConfig)
    system: SystemConfig = field(default_factory=SystemConfig)
    base_dir: Path = field(default_factory=Path.cwd)

    def path(self, value: str) -> Path:
        """Resolve a (possibly relative) path against the config file directory."""
        p = Path(value).expanduser()
        return p if p.is_absolute() else (self.base_dir / p)

    @property
    def recordings_dir(self) -> Path:
        return self.path(self.recording.directory)

    @property
    def data_dir(self) -> Path:
        return self.path(self.system.data_dir)


def _merge(obj: Any, values: dict, prefix: str = "") -> None:
    known = {f.name: f for f in fields(obj)}
    for key, value in values.items():
        if key not in known:
            raise ValueError(f"Option inconnue dans la configuration : {prefix}{key}")
        current = getattr(obj, key)
        if is_dataclass(current):
            if not isinstance(value, dict):
                raise ValueError(f"[{prefix}{key}] doit être une section")
            _merge(current, value, prefix=f"{prefix}{key}.")
        else:
            setattr(obj, key, value)


def load_config(path: str | Path | None) -> Config:
    cfg = Config()
    if path is None:
        return cfg
    path = Path(path).expanduser().resolve()
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    _merge(cfg, data)
    cfg.base_dir = path.parent
    cfg.web.public_url = cfg.web.public_url.rstrip("/")
    return cfg
