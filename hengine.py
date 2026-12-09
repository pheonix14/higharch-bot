def run(logger=None) -> None:
    """Entry point for hengine plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("hengine: initialized and running")
