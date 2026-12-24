"""Mention command router, help pagination, and server channel/role config."""

import asyncio
import math
import re

import discord

from _utils import bot_mention as _bot_mention
from _utils import is_guild_admin, optional_import

buildclub = optional_import("buildclub")
card = optional_import("card")
cred = optional_import("cred")
db = optional_import("db")
msg_mgr = optional_import("msg")
portfolio = optional_import("portfolio")
profile = optional_import("profile")
register = optional_import("register")
roles_mgr = optional_import("roles")
tracker = optional_import("tracker")

CHANNEL_MENTION_RE = re.compile(r"<#(\d+)>")
ROLE_MENTION_RE = re.compile(r"<@&(\d+)>")
POGO_ID_RE = re.compile(r"^BCL-[A-Z0-9]+-\d{4}$", re.IGNORECASE)

_RANK_COLOR_PRESETS = {
    "green": "#22C55E",
    "emerald": "#10B981",
    "blue": "#3B82F6",
    "purple": "#A855F7",
    "gold": "#F59E0B",
    "crimson": "#7A0C2E",
    "red": "#EF4444",
    "dark": "#1E1E2E",
}

_ADMIN_CMD_NAMES = frozenset({
    "setchannel",
    "clearchannel",
    "serversettings",
    "server_settings",
    "setrole",
    "setemoji",
    "setuproles",
    "setup_roles",
    "roleoptions",
    "role_options",
    "setrankrole",
    "set_rank_role",
    "setprefix",
    "set_prefix",
    "wom",
    "buildclub",
    "disable",
    "enable",
    "set nb",
    "set ub",
    "set cb",
    "set college",
    "roles enable",
    "roles disable",
    "roles on",
    "roles off",
    "roles sync",
    "roles mode verified",
    "roles mode all",
    "roles stack on",
    "roles stack off",
})
_ADMIN_CMD_PREFIXES = (
    "setchannel ",
    "setrole ",
    "setemoji ",
    "roleoptions ",
    "role_options ",
    "setrankrole ",
    "set_rank_role ",
    "setprefix ",
    "set_prefix ",
    "wom ",
    "buildclub ",
    "roles mode ",
    "roles stack ",
    "set nb ",
    "set ub ",
    "set cb ",
    "set college ",
    "rank ",
    "disable ",
    "enable ",
)
_MSG_BOOL_FLAGS = {
    "mute": ("handle_mute", True),
    "mute updates": ("handle_mute", True),
    "unmute": ("handle_mute", False),
    "unmute updates": ("handle_mute", False),
    "dm on": ("handle_dm_mode", True),
    "dm": ("handle_dm_mode", True),
    "set dm": ("handle_dm_mode", True),
    "route dm": ("handle_dm_mode", True),
    "dm off": ("handle_dm_mode", False),
    "set server": ("handle_dm_mode", False),
    "route server": ("handle_dm_mode", False),
}


def build_invite_url(client_id_override: str | int | None = None) -> str:
    if client_id_override is not None and str(client_id_override).strip():
        client_id = str(client_id_override).strip()
    elif cred is not None and hasattr(cred, "get_client_id"):
        client_id = cred.get_client_id()
    else:
        client_id = cred.get_cred("DISCORD_CLIENT_ID", "") if cred else ""
    return (
        f"https://discord.com/oauth2/authorize"
        f"?client_id={client_id}&permissions=275146460224&scope=bot%20applications.commands"
    )


def build_ping_text(bot) -> str:
    latency = getattr(bot, "latency", None)
    if isinstance(latency, (int, float)) and math.isfinite(latency):
        return f"Pong! Latency: {round(latency * 1000)}ms"
    return "Pong!"


def check_channel_allowed(
    guild,
    channel_id: int | str | None,
    member=None,
    is_admin_setup: bool = False,
) -> str | None:
    """Return an error string if guild commands are locked to another channel."""
    if guild is None or db is None:
        return None
    bot_channel_id = db.get_guild_settings(str(guild.id)).get("bot_channel_id") or ""
    if not bot_channel_id or str(channel_id) == bot_channel_id:
        return None
    if is_admin_setup and is_guild_admin(member):
        return None
    return f"Commands are restricted to <#{bot_channel_id}>. Please run commands there."


def check_command_channel_disabled(guild, channel_id, member=None, command: str = "") -> str | None:
    if guild is None or db is None or channel_id is None:
        return None
    if not db.is_command_channel_disabled(str(guild.id), str(channel_id)):
        return None
    if is_guild_admin(member) and command in ("enable", "disable"):
        return None
    return "Bot commands are disabled in this channel. Please use them in another channel."


