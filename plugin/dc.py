"""Discord gateway lifecycle, event dispatch, and auto-reconnection."""

import asyncio
from datetime import datetime, timedelta, timezone
import re
import threading
import time

import discord

from _utils import optional_import

_service_thread: threading.Thread | None = None
_stop_event = threading.Event()


def _strip_mention(content: str, bot_id: int) -> str:
    return re.sub(rf"<@!?{bot_id}>", "", content or "").strip()


async def _ensure_guild_roles(guild, logger=None) -> None:
    roles_mod = optional_import("roles")
    if roles_mod is None or guild is None:
        return
    try:
        if hasattr(roles_mod, "ensure_monarch_role"):
            await roles_mod.ensure_monarch_role(guild, logger=logger)
        db_mod = optional_import("db")
        enabled = (
            db_mod.get_guild_settings(str(guild.id)).get("rank_roles_enabled", 1)
            if db_mod is not None
            else 1
        )
        if enabled and hasattr(roles_mod, "ensure_rank_roles"):
            await roles_mod.ensure_rank_roles(guild, logger=logger)
    except Exception as exc:
        if logger:
            logger.warn(f"dc: role bootstrap skipped for guild {getattr(guild, 'id', '?')}: {exc}")


def _previous_rank_windows(now: datetime) -> tuple[tuple[str, str, str, str], ...]:
    today = now.date()
    today_start = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
    daily_start = today_start - timedelta(days=1)
    week_start = today_start - timedelta(days=today.weekday())
    weekly_start = week_start - timedelta(days=7)
    month_start = today_start.replace(day=1)
    previous_month_end = month_start
    previous_month_start = (month_start - timedelta(days=1)).replace(day=1)
    return (
        ("daily", daily_start.date().isoformat(), daily_start.isoformat(), today_start.isoformat()),
        ("weekly", f"{weekly_start.date().isoformat()}..{week_start.date().isoformat()}", weekly_start.isoformat(), week_start.isoformat()),
        ("monthly", previous_month_start.strftime("%Y-%m"), previous_month_start.isoformat(), previous_month_end.isoformat()),
    )


def _rank_period_label(period: str, period_key: str) -> str:
    if period == "daily":
        return f"Daily Rankings — {period_key} UTC"
    if period == "weekly":
        start, end = period_key.split("..", 1)
        return f"Weekly Rankings — {start} to {end} UTC"
    return f"Monthly Rankings — {period_key} UTC"


async def _publish_rank_period(client, guild, channel, period: str, period_key: str, start_at: str, end_at: str, logger=None) -> None:
    db_mod = optional_import("db")
    if db_mod is None or db_mod.rank_period_was_posted(str(guild.id), period, period_key):
        return
    rows = db_mod.get_period_leaderboard(str(guild.id), start_at, end_at, limit=10)
    if rows:
        body = "\n".join(
            f"**#{index}** {row.get('nickname') or row['name']} (`{row['unique_id']}`) — "
            f"{row['projects']} build(s), {row['xp']} XP"
            for index, row in enumerate(rows, start=1)
        )
    else:
        body = "No builds were recorded in this period."
    embed = discord.Embed(
        title=_rank_period_label(period, period_key),
        description=body,
        color=discord.Color.blurple(),
    )
    await channel.send(embed=embed)
    db_mod.mark_rank_period_posted(str(guild.id), period, period_key)
    if logger:
        logger.working(f"dc: posted {period} rankings for guild {guild.id}")


async def _rank_scheduler(client, logger=None) -> None:
    while not client.is_closed():
        db_mod = optional_import("db")
        if db_mod is not None:
            windows = _previous_rank_windows(datetime.now(timezone.utc))
            for guild in getattr(client, "guilds", []) or []:
                cfg = db_mod.get_guild_settings(str(guild.id))
                channel_id = cfg.get("rank_channel_id") or ""
                if not channel_id:
                    continue
                channel = guild.get_channel(int(channel_id)) if hasattr(guild, "get_channel") else None
                if channel is None:
                    try:
                        channel = await client.fetch_channel(int(channel_id))
                    except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
                        if logger:
                            logger.warn(f"dc: cannot reach configured rank channel {channel_id}: {exc}")
                        continue
                for period, key, start_at, end_at in windows:
                    try:
                        await _publish_rank_period(client, guild, channel, period, key, start_at, end_at, logger=logger)
                    except (discord.Forbidden, discord.HTTPException) as exc:
                        if logger:
                            logger.warn(f"dc: failed posting {period} rankings in guild {guild.id}: {exc}")
        await asyncio.sleep(60)


