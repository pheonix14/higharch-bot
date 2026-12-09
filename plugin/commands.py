import discord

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


def _build_invite_url() -> str:
    client_id = cred.get_cred("DISCORD_CLIENT_ID", "") if cred else ""
    return (
        f"https://discord.com/oauth2/authorize"
        f"?client_id={client_id}&permissions=274877975552&scope=bot"
    )


async def handle_help(bot, message) -> None:
    tag = _bot_mention(bot)
    embed = discord.Embed(
        title="Bot Commands & Guide",
        description=(
            f"Tag {tag} before any command below (example: {tag} `register`).\n\n"
            f"**Tracking Posts Format** (attachments optional, description > 60 chars):\n"
            f"```\n"
            f"id: HA-1A2B\n"
            f"title: Your title\n"
            f"description: Your detailed description (more than 60 characters)...\n"
            f"```\n"
            f"Or comma-separated: `HA-1A2B, Your title, Your detailed description (> 60 chars)...`"
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="Profile & Tracking",
        value=(
            f"- {tag} `register` - Register (Name, College, Course) and get a Unique ID\n"
            f"- {tag} `profile` - View your profile\n"
            f"- {tag} `status` - View your account and last post status\n"
            f"- {tag} `progress` - View your tracked posts and XP\n"
            f"- {tag} `profile card` - View your visual profile card\n"
            f"- {tag} `rank` - View your leaderboard rank\n"
            f"- {tag} `invite` - Get the bot invite link\n"
            f"- {tag} `help` - Show this help message"
        ),
        inline=False,
    )
    embed.add_field(
        name="Messages, DM & Nickname",
        value=(
            f"- {tag} `nickname <name>` - Set your nickname (or `nickname clear`)\n"
            f"- {tag} `mute` - Mute updates such as congratulations\n"
            f"- {tag} `unmute` - Unmute updates\n"
            f"- {tag} `dm on` - Wire updates to your DMs instead of server\n"
            f"- {tag} `dm off` - Wire updates back to server channel\n"
            f"- {tag} `settings` - View your nickname, mute, and DM settings"
        ),
        inline=False,
    )
    await message.reply(embed=embed)


async def handle_command(bot, message, cmd_text: str, logger=None) -> None:
    normalized = " ".join(cmd_text.split())
    cmd = normalized.lower()
    tag = _bot_mention(bot)

    if cmd == "register":
        if register is None:
            await message.reply("`register` plugin is currently disabled.")
            return
        await register.handle_register(bot, message, logger=logger)
    elif cmd in ("profile card", "profile", "status", "progress", "rank"):
        if profile is None:
            await message.reply("`profile` plugin is currently disabled.")
            return
        handlers = {
            "profile card": profile.handle_profile_card,
            "profile": profile.handle_profile,
            "status": profile.handle_status,
            "progress": profile.handle_progress,
            "rank": profile.handle_rank,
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
    elif cmd == "invite":
        await message.reply(f"**Invite Bot:** {_build_invite_url()}")
    elif cmd in ("help", ""):
        await handle_help(bot, message)
    elif tracker is not None and tracker.is_submission_attempt(cmd_text):
        await tracker.track_message(message, logger=logger, text_override=cmd_text)
    else:
        await message.reply(
            f"Unknown command `{cmd}`. Use {tag} `help` to see available commands."
        )


def run(logger=None) -> None:
    """Entry point for @mention command router."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("commands: command router & help ready")