def build_server_settings_text(guild) -> str:
    if guild is None:
        return "Server settings can only be viewed inside a server."
    if db is None:
        return "Storage plugin (`db.py`) is unavailable."
    cfg = db.get_guild_settings(str(guild.id))
    ch = f"<#{cfg['bot_channel_id']}>" if cfg.get("bot_channel_id") else "All channels (unrestricted)"
    role = f"<@&{cfg['verify_role_id']}>" if cfg.get("verify_role_id") else "`Monarch` (auto-created on first use)"
    emoji = cfg.get("verified_emoji") or "Default check tick"
    prefix = cfg.get("prefix") or "!"
    wom_ch = f"<#{cfg['wom_channel_id']}>" if cfg.get("wom_channel_id") else "Not set (`wom <#channel>`)"
    rank_ch = f"<#{cfg['rank_channel_id']}>" if cfg.get("rank_channel_id") else "Not set (`rank <#channel>`)"
    self_ch = f"<#{cfg['build_self_channel_id']}>" if cfg.get("build_self_channel_id") else "Not set"
    guided_ch = f"<#{cfg['build_guided_channel_id']}>" if cfg.get("build_guided_channel_id") else "Not set"
    disabled_ids = [item for item in str(cfg.get("disabled_command_channels") or "").split(",") if item]
    disabled_ch = ", ".join(f"<#{item}>" for item in disabled_ids) if disabled_ids else "None"
    rank_state = "Enabled" if cfg.get("rank_roles_enabled", 1) else "Disabled"
    count_mode = cfg.get("rank_count_mode", "verified")
    stack_mode = "Stack" if cfg.get("rank_stack_roles", 0) else "Replace"
    return (
        f"**Server Settings - {guild.name}**\n"
        f"- **Command Prefix:** `{prefix}`\n"
        f"- **Command Channel:** {ch}\n"
        f"- **Wall of Monarch Channel:** {wom_ch}\n"
        f"- **Ranking Channel:** {rank_ch}\n"
        f"- **Unique Self-Build Channel:** {self_ch}\n"
        f"- **Completed Guided Build Channel:** {guided_ch}\n"
        f"- **Commands Disabled In:** {disabled_ch}\n"
        f"- **Monarch / Verifier Role:** {role}\n"
        f"- **Verified Reaction:** {emoji}\n"
        f"- **Rank Roles:** {rank_state} (`mode: {count_mode}`, `roles: {stack_mode}`)"
    )


def build_help_pages(tag: str = "@bot", prefix: str = "!") -> list[discord.Embed]:
    sections = [
        (
            "Bot Guide - Overview & Post Format",
            f"Use `/` slash commands, `{prefix}` prefix commands (like `{prefix}portfolio`), or tag {tag} before a command.\n\n"
            "**Tracking Posts Format** (attachments optional, description at least 60 chars):\n"
            "```\n"
            "id: BCL-AECWB-0154\n"
            "project name: Your project name\n"
            "description: Example: A Discord bot that records project submissions, tracks builder progress, and lets moderators verify completed work.\n"
            "tech stack: Python, Discord.py, SQLite\n"
            "```\n"
            "Replace the example details with your own project description.\n"
            "Holders of the **Monarch** role react with the tick to verify posts. Verified builders climb colored rank roles "
            "(**Rising** @ 10, **Skilled** @ 20, **Elite** @ 30), earn **Wall of Monarch** certificates, gain **+5 XP** per "
            "surpassed builder in the `wom` channel, and appear in embedded newcomer lists.",
        ),
        (
            "Bot Guide - Profile & Custom Cards",
            f"- `/register` | `{prefix}register` | {tag} `register` - Register and get a Unique ID\n"
            f"- `{prefix}myid` - Enter your college and get its Build Club ID folder link\n"
            f"- `/profile` | `/p` | `{prefix}profile` | `{prefix}p` - View your profile (or another member)\n"
            f"- `/status` | `{prefix}status` - Account status, mute/DM mode, and last post\n"
            f"- `/progress` | `/pr` | `{prefix}progress` | `{prefix}pr` - Tracked posts, XP, and level\n"
            f"- `/profile_card` | `/pc` | `{prefix}profile card` | `{prefix}pc` - Visual PNG profile card\n"
            f"- `/pcc` | `{prefix}pcc [1|2] [color|#HEX]` - Customize card background, pill & ID colors",
        ),
        (
            "Bot Guide - Tracking, Portfolio & Ranks",
            f"- `/post` - Submit tracked post (or send formatted text directly / {tag} `<post>`)\n"
            f"- `/posts` | `{prefix}posts` - View your recent tracked posts\n"
            f"- `/projects` | `{prefix}projects [@user]` - List tracked projects\n"
            f"- `/portfolio` | `{prefix}portfolio [@user] [pdf|md|txt]` - Export document of all projects & descriptions\n"
            f"- `/buildclubid` | `{prefix}set BCL-AECWB-0154` - Link the ID issued by your Pogo bot\n"
            f"- `{prefix}buildclubid <id|clear>` | `{prefix}bcid` - View or unlink your linked ID\n"
            f"- `/roles` | `{prefix}roles` - View Monarch & rank roles (10 / 20 / 30 projects)\n"
            f"- `/rank` | `{prefix}rank` - View your rank; admins can use `{prefix}rank #channel` for scheduled rankings\n"
            f"- `/leaderboard` | `{prefix}leaderboard` - View top builders leaderboard",
        ),
        (
            "Bot Guide - Notifications, Nickname & Utility",
            f"- `/nickname` | `{prefix}nickname <name|clear>` | `{prefix}set nickname <name>` - Set or clear nickname\n"
            f"- `/mute` | `{prefix}mute` - Mute post updates, rank-ups & Wall of Monarch certificates\n"
            f"- `/unmute` | `{prefix}unmute` - Unmute bot notifications\n"
            f"- `/dm` | `{prefix}dm on` / `{prefix}dm off` - Wire updates to DM or server channel\n"
            f"- `/settings` | `{prefix}settings` - View nickname, mute & DM settings\n"
            f"- `/ping` | `{prefix}ping` - Bot responsiveness & latency\n"
            f"- `/invite` | `{prefix}invite` - Get bot invite link\n"
            f"- `/help` | `{prefix}help` | {tag} `help` - Open this paginated bot guide",
        ),
        (
            "Bot Guide - Server & Admin Setup",
            f"- `/setup_roles` | `{prefix}setuproles` - Create Monarch & colored rank roles\n"
            f"- `/role_options` | `{prefix}roleoptions <enable|disable|mode|stack|sync>` - Configure rank roles (alias `{prefix}roles`)\n"
            f"- `/set_rank_role` | `{prefix}setrankrole <tier> [@role] [#HEX] [threshold]` - Customize rank tiers\n"
            f"- `/wom` | `{prefix}wom <#channel|id|status|clear>` - Set Wall of Monarch ranking & join channel\n"
            f"- `/buildclub` | `{prefix}buildclub <links|link|unlink>` - Manage Build Club ID links\n"
            f"- `{prefix}set ub #channel|id` / `{prefix}set cb #channel|id` - Set unique self-build / completed guided-build channels\n"
            f"- `{prefix}set college <name> <Google Drive folder URL>` - Save a college ID folder for `{prefix}myid`\n"
            f"- `{prefix}disable [#channel]` / `{prefix}enable [#channel]` - Disable or restore commands in a channel\n"
            f"- `/set_prefix` | `{prefix}setprefix <prefix>` - Change server command prefix\n"
            f"- `/set_channel` | `{prefix}setchannel [#channel]` - Lock bot commands to one channel\n"
            f"- `/clear_channel` | `{prefix}clearchannel` - Allow bot commands in all channels\n"
            f"- `/set_role` | `{prefix}setrole [@role|monarch]` - Set custom verifier role or reset to Monarch\n"
            f"- `/set_verified_emoji` | `{prefix}setemoji [emoji|clear]` - Set verification tick emoji\n"
            f"- `/server_settings` | `{prefix}serversettings` - View server channel, role, WOM & prefix config",
        ),
    ]
    total = len(sections)
    pages = []
    for idx, (title, desc) in enumerate(sections, start=1):
        embed = discord.Embed(title=title, description=desc, color=discord.Color.blurple())
        embed.set_footer(text=f"Page {idx} / {total}")
        pages.append(embed)
    return pages


