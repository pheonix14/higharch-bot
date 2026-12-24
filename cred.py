import base64
import os
from pathlib import Path


_ENV_PATH = Path(__file__).resolve().parent / ".env"
_PLACEHOLDERS = frozenset({"", "your_discord_client_id_here", "your_discord_bot_token_here"})


def _load_env() -> None:
    if not _ENV_PATH.exists():
        return
    for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_env()


def get_cred(key: str, default: str | None = None) -> str | None:
    """Read a credential or config value from .env or environment variables."""
    return os.environ.get(key, default)


def get_client_id() -> str:
    """Return DISCORD_CLIENT_ID, deriving it from DISCORD_TOKEN if unset."""
    explicit = (os.environ.get("DISCORD_CLIENT_ID") or "").strip()
    if explicit and explicit not in _PLACEHOLDERS:
        return explicit

    token = (os.environ.get("DISCORD_TOKEN") or "").strip()
    if not token or token in _PLACEHOLDERS or "." not in token:
        return ""
    prefix = token.split(".", 1)[0]
    try:
        padded = prefix + "=" * (-len(prefix) % 4)
        decoded = base64.b64decode(padded).decode("ascii").strip()
        return decoded if decoded.isdigit() else ""
    except Exception:
        return ""


def run(logger=None) -> None:
    """Entry point for cred plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("cred: ready (loaded .env and environment)")