async def _dispatch_message(client: discord.Client, message: discord.Message, logger=None) -> None:
    register_mod = optional_import("register")
    if register_mod and hasattr(register_mod, "is_registering") and register_mod.is_registering(message.author.id):
        return

    commands_mod = optional_import("commands")
    if client.user in message.mentions:
        if commands_mod and hasattr(commands_mod, "handle_command"):
            await commands_mod.handle_command(
                client,
                message,
                _strip_mention(message.content, client.user.id),
                logger=logger,
            )
        return

    if commands_mod and hasattr(commands_mod, "extract_prefix_command"):
        db_mod = optional_import("db")
        guild = getattr(message, "guild", None)
        prefix = (
            db_mod.get_guild_settings(str(guild.id)).get("prefix", "!")
            if guild is not None and db_mod is not None
            else "!"
        )
        prefix_cmd = commands_mod.extract_prefix_command(message.content, prefix=prefix)
        if prefix_cmd is not None and hasattr(commands_mod, "handle_command"):
            await commands_mod.handle_command(client, message, prefix_cmd, logger=logger)
            return

    tracker_mod = optional_import("tracker")
    if tracker_mod and hasattr(tracker_mod, "track_message"):
        await tracker_mod.track_message(message, logger=logger)


def _intent_fallback_sequence() -> tuple[tuple[bool, bool], ...]:
    """Ordered (use_message_content, use_members) intent combinations for graceful fallback."""
    return (
        (True, True),
        (True, False),
        (False, True),
        (False, False),
    )


def _create_client(use_message_content: bool, use_members: bool = False, logger=None) -> discord.Client:
    if hasattr(discord, "Intents"):
        intents = discord.Intents.default()
        intents.message_content = use_message_content
        intents.members = use_members
        client = discord.Client(intents=intents)
    else:
        client = discord.Client()

    slash_mod = optional_import("slash")
    tree = slash_mod.setup_slash_commands(client, logger=logger) if slash_mod and hasattr(slash_mod, "setup_slash_commands") else None

    @client.event
    async def on_ready():
        if tree is not None:
            try:
                synced = await tree.sync()
                if logger:
                    logger.working(f"dc: synced {len(synced)} slash command(s)")
            except Exception as exc:
                if logger:
                    logger.error(f"dc: failed syncing slash commands: {exc}")

        for guild in getattr(client, "guilds", []) or []:
            await _ensure_guild_roles(guild, logger=logger)

        mode = "full message tracking" if use_message_content else "mention/modal mode (message_content intent off)"
        msg = f"dc: logged in as {client.user} (ID: {client.user.id}) [{mode}]"
        commands_mod = optional_import("commands")
        invite_url = (
            commands_mod.build_invite_url(client.user.id)
            if commands_mod and hasattr(commands_mod, "build_invite_url")
            else (
                f"https://discord.com/oauth2/authorize"
                f"?client_id={client.user.id}&permissions=275146460224&scope=bot%20applications.commands"
            )
        )
        if logger:
            logger.working(msg)
            logger.working(f"dc: Invite Bot: {invite_url}")
            if not use_message_content:
                logger.warn("dc: prefix commands and message submissions need Message Content Intent enabled in the Discord Developer Portal")
        else:
            print(msg, flush=True)
            print(f"Invite Bot: {invite_url}", flush=True)
            if not use_message_content:
                print("Message Content Intent is off; prefix commands and message submissions need it enabled in the Discord Developer Portal.", flush=True)

        scheduler = getattr(client, "_higharch_rank_scheduler", None)
        if scheduler is None or scheduler.done():
            client._higharch_rank_scheduler = asyncio.create_task(_rank_scheduler(client, logger=logger))

    @client.event
    async def on_guild_join(guild: discord.Guild):
        await _ensure_guild_roles(guild, logger=logger)

    @client.event
    async def on_member_join(member: discord.Member):
        if getattr(member, "bot", False):
            return
        wom_mod = optional_import("wom")
        if wom_mod is None or not hasattr(wom_mod, "post_wom_join_list"):
            return
        taskq_mod = optional_import("taskq")
        if taskq_mod is not None and hasattr(taskq_mod, "enqueue_fire_and_forget"):
            taskq_mod.enqueue_fire_and_forget(
                f"guild:{member.guild.id}",
                lambda: wom_mod.post_wom_join_list(member.guild, member, event_label="New User Joined", logger=logger),
                logger=logger,
            )
        else:
            await wom_mod.post_wom_join_list(member.guild, member, event_label="New User Joined", logger=logger)

    @client.event
    async def on_message(message: discord.Message):
        if message.author.bot or client.user is None:
            return
        try:
            await _dispatch_message(client, message, logger=logger)
        except Exception as exc:
            if logger:
                logger.error(f"dc: message handling error: {exc}")
            try:
                await message.reply("I hit an error while handling that request. Please check that I can read and reply in this channel, then try again.")
            except discord.HTTPException as reply_exc:
                if logger:
                    logger.error(f"dc: unable to send message error reply: {reply_exc}")

    @client.event
    async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
        try:
            tracker_mod = optional_import("tracker")
            if tracker_mod and hasattr(tracker_mod, "handle_raw_reaction_add"):
                await tracker_mod.handle_raw_reaction_add(client, payload, logger=logger)
        except Exception as exc:
            if logger:
                logger.error(f"dc: reaction handling error: {exc}")

    return client