def build_help_embed(tag: str = "@bot") -> discord.Embed:
    return build_help_pages(tag)[0]


class HelpView(discord.ui.View):
    """Paginated help menu with Previous and Next buttons."""

    def __init__(self, pages: list[discord.Embed], author_id: int) -> None:
        super().__init__(timeout=180)
        self.pages = pages
        self.author_id = author_id
        self.index = 0
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        self.prev_button.disabled = self.index <= 0
        self.next_button.disabled = self.index >= len(self.pages) - 1
        self.page_indicator.label = f"Page {self.index + 1} / {len(self.pages)}"

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Run `/help` yourself to browse pages.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        self.index = max(0, self.index - 1)
        self._sync_buttons()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)

    @discord.ui.button(label="Page 1 / 5", style=discord.ButtonStyle.secondary, disabled=True)
    async def page_indicator(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        pass

    @discord.ui.button(label="Next", style=discord.ButtonStyle.primary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        self.index = min(len(self.pages) - 1, self.index + 1)
        self._sync_buttons()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)


def build_help_payload(tag: str, author_id: int, prefix: str = "!") -> tuple[discord.Embed, HelpView]:
    pages = build_help_pages(tag, prefix=prefix)
    return pages[0], HelpView(pages, author_id=author_id)


async def handle_help(bot, message) -> None:
    guild = getattr(message, "guild", None)
    prefix = db.get_guild_settings(str(guild.id)).get("prefix", "!") if guild is not None and db is not None else "!"
    embed, view = build_help_payload(_bot_mention(bot), author_id=message.author.id, prefix=prefix)
    await message.reply(embed=embed, view=view)


def _is_admin_command(cmd: str) -> bool:
    return cmd in _ADMIN_CMD_NAMES or cmd.startswith(_ADMIN_CMD_PREFIXES)


async def _cmd_set_channel(message, arg: str, logger=None) -> str:
    match = CHANNEL_MENTION_RE.search(arg)
    target_ch_id = match.group(1) if match else str(message.channel.id)
    db.set_guild_bot_channel(str(message.guild.id), target_ch_id)
    if logger:
        logger.working(f"commands: guild {message.guild.id} locked commands to channel {target_ch_id}")
    return f"All bot commands are now restricted to <#{target_ch_id}>."


async def _cmd_set_role(message, arg: str, logger=None) -> str:
    if not arg or arg.lower() in ("clear", "reset", "none", "monarch"):
        db.set_guild_verify_role(str(message.guild.id), "")
        if roles_mgr is not None:
            role, warn = await roles_mgr.ensure_monarch_role(message.guild, logger=logger)
            if role is not None:
                return f"Verifier role reset to default Monarch role ({role.mention})."
            if warn:
                return f"Verifier role reset to default `Monarch` ({warn})."
        return "Verifier role reset to default `Monarch` role."

    guild = message.guild
    match = ROLE_MENTION_RE.search(arg)
    role = None
    if match and hasattr(guild, "get_role"):
        role = guild.get_role(int(match.group(1)))
    elif hasattr(guild, "roles"):
        role = next((r for r in guild.roles if r.name.lower() == arg.lower()), None)
    if role is None:
        return "Role not found. Mention `@Role` or pass the exact role name."

    db.set_guild_verify_role(str(guild.id), str(role.id))
    if logger:
        logger.working(f"commands: guild {guild.id} verifier role set to {role.id}")
    return f"Verifier role set to {role.mention}."


async def _cmd_set_emoji(message, arg: str) -> str:
    if not arg or arg.lower() in ("clear", "reset", "default"):
        db.set_guild_verified_emoji(str(message.guild.id), "")
        return "Verified reaction emoji reset to default."
    db.set_guild_verified_emoji(str(message.guild.id), arg)
    return f"Verified reaction emoji set to {arg}."


async def _cmd_setup_roles(guild, logger=None) -> str:
    if roles_mgr is None:
        return "`roles` plugin is currently disabled."
    monarch, m_warn = await roles_mgr.ensure_monarch_role(guild, logger=logger)
    rank_map, r_warns = await roles_mgr.ensure_rank_roles(guild, logger=logger)
    lines = ["**Role Setup Summary**"]
    if monarch is not None:
        lines.append(f"- **Monarch Verifier:** {monarch.mention}")
    elif m_warn:
        lines.append(f"- **Monarch Verifier:** {m_warn}")
    for tier in db.get_rank_tiers(str(guild.id)):
        role = rank_map.get(tier["rank_key"])
        if role is not None:
            lines.append(f"- **{tier['threshold']} Projects:** {role.mention} (`{tier['color_hex']}`)")
    if r_warns:
        lines.append(f"- **Warnings:** {'; '.join(r_warns)}")
    return "\n".join(lines)


async def _cmd_role_options(guild, arg: str, logger=None) -> str:
    tokens = [t.lower() for t in arg.split() if t]
    if not tokens:
        return (
            "Usage: `roleoptions <enable|disable|mode verified|mode all|stack on|stack off|sync>`"
        )

    action = tokens[0]
    if action in ("enable", "on"):
        db.set_guild_rank_options(str(guild.id), enabled=True)
        return "Automatic rank roles are now **enabled**."
    if action in ("disable", "off"):
        db.set_guild_rank_options(str(guild.id), enabled=False)
        return "Automatic rank roles are now **disabled**."
    if action == "mode" and len(tokens) >= 2 and tokens[1] in ("verified", "all"):
        db.set_guild_rank_options(str(guild.id), count_mode=tokens[1])
        return f"Rank role counting mode set to **{tokens[1]}** projects."
    if action == "stack" and len(tokens) >= 2 and tokens[1] in ("on", "off", "true", "false"):
        stack = tokens[1] in ("on", "true")
        db.set_guild_rank_options(str(guild.id), stack_roles=stack)
        return f"Rank role stacking is now **{'enabled' if stack else 'disabled (replace lower tiers)'}**."
    if action == "sync":
        if roles_mgr is None:
            return "`roles` plugin is currently disabled."
        synced, warns = await roles_mgr.sync_all_guild_ranks(guild, logger=logger)
        warn_note = f"\nWarnings: {'; '.join(warns)}" if warns else ""
        return f"Synced rank roles for **{synced}** server member(s).{warn_note}"
    return "Invalid option. Use `enable`, `disable`, `mode verified|all`, `stack on|off`, or `sync`."


async def _cmd_set_rank_role(guild, arg: str) -> str:
    tokens = arg.split()
    if not tokens or tokens[0].lower() not in ("rising", "skilled", "elite"):
        return "Usage: `setrankrole <rising|skilled|elite> [@role] [#HEX|color] [threshold]`"

    rank_key = tokens[0].lower()
    role_id = None
    color_hex = None
    threshold = None

    for tok in tokens[1:]:
        match = ROLE_MENTION_RE.search(tok)
        if match:
            role_id = match.group(1)
            continue
        if tok.isdigit() and int(tok) >= 1:
            threshold = int(tok)
            continue
        low = tok.lower()
        if low in _RANK_COLOR_PRESETS:
            color_hex = _RANK_COLOR_PRESETS[low]
            continue
        norm = roles_mgr.normalize_hex(tok) if roles_mgr is not None else None
        if norm:
            color_hex = norm
            continue
        return f"Unrecognized argument `{tok}`. Pass `@role`, `#RRGGBB`/color preset, or a project threshold."

    if role_id is None and color_hex is None and threshold is None:
        return "Specify at least one change: `@role`, `#HEX`, or project `threshold`."

    updated = db.upsert_rank_tier(
        str(guild.id),
        rank_key,
        role_id=role_id,
        color_hex=color_hex,
        threshold=threshold,
    )
    edit_warn = ""
    if color_hex and roles_mgr is not None and updated.get("role_id"):
        target_role = roles_mgr._find_role_in_guild(guild, role_id=updated["role_id"])
        if target_role is not None and hasattr(target_role, "edit"):
            try:
                await target_role.edit(
                    colour=roles_mgr.parse_hex_color(color_hex),
                    reason=f"Updated {rank_key} rank role color",
                )
            except (discord.Forbidden, discord.HTTPException) as exc:
                edit_warn = f"\nWarning: saved config, but could not update live Discord role color ({exc})."

    role_txt = f"<@&{updated['role_id']}>" if updated.get("role_id") else updated["role_name"]
    return (
        f"Updated **{updated['role_name']}** (`{rank_key}`): "
        f"role {role_txt} | color `{updated['color_hex']}` | threshold **{updated['threshold']}** projects.{edit_warn}"
    )


def _cmd_set_prefix(guild, arg: str) -> str:
    cleaned = arg.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned) or len(cleaned) > 5:
        return "Prefix must be 1 to 5 non-whitespace characters (example: `!` or `?`)."
    db.set_guild_prefix(str(guild.id), cleaned)
    return f"Command prefix updated to `{cleaned}`."


