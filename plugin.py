import importlib.util
import sys
import threading
from pathlib import Path


class PluginManager:
    """Plug-and-play manager for core modules and sector/ plugins."""

    def __init__(self, base_dir: Path, logger) -> None:
        self.base_dir = Path(base_dir)
        self.sector_dir = self.base_dir / "sector"
        self.plugin_dir = self.base_dir / "plugin"
        if str(self.plugin_dir) not in sys.path:
            sys.path.insert(0, str(self.plugin_dir))
        self.logger = logger
        self.loaded: dict[str, object] = {}
        self.service_threads: list[threading.Thread] = []

    def discover_plugins_in(self, directory: Path) -> list[Path]:
        if not directory.exists() or not directory.is_dir():
            return []
        return sorted(
            p for p in directory.glob("*.py")
            if not p.name.startswith("_")
        )

    def load_module(self, name: str, file_path: Path) -> object | None:
        if not file_path.exists():
            self.logger.warn(f"Skipping '{name}': file not found")
            return None

        self.logger.loading(f"Loading '{name}' from {file_path.name}")
        try:
            spec = importlib.util.spec_from_file_location(name, str(file_path))
            if spec is None or spec.loader is None:
                self.logger.warn(f"Skipping '{name}': unable to create module spec")
                return None

            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            self.loaded[name] = module
            return module
        except Exception as exc:
            self.logger.error(f"Failed loading '{name}': {exc}")
            return None

    def run_module(self, name: str, module: object) -> bool:
        self.logger.processing(f"Processing '{name}'")
        try:
            result = None
            if hasattr(module, "run") and callable(module.run):
                result = module.run(logger=self.logger)
            elif hasattr(module, "main") and callable(module.main):
                result = module.main()
            else:
                self.logger.working(f"'{name}' loaded (no run()/main() entry point)")

            if isinstance(result, threading.Thread):
                self.service_threads.append(result)
            elif hasattr(module, "get_service_thread") and callable(module.get_service_thread):
                thread = module.get_service_thread()
                if isinstance(thread, threading.Thread) and thread not in self.service_threads:
                    self.service_threads.append(thread)
            return True
        except Exception as exc:
            self.logger.error(f"Error running '{name}': {exc}")
            return False

    def run_file(self, name: str, file_path: Path) -> bool:
        module = self.load_module(name, file_path)
        if module is None:
            return False
        return self.run_module(name, module)

    def run_all(self, core_modules: list[tuple[str, Path]] | None = None) -> None:
        for name, path in (core_modules or []):
            self.run_file(name, path)

        for folder_name, directory in [("plugin", self.plugin_dir), ("sector", self.sector_dir)]:
            plugins = self.discover_plugins_in(directory)
            if plugins:
                self.logger.processing(f"Found {len(plugins)} plugin(s) in {folder_name}/")
                for plugin_path in plugins:
                    self.run_file(f"{folder_name}.{plugin_path.stem}", plugin_path)
            else:
                self.logger.info(f"No plugins found in {folder_name}/")

    def list_loaded(self) -> list[str]:
        return list(self.loaded.keys())

    def wait_for_services(self) -> None:
        if not self.service_threads:
            return
        try:
            while any(t.is_alive() for t in self.service_threads):
                for t in self.service_threads:
                    if t.is_alive():
                        t.join(timeout=0.5)
        except KeyboardInterrupt:
            self.logger.info("Shutting down services...")