async def _run_client_with_fallback(token: str, logger=None) -> None:
    sequence = _intent_fallback_sequence()
    for idx, (use_msg, use_members) in enumerate(sequence):
        try:
            client = _create_client(use_message_content=use_msg, use_members=use_members, logger=logger)
            async with client:
                await client.start(token)
            return
        except discord.PrivilegedIntentsRequired:
            if idx == len(sequence) - 1:
                raise
            if logger:
                logger.warn(
                    f"dc: privileged intent disabled (message_content={use_msg}, members={use_members}); "
                    f"retrying with reduced intents..."
                )


def get_service_thread() -> threading.Thread | None:
    return _service_thread


def stop_bot() -> None:
    _stop_event.set()


def start_bot(logger=None) -> threading.Thread | None:
    global _service_thread
    _stop_event.clear()
    cred = optional_import("cred")
    token = cred.get_cred("DISCORD_TOKEN") if cred else None
    if not token:
        if logger:
            logger.error("dc: DISCORD_TOKEN not found in .env or environment")
        return None

    db = optional_import("db")
    if db and hasattr(db, "init_db"):
        db.init_db()

    if logger:
        logger.working("dc: starting Discord bot...")

    def _runner():
        delay = 2
        while not _stop_event.is_set():
            started = time.monotonic()
            try:
                asyncio.run(_run_client_with_fallback(token, logger=logger))
                if _stop_event.is_set():
                    break
                if logger:
                    logger.warn(f"dc: connection closed; reconnecting in {delay}s...")
            except discord.LoginFailure as exc:
                if logger:
                    logger.error(f"dc: invalid Discord token ({exc}); stopping bot.")
                break
            except Exception as exc:
                if logger:
                    logger.error(f"dc: bot error ({exc}); auto-reconnecting in {delay}s...")

            if (time.monotonic() - started) > 60:
                delay = 2
            _stop_event.wait(delay)
            delay = min(delay * 2, 30)

    thread = threading.Thread(target=_runner, name="discord-bot", daemon=True)
    thread.start()
    _service_thread = thread
    return thread


def run(logger=None) -> threading.Thread | None:
    """Entry point for dc plugin."""
    return start_bot(logger=logger)