def _cmd_wom_channel(message, arg: str, logger=None) -> str:
    guild = message.guild
    cleaned = arg.strip()
    low = cleaned.lower()
    if low in ("clear", "reset", "none", "off"):
        db.set_guild_wom_channel(str(guild.id), "")
        return "Wall of Monarch (`wom`) channel cleared."
    if low in ("status", "show"):
        cur = db.get_guild_settings(str(guild.id)).get("wom_channel_id") or ""
        return f"Wall of Monarch channel: <#{cur}>." if cur else "Wall of Monarch channel is not set."

    match = CHANNEL_MENTION_RE.search(cleaned)
    if match:
        target_ch_id = match.group(1)
    elif cleaned.isdigit():
        target_ch_id = cleaned
    elif not cleaned:
        target_ch_id = str(message.channel.id)
    else:
        return "Provide a channel mention (`#channel`), numeric channel ID, or `clear`."

    if hasattr(guild, "get_channel") and guild.get_channel(int(target_ch_id)) is None:
        return f"Channel `{target_ch_id}` was not found in this server."

    db.set_guild_wom_channel(str(guild.id), target_ch_id)
    if logger:
        logger.working(f"commands: guild {guild.id} set WOM channel to {target_ch_id}")
    return f"Wall of Monarch (`wom`) channel set to <#{target_ch_id}>."


