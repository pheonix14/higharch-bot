"""Rank role progression, Monarch verifier role setup, and role status embeds."""

from dataclasses import dataclass, field
import re

import discord

from _utils import optional_import

db = optional_import("db")
wom = optional_import("wom")

MONARCH_ROLE_NAME = "Monarch"
MONARCH_COLOR_HEX = "#F59E0B"
# The three default rank rewards average 2,000 ArchGems per rank-up.
RANK_ARCHGEMS_REWARDS = getattr(db, "RANK_ARCHGEMS_REWARDS", {"rising": 1000, "skilled": 2000, "elite": 3000})
_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


@dataclass
class RankSyncResult:
    """Result of syncing a member's project rank roles on a guild."""

    newly_awarded: list[dict] = field(default_factory=list)
    current_tier: dict | None = None
    next_tier: dict | None = None
    project_count: int = 0
    archgems_awarded: int = 0
    assigned_role: object | None = None
    warning: str | None = None


def parse_hex_color(raw: str | None, fallback: int = 0x22C55E) -> discord.Colour:
    """Parse a #RRGGBB hex string into a discord.Colour."""
    match = _HEX_RE.match((raw or "").strip())
    if not match:
        return discord.Colour(fallback)
    return discord.Colour(int(match.group(1), 16))


def normalize_hex(raw: str | None) -> str | None:
    """Normalize a hex color string to '#RRGGBB', or return None if invalid."""
    match = _HEX_RE.match((raw or "").strip())
    return f"#{match.group(1).upper()}" if match else None


def _find_role_in_guild(guild, role_id: str | None = None, role_name: str | None = None):
    if guild is None:
        return None
    if role_id and str(role_id).isdigit() and hasattr(guild, "get_role"):
        by_id = guild.get_role(int(role_id))
        if by_id is not None:
            return by_id
    if role_name:
        target = role_name.strip().lower()
        for role in getattr(guild, "roles", []) or []:
            if getattr(role, "name", "").strip().lower() == target:
                return role
    return None


async def _find_or_create_role(
    guild,
    role_id: str | None,
    role_name: str,
    color_hex: str,
    mentionable: bool = False,
    reason: str = "Higharch role setup",
):
    existing = _find_role_in_guild(guild, role_id=role_id, role_name=role_name)
    if existing is not None:
        return existing, None

    if not hasattr(guild, "create_role"):
        return None, f"Guild `{getattr(guild, 'name', guild)}` does not support role creation."

    try:
        created = await guild.create_role(
            name=role_name,
            colour=parse_hex_color(color_hex),
            mentionable=mentionable,
            reason=reason,
        )
        return created, None
    except (discord.Forbidden, discord.HTTPException) as exc:
        return None, f"Unable to create `{role_name}` role (check Manage Roles permission): {exc}"


async def ensure_monarch_role(guild, logger=None) -> tuple[object | None, str | None]:
    """Find or create the Monarch verifier role and bind it to guild_settings."""
    if guild is None or db is None:
        return None, "Guild or database unavailable."

    cfg = db.get_guild_settings(str(guild.id))
    saved_id = cfg.get("verify_role_id") or ""
    role = _find_role_in_guild(guild, role_id=saved_id, role_name=None if saved_id else MONARCH_ROLE_NAME)
    if role is not None:
        if str(role.id) != saved_id:
            db.set_guild_verify_role(str(guild.id), str(role.id))
        return role, None

    role, warn = await _find_or_create_role(
        guild,
        role_id=saved_id,
        role_name=MONARCH_ROLE_NAME,
        color_hex=MONARCH_COLOR_HEX,
        mentionable=True,
        reason="Higharch Monarch verifier role setup",
    )
    if role is not None:
        db.set_guild_verify_role(str(guild.id), str(role.id))
        if logger:
            logger.working(f"roles: ensured Monarch verifier role ({role.id}) in guild {guild.id}")
    elif warn and logger:
        logger.warn(f"roles: {warn}")
    return role, warn


async def ensure_rank_roles(guild, logger=None) -> tuple[dict[str, object], list[str]]:
    """Ensure all configured rank tier roles exist on guild."""
    if guild is None or db is None:
        return {}, ["Guild or database unavailable."]

    tiers = db.get_rank_tiers(str(guild.id))
    resolved: dict[str, object] = {}
    warnings: list[str] = []
    for tier in tiers:
        role, warn = await _find_or_create_role(
            guild,
            role_id=tier.get("role_id") or "",
            role_name=tier["role_name"],
            color_hex=tier["color_hex"],
            mentionable=False,
            reason=f"Higharch rank role setup ({tier['rank_key']})",
        )
        if role is not None:
            resolved[tier["rank_key"]] = role
            if str(role.id) != str(tier.get("role_id") or ""):
                db.upsert_rank_tier(str(guild.id), tier["rank_key"], role_id=str(role.id))
        elif warn:
            warnings.append(warn)
            if logger:
                logger.warn(f"roles: {warn}")
    return resolved, warnings


