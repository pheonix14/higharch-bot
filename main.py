"""Entry point, supervisor loop, and plug-and-play worker runner."""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib
import os
import subprocess
import sys
import threading
import time
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
_IGNORED_DIRS = frozenset({".git", "__pycache__", ".venv", "venv", ".worktrees", ".godmode", ".pytest_cache", ".ruff_cache"})
_WATCH_SUFFIXES = frozenset({".py", ".env"})
_INVITE_PERMISSIONS = 275146460224


class _FallbackLogger:
    """Minimal console logger used if log.py is unavailable."""

    def _log(self, level: str, message: str) -> None:
        print(f"[{level}] {message}", flush=True)

    def loading(self, message: str) -> None: self._log("LOADING", message)
    def processing(self, message: str) -> None: self._log("PROCESSING", message)
    def working(self, message: str) -> None: self._log("WORKING", message)
    def info(self, message: str) -> None: self._log("INFO", message)
    def warn(self, message: str) -> None: self._log("WARN", message)
    def error(self, message: str) -> None: self._log("ERROR", message)
    def done(self, message: str) -> None: self._log("DONE", message)


def init_logger():
    """Load log.py if available; otherwise fall back to _FallbackLogger."""
    try:
        log_mod = importlib.import_module("log")
        if hasattr(log_mod, "get_logger"):
            logger = log_mod.get_logger()
            logger.loading("log.py loaded")
            return logger
    except Exception as exc:
        print(f"[WARN] log.py unavailable ({exc}); using fallback logger", flush=True)
    return _FallbackLogger()


def snapshot_project(base_dir: Path) -> dict[str, tuple[int, int]]:
    """Capture mtime_ns and size for watched source, env, and asset files."""
    state: dict[str, tuple[int, int]] = {}
    if not base_dir.exists():
        return state
    for path in base_dir.rglob("*"):
        if not path.is_file() or any(part in _IGNORED_DIRS for part in path.parts):
            continue
        rel = path.relative_to(base_dir).as_posix()
        if path.name == ".env" or path.suffix in _WATCH_SUFFIXES or rel.startswith("assets/"):
            try:
                stat = path.stat()
                state[rel] = (stat.st_mtime_ns, stat.st_size)
            except OSError:
                continue
    return state


def diff_snapshots(old: dict[str, tuple[int, int]], new: dict[str, tuple[int, int]]) -> list[str]:
    """Return sorted relative paths of added, removed, or modified files."""
    changed = [k for k in old.keys() ^ new.keys()]
    changed.extend(k for k in old.keys() & new.keys() if old[k] != new[k])
    return sorted(changed)


def terminate_worker(proc: subprocess.Popen | None) -> None:
    """Gracefully stop a child worker process, killing only on timeout."""
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _format_change_summary(changed: list[str]) -> str:
    preview = ", ".join(changed[:3])
    if len(changed) > 3:
        return f"{preview} (+{len(changed) - 3} more)"
    return preview


def _wait_backoff_or_change(
    backoff: float,
    base_dir: Path,
    last_snap: dict[str, tuple[int, int]],
) -> tuple[dict[str, tuple[int, int]], bool]:
    """Sleep up to backoff seconds, returning early if watched files change."""
    slept = 0.0
    while slept < backoff:
        time.sleep(min(0.5, backoff - slept))
        slept += 0.5
        check_snap = snapshot_project(base_dir)
        if diff_snapshots(last_snap, check_snap):
            return check_snap, True
    return last_snap, False


def _resolve_client_id() -> str:
    try:
        cred_mod = importlib.import_module("cred")
        if hasattr(cred_mod, "get_client_id"):
            cid = cred_mod.get_client_id()
            if cid:
                return cid
    except Exception:
        pass
    explicit = (os.environ.get("DISCORD_CLIENT_ID") or "").strip()
    if explicit and explicit != "your_discord_client_id_here":
        return explicit
    token = (os.environ.get("DISCORD_TOKEN") or "").strip()
    if "." in token:
        prefix = token.split(".", 1)[0]
        try:
            padded = prefix + "=" * (-len(prefix) % 4)
            decoded = base64.b64decode(padded).decode("ascii").strip()
            if decoded.isdigit():
                return decoded
        except Exception:
            pass
    return ""