def _resolve_channel_id(guild, channel_arg: str) -> tuple[str | None, str | None]:
    cleaned = (channel_arg or "").strip()
    match = CHANNEL_MENTION_RE.search(cleaned)
    channel_id = match.group(1) if match else (cleaned if cleaned.isdigit() else None)
    if not channel_id:
        return None, "Provide a channel mention (`#channel`) or numeric channel ID."
    if hasattr(guild, "get_channel") and guild.get_channel(int(channel_id)) is None:
        return None, f"Channel `{channel_id}` was not found in this server."
    return channel_id, None


def _cmd_set_build_channel(message, kind: str, arg: str, logger=None) -> str:
    guild = message.guild
    self_build = kind in ("ub", "nb")
    cleaned = arg.strip()
    if cleaned.lower() in ("clear", "reset", "none", "off"):
        db.set_guild_build_channel(str(guild.id), "ub" if self_build else "cb", "")
        return f"{'Unique self-build' if self_build else 'Completed guided-build'} channel cleared."
    channel_id, error = _resolve_channel_id(guild, cleaned)
    if error:
        return f"Usage: `set {'ub' if self_build else 'cb'} #channel|channel_id|clear`. {error}"
    cfg = db.get_guild_settings(str(guild.id))
    other_field = "build_guided_channel_id" if self_build else "build_self_channel_id"
    if cfg.get(other_field) and str(cfg[other_field]) == str(channel_id):
        return "Use separate channels for unique self-builds (`ub`) and completed guided builds (`cb`) so portfolio counts stay accurate."
    db.set_guild_build_channel(str(guild.id), "ub" if self_build else "cb", channel_id)
    if logger:
        logger.working(f"commands: guild {guild.id} set {'ub' if self_build else 'cb'} build channel to {channel_id}")
    label = "Unique self-built builds" if self_build else "Completed guided builds"
    return f"{label} will be tracked in <#{channel_id}>. Build submissions in other channels will be ignored."


def _cmd_set_college_drive(guild, arg: str) -> str:
    url_match = re.search(r"https://drive\.google\.com/\S+", arg, flags=re.IGNORECASE)
    if not url_match:
        return "Usage: `set college <college name> <Google Drive folder URL>`."
    url = url_match.group(0).strip("<>.,)")
    college = arg[:url_match.start()].strip().rstrip("|-").strip()
    try:
        link = db.set_college_drive_link(str(guild.id), college, url)
    except ValueError as exc:
        return str(exc)
    return f"Saved the Build Club ID folder for **{link['college_name']}**."


def _cmd_rank_channel(message, arg: str) -> str:
    cleaned = arg.strip()
    if cleaned.lower() in ("clear", "reset", "none", "off"):
        db.set_guild_rank_channel(str(message.guild.id), "")
        return "Scheduled ranking channel cleared."
    if cleaned.lower() in ("status", "show"):
        current = db.get_guild_settings(str(message.guild.id)).get("rank_channel_id") or ""
        return f"Scheduled rankings post in <#{current}>." if current else "Scheduled ranking channel is not set."
    channel_id, error = _resolve_channel_id(message.guild, cleaned)
    if error:
        return f"Usage: `rank #channel|channel_id|status|clear`. {error}"
    db.set_guild_rank_channel(str(message.guild.id), channel_id)
    return f"Daily, weekly, and monthly build rankings will post in <#{channel_id}> (UTC schedule)."


