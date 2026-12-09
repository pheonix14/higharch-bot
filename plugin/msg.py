try:
    import db
except ImportError:
    db = None

try:
    import dm
except ImportError:
    dm = None


async def send_update(user_record: dict | None, message, content: str, logger=None) -> str:
    """Deliver congratulations/update messages honoring mute and DM preferences."""
    if user_record and user_record.get("updates_muted"):
        if logger:
            logger.info(f"msg: update muted for {user_record.get('unique_id', message.author.id)}")
        return "muted"

    if user_record and user_record.get("dm_mode"):
        if dm is not None and await dm.send_dm(message.author, content=content, logger=logger):
            return "dm"
        await message.reply(f"(DM unavailable; sent here instead)\n{content}")
        return "server_fallback"

    await message.reply(content)
    return "server"


async def _require_registered(message, bot_mention: str = "@bot") -> dict | None:
    if db is None:
        await message.reply("Storage plugin (`db.py`) is unavailable.")
        return None
    user = db.get_user(str(message.author.id))
    if not user:
        await message.reply(f"You are not registered yet. Use {bot_mention} `register` first.")
        return None
    return user


async def handle_mute(message, muted: bool, bot_mention: str = "@bot", logger=None) -> None:
    user = await _require_registered(message, bot_mention=bot_mention)
    if not user:
        return

    db.set_updates_muted(str(message.author.id), muted)
    state = "muted" if muted else "unmuted"
    if logger:
        logger.working(f"msg: {user['unique_id']} updates {state}")
    await message.reply(
        f"Updates (such as congratulations) are now **{state}** for `{user['unique_id']}`."
    )


async def handle_dm_mode(message, dm_enabled: bool, bot_mention: str = "@bot", logger=None) -> None:
    user = await _require_registered(message, bot_mention=bot_mention)
    if not user:
        return

    db.set_dm_mode(str(message.author.id), dm_enabled)
    target = "DM" if dm_enabled else "server channel"
    if logger:
        logger.working(f"msg: {user['unique_id']} delivery wired to {target}")

    if dm_enabled and dm is not None:
        sent = await dm.send_dm(
            message.author,
            content=f"Updates for `{user['unique_id']}` are now wired to your DMs.",
            logger=logger,
        )
        if sent:
            await message.reply(f"Updates are now wired to **DM** for `{user['unique_id']}`.")
        else:
            await message.reply(
                f"Updates set to **DM** for `{user['unique_id']}`, but I could not DM you yet. "
                f"Please allow DMs from server members."
            )
        return

    await message.reply(f"Updates are now wired to **{target}** for `{user['unique_id']}`.")


async def handle_nickname(message, nickname_raw: str, bot_mention: str = "@bot", logger=None) -> None:
    user = await _require_registered(message, bot_mention=bot_mention)
    if not user:
        return

    cleaned = nickname_raw.strip()
    if not cleaned:
        current = user.get("nickname") or "(Not set)"
        await message.reply(
            f"Current nickname: **{current}**\n"
            f"Set one with: {bot_mention} `nickname YourName` (or {bot_mention} `nickname clear`)"
        )
        return

    if cleaned.lower() in ("clear", "reset", "none"):
        db.set_nickname(str(message.author.id), "")
        if logger:
            logger.working(f"msg: cleared nickname for {user['unique_id']}")
        await message.reply(f"Nickname cleared. Using registered name **{user['name']}**.")
        return

    if len(cleaned) > 32:
        await message.reply("Nickname must be 32 characters or fewer.")
        return

    db.set_nickname(str(message.author.id), cleaned)
    if logger:
        logger.working(f"msg: updated nickname for {user['unique_id']} -> {cleaned}")
    await message.reply(f"Nickname updated to **{cleaned}** for `{user['unique_id']}`.")


async def handle_settings(message, bot_mention: str = "@bot") -> None:
    user = await _require_registered(message, bot_mention=bot_mention)
    if not user:
        return

    nick = user.get("nickname") or "(Not set)"
    updates_state = "Muted" if user.get("updates_muted") else "Active"
    delivery = "DM" if user.get("dm_mode") else "Server Channel"
    await message.reply(
        f"**Message Settings - {db.get_display_name(user)}** (`{user['unique_id']}`)\n"
        f"- **Nickname:** {nick}\n"
        f"- **Updates / Congratulations:** {updates_state}\n"
        f"- **Delivery:** {delivery}"
    )


def run(logger=None) -> None:
    """Entry point for message manager plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("msg: message & notification manager ready")
