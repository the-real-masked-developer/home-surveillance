import pytest
from werkzeug.security import generate_password_hash

from homesurv.config import Config
from homesurv.engine import Engine
from homesurv.web import create_app


@pytest.fixture
def client(tmp_path):
    cfg = Config(base_dir=tmp_path)
    cfg.web.password_hash = generate_password_hash("secret-password")
    cfg.notify.ntfy.enabled = False
    app = create_app(Engine(cfg))
    return app.test_client()


def _login(client, pwd="secret-password"):
    return client.post("/login?next=/recordings", data={"username": "admin", "password": pwd})


def test_pages_require_login(client):
    assert client.get("/live").status_code == 302
    assert client.get("/stream.mjpg").status_code == 401
    assert client.get("/api/status").status_code == 401


def test_login_and_status(client):
    assert _login(client, "wrong").status_code == 200
    r = _login(client)
    assert r.status_code == 302 and r.headers["Location"].endswith("/recordings")
    assert client.get("/api/status").get_json()["armed"] is True


def test_open_redirect_blocked(client):
    r = client.post("/login?next=//evil.example", data={"username": "admin", "password": "secret-password"})
    assert r.headers["Location"].endswith("/live")


def test_arm_requires_csrf(client):
    _login(client)
    assert client.post("/api/arm", json={"armed": False}).status_code == 400
    client.get("/live")  # creates the CSRF token
    with client.session_transaction() as s:
        token = s["csrf"]
    r = client.post("/api/arm", json={"armed": False}, headers={"X-CSRF-Token": token})
    assert r.get_json() == {"armed": False}


def test_login_throttling(client):
    for _ in range(5):
        _login(client, "wrong")
    r = _login(client)  # even the right password is refused while locked out
    assert r.status_code == 200 and "Trop de tentatives" in r.get_data(as_text=True)
