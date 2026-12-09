import discord

try:
    import db
except ImportError:
    db = None


def _require_user(discord_id: str) -> dict | None:
    if db is None:
        return None
    return db.get_user(discord_id)


def _display_name(user: dict) -> str:
    if db is not None and hasattr(db, "get_display_name"):
        return db.get_display_name(user)
    nick = (user.get("nickname") or "").strip()
    return nick if nick else user["name"]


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

    nick = (user.get("nickname") or "").strip() or "(Not set)"
    delivery = "DM" if user.get("dm_mode") else "Server Channel"
    updates = "Muted" if user.get("updates_muted") else "Active"
    await message.reply(
        f"**Profile - {_display_name(user)}**\n"
        f"- **Name:** {user['name']}\n"
        f"- **Nickname:** {nick}\n"
        f"- **Unique ID:** `{user['unique_id']}`\n"
        f"- **College:** {user['college']}\n"
        f"- **Course:** {user['course']}\n"
        f"- **Updates:** {updates} | **Delivery:** {delivery}"
    )


async def handle_status(message, bot_mention: str = "@bot") -> None:
    if db is None:
        await message.reply("Storage plugin (`db.py`) is unavailable.")
        return

    user = _require_user(str(message.author.id))
    if not user:
        await message.reply(f"Status: **Unregistered** - run {bot_mention} `register` to get started.")
        return

    last_post = user["last_post_at"] or "No tracked posts yet"
    delivery = "DM" if user.get("dm_mode") else "Server Channel"
    updates = "Muted" if user.get("updates_muted") else "Active"
    await message.reply(
        f"**Status - {_display_name(user)}** (`{user['unique_id']}`)\n"
        f"- **Account:** Active\n"
        f"- **Updates:** {updates} | **Delivery:** {delivery}\n"
        f"- **Last Tracked Post:** {last_post}"
    )


async def handle_progress(message, bot_mention: str = "@bot") -> None:
    user = await _ensure_registered(message, bot_mention=bot_mention)
    if not user:
        return

    await message.reply(
        f"**Progress - {_display_name(user)}** (`{user['unique_id']}`)\n"
        f"- **Tracked Posts:** {user['posts_count']}\n"
        f"- **XP:** {user['xp']}"
    )


async def handle_profile_card(message, bot_mention: str = "@bot") -> None:
    user = await _ensure_registered(message, bot_mention=bot_mention)
    if not user:
        return

    rank, total = db.get_rank(str(message.author.id))
    nick = (user.get("nickname") or "").strip() or "(Not set)"
    embed = discord.Embed(
        title=f"{_display_name(user)} - Profile Card",
        color=discord.Color.blurple(),
    )
    if message.author.display_avatar:
        embed.set_thumbnail(url=message.author.display_avatar.url)
    embed.add_field(name="Unique ID", value=f"`{user['unique_id']}`", inline=True)
    embed.add_field(name="Rank", value=f"#{rank} / {total}", inline=True)
    embed.add_field(name="XP", value=str(user["xp"]), inline=True)
    embed.add_field(name="Name", value=user["name"], inline=True)
    embed.add_field(name="Nickname", value=nick, inline=True)
    embed.add_field(name="Tracked Posts", value=str(user["posts_count"]), inline=True)
    embed.add_field(name="College", value=user["college"], inline=True)
    embed.add_field(name="Course", value=user["course"], inline=True)
    embed.add_field(
        name="Delivery",
        value=f"{'DM' if user.get('dm_mode') else 'Server'} ({'Muted' if user.get('updates_muted') else 'Active'})",
        inline=True,
    )
    await message.reply(embed=embed)


async def handle_rank(message, bot_mention: str = "@bot") -> None:
    user = await _ensure_registered(message, bot_mention=bot_mention)
    if not user:
        return

    rank, total = db.get_rank(str(message.author.id))
    await message.reply(
        f"**Rank - {_display_name(user)}** (`{user['unique_id']}`)\n"
        f"- **Leaderboard Position:** #{rank} of {total}\n"
        f"- **XP:** {user['xp']} | **Posts:** {user['posts_count']}"
    )


def run(logger=None) -> None:
    """Entry point for profile, status, rank & profile card plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("profile: profile, status, rank & card generator ready")
