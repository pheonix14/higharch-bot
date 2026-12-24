"""Profile, status, progress, leaderboard, posts, and projects views."""

import discord

from _utils import is_set as _is_set
from _utils import optional_import

card = optional_import("card")
db = optional_import("db")
roles_mgr = optional_import("roles")


def _require_user(discord_id: str) -> dict | None:
    if db is None:
        return None
    return db.get_user(discord_id)


def _display_name(user: dict) -> str:
    if db is not None and hasattr(db, "get_display_name"):
        return db.get_display_name(user)
    nick = (user.get("nickname") or "").strip()
    return nick if nick else user["name"]


def _get_user_or_error(
    target_id: str | int,
    bot_mention: str = "@bot",
    is_self: bool = True,
) -> tuple[dict | None, str | None]:
    if db is None:
        return None, "Storage plugin (`db.py`) is unavailable."
    user = db.get_user(str(target_id))
    if not user:
        if is_self:
            return None, f"You are not registered yet. Use {bot_mention} `register` or `/register` first."
        return None, "That user is not registered yet."
    return user, None


def build_profile_text(
    target_id: str | int,
    bot_mention: str = "@bot",
    is_self: bool = True,
    guild_id: str | int | None = None,
) -> str:
    user, err = _get_user_or_error(target_id, bot_mention=bot_mention, is_self=is_self)
    if err:
        return err

    nick = (user.get("nickname") or "").strip()
    delivery = "DM" if user.get("dm_mode") else "Server Channel"
    updates = "Muted" if user.get("updates_muted") else "Active"
    lines = [f"**Profile - {_display_name(user)}**"]
    if _is_set(nick):
        lines.append(f"- **Nickname:** {nick}")
    else:
        lines.append(f"- **Name:** {user['name']}")
    lines.append(f"- **Unique ID:** `{user['unique_id']}`")
    lines.append(f"- **ArchGems:** {int(user.get('shop_tokens', 0)):,} AG")
    if guild_id is not None and db is not None and hasattr(db, "get_build_club_link"):
        bc = db.get_build_club_link(str(guild_id), str(target_id))
        if bc is not None:
            lines.append(f"- **Build Club ID:** `{bc['build_club_id']}`")
    if _is_set(user.get("college")):
        lines.append(f"- **College:** {user['college']}")
    if _is_set(user.get("course")):
        lines.append(f"- **Course:** {user['course']}")
    if _is_set(user.get("card_title")):
        lines.append(f"- **Profile Title:** {user['card_title']}")
    lines.append(f"- **Updates:** {updates} | **Delivery:** {delivery}")
    return "\n".join(lines)


def build_status_text(target_id: str | int, bot_mention: str = "@bot") -> str:
    if db is None:
        return "Storage plugin (`db.py`) is unavailable."
    user = db.get_user(str(target_id))
    if not user:
        return f"Status: **Unregistered** - run {bot_mention} `register` or `/register` to get started."

    last_post = user["last_post_at"] or "No tracked posts yet"
    delivery = "DM" if user.get("dm_mode") else "Server Channel"
    updates = "Muted" if user.get("updates_muted") else "Active"
    return (
        f"**Status - {_display_name(user)}** (`{user['unique_id']}`)\n"
        f"- **Account:** Active\n"
        f"- **Updates:** {updates} | **Delivery:** {delivery}\n"
        f"- **Last Tracked Post:** {last_post}"
    )


