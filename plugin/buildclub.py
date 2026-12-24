"""Build Club ID linking and admin management (modeled on arch2-discord-bot pogo_link)."""

import re

import discord

from _utils import optional_import

db = optional_import("db")

_USER_ID_RE = re.compile(r"^(?:<@!?(\d+)>|(\d+))$")


def _extract_user_id(token: str) -> str | None:
    match = _USER_ID_RE.match((token or "").strip())
    if not match:
        return None
    return match.group(1) or match.group(2)


def handle_buildclubid(
    guild,
    user,
    prefix: str = "!",
    raw_id: str | None = None,
    club_name: str | None = None,
    *,
    clear: bool = False,
) -> discord.Embed:
    """Link, inspect, or unlink a member's per-guild Build Club ID."""
    if guild is None or db is None:
        return discord.Embed(
            title="Build Club ID",
            description="This command can only be used inside a server.",
            color=discord.Color.red(),
        )

    gid = str(guild.id)
    uid = str(user.id)
    mention = getattr(user, "mention", getattr(user, "display_name", f"<@{uid}>"))

    if clear or (raw_id and raw_id.strip().lower() in ("clear", "unlink", "remove")):
        removed = db.clear_build_club_id(gid, uid)
        if removed:
            return discord.Embed(
                title="Build Club ID Unlinked",
                description=f"{mention}, your Build Club ID link in {guild.name} has been removed.",
                color=discord.Color.orange(),
            )
        return discord.Embed(
            title="No Build Club ID Linked",
            description=f"You do not have a linked Build Club ID yet. Use `{prefix}set <your_id>` to link the ID issued by your Pogo bot.",
            color=discord.Color.blurple(),
        )

    if not raw_id or not raw_id.strip():
        link = db.get_build_club_link(gid, uid)
        if link is None:
            return discord.Embed(
                title="Build Club ID Not Linked",
                description=(
                    f"You haven't linked your Build Club ID yet.\n"
                    f"Run `{prefix}set <your_id>` (for example `{prefix}set BCL-AECWB-0154`) "
                    f"or `/buildclubid`."
                ),
                color=discord.Color.blurple(),
            )
        name_line = f"\n**Club Name:** {link['club_name']}" if link.get("club_name") else ""
        return discord.Embed(
            title="Your Linked Build Club ID",
            description=(
                f"{mention} is linked to `{link['build_club_id']}`{name_line}.\n"
                f"Run `{prefix}set <new_id>` to update, or `{prefix}buildclubid clear` to unlink."
            ),
            color=discord.Color.blurple(),
        )

    try:
        link = db.set_build_club_id(
            gid,
            uid,
            raw_id,
            club_name=club_name,
            display_name=getattr(user, "display_name", None) or getattr(user, "name", None),
        )
    except db.BuildClubError as exc:
        return discord.Embed(
            title="Could Not Link Build Club ID",
            description=str(exc),
            color=discord.Color.red(),
        )

    embed = discord.Embed(
        title="Build Club ID Linked!",
        description=f"{mention} is now linked to Build Club ID `{link['build_club_id']}` in {guild.name}.",
        color=discord.Color.green(),
    )
    embed.add_field(name="Build Club ID", value=f"`{link['build_club_id']}`", inline=True)
    if link.get("club_name"):
        embed.add_field(name="Club Name", value=link["club_name"], inline=True)
    return embed


def handle_buildclub_admin(
    guild,
    subcmd: str,
    args: list[str] | None = None,
    mentions=(),
    bot_id: int | None = None,
) -> discord.Embed:
    """Admin controls for viewing, linking, or unlinking Build Club IDs."""
    if guild is None or db is None:
        return discord.Embed(
            title="Build Club Admin",
            description="Must be run inside a server.",
            color=discord.Color.red(),
        )

    gid = str(guild.id)
    tokens = list(args or [])
    sub = (subcmd or "links").strip().lower()

    if sub == "links":
        links = db.list_build_club_links(gid)
        if not links:
            return discord.Embed(
                title="Build Club ID Links",
                description="No members have linked a Build Club ID yet.",
                color=discord.Color.blurple(),
            )
        lines = [
            f"`{lk['build_club_id']}` -> <@{lk['discord_id']}>"
            + (f" ({lk['club_name']})" if lk.get("club_name") else "")
            for lk in links[:25]
        ]
        return discord.Embed(
            title=f"Build Club ID Links ({len(links)})",
            description="\n".join(lines),
            color=discord.Color.blurple(),
        )

    other_mentions = [m for m in (mentions or ()) if getattr(m, "id", None) != bot_id]

    if sub == "link" and len(tokens) >= 2:
        target_uid = str(other_mentions[0].id) if other_mentions else _extract_user_id(tokens[0])
        if not target_uid:
            return discord.Embed(
                title="Member Not Found",
                description=f"Could not resolve member `{tokens[0]}`.",
                color=discord.Color.red(),
            )
        club_name = " ".join(tokens[2:]).strip() if len(tokens) > 2 else None
        try:
            target_member = other_mentions[0] if other_mentions else None
            link = db.set_build_club_id(
                gid,
                target_uid,
                tokens[1],
                club_name=club_name,
                display_name=getattr(target_member, "display_name", None) or getattr(target_member, "name", None),
            )
        except db.BuildClubError as exc:
            return discord.Embed(title="Link Failed", description=str(exc), color=discord.Color.red())
        return discord.Embed(
            title="Build Club ID Linked",
            description=f"Linked <@{target_uid}> to `{link['build_club_id']}`.",
            color=discord.Color.green(),
        )

    if sub == "unlink" and len(tokens) >= 1:
        target_uid = str(other_mentions[0].id) if other_mentions else _extract_user_id(tokens[0])
        removed = (
            db.admin_unlink_build_club(gid, discord_id=target_uid)
            if target_uid
            else db.admin_unlink_build_club(gid, build_club_id=tokens[0])
        )
        msg = (
            f"Removed {removed} Build Club ID link(s)."
            if removed
            else f"No Build Club ID link found for `{tokens[0]}`."
        )
        return discord.Embed(title="Build Club Unlink", description=msg, color=discord.Color.blurple())

    return discord.Embed(
        title="Build Club Admin Usage",
        description="`buildclub links` | `buildclub link @user <id> [club_name]` | `buildclub unlink <@user|id>`",
        color=discord.Color.blurple(),
    )


def run(logger=None) -> None:
    """Entry point for Build Club ID plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("buildclub: Build Club ID linking ready")
