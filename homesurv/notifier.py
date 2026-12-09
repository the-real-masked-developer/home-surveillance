"""Push notifications to the phone (ntfy app on iPhone, or Telegram)."""

from __future__ import annotations

import base64
import logging
import threading
import time

import requests

from .config import NotifyConfig

log = logging.getLogger(__name__)


def rfc2047(text: str) -> str:
    """HTTP headers are latin-1 only: encode UTF-8 text (accents, emoji) for ntfy."""
    try:
        text.encode("ascii")
        return text
    except UnicodeEncodeError:
        return "=?UTF-8?B?" + base64.b64encode(text.encode("utf-8")).decode("ascii") + "?="


class Notifier:
    def __init__(self, cfg: NotifyConfig, public_url: str):
        self.cfg = cfg
        self.public_url = public_url.rstrip("/")
        self._last_sent = 0.0
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return (self.cfg.ntfy.enabled and bool(self.cfg.ntfy.topic)) or (
            self.cfg.telegram.enabled and bool(self.cfg.telegram.bot_token)
        )

    def motion(self, when_text: str, snapshot_jpeg: bytes | None, clip_url: str | None = None,
               force: bool = False) -> bool:
        """Send a motion alert unless one was sent less than `cooldown_seconds` ago.

        The HTTP calls run in a background thread so video capture never blocks.
        """
        with self._lock:
            now = time.monotonic()
            if not force and now - self._last_sent < self.cfg.cooldown_seconds:
                return False
            self._last_sent = now
        threading.Thread(
            target=self._send_all,
            args=(when_text, snapshot_jpeg, clip_url),
            name="notifier",
            daemon=True,
        ).start()
        return True

    # -- channels ---------------------------------------------------------

    def _send_all(self, when_text: str, snapshot: bytes | None, clip_url: str | None) -> None:
        title = "🚨 Mouvement détecté"
        message = f"Mouvement détecté à {when_text}. Touchez pour voir le direct."
        live_url = f"{self.public_url}/live"
        if self.cfg.ntfy.enabled and self.cfg.ntfy.topic:
            self._safe(self.send_ntfy, title, message, live_url, snapshot, clip_url)
        if self.cfg.telegram.enabled and self.cfg.telegram.bot_token:
            self._safe(self.send_telegram, title, message, live_url, snapshot, clip_url)

    @staticmethod
    def _safe(fn, *args) -> None:
        for attempt in range(3):
            try:
                fn(*args)
                return
            except Exception as exc:  # noqa: BLE001 - network errors must never crash capture
                log.warning("Notification échouée (%s), essai %d/3 : %s", fn.__name__, attempt + 1, exc)
                time.sleep(2 * (attempt + 1))

    def send_ntfy(self, title: str, message: str, live_url: str,
                  snapshot: bytes | None, clip_url: str | None) -> None:
        c = self.cfg.ntfy
        actions = [f"view, Direct, {live_url}"]
        actions.append(f"view, Enregistrements, {clip_url or self.public_url + '/recordings'}")
        headers = {
            "Title": rfc2047(title),
            "Priority": str(c.priority),
            "Tags": "rotating_light,video_camera",
            "Click": live_url,
            "Actions": rfc2047("; ".join(actions)),
        }
        if c.token:
            headers["Authorization"] = f"Bearer {c.token}"
        url = f"{c.server.rstrip('/')}/{c.topic}"
        if snapshot and c.attach_snapshot:
            headers["Message"] = rfc2047(message)
            headers["Filename"] = "mouvement.jpg"
            resp = requests.put(url, data=snapshot, headers=headers, timeout=20)
        else:
            resp = requests.post(url, data=message.encode("utf-8"), headers=headers, timeout=20)
        resp.raise_for_status()
        log.info("Notification ntfy envoyée")

    def send_telegram(self, title: str, message: str, live_url: str,
                      snapshot: bytes | None, clip_url: str | None) -> None:
        t = self.cfg.telegram
        api = f"https://api.telegram.org/bot{t.bot_token}"
        # Link in the text rather than a button: Telegram rejects button URLs that are not
        # public domains (e.g. a Tailscale machine name).
        text = f"{title}\n{message}\n\n📹 Direct : {live_url}"
        if clip_url:
            text += f"\n🎞️ Clip : {clip_url}"
        if snapshot:
            resp = requests.post(
                f"{api}/sendPhoto",
                data={"chat_id": t.chat_id, "caption": text},
                files={"photo": ("mouvement.jpg", snapshot, "image/jpeg")},
                timeout=20,
            )
        else:
            resp = requests.post(
                f"{api}/sendMessage",
                data={"chat_id": t.chat_id, "text": text, "disable_web_page_preview": "true"},
                timeout=20,
            )
        resp.raise_for_status()
        log.info("Notification Telegram envoyée")

