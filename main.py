import importlib
import sys
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


class _FallbackLogger:
    """Used if log.py is missing or fails to load."""

    def _log(self, level: str, message: str) -> None:
        print(f"[{level}] {message}", flush=True)

    def loading(self, message: str) -> None:
        self._log("LOADING", message)

    def processing(self, message: str) -> None:
        self._log("PROCESSING", message)

    def working(self, message: str) -> None:
        self._log("WORKING", message)

    def info(self, message: str) -> None:
        self._log("INFO", message)

    def warn(self, message: str) -> None:
        self._log("WARN", message)

    def error(self, message: str) -> None:
        self._log("ERROR", message)

    def done(self, message: str) -> None:
        self._log("DONE", message)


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


def main() -> None:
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

    core_modules = [
        ("hengine", BASE_DIR / "hengine.py"),
    ]
    manager.run_all(core_modules=core_modules)
    logger.done("All available modules processed")
    if hasattr(manager, "wait_for_services"):
        manager.wait_for_services()


if __name__ == "__main__":
    main()