def get_user_rank_progress(
    discord_id: str | int,
    guild_id: str | int | None,
) -> tuple[int, dict | None, dict | None, list[dict]]:
    """Compute (project_count, current_tier, next_tier, all_tiers) for a user."""
    if db is None or guild_id is None:
        return 0, None, None, []
    gid = str(guild_id)
    cfg = db.get_guild_settings(gid)
    verified_only = cfg.get("rank_count_mode", "verified") == "verified"
    count = db.get_user_project_count(str(discord_id), guild_id=gid, verified_only=verified_only)
    tiers = db.get_rank_tiers(gid)
    qualifying = [t for t in tiers if count >= int(t["threshold"])]
    current_tier = qualifying[-1] if qualifying else None
    next_tier = next((t for t in tiers if count < int(t["threshold"])), None)
    return count, current_tier, next_tier, tiers


async def sync_member_rank(guild, member, user_record: dict | None = None, logger=None) -> RankSyncResult:
    """Sync a member's Discord rank roles based on project count and return unlocked ranks."""
    if guild is None or member is None or db is None:
        return RankSyncResult()

    gid = str(guild.id)
    uid = str(member.id)
    cfg = db.get_guild_settings(gid)
    project_count, current_tier, next_tier, tiers = get_user_rank_progress(uid, gid)

    qualifying = [t for t in tiers if project_count >= int(t["threshold"])]
    if not qualifying:
        return RankSyncResult(
            current_tier=None,
            next_tier=next_tier,
            project_count=project_count,
        )

    if not cfg.get("rank_roles_enabled", 1):
        return RankSyncResult(
            current_tier=current_tier,
            next_tier=next_tier,
            project_count=project_count,
        )

    role_map, warnings = await ensure_rank_roles(guild, logger=logger)
    stack_roles = bool(cfg.get("rank_stack_roles", 0))
    desired_tiers = qualifying if stack_roles else [qualifying[-1]]
    desired_roles = [role_map[t["rank_key"]] for t in desired_tiers if t["rank_key"] in role_map]

    if not desired_roles:
        return RankSyncResult(
            current_tier=current_tier,
            next_tier=next_tier,
            project_count=project_count,
            warning=warnings[0] if warnings else "Rank role unavailable.",
        )

    current_member_roles = list(getattr(member, "roles", []) or [])
    current_role_ids = {getattr(r, "id", None) for r in current_member_roles}
    desired_role_ids = {r.id for r in desired_roles}
    managed_role_ids = {r.id for r in role_map.values()}

    to_add = [r for r in desired_roles if r.id not in current_role_ids]
    to_remove = [
        r for r in current_member_roles
        if r.id in managed_role_ids and r.id not in desired_role_ids
    ]

    try:
        if to_add and hasattr(member, "add_roles"):
            await member.add_roles(*to_add, reason="Higharch rank milestone reached")
        if to_remove and hasattr(member, "remove_roles"):
            await member.remove_roles(*to_remove, reason="Higharch rank tier updated")
    except (discord.Forbidden, discord.HTTPException) as exc:
        warn_msg = (
            f"Could not assign rank role to {getattr(member, 'display_name', uid)} "
            f"(ensure bot role is above rank roles with Manage Roles): {exc}"
        )
        if logger:
            logger.warn(f"roles: {warn_msg}")
        return RankSyncResult(
            current_tier=current_tier,
            next_tier=next_tier,
            project_count=project_count,
            warning=warn_msg,
        )

    newly_awarded: list[dict] = []
    archgems_awarded = 0
    for tier in qualifying:
        if tier["rank_key"] not in role_map:
            continue
        reward = RANK_ARCHGEMS_REWARDS.get(tier["rank_key"], 2000)
        if db.record_awarded_rank(
            gid,
            uid,
            tier["rank_key"],
            project_count,
            archgems_reward=reward,
        ):
            newly_awarded.append(tier)
            archgems_awarded += reward

    assigned_role = role_map.get(current_tier["rank_key"]) if current_tier else None
    if logger and newly_awarded:
        label = ", ".join(t["role_name"] for t in newly_awarded)
        logger.working(
            f"roles: awarded [{label}] to {uid} in guild {gid} "
            f"({project_count} projects, +{archgems_awarded:,} AG)"
        )

    return RankSyncResult(
        newly_awarded=newly_awarded,
        current_tier=current_tier,
        next_tier=next_tier,
        project_count=project_count,
        archgems_awarded=archgems_awarded,
        assigned_role=assigned_role,
        warning=warnings[0] if warnings else None,
    )


