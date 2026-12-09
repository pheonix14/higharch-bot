import discord
from discord import app_commands

try:
    import card
except ImportError:
    card = None

try:
    import commands as cmd_mgr
except ImportError:
    cmd_mgr = None

try:
    import db
except ImportError:
    db = None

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


def _bot_tag(client: discord.Client) -> str:
    user = getattr(client, "user", None)
    return user.mention if user is not None and hasattr(user, "mention") else "@bot"


def setup_slash_commands(client: discord.Client, logger=None) -> app_commands.CommandTree:
    """Register all slash commands on a CommandTree bound to client."""
    tree = app_commands.CommandTree(client)

    @tree.command(name="register", description="Register with Name, College, and Course to get a Unique ID")
    async def slash_register(interaction: discord.Interaction):
        if register is None:
            await interaction.response.send_message("`register` plugin is unavailable.", ephemeral=True)
            return
        await register.handle_register_interaction(interaction, logger=logger)

    @tree.command(name="profile", description="View your profile or another member's profile")
    @app_commands.describe(member="Optional member to view")
    async def slash_profile(interaction: discord.Interaction, member: discord.Member | None = None):
        if profile is None:
            await interaction.response.send_message("`profile` plugin is unavailable.", ephemeral=True)
            return
        target = member or interaction.user
        text = profile.build_profile_text(
            target.id,
            bot_mention=_bot_tag(client),
            is_self=(target.id == interaction.user.id),
        )
        await interaction.response.send_message(text)

    @tree.command(name="status", description="View your account status, settings, and last tracked post")
    async def slash_status(interaction: discord.Interaction):
        if profile is None:
            await interaction.response.send_message("`profile` plugin is unavailable.", ephemeral=True)
            return
        await interaction.response.send_message(profile.build_status_text(interaction.user.id, _bot_tag(client)))

    @tree.command(name="progress", description="View your tracked posts, XP, and level")
    async def slash_progress(interaction: discord.Interaction):
        if profile is None:
            await interaction.response.send_message("`profile` plugin is unavailable.", ephemeral=True)
            return
        await interaction.response.send_message(profile.build_progress_text(interaction.user.id, _bot_tag(client)))

    @tree.command(name="profile_card", description="View your visual profile card or another member's card")
    @app_commands.describe(member="Optional member to view")
    async def slash_profile_card(interaction: discord.Interaction, member: discord.Member | None = None):
        if profile is None:
            await interaction.response.send_message("`profile` plugin is unavailable.", ephemeral=True)
            return
        await interaction.response.defer()
        target = member or interaction.user
        err, embed, file = await profile.build_profile_card_payload(
            target,
            bot_mention=_bot_tag(client),
            is_self=(target.id == interaction.user.id),
        )
        if err:
            await interaction.followup.send(err, ephemeral=True)
            return
        if file is not None:
            await interaction.followup.send(file=file)
        else:
            await interaction.followup.send(embed=embed)

    @tree.command(name="pcc", description="Customize your profile card background and colors")
    @app_commands.describe(
        background="Choose card background",
        color="Name pill color (purple, blue, crimson, emerald, dark, or #HEX)",
        code_color="Unique ID text color (#HEX)",
    )
    @app_commands.choices(
        background=[
            app_commands.Choice(name="1 - Halftone Dots", value="halftone"),
            app_commands.Choice(name="2 - Ink Wash", value="ink"),
        ]
    )
    async def slash_pcc(
        interaction: discord.Interaction,
        background: app_commands.Choice[str] | None = None,
        color: str | None = None,
        code_color: str | None = None,
    ):
        if card is None or db is None:
            await interaction.response.send_message("Card customization plugin is unavailable.", ephemeral=True)
            return

        user = db.get_user(str(interaction.user.id))
        if not user:
            await interaction.response.send_message(
                f"You are not registered yet. Use `/register` or {_bot_tag(client)} `register` first.",
                ephemeral=True,
            )
            return

        if background is None and color is None and code_color is None:
            bg_label = card.CARD_BACKGROUNDS.get(user.get("card_bg", "ink"), ("Ink Wash", ""))[0]
            await interaction.response.send_message(
                f"**Profile Card Customizer (`pcc`)**\n"
                f"- **Current Background:** {bg_label}\n"
                f"- **Current Pill Color:** `{user.get('card_color', '#360087')}`\n"
                f"- **ID Text Color:** `{user.get('card_code_color', '#111111')}`",
                view=card.PCCView(interaction.user.id),
                ephemeral=True,
            )
            return

        new_bg = background.value if background is not None else None
        new_color = None
        new_code_color = None
        if color is not None:
            new_color = card.resolve_color(color)
            if not new_color:
                await interaction.response.send_message(
                    "Invalid color. Use purple, blue, crimson, emerald, dark, or `#RRGGBB`.",
                    ephemeral=True,
                )
                return
        if code_color is not None:
            new_code_color = card.resolve_color(code_color)
            if not new_code_color:
                await interaction.response.send_message(
                    "Invalid code_color. Use a preset name or `#RRGGBB`.",
                    ephemeral=True,
                )
                return

        await interaction.response.defer(ephemeral=True)
        db.set_card_prefs(str(interaction.user.id), bg=new_bg, color=new_color, code_color=new_code_color)
        updated = db.get_user(str(interaction.user.id))
        buf = await card.render_profile_card(interaction.user, updated)
        await interaction.followup.send(
            content=(
                f"Updated card: background `{card.CARD_BACKGROUNDS.get(updated.get('card_bg', 'ink'), ('Ink Wash', ''))[0]}` "
                f"| pill `{updated.get('card_color', '#360087')}` | ID text `{updated.get('card_code_color', '#111111')}`"
            ),
            file=discord.File(buf, filename="profile_card.png"),
            ephemeral=True,
        )

    @tree.command(name="rank", description="View your leaderboard rank")
    async def slash_rank(interaction: discord.Interaction):
        if profile is None:
            await interaction.response.send_message("`profile` plugin is unavailable.", ephemeral=True)
            return
        await interaction.response.send_message(profile.build_rank_text(interaction.user.id, _bot_tag(client)))

    @tree.command(name="leaderboard", description="View the top users leaderboard")
    async def slash_leaderboard(interaction: discord.Interaction):
        if profile is None:
            await interaction.response.send_message("`profile` plugin is unavailable.", ephemeral=True)
            return
        err, embed = profile.build_leaderboard_embed()
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        await interaction.response.send_message(embed=embed)

    @tree.command(name="posts", description="View your recent tracked posts")
    async def slash_posts(interaction: discord.Interaction):
        if profile is None:
            await interaction.response.send_message("`profile` plugin is unavailable.", ephemeral=True)
            return
        await interaction.response.send_message(profile.build_posts_text(interaction.user.id, _bot_tag(client)))

    @tree.command(name="post", description="Submit a tracked post (requires description > 60 characters)")
    @app_commands.describe(
        title="Post title",
        description="Detailed description (must be more than 60 characters)",
        unique_id="Optional Unique ID (uses your registered ID if omitted)",
        attachment="Optional file attachment",
    )
    async def slash_post(
        interaction: discord.Interaction,
        title: str,
        description: str,
        unique_id: str | None = None,
        attachment: discord.Attachment | None = None,
    ):
        if tracker is None:
            await interaction.response.send_message("`tracker` plugin is unavailable.", ephemeral=True)
            return
        await tracker.track_slash_post(
            interaction,
            title=title,
            description=description,
            unique_id=unique_id,
            attachment=attachment,
            logger=logger,
        )

    @tree.command(name="nickname", description="Set or clear your nickname")
    @app_commands.describe(name="Your new nickname (or 'clear' to remove)")
    async def slash_nickname(interaction: discord.Interaction, name: str):
        if msg_mgr is None:
            await interaction.response.send_message("`msg` plugin is unavailable.", ephemeral=True)
            return
        reply = msg_mgr.apply_nickname(interaction.user.id, name, _bot_tag(client), logger=logger)
        await interaction.response.send_message(reply, ephemeral=True)

    @tree.command(name="mute", description="Mute updates such as congratulations")
    async def slash_mute(interaction: discord.Interaction):
        if msg_mgr is None:
            await interaction.response.send_message("`msg` plugin is unavailable.", ephemeral=True)
            return
        reply = msg_mgr.apply_mute(interaction.user.id, True, _bot_tag(client), logger=logger)
        await interaction.response.send_message(reply, ephemeral=True)

    @tree.command(name="unmute", description="Unmute updates such as congratulations")
    async def slash_unmute(interaction: discord.Interaction):
        if msg_mgr is None:
            await interaction.response.send_message("`msg` plugin is unavailable.", ephemeral=True)
            return
        reply = msg_mgr.apply_mute(interaction.user.id, False, _bot_tag(client), logger=logger)
        await interaction.response.send_message(reply, ephemeral=True)

    @tree.command(name="dm", description="Route updates to your DMs instead of the server channel")
    @app_commands.describe(enabled="True to receive updates via DM, False for server channel")
    async def slash_dm(interaction: discord.Interaction, enabled: bool):
        if msg_mgr is None:
            await interaction.response.send_message("`msg` plugin is unavailable.", ephemeral=True)
            return
        reply = await msg_mgr.apply_dm_mode(interaction.user, enabled, _bot_tag(client), logger=logger)
        await interaction.response.send_message(reply, ephemeral=True)

    @tree.command(name="settings", description="View your nickname, mute, and DM settings")
    async def slash_settings(interaction: discord.Interaction):
        if msg_mgr is None:
            await interaction.response.send_message("`msg` plugin is unavailable.", ephemeral=True)
            return
        await interaction.response.send_message(
            msg_mgr.build_settings_text(interaction.user.id, _bot_tag(client)),
            ephemeral=True,
        )

    @tree.command(name="ping", description="Check bot responsiveness and latency")
    async def slash_ping(interaction: discord.Interaction):
        text = cmd_mgr.build_ping_text(client) if cmd_mgr else "Pong!"
        await interaction.response.send_message(text)

    @tree.command(name="invite", description="Get the bot invite link")
    async def slash_invite(interaction: discord.Interaction):
        if cmd_mgr is None:
            await interaction.response.send_message("`commands` plugin is unavailable.", ephemeral=True)
            return
        await interaction.response.send_message(f"**Invite Bot:** {cmd_mgr.build_invite_url()}", ephemeral=True)

    @tree.command(name="help", description="Show all bot commands and post tracking format")
    async def slash_help(interaction: discord.Interaction):
        if cmd_mgr is None:
            await interaction.response.send_message("`commands` plugin is unavailable.", ephemeral=True)
            return
        embed, view = cmd_mgr.build_help_payload(_bot_tag(client), author_id=interaction.user.id)
        await interaction.response.send_message(embed=embed, view=view)

    @tree.error
    async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
        if logger:
            logger.error(f"slash: command error: {error}")
        msg = f"Command failed: {error}"
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    return tree


def run(logger=None) -> None:
    """Entry point for slash command plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("slash: slash command definitions ready")
