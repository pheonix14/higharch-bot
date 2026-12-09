import discord

try:
    import cred
except ImportError:
    cred = None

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
        name="Commands",
        value=(
            f"• {tag} `register` — Register (Name, College, Course) and get a Unique ID\n"
            f"• {tag} `profile` — View your profile\n"
            f"• {tag} `status` — View your account & last post status\n"
            f"• {tag} `progress` — View your tracked posts & XP\n"
            f"• {tag} `profile card` — View your visual profile card\n"
            f"• {tag} `rank` — View your leaderboard rank\n"
            f"• {tag} `invite` — Get the bot invite link\n"
            f"• {tag} `help` — Show this help message"
        ),
        inline=False,
    )
    await message.reply(embed=embed)


async def handle_command(bot, message, cmd_text: str, logger=None) -> None:
    cmd = " ".join(cmd_text.split()).lower()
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
