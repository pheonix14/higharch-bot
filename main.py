"""Entry point, supervisor loop, and plug-and-play worker runner."""

import importlib
import subprocess
import sys
import time
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
_IGNORED_DIRS = frozenset({".git", "__pycache__", ".venv", "venv"})
_WATCH_SUFFIXES = frozenset({".py", ".env"})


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


def run_worker() -> None:
    """Load and execute all plugins in a single worker process."""
    if str(BASE_DIR) not in sys.path:
        sys.path.insert(0, str(BASE_DIR))

    logger = init_logger()
    logger.loading("Starting plug-and-play pipeline...")

    try:
        plugin_mod = importlib.import_module("plugin")
        manager = plugin_mod.PluginManager(BASE_DIR, logger)
        logger.loading("plugin.py loaded")
    except Exception as exc:
        logger.error(f"plugin.py unavailable ({exc}); nothing to run")
        return

    manager.run_all(core_modules=[("hengine", BASE_DIR / "hengine.py")])
    logger.done("All available modules processed")
    if hasattr(manager, "wait_for_services"):
        manager.wait_for_services()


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