def _cmd_toggle_channel_commands(message, arg: str, disabled: bool) -> str:
    channel_arg = arg.strip()
    if not channel_arg:
        channel_id = str(message.channel.id)
    else:
        channel_id, error = _resolve_channel_id(message.guild, channel_arg)
        if error:
            verb = "disable" if disabled else "enable"
            return f"Usage: `{verb} [#channel|channel_id]`. {error}"
    db.set_command_channel_disabled(str(message.guild.id), channel_id, disabled=disabled)
    return (
        f"Bot commands are disabled in <#{channel_id}>."
        if disabled
        else f"Bot commands are enabled in <#{channel_id}>."
    )


async def _handle_myid(bot, message) -> None:
    guild = getattr(message, "guild", None)
    if guild is None:
        await message.reply("`myid` can only look up college folders inside a server.")
        return
    if db is None:
        await message.reply("Storage plugin (`db.py`) is unavailable.")
        return
    configured = db.list_college_drive_links(str(guild.id))
    names = ", ".join(f"**{row['college_name']}**" for row in configured) if configured else "No college folders are set up yet."
    await message.channel.send(
        f"{message.author.mention} Which college are you from?\n"
        f"Available college folders: {names}\n"
        "Reply with your college name."
    )

    def check(reply):
        return (
            reply.author.id == message.author.id
            and reply.channel.id == message.channel.id
            and bool((reply.content or "").strip())
        )

    try:
        answer = await bot.wait_for("message", check=check, timeout=60.0)
    except asyncio.TimeoutError:
        await message.channel.send(f"{message.author.mention} College lookup timed out. Run `!myid` again when ready.")
        return

    link = db.get_college_drive_link(str(guild.id), answer.content.strip())
    if link:
        await message.channel.send(f"{message.author.mention} Here is the **{link['college_name']}** Build Club ID folder: {link['drive_url']}")
        return
    if configured:
        await message.channel.send(
            f"{message.author.mention} I couldn't find a folder for **{answer.content.strip()}**. "
            "Check the college name or ask a server admin to add its Google Drive folder."
        )
    else:
        await message.channel.send(
            f"{message.author.mention} No college folders are configured yet. A server admin can add one with "
            "`!set college <college name> <Google Drive folder URL>`."
        )


async def _handle_admin_mention(message, normalized: str, cmd: str, logger=None, bot_id: int | None = None) -> None:
    guild = getattr(message, "guild", None)
    if guild is None:
        await message.reply("Server configuration commands must be run inside a server.")
        return
    if db is None:
        await message.reply("Storage plugin (`db.py`) is unavailable.")
        return
    if not is_guild_admin(message.author):
        await message.reply("Only server administrators or managers can change server settings.")
        return

    if cmd == "setchannel" or cmd.startswith("setchannel "):
        reply = await _cmd_set_channel(message, normalized[len("setchannel"):].strip(), logger=logger)
    elif cmd == "clearchannel":
        db.set_guild_bot_channel(str(guild.id), "")
        if logger:
            logger.working(f"commands: guild {guild.id} cleared command channel restriction")
        reply = "Command channel restriction cleared. Commands now work in any channel."
    elif cmd == "setrole" or cmd.startswith("setrole "):
        reply = await _cmd_set_role(message, normalized[len("setrole"):].strip(), logger=logger)
    elif cmd == "setemoji" or cmd.startswith("setemoji "):
        reply = await _cmd_set_emoji(message, normalized[len("setemoji"):].strip())
    elif cmd in ("setuproles", "setup_roles"):
        reply = await _cmd_setup_roles(guild, logger=logger)
    elif cmd in ("roleoptions", "role_options") or cmd.startswith(("roleoptions ", "role_options ")):
        prefix_len = len("role_options") if cmd.startswith("role_options") else len("roleoptions")
        reply = await _cmd_role_options(guild, normalized[prefix_len:].strip(), logger=logger)
    elif cmd.startswith("roles "):
        reply = await _cmd_role_options(guild, normalized[len("roles"):].strip(), logger=logger)
    elif cmd in ("setrankrole", "set_rank_role") or cmd.startswith(("setrankrole ", "set_rank_role ")):
        prefix_len = len("set_rank_role") if cmd.startswith("set_rank_role") else len("setrankrole")
        reply = await _cmd_set_rank_role(guild, normalized[prefix_len:].strip())
    elif cmd in ("setprefix", "set_prefix") or cmd.startswith(("setprefix ", "set_prefix ")):
        prefix_len = len("set_prefix") if cmd.startswith("set_prefix") else len("setprefix")
        reply = _cmd_set_prefix(guild, normalized[prefix_len:].strip())
    elif cmd == "wom" or cmd.startswith("wom "):
        reply = _cmd_wom_channel(message, normalized[len("wom"):].strip(), logger=logger)
    elif cmd == "buildclub" or cmd.startswith("buildclub "):
        if buildclub is None:
            await message.reply("`buildclub` plugin is currently disabled.")
            return
        tokens = normalized[len("buildclub"):].strip().split()
        sub = tokens[0] if tokens else "links"
        embed = buildclub.handle_buildclub_admin(
            guild,
            sub,
            tokens[1:],
            mentions=getattr(message, "mentions", ()),
            bot_id=bot_id,
        )
        await message.reply(embed=embed)
        return
    elif cmd.startswith("set ub ") or cmd == "set ub":
        reply = _cmd_set_build_channel(message, "ub", normalized[len("set ub"):].strip(), logger=logger)
    elif cmd.startswith("set nb ") or cmd == "set nb":
        reply = _cmd_set_build_channel(message, "nb", normalized[len("set nb"):].strip(), logger=logger)
    elif cmd.startswith("set cb ") or cmd == "set cb":
        reply = _cmd_set_build_channel(message, "cb", normalized[len("set cb"):].strip(), logger=logger)
    elif cmd.startswith("set college ") or cmd == "set college":
        reply = _cmd_set_college_drive(guild, normalized[len("set college"):].strip())
    elif cmd == "rank" or cmd.startswith("rank "):
        reply = _cmd_rank_channel(message, normalized[len("rank"):].strip())
    elif cmd == "disable" or cmd.startswith("disable "):
        reply = _cmd_toggle_channel_commands(message, normalized[len("disable"):].strip(), disabled=True)
    elif cmd == "enable" or cmd.startswith("enable "):
        reply = _cmd_toggle_channel_commands(message, normalized[len("enable"):].strip(), disabled=False)
    else:
        reply = build_server_settings_text(guild)
    await message.reply(reply)


