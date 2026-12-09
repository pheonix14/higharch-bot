def run(logger=None) -> None:
    """Entry point for glab plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("glab: initialized and running")
