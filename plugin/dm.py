import discord


async def send_dm(discord_user, content: str | None = None, embed=None, file=None, logger=None) -> bool:
    """Safely send a Direct Message to a Discord user."""
    if discord_user is None:
        return False
    try:
        kwargs = {"content": content, "embed": embed}
        if file is not None:
            kwargs["file"] = file
        await discord_user.send(**kwargs)
        if logger:
            logger.working(f"dm: delivered direct message to {discord_user.id}")
        return True
    except (discord.Forbidden, discord.HTTPException) as exc:
        if logger:
            logger.warn(f"dm: unable to DM user {discord_user.id}: {exc}")
        return False


def run(logger=None) -> None:
    """Entry point for dm manager plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("dm: direct message manager ready")