def build_progress_text(target_id: str | int, bot_mention: str = "@bot") -> str:
    user, err = _get_user_or_error(target_id, bot_mention=bot_mention)
    if err:
        return err

    level = (user["xp"] // 50) + 1
    return (
        f"**Progress - {_display_name(user)}** (`{user['unique_id']}`)\n"
        f"- **Tracked Posts:** {user['posts_count']}\n"
        f"- **ArchGems:** {int(user.get('shop_tokens', 0)):,} AG\n"
        f"- **XP:** {user['xp']} (Level {level})"
    )


def build_balance_embed(
    target_id: str | int,
    bot_mention: str = "@bot",
) -> tuple[str | None, discord.Embed | None]:
    user, err = _get_user_or_error(target_id, bot_mention=bot_mention)
    if err:
        return err, None
    balance = int(user.get("shop_tokens", 0))
    embed = discord.Embed(
        title=f"ArchGems Balance · {_display_name(user)}",
        description=f"**{balance:,} AG**",
        color=discord.Color.from_rgb(49, 63, 69),
    )
    embed.add_field(name="Earn ArchGems", value="10 AG per tracked project, plus rank-up rewards.", inline=False)
    embed.set_footer(text="Spend AG on profile styles with /shop.")
    return None, embed


async def build_progress_card_payload(
    discord_user,
    guild_id: str | int | None = None,
    guild_name: str = "",
    bot_mention: str = "@bot",
) -> tuple[str | None, discord.File | None]:
    user, err = _get_user_or_error(discord_user.id, bot_mention=bot_mention)
    if err:
        return err, None
    if card is None or not hasattr(card, "render_progress_card"):
        return "The visual progress card is unavailable right now.", None

    if guild_id is not None:
        cfg = db.get_guild_settings(str(guild_id))
        verified_only = cfg.get("rank_count_mode", "verified") == "verified"
        if roles_mgr is not None and hasattr(roles_mgr, "get_user_rank_progress"):
            project_count, _current, _next, tiers = roles_mgr.get_user_rank_progress(
                discord_user.id, guild_id
            )
        else:
            project_count = db.get_user_project_count(
                str(discord_user.id), guild_id=str(guild_id), verified_only=verified_only
            )
            tiers = db.get_rank_tiers(str(guild_id))
    else:
        project_count = int(user.get("posts_count", 0))
        verified_only = False
        tiers = [
            {
                "rank_key": rank_key,
                "role_name": role_name,
                "color_hex": color_hex,
                "threshold": threshold,
            }
            for rank_key, role_name, color_hex, threshold in db.DEFAULT_RANK_TIERS
        ]

    image = await card.render_progress_card(
        user,
        project_count,
        tiers,
        guild_name=guild_name,
        verified_only=verified_only,
    )
    return None, discord.File(image, filename="builder_progress.png")


def build_profile_card_embed(
    discord_user,
    bot_mention: str = "@bot",
    is_self: bool = True,
    guild_id: str | int | None = None,
) -> tuple[str | None, discord.Embed | None]:
    user, err = _get_user_or_error(discord_user.id, bot_mention=bot_mention, is_self=is_self)
    if err:
        return err, None

    rank, total = db.get_rank(str(discord_user.id))
    nick = (user.get("nickname") or "").strip()
    embed = discord.Embed(title=f"{_display_name(user)} - Profile Card", color=discord.Color.blurple())
    if getattr(discord_user, "display_avatar", None):
        embed.set_thumbnail(url=discord_user.display_avatar.url)
    embed.add_field(name="Unique ID", value=f"`{user['unique_id']}`", inline=True)
    if guild_id is not None and db is not None and hasattr(db, "get_build_club_link"):
        bc = db.get_build_club_link(str(guild_id), str(discord_user.id))
        if bc is not None:
            embed.add_field(name="Build Club ID", value=f"`{bc['build_club_id']}`", inline=True)
    embed.add_field(name="Rank", value=f"#{rank} / {total}", inline=True)
    embed.add_field(name="XP", value=str(user["xp"]), inline=True)
    embed.add_field(name="ArchGems", value=f"{int(user.get('shop_tokens', 0)):,} AG", inline=True)
    if _is_set(nick):
        embed.add_field(name="Nickname", value=nick, inline=True)
    else:
        embed.add_field(name="Name", value=user["name"], inline=True)
    embed.add_field(name="Tracked Posts", value=str(user["posts_count"]), inline=True)
    if _is_set(user.get("college")):
        embed.add_field(name="College", value=user["college"], inline=True)
    if _is_set(user.get("course")):
        embed.add_field(name="Course", value=user["course"], inline=True)
    if _is_set(user.get("card_title")):
        embed.add_field(name="Profile Title", value=user["card_title"], inline=True)
    embed.add_field(
        name="Delivery",
        value=f"{'DM' if user.get('dm_mode') else 'Server'} ({'Muted' if user.get('updates_muted') else 'Active'})",
        inline=True,
    )
    return None, embed


async def build_profile_card_payload(
    discord_user,
    bot_mention: str = "@bot",
    is_self: bool = True,
    guild_id: str | int | None = None,
) -> tuple[str | None, discord.Embed | None, discord.File | None]:
    user, err = _get_user_or_error(discord_user.id, bot_mention=bot_mention, is_self=is_self)
    if err:
        return err, None, None

    if card is not None:
        buf = await card.render_profile_card(discord_user, user)
        return None, None, discord.File(buf, filename="profile_card.png")

    _, embed = build_profile_card_embed(discord_user, bot_mention=bot_mention, is_self=is_self, guild_id=guild_id)
    return None, embed, None


def build_rank_text(target_id: str | int, bot_mention: str = "@bot") -> str:
    user, err = _get_user_or_error(target_id, bot_mention=bot_mention)
    if err:
        return err

    rank, total = db.get_rank(str(target_id))
    return (
        f"**Rank - {_display_name(user)}** (`{user['unique_id']}`)\n"
        f"- **Leaderboard Position:** #{rank} of {total}\n"
        f"- **ArchGems:** {int(user.get('shop_tokens', 0)):,} AG\n"
        f"- **XP:** {user['xp']} | **Posts:** {user['posts_count']}"
    )


def build_leaderboard_embed(limit: int = 10) -> tuple[str | None, discord.Embed | None]:
    if db is None:
        return "Storage plugin (`db.py`) is unavailable.", None
    rows = db.get_leaderboard(limit=limit)
    if not rows:
        return "No registered users yet.", None

    lines = [
        f"**#{idx}** {_display_name(row)} (`{row['unique_id']}`) - {row['xp']} XP | {row['posts_count']} posts"
        for idx, row in enumerate(rows, start=1)
    ]
    embed = discord.Embed(
        title=f"Leaderboard (Top {len(rows)})",
        description="\n".join(lines),
        color=discord.Color.blurple(),
    )
    return None, embed


def build_posts_text(target_id: str | int, bot_mention: str = "@bot", limit: int = 5) -> str:
    user, err = _get_user_or_error(target_id, bot_mention=bot_mention)
    if err:
        return err

    posts = db.get_user_posts(str(target_id), limit=limit)
    if not posts:
        return f"**Recent Posts - {_display_name(user)}** (`{user['unique_id']}`)\nNo tracked posts yet."

    lines = [f"**Recent Posts - {_display_name(user)}** (`{user['unique_id']}`)"]
    for p in posts:
        title = p["title"] or "(Untitled)"
        att = f" | {p['attachments_count']} attachment(s)" if p["attachments_count"] else ""
        status = "Verified" if p.get("verified") else "Pending"
        lines.append(f"- **{title}** [{status}]{att} ({p['created_at'][:10]})")
    return "\n".join(lines)


def build_projects_embed(
    guild_id: str | int | None = None,
    member=None,
    limit: int = 10,
) -> tuple[str | None, discord.Embed | None]:
    if db is None:
        return "Storage plugin (`db.py`) is unavailable.", None

    target_id = str(member.id) if member is not None else None
    rows = db.get_projects(
        guild_id=str(guild_id) if guild_id is not None else None,
        discord_id=target_id,
        limit=limit,
    )
    if not rows:
        scope = "for that member " if member is not None else ""
        return f"No tracked projects found {scope}yet.".strip(), None

    lines = []
    for idx, row in enumerate(rows, start=1):
        title = row.get("title") or "(Untitled)"
        author = row.get("display_name") or row["unique_id"]
        status = "Verified" if row.get("verified") else "Pending"
        date_str = (row.get("created_at") or "")[:10]
        snippet = " ".join((row.get("content") or "").split())
        if len(snippet) > 70:
            snippet = snippet[:67] + "..."
        lines.append(
            f"**{idx}. {title}** [{status}] - {author} (`{row['unique_id']}`) ({date_str})\n"
            f"   {snippet}"
        )

    header = "Projects"
    if member is not None:
        user = db.get_user(str(member.id))
        label = _display_name(user) if user else getattr(member, "display_name", str(member.id))
        header = f"Projects by {label}"

    embed = discord.Embed(title=header, description="\n".join(lines), color=discord.Color.blurple())
    return None, embed


async def handle_profile(message, bot_mention: str = "@bot") -> None:
    guild = getattr(message, "guild", None)
    await message.reply(
        build_profile_text(
            message.author.id,
            bot_mention=bot_mention,
            guild_id=guild.id if guild is not None else None,
        )
    )


async def handle_status(message, bot_mention: str = "@bot") -> None:
    await message.reply(build_status_text(message.author.id, bot_mention=bot_mention))


async def handle_progress(message, bot_mention: str = "@bot") -> None:
    guild = getattr(message, "guild", None)
    err, file = await build_progress_card_payload(
        message.author,
        guild_id=guild.id if guild is not None else None,
        guild_name=getattr(guild, "name", "") if guild is not None else "",
        bot_mention=bot_mention,
    )
    if err:
        await message.reply(err)
        return
    await message.reply(file=file)


async def handle_balance(message, bot_mention: str = "@bot") -> None:
    err, embed = build_balance_embed(message.author.id, bot_mention=bot_mention)
    if err:
        await message.reply(err)
        return
    await message.reply(embed=embed)


async def handle_profile_card(message, bot_mention: str = "@bot") -> None:
    guild = getattr(message, "guild", None)
    err, embed, file = await build_profile_card_payload(
        message.author,
        bot_mention=bot_mention,
        guild_id=guild.id if guild is not None else None,
    )
    if err:
        await message.reply(err)
        return
    if file is not None:
        await message.reply(file=file)
    else:
        await message.reply(embed=embed)


async def handle_rank(message, bot_mention: str = "@bot") -> None:
    await message.reply(build_rank_text(message.author.id, bot_mention=bot_mention))


async def handle_leaderboard(message, bot_mention: str = "@bot") -> None:
    err, embed = build_leaderboard_embed()
    if err:
        await message.reply(err)
        return
    await message.reply(embed=embed)


async def handle_posts(message, bot_mention: str = "@bot") -> None:
    await message.reply(build_posts_text(message.author.id, bot_mention=bot_mention))


async def handle_projects(message, bot_mention: str = "@bot", target_member=None) -> None:
    guild = getattr(message, "guild", None)
    err, embed = build_projects_embed(
        guild_id=guild.id if guild is not None else None,
        member=target_member,
    )
    if err:
        await message.reply(err)
        return
    await message.reply(embed=embed)


def run(logger=None) -> None:
    """Entry point for profile, status, rank & card generator plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("profile: profile, status, rank & card generator ready")