def _profile_handlers() -> dict[str, object]:
    if profile is None:
        return {}
    return {
        "profile card": profile.handle_profile_card,
        "pc": profile.handle_profile_card,
        "profile": profile.handle_profile,
        "p": profile.handle_profile,
        "status": profile.handle_status,
        "progress": profile.handle_progress,
        "pr": profile.handle_progress,
        "rank": profile.handle_rank,
        "leaderboard": profile.handle_leaderboard,
        "posts": profile.handle_posts,
        "projects": profile.handle_projects,
    }


def _is_recognized_command(cmd: str) -> bool:
    return (
        _is_admin_command(cmd)
        or cmd in _MSG_BOOL_FLAGS
        or cmd in (
            "register",
            "myid",
            "settings",
            "nickname",
            "set nickname",
            "pcc",
            "ping",
            "invite",
            "help",
            "roles",
            "portfolio",
            "buildclubid",
            "bcid",
            "setbuildclubid",
            "buildclubidset",
            "set",
        )
        or cmd in (
            "profile card",
            "pc",
            "profile",
            "p",
            "status",
            "progress",
            "pr",
            "rank",
            "leaderboard",
            "posts",
            "projects",
        )
        or cmd.startswith((
            "nickname ",
            "set nickname ",
            "pcc ",
            "projects ",
            "myid ",
            "set ",
            "portfolio ",
            "buildclubid ",
            "bcid ",
            "setbuildclubid ",
            "buildclubidset ",
        ))
    )


def _is_recognized_mention(cmd: str) -> bool:
    return cmd == "" or _is_recognized_command(cmd)


def extract_prefix_command(content: str, prefix: str = "!") -> str | None:
    """Extract a recognized command string after prefix, or return None."""
    if not content or not prefix or not content.startswith(prefix):
        return None
    remainder = content[len(prefix):]
    if not remainder or remainder[0].isspace():
        return None
    normalized = " ".join(remainder.split())
    if _is_recognized_command(normalized.lower()):
        return normalized
    return None


def _parse_portfolio_args(bot, message, raw_args: str) -> tuple[object | None, str]:
    bot_id = getattr(getattr(bot, "user", None), "id", None)
    other_mentions = [m for m in getattr(message, "mentions", []) or [] if getattr(m, "id", None) != bot_id]
    target_member = other_mentions[0] if other_mentions else None
    fmt = "pdf"
    for tok in raw_args.split():
        if tok.startswith("<@") and tok.endswith(">"):
            continue
        fmt = tok.lower()
        break
    return target_member, fmt