async def sync_all_guild_ranks(guild, logger=None) -> tuple[int, list[str]]:
    """Sync rank roles for all registered members currently present in guild."""
    if guild is None or db is None:
        return 0, ["Guild or database unavailable."]
    synced = 0
    warnings: list[str] = []
    for user in db.list_users():
        uid = int(user["discord_id"]) if str(user["discord_id"]).isdigit() else None
        member = guild.get_member(uid) if uid is not None and hasattr(guild, "get_member") else None
        if member is None and uid is not None and hasattr(guild, "fetch_member"):
            try:
                member = await guild.fetch_member(uid)
            except discord.HTTPException:
                member = None
        if member is None:
            continue
        result = await sync_member_rank(guild, member, user_record=user, logger=logger)
        if result.newly_awarded and wom is not None and hasattr(wom, "post_wom_rank_achievements"):
            updated_user = db.get_user(str(member.id)) or user
            await wom.post_wom_rank_achievements(
                guild,
                member,
                updated_user,
                result.newly_awarded,
                result.project_count,
                archgems_awarded=result.archgems_awarded,
                logger=logger,
            )
        synced += 1
        if result.warning and result.warning not in warnings:
            warnings.append(result.warning)
    return synced, warnings


def build_roles_embed(guild, member=None) -> discord.Embed:
    """Build an embed showing server rank roles, Monarch verifier role, and user progress."""
    if guild is None or db is None:
        return discord.Embed(
            title="Rank Roles",
            description="Role information can only be viewed inside a server.",
            color=discord.Color.blurple(),
        )

    gid = str(guild.id)
    cfg = db.get_guild_settings(gid)
    tiers = db.get_rank_tiers(gid)

    verify_id = cfg.get("verify_role_id") or ""
    monarch_role = _find_role_in_guild(guild, role_id=verify_id, role_name=None if verify_id else MONARCH_ROLE_NAME)
    monarch_display = monarch_role.mention if monarch_role is not None else f"`{MONARCH_ROLE_NAME}` (not created yet)"

    tier_lines = []
    for tier in tiers:
        role = _find_role_in_guild(guild, role_id=tier.get("role_id") or "", role_name=tier["role_name"])
        role_text = role.mention if role is not None else f"`{tier['role_name']}` (auto-created)"
        tier_lines.append(
            f"- **{tier['threshold']} Projects:** {role_text} (`{tier['color_hex']}`)"
        )

    enabled_text = "Enabled" if cfg.get("rank_roles_enabled", 1) else "Disabled"
    mode_text = "Monarch-Verified Projects" if cfg.get("rank_count_mode", "verified") == "verified" else "All Tracked Posts"
    stack_text = "Stack All Tiers" if cfg.get("rank_stack_roles", 0) else "Highest Tier Only"

    embed = discord.Embed(
        title=f"Server Ranks & Monarch Setup — {guild.name}",
        description="\n".join(tier_lines),
        color=parse_hex_color(tiers[-1]["color_hex"] if tiers else MONARCH_COLOR_HEX),
    )
    embed.add_field(name="Monarch Verifier Role", value=monarch_display, inline=True)
    embed.add_field(name="Auto Rank Roles", value=enabled_text, inline=True)
    embed.add_field(name="Project Count Basis", value=mode_text, inline=True)
    embed.add_field(name="Role Stacking", value=stack_text, inline=True)

    if member is not None:
        user = db.get_user(str(member.id))
        if user:
            count, current_tier, next_tier, _ = get_user_rank_progress(member.id, gid)
            cur_name = current_tier["role_name"] if current_tier else "Builder (Unranked)"
            if next_tier:
                remaining = max(0, int(next_tier["threshold"]) - count)
                prog_val = f"**{cur_name}** — {count} projects ({remaining} more for **{next_tier['role_name']}**)"
            else:
                prog_val = f"**{cur_name}** — {count} projects (Max Rank Achieved)"
            embed.add_field(name=f"Progress ({db.get_display_name(user)})", value=prog_val, inline=False)

    return embed


def run(logger=None) -> None:
    """Entry point for rank roles and Monarch role manager plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("roles: Monarch & rank roles manager ready")
