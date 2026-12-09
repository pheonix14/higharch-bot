import discord

try:
    import db
except ImportError:
    db = None


def _require_user(discord_id: str) -> dict | None:
    if db is None:
        return None
    return db.get_user(discord_id)


async def _ensure_registered(message, bot_mention: str = "@bot") -> dict | None:
    if db is None:
        await message.reply("Storage plugin (`db.py`) is unavailable.")
        return None
    user = _require_user(str(message.author.id))
    if not user:
        await message.reply(f"You are not registered yet. Use {bot_mention} `register` first.")
        return None
    return user


async def handle_profile(message, bot_mention: str = "@bot") -> None:
    user = await _ensure_registered(message, bot_mention=bot_mention)
    if not user:
        return

    await message.reply(
        f"**Profile — {user['name']}**\n"
        f"• **Unique ID:** `{user['unique_id']}`\n"
        f"• **College:** {user['college']}\n"
        f"• **Course:** {user['course']}"
    )


async def handle_status(message, bot_mention: str = "@bot") -> None:
    if db is None:
        await message.reply("Storage plugin (`db.py`) is unavailable.")
        return

    user = _require_user(str(message.author.id))
    if not user:
        await message.reply(f"Status: **Unregistered** — run {bot_mention} `register` to get started.")
        return

    last_post = user["last_post_at"] or "No tracked posts yet"
    await message.reply(
        f"**Status — {user['name']}** (`{user['unique_id']}`)\n"
        f"• **Account:** Active\n"
        f"• **Last Tracked Post:** {last_post}"
    )


async def handle_progress(message, bot_mention: str = "@bot") -> None:
    user = await _ensure_registered(message, bot_mention=bot_mention)
    if not user:
        return

    await message.reply(
        f"**Progress — {user['name']}** (`{user['unique_id']}`)\n"
        f"• **Tracked Posts:** {user['posts_count']}\n"
        f"• **XP:** {user['xp']}"
    )


async def handle_profile_card(message, bot_mention: str = "@bot") -> None:
    user = await _ensure_registered(message, bot_mention=bot_mention)
    if not user:
        return

    rank, total = db.get_rank(str(message.author.id))
    embed = discord.Embed(
        title=f"{user['name']} — Profile Card",
        color=discord.Color.blurple(),
    )
    if message.author.display_avatar:
        embed.set_thumbnail(url=message.author.display_avatar.url)
    embed.add_field(name="Unique ID", value=f"`{user['unique_id']}`", inline=True)
    embed.add_field(name="Rank", value=f"#{rank} / {total}", inline=True)
    embed.add_field(name="XP", value=str(user["xp"]), inline=True)
    embed.add_field(name="College", value=user["college"], inline=True)
    embed.add_field(name="Course", value=user["course"], inline=True)
    embed.add_field(name="Tracked Posts", value=str(user["posts_count"]), inline=True)
    await message.reply(embed=embed)


async def handle_rank(message, bot_mention: str = "@bot") -> None:
    user = await _ensure_registered(message, bot_mention=bot_mention)
    if not user:
        return

    rank, total = db.get_rank(str(message.author.id))
    await message.reply(
        f"**Rank — {user['name']}** (`{user['unique_id']}`)\n"
        f"• **Leaderboard Position:** #{rank} of {total}\n"
        f"• **XP:** {user['xp']} | **Posts:** {user['posts_count']}"
    )


def run(logger=None) -> None:
    """Entry point for profile, status, rank & profile card plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("profile: profile, status, rank & card generator ready")