def log_invite_url(logger=None) -> str | None:
    """Print and return the bot OAuth2 invite URL in the terminal at startup."""
    client_id = _resolve_client_id()
    if not client_id:
        return None
    url = (
        f"https://discord.com/oauth2/authorize"
        f"?client_id={client_id}&permissions={_INVITE_PERMISSIONS}&scope=bot%20applications.commands"
    )
    if logger and hasattr(logger, "working"):
        logger.working(f"Invite Bot: {url}")
    else:
        print(f"[WORKING] Invite Bot: {url}", flush=True)
    return url


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"ok")

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return


def start_health_server_if_configured(logger=None) -> ThreadingHTTPServer | None:
    """Start a lightweight HTTP healthcheck server when PORT is set (e.g. Render Web Service)."""
    raw_port = (os.environ.get("PORT") or "").strip()
    if not raw_port or not raw_port.isdigit():
        return None
    server = ThreadingHTTPServer(("0.0.0.0", int(raw_port)), _HealthHandler)
    thread = threading.Thread(target=server.serve_forever, name="health-http", daemon=True)
    thread.start()
    if logger and hasattr(logger, "info"):
        logger.info(f"Health endpoint listening on 0.0.0.0:{server.server_address[1]}")
    return server


def run_worker() -> None:
    """Load and execute all plugins in a single worker process."""
    if str(BASE_DIR) not in sys.path:
        sys.path.insert(0, str(BASE_DIR))

    logger = init_logger()
    logger.loading("Starting plug-and-play pipeline...")
    log_invite_url(logger)
    health_server = start_health_server_if_configured(logger)

    try:
        plugin_mod = importlib.import_module("plugin")
        manager = plugin_mod.PluginManager(BASE_DIR, logger)
        logger.loading("plugin.py loaded")
    except Exception as exc:
        logger.error(f"plugin.py unavailable ({exc}); nothing to run")
        if health_server is not None:
            health_server.shutdown()
            health_server.server_close()
        return

    try:
        manager.run_all(core_modules=[("hengine", BASE_DIR / "hengine.py")])
        logger.done("All available modules processed")
        if hasattr(manager, "wait_for_services"):
            manager.wait_for_services()
    finally:
        if health_server is not None:
            health_server.shutdown()
            health_server.server_close()


def run_supervisor(
    base_dir: Path = BASE_DIR,
    script_path: Path | None = None,
    poll_interval: float = 1.5,
    max_cycles: int | None = None,
) -> None:
    """Supervise worker process with hot-reload on file changes and crash auto-restart."""
    if str(base_dir) not in sys.path:
        sys.path.insert(0, str(base_dir))

    logger = init_logger()
    target_script = script_path or Path(__file__).resolve()
    last_snap = snapshot_project(base_dir)
    backoff = 2.0
    cycles = 0

    def _spawn() -> subprocess.Popen:
        return subprocess.Popen([sys.executable, str(target_script), "--worker"])

    logger.loading("Supervisor started (auto-reload & crash recovery enabled)")
    log_invite_url(logger)
    proc = _spawn()
    started_at = time.monotonic()

    try:
        while max_cycles is None or cycles < max_cycles:
            cycles += 1
            time.sleep(poll_interval)

            new_snap = snapshot_project(base_dir)
            changed = diff_snapshots(last_snap, new_snap)
            if changed:
                last_snap = new_snap
                logger.loading(f"Update detected ({_format_change_summary(changed)}); restarting without manual stop...")
                terminate_worker(proc)
                backoff = 2.0
                proc = _spawn()
                started_at = time.monotonic()
                continue

            ret = proc.poll()
            if ret is None or ret == 0:
                continue

            if (time.monotonic() - started_at) > 60:
                backoff = 2.0
            logger.warn(f"Worker stopped unexpectedly (code {ret}); auto-restarting in {int(backoff)}s...")
            last_snap, file_changed = _wait_backoff_or_change(backoff, base_dir, last_snap)
            backoff = 2.0 if file_changed else min(backoff * 2, 30.0)
            proc = _spawn()
            started_at = time.monotonic()
    except KeyboardInterrupt:
        logger.info("Stopping supervisor and worker...")
    finally:
        terminate_worker(proc)


def main() -> None:
    if "--worker" in sys.argv:
        run_worker()
    else:
        run_supervisor()


if __name__ == "__main__":
    main()
