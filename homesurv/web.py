"""Web interface: login, live MJPEG stream, recordings, arm/disarm."""

from __future__ import annotations

import hmac
import logging
import secrets
import threading
import time
from datetime import timedelta
from functools import wraps

from flask import (
    Flask, Response, abort, jsonify, redirect, render_template, request, send_from_directory,
    session, url_for,
)
from werkzeug.security import check_password_hash

from . import storage
from .engine import Engine

log = logging.getLogger(__name__)

_MAX_FAILURES = 5
_LOCKOUT_SECONDS = 300


class _LoginThrottle:
    def __init__(self):
        self._lock = threading.Lock()
        self._fails: dict[str, list[float]] = {}

    def blocked(self, ip: str) -> bool:
        with self._lock:
            recent = [t for t in self._fails.get(ip, []) if time.time() - t < _LOCKOUT_SECONDS]
            self._fails[ip] = recent
            return len(recent) >= _MAX_FAILURES

    def fail(self, ip: str) -> None:
        with self._lock:
            self._fails.setdefault(ip, []).append(time.time())

    def reset(self, ip: str) -> None:
        with self._lock:
            self._fails.pop(ip, None)


def _secret_key(engine: Engine) -> bytes:
    path = engine.cfg.data_dir / "secret.key"
    if path.exists():
        return path.read_bytes()
    key = secrets.token_bytes(32)
    path.write_bytes(key)
    return key


def create_app(engine: Engine) -> Flask:
    cfg = engine.cfg
    app = Flask(__name__)
    app.secret_key = _secret_key(engine)
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cfg.web.public_url.startswith("https://"),
        PERMANENT_SESSION_LIFETIME=timedelta(days=90),
    )
    throttle = _LoginThrottle()
    rec_root = engine.recordings_dir

    def login_required(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not session.get("user"):
                if request.path.startswith("/api/") or request.path.endswith((".mjpg", ".jpg")):
                    abort(401)
                return redirect(url_for("login", next=request.full_path))
            return view(*args, **kwargs)

        return wrapper

    def csrf_ok() -> bool:
        token = request.headers.get("X-CSRF-Token") or request.form.get("csrf")
        return bool(token) and hmac.compare_digest(token, session.get("csrf", ""))

    @app.context_processor
    def inject():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(24)
        return {"engine": engine, "csrf": session["csrf"]}

    @app.after_request
    def headers(resp):
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp

    # -- auth -----------------------------------------------------------------

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            ip = request.remote_addr or "?"
            if throttle.blocked(ip):
                error = "Trop de tentatives. Réessayez dans quelques minutes."
            else:
                user = request.form.get("username", "")
                pwd = request.form.get("password", "")
                valid = (
                    bool(cfg.web.password_hash)
                    and hmac.compare_digest(user, cfg.web.username)
                    and check_password_hash(cfg.web.password_hash, pwd)
                )
                if valid:
                    throttle.reset(ip)
                    session.clear()
                    session.permanent = True
                    session["user"] = user
                    session["csrf"] = secrets.token_urlsafe(24)
                    nxt = request.args.get("next", "")
                    if not nxt.startswith("/") or nxt.startswith("//"):
                        nxt = url_for("live")
                    return redirect(nxt)
                throttle.fail(ip)
                log.warning("Échec de connexion depuis %s", ip)
                error = "Identifiant ou mot de passe incorrect."
        return render_template("login.html", error=error,
                               no_password=not cfg.web.password_hash)

    @app.post("/logout")
    def logout():
        if csrf_ok():
            session.clear()
        return redirect(url_for("login"))

    # -- pages ---------------------------------------------------------------

    @app.get("/")
    @login_required
    def index():
        return redirect(url_for("live"))

    @app.get("/live")
    @login_required
    def live():
        return render_template("live.html")

    @app.get("/recordings")
    @login_required
    def recordings():
        days = storage.list_days(rec_root)
        day = request.args.get("day") or (days[0][0] if days else "")
        clips = storage.list_clips(rec_root, day) if storage.is_valid_day(day) else []
        usage = storage.disk_usage(rec_root)
        return render_template("recordings.html", days=days, day=day, clips=clips, usage=usage)

    @app.get("/media/<day>/<filename>")
    @login_required
    def media(day: str, filename: str):
        stem, _, ext = filename.rpartition(".")
        if not (storage.is_valid_day(day) and storage.is_valid_stem(stem) and ext in ("mp4", "jpg")):
            abort(404)
        # send_from_directory supports HTTP Range requests, required by Safari for <video>.
        return send_from_directory(rec_root / day, filename, conditional=True,
                                   as_attachment=request.args.get("download") == "1")

    @app.post("/recordings/<day>/<stem>/delete")
    @login_required
    def delete_recording(day: str, stem: str):
        if not csrf_ok():
            abort(400)
        storage.delete_clip(rec_root, day, stem)
        return redirect(url_for("recordings", day=day))

    # -- stream --------------------------------------------------------------

    @app.get("/stream.mjpg")
    @login_required
    def stream():
        interval = 1.0 / max(1, cfg.web.stream_fps)

        def gen():
            last_id = 0
            next_t = 0.0
            while True:
                last_id = engine.wait_frame(last_id, timeout=5)
                now = time.monotonic()
                if now < next_t:
                    time.sleep(next_t - now)
                next_t = time.monotonic() + interval
                data = engine.jpeg()
                if data is None:
                    continue
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                       + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")

        resp = Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/snapshot.jpg")
    @login_required
    def snapshot():
        data = engine.jpeg(quality=90)
        if data is None:
            abort(503)
        resp = Response(data, mimetype="image/jpeg")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    # -- API -----------------------------------------------------------------

    @app.get("/api/status")
    @login_required
    def api_status():
        return jsonify(
            armed=engine.armed,
            camera_ok=engine.camera_ok,
            recording=engine.recording,
            fps=round(engine.fps, 1),
            motion=round(engine.motion_ratio * 100, 2),
            last_motion=engine.last_motion.strftime("%d/%m %H:%M:%S") if engine.last_motion else None,
            notifications=engine.notifier.enabled,
        )

    @app.post("/api/arm")
    @login_required
    def api_arm():
        if not csrf_ok():
            abort(400)
        engine.set_armed(bool((request.get_json(silent=True) or {}).get("armed", True)))
        return jsonify(armed=engine.armed)

    @app.post("/api/test-notification")
    @login_required
    def api_test_notification():
        if not csrf_ok():
            abort(400)
        if not engine.notifier.enabled:
            return jsonify(ok=False, error="Aucune notification configurée"), 400
        engine.notifier.motion("(test) " + storage.now_label(), engine.jpeg(), force=True)
        return jsonify(ok=True)

    @app.get("/manifest.webmanifest")
    def manifest():
        return send_from_directory(app.static_folder, "manifest.webmanifest",
                                   mimetype="application/manifest+json")

    @app.template_filter("filesize")
    def filesize(n: int) -> str:
        for unit in ("o", "Ko", "Mo", "Go"):
            if n < 1024 or unit == "Go":
                return f"{n:.0f} {unit}" if unit == "o" else f"{n:.1f} {unit}"
            n /= 1024
        return str(n)

    return app
