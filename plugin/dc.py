import asyncio
import importlib
import re
import threading

import discord


def _optional_import(name: str):
    try:
        return importlib.import_module(name)
    except Exception:
        return None


def _strip_mention(content: str, bot_id: int) -> str:
    return re.sub(rf"<@!?{bot_id}>", "", content or "").strip()


def _create_client(use_message_content: bool, logger=None) -> discord.Client:
    if hasattr(discord, "Intents"):
        intents = discord.Intents.default()
        intents.message_content = use_message_content
        client = discord.Client(intents=intents)
    else:
        client = discord.Client()

    slash_mod = _optional_import("slash")
    tree = None
    if slash_mod and hasattr(slash_mod, "setup_slash_commands"):
        tree = slash_mod.setup_slash_commands(client, logger=logger)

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

        mode = "full message tracking" if use_message_content else "mention/modal mode (message_content intent off)"
        msg = f"dc: logged in as {client.user} (ID: {client.user.id}) [{mode}]"
        if logger:
            logger.working(msg)
        else:
            print(msg, flush=True)

    @client.event
    async def on_message(message: discord.Message):
        if message.author.bot or client.user is None:
            return

        try:
            register_mod = _optional_import("register")
            if register_mod and hasattr(register_mod, "is_registering"):
                if register_mod.is_registering(message.author.id):
                    return

            if client.user in message.mentions:
                commands_mod = _optional_import("commands")
                if commands_mod and hasattr(commands_mod, "handle_command"):
                    cmd_text = _strip_mention(message.content, client.user.id)
                    await commands_mod.handle_command(client, message, cmd_text, logger=logger)
                return

            tracker_mod = _optional_import("tracker")
            if tracker_mod and hasattr(tracker_mod, "track_message"):
                await tracker_mod.track_message(message, logger=logger)
        except Exception as exc:
            if logger:
                logger.error(f"dc: message handling error: {exc}")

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


_service_thread: threading.Thread | None = None


def get_service_thread() -> threading.Thread | None:
    return _service_thread


def start_bot(logger=None) -> threading.Thread | None:
    global _service_thread
    cred = _optional_import("cred")
    token = cred.get_cred("DISCORD_TOKEN") if cred else None
    if not token:
        if logger:
            logger.error("dc: DISCORD_TOKEN not found in .env or environment")
        return None

    db = _optional_import("db")
    if db and hasattr(db, "init_db"):
        db.init_db()

    if logger:
        logger.working("dc: starting Discord bot...")

    def _runner():
        try:
            asyncio.run(_run_client_with_fallback(token, logger=logger))
        except Exception as exc:
            if logger:
                logger.error(f"dc: bot stopped with error: {exc}")

    thread = threading.Thread(target=_runner, name="discord-bot", daemon=True)
    thread.start()
    _service_thread = thread
    return thread


def run(logger=None) -> threading.Thread | None:
    """Entry point for dc plugin."""
    return start_bot(logger=logger)
