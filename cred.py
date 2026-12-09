import os
from pathlib import Path


_ENV_PATH = Path(__file__).resolve().parent / ".env"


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


def run(logger=None) -> None:
    """Entry point for cred plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("cred: ready (loaded .env and environment)")
