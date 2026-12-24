import base64
from pathlib import Path
import urllib.request

import commands
import cred
import main as entrypoint


def test_cred_get_client_id_explicit_and_token_fallback(monkeypatch):
    monkeypatch.setenv("DISCORD_CLIENT_ID", "555666777")
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    assert cred.get_client_id() == "555666777"
    assert "client_id=555666777" in commands.build_invite_url()

    # Placeholder client ID falls back to decoding DISCORD_TOKEN prefix
    fake_id = "123456789012345678"
    prefix_b64 = base64.b64encode(fake_id.encode("ascii")).decode("ascii").rstrip("=")
    monkeypatch.setenv("DISCORD_CLIENT_ID", "your_discord_client_id_here")
    monkeypatch.setenv("DISCORD_TOKEN", f"{prefix_b64}.fake_part.fake_sig")
    assert cred.get_client_id() == fake_id
    url = commands.build_invite_url()
    assert f"client_id={fake_id}" in url
    assert "permissions=275146460224" in url


def test_main_prints_invite_url_and_optional_port_healthcheck(monkeypatch, capsys):
    fake_id = "223344556677889900"
    prefix_b64 = base64.b64encode(fake_id.encode("ascii")).decode("ascii").rstrip("=")
    monkeypatch.setenv("DISCORD_CLIENT_ID", "")
    monkeypatch.setenv("DISCORD_TOKEN", f"{prefix_b64}.x.y")

    logged = []

    class DummyLogger:
        def working(self, msg: str) -> None:
            logged.append(msg)

        def info(self, msg: str) -> None:
            logged.append(msg)

    url = entrypoint.log_invite_url(DummyLogger())
    assert url is not None and f"client_id={fake_id}" in url
    assert any(f"client_id={fake_id}" in line for line in logged)

    # When PORT is unset, no server starts
    monkeypatch.delenv("PORT", raising=False)
    assert entrypoint.start_health_server_if_configured() is None

    # When PORT is set (0 picks a free port), HTTP GET / returns 200
    monkeypatch.setenv("PORT", "0")
    srv = entrypoint.start_health_server_if_configured()
    assert srv is not None
    try:
        port = srv.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as resp:
            assert resp.status == 200
            assert b"ok" in resp.read().lower()
    finally:
        srv.shutdown()
        srv.server_close()


def test_dockerfile_and_dockerignore_present():
    root = Path(__file__).resolve().parent.parent
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (root / ".dockerignore").read_text(encoding="utf-8")

    assert "python:3.13" in dockerfile
    assert "fonts-dejavu-core" in dockerfile
    assert "requirements.txt" in dockerfile
    assert "PYTHONUNBUFFERED=1" in dockerfile
    assert "main.py" in dockerfile

    for pattern in (".env", "*.db", ".git", ".worktrees"):
        assert pattern in dockerignore
