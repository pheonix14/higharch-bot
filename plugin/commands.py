"""Mention command router, help pagination, and server channel/role config."""

import math
import re

import discord

from _utils import bot_mention as _bot_mention
from _utils import is_guild_admin, optional_import

card = optional_import("card")
cred = optional_import("cred")
db = optional_import("db")
msg_mgr = optional_import("msg")
profile = optional_import("profile")
register = optional_import("register")
tracker = optional_import("tracker")

CHANNEL_MENTION_RE = re.compile(r"<#(\d+)>")
ROLE_MENTION_RE = re.compile(r"<@&(\d+)>")

_ADMIN_CMD_NAMES = frozenset({"setchannel", "clearchannel", "serversettings", "server_settings", "setrole", "setemoji"})
_ADMIN_CMD_PREFIXES = ("setchannel ", "setrole ", "setemoji ")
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


def build_invite_url() -> str:
    client_id = cred.get_cred("DISCORD_CLIENT_ID", "") if cred else ""
    return (
        f"https://discord.com/oauth2/authorize"
        f"?client_id={client_id}&permissions=274877975552&scope=bot%20applications.commands"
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


def build_server_settings_text(guild) -> str:
    if guild is None:
        return "Server settings can only be viewed inside a server."
    if db is None:
        return "Storage plugin (`db.py`) is unavailable."
    cfg = db.get_guild_settings(str(guild.id))
    ch = f"<#{cfg['bot_channel_id']}>" if cfg.get("bot_channel_id") else "All channels (unrestricted)"
    role = f"<@&{cfg['verify_role_id']}>" if cfg.get("verify_role_id") else "Default (Admin role / Administrators)"
    emoji = cfg.get("verified_emoji") or "Default check tick"
    return (
        f"**Server Settings - {guild.name}**\n"
        f"- **Command Channel:** {ch}\n"
        f"- **Verifier Role:** {role}\n"
        f"- **Verified Reaction:** {emoji}"
    )


def build_help_pages(tag: str = "@bot") -> list[discord.Embed]:
    sections = [
        (
            "Bot Guide - Overview & Post Format",
            f"Use `/` slash commands or tag {tag} before a command (example: `/register` or {tag} `register`).\n\n"
            "**Tracking Posts Format** (attachments optional, description > 60 chars):\n"
            "```\n"
            "id: HA-1A2B\n"
            "title: Your title\n"
            "description: Your detailed description (more than 60 characters)...\n"
            "```\n"
            "Admins / verifier role can click the tick reaction on a post to mark it verified.",
        ),
        (
            "Bot Guide - Profile & Custom Cards",
            f"- `/register` | {tag} `register` - Register and get a Unique ID\n"
            f"- `/p` | `/profile` | {tag} `p` - View your profile\n"
            f"- `/status` | {tag} `status` - Account and last post status\n"
            f"- `/pr` | `/progress` | {tag} `pr` - Tracked posts, XP, and level\n"
            f"- `/pc` | `/profile_card` | {tag} `pc` - Visual PNG profile card\n"
            f"- `/pcc` | {tag} `pcc` - Customize card background and colors",
        ),
        (
            "Bot Guide - Tracking & Leaderboard",
            f"- `/post` - Submit tracked post (description > 60 chars)\n"
            f"- `/posts` | {tag} `posts` - View your recent tracked posts\n"
            f"- `/projects` | {tag} `projects` - List tracked projects\n"
            f"- `/rank` | {tag} `rank` - View your leaderboard rank\n"
            f"- `/leaderboard` | {tag} `leaderboard` - Top users leaderboard",
        ),
        (
            "Bot Guide - Messages, DM & Utility",
            f"- `/nickname` | {tag} `nickname <name>` - Set or clear nickname\n"
            f"- `/mute` | {tag} `mute` - Mute updates/congratulations\n"
            f"- `/unmute` | {tag} `unmute` - Unmute updates\n"
            f"- `/dm` | {tag} `dm on` / `dm off` - Wire updates to DM or server\n"
            f"- `/settings` | {tag} `settings` - View message settings\n"
            f"- `/ping` | {tag} `ping` - Check bot latency\n"
            f"- `/invite` | {tag} `invite` - Get bot invite link\n"
            f"- `/help` | {tag} `help` - Show this help menu",
        ),
        (
            "Bot Guide - Server & Admin Setup",
            f"- `/set_channel` | {tag} `setchannel [#channel]` - Lock all commands to one channel\n"
            f"- `/clear_channel` | {tag} `clearchannel` - Allow commands in all channels\n"
            f"- `/set_role` | {tag} `setrole [@role]` - Set verifier role for posts (empty to clear)\n"
            f"- `/set_verified_emoji` | {tag} `setemoji <emoji>` - Set custom verified tick emoji\n"
            f"- `/server_settings` | {tag} `serversettings` - View server configuration",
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


def build_help_payload(tag: str, author_id: int) -> tuple[discord.Embed, HelpView]:
    pages = build_help_pages(tag)
    return pages[0], HelpView(pages, author_id=author_id)


async def handle_help(bot, message) -> None:
    embed, view = build_help_payload(_bot_mention(bot), author_id=message.author.id)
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
    if not arg or arg.lower() in ("clear", "reset", "none"):
        db.set_guild_verify_role(str(message.guild.id), "")
        return "Verifier role cleared. Using default Admin role."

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


async def _handle_admin_mention(message, normalized: str, cmd: str, logger=None) -> None:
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


def _is_recognized_mention(cmd: str) -> bool:
    return (
        _is_admin_command(cmd)
        or cmd in _MSG_BOOL_FLAGS
        or cmd in ("register", "settings", "nickname", "set nickname", "pcc", "ping", "invite", "help", "")
        or cmd in ("profile card", "pc", "profile", "p", "status", "progress", "pr", "rank", "leaderboard", "posts", "projects")
        or cmd.startswith(("nickname ", "set nickname ", "pcc ", "projects "))
    )


async def handle_command(bot, message, cmd_text: str, logger=None) -> None:
    normalized = " ".join(cmd_text.split())
    cmd = normalized.lower()
    tag = _bot_mention(bot)

    is_submission = not _is_recognized_mention(cmd) and tracker is not None and tracker.is_submission_attempt(cmd_text)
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
        await _handle_admin_mention(message, normalized, cmd, logger=logger)
        return

    if cmd == "register":
        if register is None:
            await message.reply("`register` plugin is currently disabled.")
            return
        await register.handle_register(bot, message, logger=logger)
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
