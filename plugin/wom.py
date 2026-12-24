"""Wall of Monarch (wom) channel ranking updates, surpass bonus XP, and join roster embeds."""

import discord

from _utils import optional_import

db = optional_import("db")

SURPASS_BONUS_PER_USER = 5


def capture_rank_snapshot() -> dict[str, int]:
    """Capture current 1-based leaderboard rank for every registered user."""
    if db is None or not hasattr(db, "get_all_ranked_users"):
        return {}
    return {
        row["discord_id"]: idx
        for idx, row in enumerate(db.get_all_ranked_users(), start=1)
    }


async def _resolve_wom_channel(guild):
    if guild is None or db is None:
        return None
    ch_id = db.get_guild_settings(str(guild.id)).get("wom_channel_id") or ""
    if not ch_id or not str(ch_id).isdigit():
        return None
    cid = int(ch_id)
    channel = guild.get_channel(cid) if hasattr(guild, "get_channel") else None
    if channel is None and hasattr(guild, "fetch_channel"):
        try:
            channel = await guild.fetch_channel(cid)
        except discord.HTTPException:
            return None
    return channel


def _display_name(user_record: dict) -> str:
    if db is not None and hasattr(db, "get_display_name"):
        return db.get_display_name(user_record)
    nick = (user_record.get("nickname") or "").strip()
    return nick if nick else user_record["name"]


def _format_ranked_lines(guild, ranked_rows: list[dict], limit: int = 15, max_chars: int = 1024) -> list[str]:
    links_by_uid: dict[str, str] = {}
    if db is not None and guild is not None and hasattr(db, "list_build_club_links"):
        links_by_uid = {
            lk["discord_id"]: lk["build_club_id"]
            for lk in db.list_build_club_links(str(guild.id))
        }

    lines: list[str] = []
    used = 0
    for idx, row in enumerate(ranked_rows[:limit], start=1):
        name = _display_name(row)[:32]
        bc_id = links_by_uid.get(row["discord_id"])
        bc_part = f" | Club: `{bc_id[:24]}`" if bc_id else ""
        line = f"**#{idx}** {name} (`{row['unique_id']}`{bc_part}) - {row['xp']} XP | {row['posts_count']} posts"
        needed = len(line) + (1 if lines else 0)
        if used + needed > max_chars:
            break
        lines.append(line)
        used += needed
    return lines


def build_wom_surpass_embed(
    guild,
    actor_record: dict,
    old_rank: int,
    final_rank: int,
    bonus_xp: int,
    surpassed_records: list[dict],
    ranked_rows: list[dict],
) -> discord.Embed:
    """Build an embedded Wall of Monarch leaderboard update on rank surpass."""
    actor_name = _display_name(actor_record)
    overtaken_labels = ", ".join(f"**{_display_name(r)}**" for r in surpassed_records[:5])
    if len(surpassed_records) > 5:
        overtaken_labels += f" (+{len(surpassed_records) - 5} more)"

    embed = discord.Embed(
        title="The Wall of Monarch - Leaderboard Shift!",
        description=(
            f"**{actor_name}** (`{actor_record['unique_id']}`) climbed from "
            f"**#{old_rank}** to **#{final_rank}**, surpassing {overtaken_labels}, "
            f"and earned **+{bonus_xp} Surpass XP**!"
        ),
        color=discord.Color.gold(),
    )
    lines = _format_ranked_lines(guild, ranked_rows, limit=15)
    embed.add_field(
        name=f"Wall of Monarch Rankings (Top {len(lines)})",
        value="\n".join(lines) if lines else "No ranked builders yet.",
        inline=False,
    )
    embed.set_footer(text="The Wall of Monarch • Live Ranking")
    return embed


