import math

import discord

try:
    import card
except ImportError:
    card = None

try:
    import cred
except ImportError:
    cred = None

try:
    import msg as msg_mgr
except ImportError:
    msg_mgr = None

try:
    import profile
except ImportError:
    profile = None

try:
    import register
except ImportError:
    register = None

try:
    import tracker
except ImportError:
    tracker = None


def _bot_mention(bot) -> str:
    user = getattr(bot, "user", None)
    if user is not None and hasattr(user, "mention"):
        return user.mention
    return "@bot"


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


def build_help_pages(tag: str = "@bot") -> list[discord.Embed]:
    pages = [
        discord.Embed(
            title="Bot Guide - Overview & Post Format",
            description=(
                f"Use `/` slash commands or tag {tag} before a command (example: `/register` or {tag} `register`).\n\n"
                f"**Tracking Posts Format** (attachments optional, description > 60 chars):\n"
                f"```\n"
                f"id: HA-1A2B\n"
                f"title: Your title\n"
                f"description: Your detailed description (more than 60 characters)...\n"
                f"```\n"
                f"Or submit directly with `/post`."
            ),
            color=discord.Color.blurple(),
        ),
        discord.Embed(
            title="Bot Guide - Profile & Custom Cards",
            description=(
                f"- `/register` | {tag} `register` - Register and get a Unique ID\n"
                f"- `/profile` | {tag} `profile` - View your profile\n"
                f"- `/status` | {tag} `status` - Account and last post status\n"
                f"- `/progress` | {tag} `progress` - Tracked posts, XP, and level\n"
                f"- `/profile_card` | {tag} `profile card` - Visual PNG profile card\n"
                f"- `/pcc` | {tag} `pcc` - Customize card background and colors"
            ),
            color=discord.Color.blurple(),
        ),
        discord.Embed(
            title="Bot Guide - Tracking & Leaderboard",
            description=(
                f"- `/post` - Submit tracked post (description > 60 chars)\n"
                f"- `/posts` | {tag} `posts` - View your recent tracked posts\n"
                f"- `/rank` | {tag} `rank` - View your leaderboard rank\n"
                f"- `/leaderboard` | {tag} `leaderboard` - Top users leaderboard"
            ),
            color=discord.Color.blurple(),
        ),
        discord.Embed(
            title="Bot Guide - Messages, DM & Utility",
            description=(
                f"- `/nickname` | {tag} `nickname <name>` - Set or clear nickname\n"
                f"- `/mute` | {tag} `mute` - Mute updates/congratulations\n"
                f"- `/unmute` | {tag} `unmute` - Unmute updates\n"
                f"- `/dm` | {tag} `dm on` / `dm off` - Wire updates to DM or server\n"
                f"- `/settings` | {tag} `settings` - View message settings\n"
                f"- `/ping` | {tag} `ping` - Check bot latency\n"
                f"- `/invite` | {tag} `invite` - Get bot invite link\n"
                f"- `/help` | {tag} `help` - Show this help menu"
            ),
            color=discord.Color.blurple(),
        ),
    ]
    total = len(pages)
    for idx, embed in enumerate(pages, start=1):
        embed.set_footer(text=f"Page {idx} / {total}")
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
            await interaction.response.send_message(
                "Run `/help` yourself to browse pages.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        if self.index > 0:
            self.index -= 1
        self._sync_buttons()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)

    @discord.ui.button(label="Page 1 / 4", style=discord.ButtonStyle.secondary, disabled=True)
    async def page_indicator(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        pass

    @discord.ui.button(label="Next", style=discord.ButtonStyle.primary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        if self.index < len(self.pages) - 1:
            self.index += 1
        self._sync_buttons()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)


def build_help_payload(tag: str, author_id: int) -> tuple[discord.Embed, HelpView]:
    pages = build_help_pages(tag)
    return pages[0], HelpView(pages, author_id=author_id)


async def handle_help(bot, message) -> None:
    embed, view = build_help_payload(_bot_mention(bot), author_id=message.author.id)
    await message.reply(embed=embed, view=view)


async def handle_command(bot, message, cmd_text: str, logger=None) -> None:
    normalized = " ".join(cmd_text.split())
    cmd = normalized.lower()
    tag = _bot_mention(bot)

    if cmd == "register":
        if register is None:
            await message.reply("`register` plugin is currently disabled.")
            return
        await register.handle_register(bot, message, logger=logger)
    elif cmd in ("profile card", "profile", "status", "progress", "rank", "leaderboard", "posts"):
        if profile is None:
            await message.reply("`profile` plugin is currently disabled.")
            return
        handlers = {
            "profile card": profile.handle_profile_card,
            "profile": profile.handle_profile,
            "status": profile.handle_status,
            "progress": profile.handle_progress,
            "rank": profile.handle_rank,
            "leaderboard": profile.handle_leaderboard,
            "posts": profile.handle_posts,
        }
        await handlers[cmd](message, bot_mention=tag)
    elif cmd in ("mute", "mute updates"):
        if msg_mgr is None:
            await message.reply("`msg` plugin is currently disabled.")
            return
        await msg_mgr.handle_mute(message, True, bot_mention=tag, logger=logger)
    elif cmd in ("unmute", "unmute updates"):
        if msg_mgr is None:
            await message.reply("`msg` plugin is currently disabled.")
            return
        await msg_mgr.handle_mute(message, False, bot_mention=tag, logger=logger)
    elif cmd in ("dm on", "dm", "set dm", "route dm"):
        if msg_mgr is None:
            await message.reply("`msg` plugin is currently disabled.")
            return
        await msg_mgr.handle_dm_mode(message, True, bot_mention=tag, logger=logger)
    elif cmd in ("dm off", "set server", "route server"):
        if msg_mgr is None:
            await message.reply("`msg` plugin is currently disabled.")
            return
        await msg_mgr.handle_dm_mode(message, False, bot_mention=tag, logger=logger)
    elif cmd == "settings":
        if msg_mgr is None:
            await message.reply("`msg` plugin is currently disabled.")
            return
        await msg_mgr.handle_settings(message, bot_mention=tag)
    elif cmd == "nickname" or cmd.startswith("nickname ") or cmd == "set nickname" or cmd.startswith("set nickname "):
        if msg_mgr is None:
            await message.reply("`msg` plugin is currently disabled.")
            return
        lower_prefix = "set nickname" if cmd.startswith("set nickname") else "nickname"
        nick_value = normalized[len(lower_prefix):].strip()
        await msg_mgr.handle_nickname(message, nick_value, bot_mention=tag, logger=logger)
    elif cmd == "pcc" or cmd.startswith("pcc "):
        if card is None:
            await message.reply("`card` plugin is currently disabled.")
            return
        args_text = normalized[3:].strip()
        await card.handle_pcc(message, args_text=args_text, bot_mention=tag)
    elif cmd == "ping":
        await message.reply(build_ping_text(bot))
    elif cmd == "invite":
        await message.reply(f"**Invite Bot:** {build_invite_url()}")
    elif cmd in ("help", ""):
        await handle_help(bot, message)
    elif tracker is not None and tracker.is_submission_attempt(cmd_text):
        await tracker.track_message(message, logger=logger, text_override=cmd_text)
    else:
        await message.reply(
            f"Unknown command `{cmd}`. Use `/help` or {tag} `help` to see available commands."
        )


def run(logger=None) -> None:
    """Entry point for @mention command router."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("commands: command router & help ready")
