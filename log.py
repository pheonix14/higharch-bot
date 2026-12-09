from datetime import datetime


class TerminalLogger:
    """Simple terminal logger for loading, processing, and working states."""

    def _log(self, level: str, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] [{level}] {message}", flush=True)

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


def get_logger() -> TerminalLogger:
    return TerminalLogger()
