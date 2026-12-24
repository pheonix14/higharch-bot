"""Message delivery manager for DM routing, update muting, and nicknames."""

from _utils import optional_import

db = optional_import("db")
dm = optional_import("dm")


def _build_send_kwargs(content: str | None, embed=None, file_factory=None) -> dict:
    kwargs: dict = {}
    if content is not None:
        kwargs["content"] = content
    if embed is not None:
        kwargs["embed"] = embed
    if file_factory is not None:
        kwargs["file"] = file_factory()
    return kwargs


async def send_update(
    user_record: dict | None,
    message,
    content: str | None = None,
    logger=None,
    author=None,
    reply_fn=None,
    embed=None,
    file_factory=None,
) -> str:
    """Deliver congratulations/update messages honoring mute and DM preferences."""
    target_author = author if author is not None else getattr(message, "author", None)
    send_reply = reply_fn if reply_fn is not None else getattr(message, "reply", None)

    if user_record and user_record.get("updates_muted"):
        uid = user_record.get("unique_id", getattr(target_author, "id", "unknown"))
        if logger:
            logger.info(f"msg: update muted for {uid}")
        return "muted"

    if user_record and user_record.get("dm_mode"):
        if dm is not None:
            dm_file = file_factory() if file_factory is not None else None
            if await dm.send_dm(target_author, content=content, embed=embed, file=dm_file, logger=logger):
                return "dm"
        if send_reply is not None:
            fallback_text = "(DM unavailable; sent here instead)"
            if content:
                fallback_text = f"{fallback_text}\n{content}"
            await send_reply(**_build_send_kwargs(fallback_text, embed=embed, file_factory=file_factory))
        return "server_fallback"

    if send_reply is not None:
        await send_reply(**_build_send_kwargs(content, embed=embed, file_factory=file_factory))
    return "server"


def _require_user(discord_id: str | int, bot_mention: str = "@bot") -> tuple[dict | None, str | None]:
    if db is None:
        return None, "Storage plugin (`db.py`) is unavailable."
    user = db.get_user(str(discord_id))
    if not user:
        return None, f"You are not registered yet. Use {bot_mention} `register` or `/register` first."
    return user, None


def apply_mute(discord_id: str | int, muted: bool, bot_mention: str = "@bot", logger=None) -> str:
    user, err = _require_user(discord_id, bot_mention=bot_mention)
    if err:
        return err

    db.set_updates_muted(str(discord_id), muted)
    state = "muted" if muted else "unmuted"
    if logger:
        logger.working(f"msg: {user['unique_id']} notifications {state}")
    return (
        f"All bot notifications (post updates, verifications, and rank-climb certificates) "
        f"are now **{state}** for `{user['unique_id']}`."
    )


async def apply_dm_mode(discord_user, dm_enabled: bool, bot_mention: str = "@bot", logger=None) -> str:
    user, err = _require_user(discord_user.id, bot_mention=bot_mention)
    if err:
        return err

    db.set_dm_mode(str(discord_user.id), dm_enabled)
    target = "DM" if dm_enabled else "server channel"
    if logger:
        logger.working(f"msg: {user['unique_id']} delivery wired to {target}")

    if dm_enabled and dm is not None:
        sent = await dm.send_dm(
            discord_user,
            content=f"Updates for `{user['unique_id']}` are now wired to your DMs.",
            logger=logger,
        )
        if sent:
            return f"Updates are now wired to **DM** for `{user['unique_id']}`."
        return (
            f"Updates set to **DM** for `{user['unique_id']}`, but I could not DM you yet. "
            f"Please allow DMs from server members."
        )

    return f"Updates are now wired to **{target}** for `{user['unique_id']}`."


def apply_nickname(discord_id: str | int, nickname_raw: str, bot_mention: str = "@bot", logger=None) -> str:
    user, err = _require_user(discord_id, bot_mention=bot_mention)
    if err:
        return err

    cleaned = nickname_raw.strip()
    if not cleaned:
        current = user.get("nickname") or "(Not set)"
        return (
            f"Current nickname: **{current}**\n"
            f"Set one with: {bot_mention} `nickname YourName` or `/nickname` (or `nickname clear`)"
        )

    if cleaned.lower() in ("clear", "reset", "none"):
        db.set_nickname(str(discord_id), "")
        if logger:
            logger.working(f"msg: cleared nickname for {user['unique_id']}")
        return f"Nickname cleared. Using registered name **{user['name']}**."

    if len(cleaned) > 32:
        return "Nickname must be 32 characters or fewer."

    db.set_nickname(str(discord_id), cleaned)
    if logger:
        logger.working(f"msg: updated nickname for {user['unique_id']} -> {cleaned}")
    return f"Nickname updated to **{cleaned}** for `{user['unique_id']}`."


def build_settings_text(discord_id: str | int, bot_mention: str = "@bot") -> str:
    user, err = _require_user(discord_id, bot_mention=bot_mention)
    if err:
        return err

    nick = user.get("nickname") or "(Not set)"
    updates_state = "Muted" if user.get("updates_muted") else "Active"
    delivery = "DM" if user.get("dm_mode") else "Server Channel"
    return (
        f"**Message Settings - {db.get_display_name(user)}** (`{user['unique_id']}`)\n"
        f"- **Nickname:** {nick}\n"
        f"- **Updates / Congratulations:** {updates_state}\n"
        f"- **Delivery:** {delivery}"
    )


async def handle_mute(message, muted: bool, bot_mention: str = "@bot", logger=None) -> None:
    await message.reply(apply_mute(message.author.id, muted, bot_mention=bot_mention, logger=logger))


async def handle_dm_mode(message, dm_enabled: bool, bot_mention: str = "@bot", logger=None) -> None:
    await message.reply(await apply_dm_mode(message.author, dm_enabled, bot_mention=bot_mention, logger=logger))


async def handle_nickname(message, nickname_raw: str, bot_mention: str = "@bot", logger=None) -> None:
    await message.reply(apply_nickname(message.author.id, nickname_raw, bot_mention=bot_mention, logger=logger))


async def handle_settings(message, bot_mention: str = "@bot") -> None:
    await message.reply(build_settings_text(message.author.id, bot_mention=bot_mention))


def run(logger=None) -> None:
    """Entry point for message manager plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("msg: message & notification manager ready")
