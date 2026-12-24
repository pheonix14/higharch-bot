"""Discord gateway lifecycle, event dispatch, and auto-reconnection."""

import asyncio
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
        if hasattr(roles_mod, "ensure_rank_roles"):
            await roles_mod.ensure_rank_roles(guild, logger=logger)
    except Exception as exc:
        if logger:
            logger.warn(f"dc: role bootstrap skipped for guild {getattr(guild, 'id', '?')}: {exc}")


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


def _create_client(use_message_content: bool, logger=None) -> discord.Client:
    if hasattr(discord, "Intents"):
        intents = discord.Intents.default()
        intents.message_content = use_message_content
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
        if logger:
            logger.working(msg)
        else:
            print(msg, flush=True)

    @client.event
    async def on_guild_join(guild: discord.Guild):
        await _ensure_guild_roles(guild, logger=logger)

    @client.event
    async def on_message(message: discord.Message):
        if message.author.bot or client.user is None:
            return
        try:
            await _dispatch_message(client, message, logger=logger)
        except Exception as exc:
            if logger:
                logger.error(f"dc: message handling error: {exc}")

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
    try:
        client = _create_client(use_message_content=True, logger=logger)
        async with client:
            await client.start(token)
    except discord.PrivilegedIntentsRequired:
        if logger:
            logger.warn(
                "dc: Message Content Intent is disabled in Discord Developer Portal; "
                "falling back to mention/modal mode. Enable 'Message Content Intent' "
                "under Bot -> Privileged Gateway Intents for passive post tracking."
            )
        client = _create_client(use_message_content=False, logger=logger)
        async with client:
            await client.start(token)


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
