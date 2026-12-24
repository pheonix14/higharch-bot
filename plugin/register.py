import asyncio
import random
import string

import discord

from _utils import bot_mention as _get_bot_mention
from _utils import optional_import

db = optional_import("db")
wom = optional_import("wom")

_active_registrations: set[str] = set()


def is_registering(discord_id: str | int) -> bool:
    return str(discord_id) in _active_registrations


def _generate_unique_id() -> str:
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return f"HA-{suffix}"


def _save_registration(discord_id: str, name: str, college: str, course: str, logger=None) -> str:
    unique_id = _generate_unique_id()
    while db.get_user_by_uid(unique_id) is not None:
        unique_id = _generate_unique_id()

    db.create_user(
        discord_id=discord_id,
        unique_id=unique_id,
        name=name.strip(),
        college=college.strip(),
        course=course.strip(),
    )
    if logger:
        logger.working(f"register: created {unique_id} for {name.strip()}")
    return unique_id


def _format_success(mention: str, unique_id: str, name: str, college: str, course: str) -> str:
    return (
        f"Registration complete, {mention}!\n"
        f"**Unique ID:** `{unique_id}`\n"
        f"**Name:** {name.strip()}\n"
        f"**College:** {college.strip()}\n"
        f"**Course:** {course.strip()}\n\n"
        f"Include `{unique_id}` in your Discord posts to track your progress!"
    )


class RegisterModal(discord.ui.Modal, title="User Registration"):
    name_input = discord.ui.TextInput(label="Name", placeholder="Enter your full name", max_length=100)
    college_input = discord.ui.TextInput(label="College", placeholder="Enter your college name", max_length=150)
    course_input = discord.ui.TextInput(label="Course", placeholder="Enter your course", max_length=100)

    def __init__(self, target_user_id: int, logger=None) -> None:
        super().__init__()
        self.target_user_id = str(target_user_id)
        self.logger = logger

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if db is None:
            await interaction.response.send_message("Storage plugin (`db.py`) is unavailable.", ephemeral=True)
            return

        if str(interaction.user.id) != self.target_user_id:
            await interaction.response.send_message("This registration button is for another user.", ephemeral=True)
            return

        existing = db.get_user(self.target_user_id)
        if existing:
            await interaction.response.send_message(
                f"You are already registered! **Unique ID:** `{existing['unique_id']}`",
                ephemeral=True,
            )
            return

        unique_id = _save_registration(
            discord_id=self.target_user_id,
            name=self.name_input.value,
            college=self.college_input.value,
            course=self.course_input.value,
            logger=self.logger,
        )
        await interaction.response.send_message(
            _format_success(
                interaction.user.mention,
                unique_id,
                self.name_input.value,
                self.college_input.value,
                self.course_input.value,
            )
        )
        if wom is not None and getattr(interaction, "guild", None) is not None:
            await wom.post_wom_join_list(
                interaction.guild,
                interaction.user,
                event_label="New Builder Registered",
                logger=self.logger,
            )


class RegisterView(discord.ui.View):
    def __init__(self, target_user_id: int, bot_mention: str = "@bot", logger=None) -> None:
        super().__init__(timeout=180)
        self.target_user_id = target_user_id
        self.bot_mention = bot_mention
        self.logger = logger

    @discord.ui.button(label="Complete Registration", style=discord.ButtonStyle.primary)
    async def open_modal(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.target_user_id:
            await interaction.response.send_message(
                f"Run {self.bot_mention} `register` yourself to register.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(RegisterModal(self.target_user_id, logger=self.logger))


async def handle_register_interaction(interaction: discord.Interaction, logger=None) -> None:
    if db is None:
        await interaction.response.send_message("Registration unavailable (`db.py` is not loaded).", ephemeral=True)
        return

    user_id = str(interaction.user.id)
    existing = db.get_user(user_id)
    if existing:
        await interaction.response.send_message(
            f"You are already registered!\n"
            f"**Unique ID:** `{existing['unique_id']}`\n"
            f"**Name:** {existing['name']}",
            ephemeral=True,
        )
        return

    await interaction.response.send_modal(RegisterModal(interaction.user.id, logger=logger))


async def _collect_qa_answers(bot, message, tag: str) -> dict[str, str] | None:
    def check(m):
        return (
            m.author.id == message.author.id
            and m.channel.id == message.channel.id
            and bool((m.content or "").strip())
        )

    questions = [
        ("name", "Let's get you registered! What is your **Name**?"),
        ("college", "What is your **College** name?"),
        ("course", "What is your **Course**?"),
    ]
    answers: dict[str, str] = {}
    for key, prompt in questions:
        await message.channel.send(f"{message.author.mention} {prompt}")
        try:
            reply = await bot.wait_for("message", check=check, timeout=60.0)
            answers[key] = reply.content.strip()
        except asyncio.TimeoutError:
            await message.channel.send(f"{message.author.mention} Registration timed out. Run {tag} `register` again.")
            return None
    return answers


async def handle_register(bot, message, logger=None) -> None:
    if db is None:
        await message.reply("Registration unavailable (`db.py` is not loaded).")
        return

    tag = _get_bot_mention(bot)
    user_id = str(message.author.id)
    existing = db.get_user(user_id)
    if existing:
        await message.reply(
            f"You are already registered!\n"
            f"**Unique ID:** `{existing['unique_id']}`\n"
            f"**Display Name:** {db.get_display_name(existing)}"
        )
        return

    if is_registering(user_id):
        await message.reply("You already have an active registration in progress.")
        return

    has_msg_content = bool(getattr(getattr(bot, "intents", None), "message_content", False))
    if not has_msg_content and not isinstance(message.channel, discord.DMChannel):
        await message.reply(
            "Click below to enter your **Name**, **College**, and **Course**:",
            view=RegisterView(message.author.id, bot_mention=tag, logger=logger),
        )
        return

    _active_registrations.add(user_id)
    try:
        answers = await _collect_qa_answers(bot, message, tag)
        if not answers:
            return
        unique_id = _save_registration(
            discord_id=user_id,
            name=answers["name"],
            college=answers["college"],
            course=answers["course"],
            logger=logger,
        )
        await message.channel.send(
            _format_success(message.author.mention, unique_id, answers["name"], answers["college"], answers["course"])
        )
        if wom is not None and getattr(message, "guild", None) is not None:
            await wom.post_wom_join_list(
                message.guild,
                message.author,
                event_label="New Builder Registered",
                logger=logger,
            )
    finally:
        _active_registrations.discard(user_id)


def run(logger=None) -> None:
    """Entry point for registration and unique ID generation plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("register: onboarding & unique ID generator ready")