def build_wom_join_embed(
    guild,
    member,
    ranked_rows: list[dict],
    event_label: str = "New User Joined",
) -> discord.Embed:
    """Build an embedded Wall of Monarch roster/welcome list when a user joins."""
    user_rec = db.get_user(str(member.id)) if db is not None else None
    member_name = (
        _display_name(user_rec)
        if user_rec is not None
        else getattr(member, "display_name", getattr(member, "name", "New Member"))
    )
    mention = getattr(member, "mention", member_name)
    embed = discord.Embed(
        title=f"The Wall of Monarch - {event_label}",
        description=(
            f"**{member_name}** ({mention}) entered the arena! "
            f"Here is the current Wall of Monarch builder ranking:"
        ),
        color=discord.Color.gold(),
    )
    lines = _format_ranked_lines(guild, ranked_rows, limit=15)
    embed.add_field(
        name="Wall of Monarch Rankings",
        value="\n".join(lines) if lines else "No registered builders yet. Use `/register` or `!register` to enter!",
        inline=False,
    )
    embed.set_footer(text=f"{getattr(guild, 'name', 'Higharch')} • The Wall of Monarch")
    return embed


async def evaluate_and_post_surpass(
    guild,
    actor_discord_id: str | int,
    before_ranks: dict[str, int],
    logger=None,
) -> dict | None:
    """Check if actor surpassed higher-ranked users, award bonus XP, and post to WOM channel."""
    if db is None:
        return None
    actor_id = str(actor_discord_id)
    after_rows = db.get_all_ranked_users()
    after_ranks = {row["discord_id"]: idx for idx, row in enumerate(after_rows, start=1)}
    new_rank = after_ranks.get(actor_id)
    if new_rank is None:
        return None

    old_rank = before_ranks.get(actor_id, len(after_rows) + 1)
    if new_rank >= old_rank:
        return None

    surpassed_rows = [
        row
        for idx, row in enumerate(after_rows, start=1)
        if row["discord_id"] != actor_id
        and before_ranks.get(row["discord_id"], len(after_rows) + 1) < old_rank
        and idx > new_rank
    ]
    if not surpassed_rows:
        return None

    bonus_xp = len(surpassed_rows) * SURPASS_BONUS_PER_USER
    actor_record = db.add_user_xp(actor_id, bonus_xp)
    if actor_record is None:
        return None

    final_rows = db.get_all_ranked_users()
    final_rank = next(
        (idx for idx, r in enumerate(final_rows, start=1) if r["discord_id"] == actor_id),
        new_rank,
    )

    if logger:
        logger.working(
            f"wom: {actor_record['unique_id']} surpassed {len(surpassed_rows)} user(s) "
            f"(#{old_rank} -> #{final_rank}, +{bonus_xp} XP)"
        )

    channel = await _resolve_wom_channel(guild)
    if channel is not None and hasattr(channel, "send"):
        embed = build_wom_surpass_embed(
            guild=guild,
            actor_record=actor_record,
            old_rank=old_rank,
            final_rank=final_rank,
            bonus_xp=bonus_xp,
            surpassed_records=surpassed_rows,
            ranked_rows=final_rows,
        )
        try:
            await channel.send(embed=embed)
        except discord.HTTPException as exc:
            if logger:
                logger.warn(f"wom: failed posting surpass embed to {channel.id}: {exc}")

    return {
        "bonus_xp": bonus_xp,
        "surpassed": [r["discord_id"] for r in surpassed_rows],
        "old_rank": old_rank,
        "new_rank": final_rank,
    }


async def post_wom_join_list(
    guild,
    member,
    event_label: str = "New User Joined",
    logger=None,
) -> bool:
    """Post an embedded Wall of Monarch roster update when a user joins or registers."""
    if guild is None or member is None or getattr(member, "bot", False) or db is None:
        return False

    channel = await _resolve_wom_channel(guild)
    if channel is None or not hasattr(channel, "send"):
        return False

    ranked_rows = db.get_all_ranked_users()
    embed = build_wom_join_embed(guild, member, ranked_rows, event_label=event_label)
    try:
        await channel.send(embed=embed)
        if logger:
            logger.working(f"wom: posted {event_label.lower()} list in channel {channel.id}")
        return True
    except discord.HTTPException as exc:
        if logger:
            logger.warn(f"wom: failed posting join list in channel {channel.id}: {exc}")
        return False


def run(logger=None) -> None:
    """Entry point for Wall of Monarch ranking & join plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("wom: Wall of Monarch ranking & join manager ready")
