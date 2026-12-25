"""Mention command router, help pagination, and server channel/role config."""

import asyncio
import math
import re

import discord

from _utils import bot_mention as _bot_mention
from _utils import check_bot_owner, is_guild_admin, optional_import

buildclub = optional_import("buildclub")
card = optional_import("card")
cred = optional_import("cred")
db = optional_import("db")
msg_mgr = optional_import("msg")
portfolio = optional_import("portfolio")
profile = optional_import("profile")
register = optional_import("register")
roles_mgr = optional_import("roles")
shop = optional_import("shop")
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
    "autosetall",
    "stickformat",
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
    "stickformat ",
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
            "Bot Guide - Getting Started & Build Posts",
            f"Use `/` slash commands, `{prefix}` prefix commands, or tag {tag} before a command.\n\n"
            f"- `/register` | `{prefix}register` - Register and receive a Higharch ID.\n"
            f"- `/buildclubid` | `{prefix}set <BCL-ID>` | `{prefix}buildclubid` | `{prefix}bcid` - Link, view, or clear your Pogo Build Club ID. Prefix aliases also include `{prefix}setbuildclubid` and `{prefix}buildclubidset`.\n"
            f"- `{prefix}myid` - Choose your college and get its configured Build Club ID folder.\n"
            f"- `{prefix}format` - Show the message format for build submissions.\n"
            f"- `/post` - Submit a build with a title and description; your linked ID is used unless you provide `unique_id`.\n\n"
            "**Message post format** (include a description; attachments are optional):\n"
            "```\n"
            "id: BCL-AECWB-0154\n"
            "project name: Your project name\n"
            "description: Example: A Discord bot that records project submissions, tracks builder progress, and lets moderators verify completed work.\n"
            "tech stack: Python, Discord.py, SQLite\n"
            "```\n"
            "Replace the example details with your own project description.\n"
            "Use your linked Pogo Build Club ID, or your registered `HA-XXXX` ID. Posts are tracked in configured build channels and verified by a Monarch tick reaction.",
        ),
        (
            "Bot Guide - Profiles, Projects & Portfolios",
            f"- `/profile` | `/p` | `{prefix}profile` | `{prefix}p` [@member] - View a profile.\n"
            f"- `/profile_card` | `/pc` | `{prefix}profile card` | `{prefix}pc` [@member] - View a profile card.\n"
            f"- `/pcc` | `{prefix}pcc [1-6|background] [color] [ID text color]` - View or customize your card background and colors.\n"
            f"- `/shop` | `{prefix}shop` - Browse frames, profile titles, and stickers with your ArchGems (AG).\n"
            f"- `/buy <item>` | `{prefix}buy <item>` - Unlock and equip a shop item.\n"
            f"- `/equip <item>` | `{prefix}equip <item>` - Equip an owned item or reset with `standard`.\n"
            f"- `/status` | `{prefix}status` - View account status, notification settings, and last post.\n"
            f"- `/progress` | `/pr` | `{prefix}progress` | `{prefix}pr` - See your three rank goals and status in a progress image.\n"
            f"- `/balance` | `/bal` | `{prefix}balance` | `{prefix}bal` - View your ArchGems balance.\n"
            f"- `/posts` | `{prefix}posts` - View your recent tracked posts.\n"
            f"- `/projects [member]` | `{prefix}projects [@member]` - List tracked projects.\n"
            f"- `/portfolio [member] [format]` | `{prefix}portfolio [@member] [pdf|md|txt]` - Export a project portfolio.\n"
            f"- `/rank` | `{prefix}rank` - View your leaderboard rank.\n"
            f"- `/leaderboard` | `{prefix}leaderboard` - View the top builders.\n"
            f"- `/roles` | `{prefix}roles` - View verifier role, rank tiers, and your progress.",
        ),
        (
            "Bot Guide - Notifications & Utility",
            f"- `/nickname <name>` | `{prefix}nickname <name|clear>` | `{prefix}set nickname <name>` - Set or clear your nickname.\n"
            f"- `/mute` | `{prefix}mute` or `{prefix}mute updates` - Mute bot notifications.\n"
            f"- `/unmute` | `{prefix}unmute` or `{prefix}unmute updates` - Turn notifications back on.\n"
            f"- `/dm enabled:true|false` | `{prefix}dm on` | `{prefix}dm off` - Choose DMs or the server channel for updates. Prefix aliases include `{prefix}route dm`, `{prefix}set dm`, `{prefix}route server`, and `{prefix}set server`.\n"
            f"- `/settings` | `{prefix}settings` - View nickname, mute, and delivery settings.\n"
            f"- `/ping` | `{prefix}ping` - Check bot responsiveness and latency.\n"
            f"- `/invite` | `{prefix}invite` - Get the bot invite link.\n"
            f"- `/help` | `{prefix}help` | {tag} `help` - Open this guide.",
        ),
        (
            "Bot Guide - Admin: Channels & Build Setup",
            "Admin commands require server administrator or manager permissions.\n\n"
            f"- `/set_channel [channel]` | `{prefix}setchannel [#channel]` - Restrict bot commands to one channel; prefix form defaults to the current channel.\n"
            f"- `/clear_channel` | `{prefix}clearchannel` - Remove the command channel restriction.\n"
            f"- `{prefix}set ub #channel|id` or `{prefix}set nb #channel|id` - Set the unique self-built channel (`nb` is an alias).\n"
            f"- `{prefix}set cb #channel|id` - Set the completed guided-build channel. Use `clear` to unset either channel.\n"
            f"- `{prefix}rank #channel|status|clear` - Set, view, or clear the daily, weekly, and monthly rankings channel (UTC).\n"
            f"- `/wom [channel]` | `{prefix}wom #channel|status|clear` - Set, view, or clear the Wall of Monarch channel.\n"
            f"- `{prefix}set college <name> <Google Drive folder URL>` - Add a college folder for `{prefix}myid`.\n"
            f"- `{prefix}stickformat <#channel|id|all>` - Post or update and pin the build format in configured UB/CB channels.\n"
            f"- `/server_settings` | `{prefix}serversettings` or `{prefix}server_settings` - View server command channel, build channels, verifier, and rank settings.",
        ),
        (
            "Bot Guide - Admin: Roles, IDs & Controls",
            "Admin commands require server administrator or manager permissions.\n\n"
            f"- `/setup_roles` | `{prefix}setuproles` or `{prefix}setup_roles` - Create or check Monarch and rank roles.\n"
            f"- `{prefix}autosetall` - Set up roles, answer prompts for missing UB/CB, rankings, and WOM channels, then review duplicate role cleanup.\n"
            f"- `/role_options` | `{prefix}roleoptions` or `{prefix}role_options` - Configure automatic rank roles. Prefix forms: `{prefix}roleoptions enable|disable`, `{prefix}roleoptions mode verified|all`, `{prefix}roleoptions stack on|off`, `{prefix}roleoptions sync`; `{prefix}roles` accepts these too.\n"
            f"- `/set_rank_role` | `{prefix}setrankrole` or `{prefix}set_rank_role` - Customize a tier. Prefix syntax: `<rising|skilled|elite> [@role] [color] [threshold]`.\n"
            f"- `/set_role [role]` | `{prefix}setrole [@role|monarch]` - Set the verifier role; omit or use `monarch` to reset it.\n"
            f"- `/set_verified_emoji [emoji]` | `{prefix}setemoji [emoji|clear]` - Set or reset the verified reaction.\n"
            f"- `/buildclub` | `{prefix}buildclub links|link|unlink` - Administer Build Club ID links.\n"
            f"- `/set_prefix <prefix>` | `{prefix}setprefix <prefix>` or `{prefix}set_prefix <prefix>` - Change the server prefix.\n"
            f"- `{prefix}disable [#channel]` / `{prefix}enable [#channel]` - Disable or restore commands in the current or named channel.\n"
            f"- `/resetall` | `{prefix}resetall` - Bot owner only: confirm and clear user, post, rank, and shop records.\n"
            f"- `/help` - Browse all help pages with the page buttons.",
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
        super().__init__(timeout=900)
        self.pages = pages
        self.author_id = author_id
        self.index = 0
        self.message = None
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

    async def on_timeout(self) -> None:
        for item in self.children:
            item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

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
    view.message = await message.reply(embed=embed, view=view)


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


def _find_duplicate_managed_roles(guild) -> list[object]:
    if guild is None or db is None:
        return []
    cfg = db.get_guild_settings(str(guild.id))
    managed_names = {"monarch", "rising builder", "skilled builder", "elite builder"}
    keep_ids: dict[str, set[str]] = {}

    verifier_id = str(cfg.get("verify_role_id") or "")
    if verifier_id:
        role = guild.get_role(int(verifier_id)) if verifier_id.isdigit() and hasattr(guild, "get_role") else None
        if role is not None:
            name = " ".join(role.name.casefold().split())
            managed_names.add(name)
            keep_ids.setdefault(name, set()).add(str(role.id))

    for tier in db.get_rank_tiers(str(guild.id)):
        name = " ".join(str(tier.get("role_name") or "").casefold().split())
        if name:
            managed_names.add(name)
        role_id = str(tier.get("role_id") or "")
        role = guild.get_role(int(role_id)) if role_id.isdigit() and hasattr(guild, "get_role") else None
        if role is not None:
            role_name = " ".join(role.name.casefold().split())
            managed_names.add(role_name)
            keep_ids.setdefault(role_name, set()).add(str(role.id))

    groups: dict[str, list[object]] = {}
    for role in getattr(guild, "roles", []) or []:
        name = " ".join(str(getattr(role, "name", "")).casefold().split())
        if name in managed_names:
            groups.setdefault(name, []).append(role)

    duplicates: list[object] = []
    for name, roles in groups.items():
        if len(roles) < 2:
            continue
        configured_ids = keep_ids.get(name, set())
        if configured_ids:
            duplicates.extend(role for role in roles if str(role.id) not in configured_ids)
        else:
            keeper = min(roles, key=lambda role: int(getattr(role, "id", 0)))
            duplicates.extend(role for role in roles if role.id != keeper.id)
    return duplicates


class AutoSetAllConfirmationView(discord.ui.View):
    def __init__(self, guild, initiating_user_id: int, setup_summary: str, duplicates: list[object], logger=None) -> None:
        super().__init__(timeout=180)
        self.guild = guild
        self.initiating_user_id = initiating_user_id
        self.setup_summary = setup_summary
        self.duplicates = duplicates
        self.logger = logger
        self.message = None

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.initiating_user_id:
            await interaction.response.send_message("Only the admin who started `!autosetall` can confirm this cleanup.", ephemeral=True)
            return False
        if not is_guild_admin(interaction.user):
            await interaction.response.send_message("You need server admin permissions to confirm role cleanup.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Yes, delete duplicates", style=discord.ButtonStyle.danger)
    async def confirm_delete(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        await interaction.response.edit_message(content="Removing duplicate role names…", embed=None, view=None)
        deleted: list[str] = []
        failed: list[str] = []
        for role in self.duplicates:
            try:
                await role.delete(reason=f"Duplicate role cleanup confirmed by {interaction.user}")
                deleted.append(role.name)
            except (discord.Forbidden, discord.HTTPException, AttributeError) as exc:
                failed.append(f"{role.name} ({exc})")
        lines = [self.setup_summary]
        lines.append(f"Deleted **{len(deleted)}** duplicate role(s)." if deleted else "No duplicate roles were deleted.")
        if failed:
            lines.append("Could not delete: " + ", ".join(failed))
        await interaction.followup.send("\n".join(lines), ephemeral=True)
        if self.logger:
            self.logger.working(f"commands: autosetall deleted {len(deleted)} duplicate roles in guild {self.guild.id}")

    @discord.ui.button(label="No, keep them", style=discord.ButtonStyle.secondary)
    async def cancel_delete(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        await interaction.response.edit_message(
            content=f"Cancelled. No duplicate roles were deleted.\n{self.setup_summary}",
            embed=None,
            view=None,
        )

    async def on_timeout(self) -> None:
        if self.message is None:
            return
        for item in self.children:
            item.disabled = True
        try:
            await self.message.edit(view=self)
        except discord.HTTPException:
            pass


async def _prompt_missing_autosetall_channels(bot, message, guild) -> list[str]:
    if db is None:
        return []
    wait_for = getattr(bot, "wait_for", None)
    settings = db.get_guild_settings(str(guild.id))
    missing = (
        ("UB unique self-build channel", "build_self_channel_id", "ub"),
        ("CB completed guided-build channel", "build_guided_channel_id", "cb"),
        ("scheduled rankings channel", "rank_channel_id", "rank"),
        ("Wall of Monarch channel", "wom_channel_id", "wom"),
    )
    results: list[str] = []

    for label, field, kind in missing:
        if settings.get(field):
            continue
        if wait_for is None:
            results.append(f"- {label}: not set; use the matching channel command later.")
            continue

        prompted_result = False
        for attempt in range(3):
            instruction = (
                f"{message.author.mention}, which channel should I use for the **{label}**? "
                "Reply with a channel mention or ID, or `skip`."
            )
            if attempt:
                instruction = f"I couldn't use that channel. Send a valid text channel mention/ID, or `skip` to leave it unset."
            await message.channel.send(instruction)

            def check(reply):
                return (
                    getattr(getattr(reply, "author", None), "id", None) == message.author.id
                    and getattr(getattr(reply, "channel", None), "id", None) == message.channel.id
                )

            try:
                answer = await wait_for("message", check=check, timeout=60.0)
            except asyncio.TimeoutError:
                results.append(f"- {label}: left unset (setup prompt timed out).")
                return results

            raw = (getattr(answer, "content", "") or "").strip()
            if raw.lower() in ("skip", "none", "later", "cancel"):
                results.append(f"- {label}: skipped.")
                prompted_result = True
                break

            candidate, error = _resolve_channel_id(guild, raw)
            channel = guild.get_channel(int(candidate)) if candidate and hasattr(guild, "get_channel") else None
            if error or channel is None or not hasattr(channel, "send"):
                continue

            if kind in ("ub", "cb"):
                other_field = "build_guided_channel_id" if kind == "ub" else "build_self_channel_id"
                if str(settings.get(other_field) or "") == str(candidate):
                    await message.channel.send("UB and CB need separate channels so build counts stay accurate.")
                    continue
                db.set_guild_build_channel(str(guild.id), kind, candidate)
            elif kind == "rank":
                db.set_guild_rank_channel(str(guild.id), candidate)
            else:
                db.set_guild_wom_channel(str(guild.id), candidate)
            settings[field] = str(candidate)
            results.append(f"- {label}: set to <#{candidate}>.")
            prompted_result = True
            break

        if not prompted_result:
            results.append(f"- {label}: left unset after 3 invalid replies.")

    return results


async def _handle_autosetall(bot, message, logger=None) -> None:
    guild = getattr(message, "guild", None)
    if guild is None:
        await message.reply("`autosetall` can only run inside a server.")
        return
    if roles_mgr is None:
        await message.reply("`roles` plugin is currently disabled, so `autosetall` cannot set up roles.")
        return
    setup_summary = await _cmd_setup_roles(guild, logger=logger)
    channel_results = await _prompt_missing_autosetall_channels(bot, message, guild)
    if channel_results:
        setup_summary += "\n\n**Channel setup**\n" + "\n".join(channel_results)
    synced, sync_warnings = await roles_mgr.sync_all_guild_ranks(guild, logger=logger)
    setup_summary += f"\n- Existing member ranks synced: {synced}"
    if sync_warnings:
        setup_summary += "\n- **Rank sync notes:** " + "; ".join(sync_warnings)
    duplicates = _find_duplicate_managed_roles(guild)
    if not duplicates:
        await message.reply(f"{setup_summary}\nNo unused duplicate managed roles found.")
        return

    shown_roles = duplicates[:20]
    duplicate_list = "\n".join(f"- {role.mention} (`{role.name}` | `{role.id}`)" for role in shown_roles)
    if len(duplicates) > len(shown_roles):
        duplicate_list += f"\n- And {len(duplicates) - len(shown_roles)} more duplicate role(s)."
    view = AutoSetAllConfirmationView(guild, message.author.id, setup_summary, duplicates, logger=logger)
    view.message = await message.reply(
        f"{setup_summary}\n\n**Are you sure you want to delete these duplicate roles|**\n"
        f"Deleting a role also removes it from members and role-based permissions.\n{duplicate_list}",
        view=view,
    )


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
        return "Prefix must be 1 to 5 non-whitespace characters (example: `!` or `|`)."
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


def build_post_format_text(prefix: str = "!") -> str:
    return (
        "**Build submission format** (include a description; attach files to the same message):\n"
        "```text\n"
        "id: BCL-AECWB-0154\n"
        "project name: Your project name\n"
        "description: Explain what you built and what it does.\n"
        "tech stack: Python, Discord.py, SQLite\n"
        "```\n"
        f"Use your own Pogo ID. Link it first with `{prefix}set BCL-AECWB-0154`."
    )


def build_sticky_format_embed() -> discord.Embed:
    embed = discord.Embed(
        title="Build Submission Format",
        description=(
            "Post a completed build in this channel using the format below. "
            "Include a description. Attach supporting files to the same message if you have them."
        ),
        color=discord.Color.from_rgb(74, 89, 100),
    )
    embed.add_field(
        name="Copy this format",
        value=(
            "```text\n"
            "id: BCL-AECWB-0154\n"
            "project name: Your project name\n"
            "description: Explain what you built and what it does.\n"
            "tech stack: Python, Discord.py, SQLite\n"
            "```"
        ),
        inline=False,
    )
    embed.add_field(name="ID", value="Use the Pogo ID you linked with the server's `set <id>` command.", inline=True)
    embed.add_field(name="Build channel", value="`UB` = unique self-built  |  `CB` = completed guided build", inline=True)
    embed.set_footer(text="Pinned by Higharch Bot")
    return embed


async def _publish_sticky_format(guild, channel, logger=None) -> tuple[str, bool]:
    message = None
    old_id = db.get_sticky_format_message(str(guild.id), str(channel.id))
    if old_id and hasattr(channel, "fetch_message"):
        try:
            message = await channel.fetch_message(int(old_id))
        except discord.NotFound:
            message = None
        except discord.HTTPException as exc:
            return f"Could not update the existing format note in <#{channel.id}>: {exc}", False

    embed = build_sticky_format_embed()
    if message is not None:
        await message.edit(embed=embed)
        action = "Updated"
    else:
        message = await channel.send(embed=embed)
        db.set_sticky_format_message(str(guild.id), str(channel.id), str(message.id))
        action = "Posted"

    pinned = bool(getattr(message, "pinned", False))
    if not pinned:
        try:
            await message.pin(reason="Keep the build submission format visible in the UB/CB channel")
            pinned = True
        except discord.HTTPException as exc:
            if logger:
                logger.warn(f"commands: format note posted in {channel.id} but could not be pinned ({exc})")
    return f"{action} the format note in <#{channel.id}>" + (" and pinned it." if pinned else "; I could not pin it (check Manage Messages)."), pinned


async def _cmd_stick_format(guild, arg: str, logger=None) -> str:
    cfg = db.get_guild_settings(str(guild.id))
    allowed = {
        str(channel_id)
        for channel_id in (cfg.get("build_self_channel_id"), cfg.get("build_guided_channel_id"))
        if channel_id
    }
    if not allowed:
        return "Set the UB and/or CB channel first with `!set ub #channel` or `!set cb #channel`."

    cleaned = arg.strip()
    if cleaned.lower() == "all":
        targets = sorted(allowed)
    else:
        target, error = _resolve_channel_id(guild, cleaned)
        if error:
            return f"Usage: `stickformat <channel_id|#channel|all>`. {error}"
        if target not in allowed:
            return "`stickformat` only works in the configured UB and CB channels. Use `all` for both."
        targets = [target]

    results = []
    for target_id in targets:
        channel = guild.get_channel(int(target_id)) if hasattr(guild, "get_channel") else None
        if channel is None:
            results.append(f"Could not find <#{target_id}> in this server.")
            continue
        try:
            result, _pinned = await _publish_sticky_format(guild, channel, logger=logger)
        except discord.HTTPException as exc:
            result = f"Could not post the format note in <#{target_id}>: {exc}"
        results.append(result)
    return "\n".join(results)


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


async def _handle_admin_mention(
    message,
    normalized: str,
    cmd: str,
    logger=None,
    bot_id: int | None = None,
    bot=None,
) -> None:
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
    elif cmd == "autosetall":
        await _handle_autosetall(bot, message, logger=logger)
        return
    elif cmd == "stickformat" or cmd.startswith("stickformat "):
        reply = await _cmd_stick_format(guild, normalized[len("stickformat"):].strip(), logger=logger)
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


_RESETALL_PROMPT = (
    "**Are you sure?** This will delete all user accounts, tracked posts, Build Club links, "
    "ArchGems/shop purchases, awarded ranks, first rank achievements, and ranking period logs "
    "**across ALL servers** (server channel and role settings will be kept). This cannot be undone."
)


class ResetAllConfirmationView(discord.ui.View):
    """Owner-only confirmation view for deleting all user and activity records."""

    def __init__(self, client, owner_id: int, logger=None) -> None:
        super().__init__(timeout=60)
        self.client = client
        self.owner_id = owner_id
        self.logger = logger
        self.message = None
        self._handled = False

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if self._handled:
            await interaction.response.send_message("This reset confirmation has already finished.", ephemeral=True)
            return False
        if getattr(interaction.user, "id", None) != self.owner_id:
            await interaction.response.send_message("Only the bot owner can use this command.", ephemeral=True)
            return False
        ok, err = await check_bot_owner(self.client, interaction.user, logger=self.logger)
        if self._handled:
            await interaction.response.send_message("This reset confirmation has already finished.", ephemeral=True)
            return False
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return False
        if not ok:
            await interaction.response.send_message("Only the bot owner can use this command.", ephemeral=True)
            return False
        self._handled = True
        self.stop()
        return True

    @discord.ui.button(label="Yes, delete all records", style=discord.ButtonStyle.danger)
    async def confirm_reset(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        if db is None:
            await interaction.response.edit_message(content="Storage plugin (`db.py`) is unavailable.", view=None)
            return
        try:
            deleted = await asyncio.to_thread(db.reset_user_records)
        except Exception as exc:
            if self.logger:
                self.logger.error(f"commands: resetall failed for owner {interaction.user.id}: {exc}")
            await interaction.response.edit_message(
                content="Failed to reset database records. Check bot logs for details.",
                view=None,
            )
            return
        summary = ", ".join(f"{table}: {count}" for table, count in deleted.items())
        if self.logger:
            self.logger.working(f"commands: bot owner {interaction.user.id} reset user records ({summary})")
        await interaction.response.edit_message(
            content=(
                "Deleted all user, post, link, shop, rank, first rank achievements, and ranking period records "
                "across ALL servers (server channel and role settings kept).\n"
                f"Cleared: {summary}"
            ),
            view=None,
        )

    @discord.ui.button(label="No, cancel", style=discord.ButtonStyle.secondary)
    async def cancel_reset(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        await interaction.response.edit_message(
            content="Cancelled. No database records were deleted.",
            view=None,
        )

    async def on_timeout(self) -> None:
        if self._handled:
            return
        self._handled = True
        for item in self.children:
            item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


async def handle_resetall_message(
    bot,
    message,
    logger=None,
    *,
    verified_owner: bool = False,
) -> None:
    """Prompt the bot owner to confirm wiping user and activity records."""
    if not verified_owner:
        ok, err = await check_bot_owner(bot, getattr(message, "author", None), logger=logger)
        if err:
            await message.reply(err)
            return
        if not ok:
            await message.reply("Only the bot owner can use this command.")
            return
    if db is None:
        await message.reply("Storage plugin (`db.py`) is unavailable.")
        return
    view = ResetAllConfirmationView(bot, message.author.id, logger=logger)
    view.message = await message.reply(_RESETALL_PROMPT, view=view)


async def handle_resetall_interaction(client, interaction: discord.Interaction, logger=None) -> None:
    """Slash handler prompting the bot owner to confirm wiping user and activity records."""
    extras = getattr(interaction, "extras", None)
    if not (isinstance(extras, dict) and extras.get("higharch_owner_verified")):
        ok, err = await check_bot_owner(client, getattr(interaction, "user", None), logger=logger)
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        if not ok:
            await interaction.response.send_message("Only the bot owner can use this command.", ephemeral=True)
            return
    if db is None:
        await interaction.response.send_message("Storage plugin (`db.py`) is unavailable.", ephemeral=True)
        return
    view = ResetAllConfirmationView(client, interaction.user.id, logger=logger)
    await interaction.response.send_message(_RESETALL_PROMPT, view=view, ephemeral=True)
    if hasattr(interaction, "original_response"):
        try:
            view.message = await interaction.original_response()
        except Exception as exc:
            if logger and hasattr(logger, "warn"):
                logger.warn(f"commands: could not bind slash resetall confirmation message: {exc}")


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
        "balance": profile.handle_balance,
        "bal": profile.handle_balance,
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
            "format",
            "settings",
            "nickname",
            "set nickname",
            "pcc",
            "shop",
            "buy",
            "equip",
            "balance",
            "bal",
            "ping",
            "invite",
            "help",
            "resetall",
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
            "buy ",
            "equip ",
            "projects ",
            "myid ",
            "format ",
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
    channel_err = None if is_submission else check_channel_allowed(
        getattr(message, "guild", None),
        getattr(getattr(message, "channel", None), "id", None),
        member=getattr(message, "author", None),
        is_admin_setup=_is_admin_command(cmd),
    )

    if cmd == "resetall":
        if disabled_err or channel_err:
            owner_ok, owner_err = await check_bot_owner(bot, getattr(message, "author", None), logger=logger)
            if owner_err:
                await message.reply(owner_err)
                return
            if not owner_ok:
                await message.reply(disabled_err or channel_err)
                return
            await handle_resetall_message(bot, message, logger=logger, verified_owner=True)
            return
        await handle_resetall_message(bot, message, logger=logger)
        return

    if disabled_err and not is_submission:
        await message.reply(disabled_err)
        return
    if channel_err:
        await message.reply(channel_err)
        return

    if _is_admin_command(cmd):
        bot_id = getattr(getattr(bot, "user", None), "id", None)
        await _handle_admin_mention(message, normalized, cmd, logger=logger, bot_id=bot_id, bot=bot)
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

    if cmd == "format":
        guild = getattr(message, "guild", None)
        prefix = db.get_guild_settings(str(guild.id)).get("prefix", "!") if guild is not None and db is not None else "!"
        await message.reply(build_post_format_text(prefix=prefix))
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
            await message.reply("Use the Pogo ID format `BCL-AECWB-0154` with the server's `set <id>` command. Your ID must start with `BCL-` and end with four digits.")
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

    if cmd in ("profile card", "pc", "profile", "p", "status", "progress", "pr", "balance", "bal", "rank", "leaderboard", "posts"):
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

    if cmd == "shop":
        if shop is None:
            await message.reply("`shop` plugin is currently disabled.")
            return
        await shop.handle_shop(message)
        return

    if cmd == "buy" or cmd.startswith("buy "):
        if shop is None:
            await message.reply("`shop` plugin is currently disabled.")
            return
        await shop.handle_buy(message, normalized[len("buy"):].strip())
        return

    if cmd == "equip" or cmd.startswith("equip "):
        if shop is None:
            await message.reply("`shop` plugin is currently disabled.")
            return
        await shop.handle_equip(message, normalized[len("equip"):].strip())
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
