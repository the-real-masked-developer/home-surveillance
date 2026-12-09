"""Keep the computer awake while surveillance is running."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys

log = logging.getLogger(__name__)


class SleepInhibitor:
    def __init__(self):
        self._proc = None

    def start(self) -> None:
        try:
            if sys.platform == "win32":
                import ctypes

                ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
                # Must be called from the thread that lives as long as the app (main thread).
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
                log.info("Mise en veille automatique désactivée (Windows)")
            elif sys.platform == "darwin" and shutil.which("caffeinate"):
                self._proc = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
                log.info("Mise en veille automatique désactivée (caffeinate)")
            elif shutil.which("systemd-inhibit"):
                self._proc = subprocess.Popen(
                    ["systemd-inhibit", "--what=idle:sleep", "--who=home-surveillance",
                     "--why=Vidéosurveillance active", "--mode=block", "sleep", "infinity"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                log.info("Mise en veille automatique désactivée (systemd-inhibit)")
        except Exception as exc:  # noqa: BLE001
            log.warning("Impossible d'empêcher la mise en veille : %s", exc)

    def stop(self) -> None:
        if sys.platform == "win32":
            try:
                import ctypes

                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            except Exception:  # noqa: BLE001
                pass
        if self._proc:
            self._proc.terminate()
            self._proc = None
