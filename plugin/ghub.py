def run(logger=None) -> None:
    """Entry point for ghub plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("ghub: initialized and running")