async def handle_command(bot, message, cmd_text: str, logger=None) -> None:
    normalized = " ".join(cmd_text.split())
    cmd = normalized.lower()
    tag = _bot_mention(bot)

    is_submission = not _is_recognized_mention(cmd) and tracker is not None and tracker.is_submission_attempt(cmd_text)
    command_name = cmd.split(None, 1)[0] if cmd else ""
    disabled_err = check_command_channel_disabled(
        getattr(message, "guild", None),
        getattr(getattr(message, "channel", None), "id", None),
        member=getattr(message, "author", None),
        command=command_name,
    )
    if disabled_err and not is_submission:
        await message.reply(disabled_err)
        return
    if not is_submission:
        channel_err = check_channel_allowed(
            getattr(message, "guild", None),
            getattr(getattr(message, "channel", None), "id", None),
            member=getattr(message, "author", None),
            is_admin_setup=_is_admin_command(cmd),
        )
        if channel_err:
            await message.reply(channel_err)
            return

    if _is_admin_command(cmd):
        bot_id = getattr(getattr(bot, "user", None), "id", None)
        await _handle_admin_mention(message, normalized, cmd, logger=logger, bot_id=bot_id)
        return

    if cmd == "register":
        if register is None:
            await message.reply("`register` plugin is currently disabled.")
            return
        await register.handle_register(bot, message, logger=logger)
        return

    if cmd == "myid":
        await _handle_myid(bot, message)
        return

    if cmd == "set" or cmd.startswith("set "):
        rest = normalized[len("set"):].strip()
        parts = rest.split(None, 1)
        if len(parts) >= 2 and parts[0].lower() in ("nb", "cb", "college"):
            await message.reply("Only server admins or managers can configure build channels and college folders.")
            return
        build_id = parts[0] if parts else ""
        if not build_id:
            await message.reply("Usage: `!set BCL-AECWB-0154` to link your Build Club ID.")
            return
        if not POGO_ID_RE.fullmatch(build_id):
            await message.reply("Use the Pogo ID format `BCL-AECWB-0154` with `!set <id>`. Your ID must start with `BCL-` and end with four digits.")
            return
        if buildclub is None:
            await message.reply("`buildclub` plugin is currently disabled.")
            return
        guild = getattr(message, "guild", None)
        cur_prefix = db.get_guild_settings(str(guild.id)).get("prefix", "!") if guild is not None and db is not None else "!"
        embed = buildclub.handle_buildclubid(
            guild,
            message.author,
            prefix=cur_prefix,
            raw_id=build_id,
            club_name=parts[1] if len(parts) > 1 else None,
        )
        await message.reply(embed=embed)
        return

    if cmd == "portfolio" or cmd.startswith("portfolio "):
        if portfolio is None:
            await message.reply("`portfolio` plugin is currently disabled.")
            return
        target_member, fmt = _parse_portfolio_args(bot, message, normalized[len("portfolio"):].strip())
        await portfolio.handle_portfolio(message, target_member=target_member, fmt=fmt, bot_mention=tag)
        return

    if cmd in ("buildclubid", "bcid", "setbuildclubid", "buildclubidset") or cmd.startswith(
        ("buildclubid ", "bcid ", "setbuildclubid ", "buildclubidset ")
    ):
        if buildclub is None:
            await message.reply("`buildclub` plugin is currently disabled.")
            return
        first_tok = normalized.split(None, 1)
        rest = first_tok[1].strip() if len(first_tok) > 1 else ""
        parts = rest.split(None, 1)
        raw_id = parts[0] if parts else None
        club_name = parts[1] if len(parts) > 1 else None
        guild = getattr(message, "guild", None)
        cur_prefix = db.get_guild_settings(str(guild.id)).get("prefix", "!") if guild is not None and db is not None else "!"
        embed = buildclub.handle_buildclubid(guild, message.author, prefix=cur_prefix, raw_id=raw_id, club_name=club_name)
        await message.reply(embed=embed)
        return

    if cmd == "roles":
        if roles_mgr is None:
            await message.reply("`roles` plugin is currently disabled.")
            return
        embed = roles_mgr.build_roles_embed(getattr(message, "guild", None), member=getattr(message, "author", None))
        await message.reply(embed=embed)
        return

    if cmd == "projects" or cmd.startswith("projects "):
        if profile is None:
            await message.reply("`profile` plugin is currently disabled.")
            return
        bot_id = getattr(getattr(bot, "user", None), "id", None)
        other_mentions = [m for m in getattr(message, "mentions", []) or [] if getattr(m, "id", None) != bot_id]
        target_member = other_mentions[0] if other_mentions else None
        await profile.handle_projects(message, bot_mention=tag, target_member=target_member)
        return

    if cmd in ("profile card", "pc", "profile", "p", "status", "progress", "pr", "rank", "leaderboard", "posts"):
        handlers = _profile_handlers()
        if not handlers:
            await message.reply("`profile` plugin is currently disabled.")
            return
        await handlers[cmd](message, bot_mention=tag)
        return

    if cmd in _MSG_BOOL_FLAGS:
        if msg_mgr is None:
            await message.reply("`msg` plugin is currently disabled.")
            return
        method_name, flag = _MSG_BOOL_FLAGS[cmd]
        await getattr(msg_mgr, method_name)(message, flag, bot_mention=tag, logger=logger)
        return

    if cmd == "settings":
        if msg_mgr is None:
            await message.reply("`msg` plugin is currently disabled.")
            return
        await msg_mgr.handle_settings(message, bot_mention=tag)
        return

    if cmd == "nickname" or cmd.startswith(("nickname ", "set nickname ")) or cmd == "set nickname":
        if msg_mgr is None:
            await message.reply("`msg` plugin is currently disabled.")
            return
        prefix = "set nickname" if cmd.startswith("set nickname") else "nickname"
        await msg_mgr.handle_nickname(message, normalized[len(prefix):].strip(), bot_mention=tag, logger=logger)
        return

    if cmd == "pcc" or cmd.startswith("pcc "):
        if card is None:
            await message.reply("`card` plugin is currently disabled.")
            return
        await card.handle_pcc(message, args_text=normalized[3:].strip(), bot_mention=tag)
        return

    if cmd == "ping":
        await message.reply(build_ping_text(bot))
    elif cmd == "invite":
        await message.reply(f"**Invite Bot:** {build_invite_url()}")
    elif cmd in ("help", ""):
        await handle_help(bot, message)
    elif is_submission:
        await tracker.track_message(message, logger=logger, text_override=cmd_text)
    else:
        await message.reply(f"Unknown command `{cmd}`. Use `/help` or {tag} `help` to see available commands.")


def run(logger=None) -> None:
    """Entry point for @mention command router."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("commands: command router & help ready")
