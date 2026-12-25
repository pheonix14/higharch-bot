"""Slash command registration and Discord app_commands tree."""

import discord
from discord import app_commands

from _utils import bot_mention as _bot_tag
from _utils import check_bot_owner, optional_import

buildclub = optional_import("buildclub")
card = optional_import("card")
cmd_mgr = optional_import("commands")
db = optional_import("db")
msg_mgr = optional_import("msg")
portfolio = optional_import("portfolio")
profile = optional_import("profile")
register = optional_import("register")
roles_mgr = optional_import("roles")
shop = optional_import("shop")
taskq = optional_import("taskq")
tracker = optional_import("tracker")

_ADMIN_SLASH_CMDS = frozenset({
    "set_channel",
    "clear_channel",
    "set_role",
    "set_verified_emoji",
    "server_settings",
    "setup_roles",
    "role_options",
    "set_rank_role",
    "set_prefix",
    "wom",
    "buildclub",
})


class _ArchyTree(app_commands.CommandTree):
    def __init__(self, client: discord.Client, logger=None) -> None:
        super().__init__(client)
        self._logger = logger

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if cmd_mgr is None:
            return True
        cmd_name = interaction.command.name if interaction.command else ""
        if cmd_name == "resetall":
            owner_ok, owner_err = await check_bot_owner(
                self.client, getattr(interaction, "user", None), logger=self._logger
            )
            if owner_err:
                await interaction.response.send_message(owner_err, ephemeral=True)
                return False
            if owner_ok:
                extras = getattr(interaction, "extras", None)
                if isinstance(extras, dict):
                    extras["higharch_owner_verified"] = True
                return True
        err = cmd_mgr.check_channel_allowed(
            getattr(interaction, "guild", None),
            getattr(interaction, "channel_id", None),
            member=getattr(interaction, "user", None),
            is_admin_setup=(cmd_name in _ADMIN_SLASH_CMDS),
        )
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return False
        disabled_err = cmd_mgr.check_command_channel_disabled(
            getattr(interaction, "guild", None),
            getattr(interaction, "channel_id", None),
            member=getattr(interaction, "user", None),
            command=cmd_name,
        )
        if disabled_err:
            await interaction.response.send_message(disabled_err, ephemeral=True)
            return False
        return True


async def _require_plugin(interaction: discord.Interaction, module, name: str) -> bool:
    if module is not None:
        return True
    await interaction.response.send_message(f"`{name}` plugin is unavailable.", ephemeral=True)
    return False


async def _require_admin_guild(interaction: discord.Interaction) -> bool:
    if interaction.guild is None or db is None:
        await interaction.response.send_message("Must be run inside a server.", ephemeral=True)
        return False
    if cmd_mgr is None or not cmd_mgr.is_guild_admin(interaction.user):
        await interaction.response.send_message("Only server administrators can configure this.", ephemeral=True)
        return False
    return True


def _register_profile_commands(tree: app_commands.CommandTree, client: discord.Client, logger=None) -> None:
    @tree.command(name="register", description="Register with Name, College, and Course to get a Unique ID")
    async def slash_register(interaction: discord.Interaction):
        if await _require_plugin(interaction, register, "register"):
            await register.handle_register_interaction(interaction, logger=logger)

    @tree.command(name="shop", description="Browse profile card styles")
    async def slash_shop(interaction: discord.Interaction):
        if not await _require_plugin(interaction, shop, "shop") or not await _require_plugin(interaction, db, "db"):
            return
        if db.get_user(str(interaction.user.id)) is None:
            await interaction.response.send_message(
                "Register first to earn ArchGems (AG) and customize your profile card.",
                ephemeral=True,
            )
            return
        view = shop.ShopView(interaction.user.id)
        embed, file = await shop.make_shop_display(interaction.user, interaction.user.id, view.selected_item_id)
        response_kwargs = {"embed": embed, "view": view, "ephemeral": True}
        if file is not None:
            response_kwargs["file"] = file
        await interaction.response.send_message(**response_kwargs)

    @tree.command(name="buy", description="Unlock and equip a profile card style")
    @app_commands.choices(item=shop.SHOP_CHOICES if shop is not None else [])
    async def slash_buy(interaction: discord.Interaction, item: app_commands.Choice[str]):
        if not await _require_plugin(interaction, shop, "shop") or not await _require_plugin(interaction, db, "db"):
            return
        text = shop.purchase_item(interaction.user.id, item.value)
        embed, file = await shop.make_shop_display(interaction.user, interaction.user.id, item.value)
        response_kwargs = {
            "content": text,
            "embed": embed,
            "view": shop.ShopView(interaction.user.id, item.value),
            "ephemeral": True,
        }
        if file is not None:
            response_kwargs["file"] = file
        await interaction.response.send_message(**response_kwargs)

    @tree.command(name="equip", description="Equip an owned profile card style")
    @app_commands.choices(item=shop.EQUIP_CHOICES if shop is not None else [])
    async def slash_equip(interaction: discord.Interaction, item: app_commands.Choice[str]):
        if not await _require_plugin(interaction, shop, "shop") or not await _require_plugin(interaction, db, "db"):
            return
        text = shop.equip_item(interaction.user.id, item.value)
        selected = item.value if item.value != "standard" else None
        embed, file = await shop.make_shop_display(interaction.user, interaction.user.id, selected)
        response_kwargs = {
            "content": text,
            "embed": embed,
            "view": shop.ShopView(interaction.user.id, selected),
            "ephemeral": True,
        }
        if file is not None:
            response_kwargs["file"] = file
        await interaction.response.send_message(**response_kwargs)

    async def _send_profile(interaction: discord.Interaction, member: discord.Member | None = None):
        if not await _require_plugin(interaction, profile, "profile"):
            return
        target = member or interaction.user
        text = profile.build_profile_text(
            target.id,
            bot_mention=_bot_tag(client),
            is_self=(target.id == interaction.user.id),
            guild_id=interaction.guild_id,
        )
        await interaction.response.send_message(text)

    @tree.command(name="profile", description="View your profile or another member's profile")
    @app_commands.describe(member="Optional member to view")
    async def slash_profile(interaction: discord.Interaction, member: discord.Member | None = None):
        await _send_profile(interaction, member=member)

    @tree.command(name="p", description="Shortcut for /profile")
    @app_commands.describe(member="Optional member to view")
    async def slash_p(interaction: discord.Interaction, member: discord.Member | None = None):
        await _send_profile(interaction, member=member)

    @tree.command(name="status", description="View your account status, settings, and last tracked post")
    async def slash_status(interaction: discord.Interaction):
        if await _require_plugin(interaction, profile, "profile"):
            await interaction.response.send_message(profile.build_status_text(interaction.user.id, _bot_tag(client)))

    async def _send_progress(interaction: discord.Interaction):
        if not await _require_plugin(interaction, profile, "profile"):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        err, file = await profile.build_progress_card_payload(
            interaction.user,
            guild_id=interaction.guild_id,
            guild_name=getattr(interaction.guild, "name", "") if interaction.guild is not None else "",
            bot_mention=_bot_tag(client),
        )
        if err:
            await interaction.followup.send(err, ephemeral=True)
            return
        await interaction.followup.send(file=file, ephemeral=True)

    @tree.command(name="progress", description="View your three builder goals as a progress card")
    async def slash_progress(interaction: discord.Interaction):
        await _send_progress(interaction)

    @tree.command(name="pr", description="Shortcut for /progress")
    async def slash_pr(interaction: discord.Interaction):
        await _send_progress(interaction)

    async def _send_balance(interaction: discord.Interaction):
        if not await _require_plugin(interaction, profile, "profile"):
            return
        err, embed = profile.build_balance_embed(interaction.user.id, bot_mention=_bot_tag(client))
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @tree.command(name="balance", description="View your ArchGems balance")
    async def slash_balance(interaction: discord.Interaction):
        await _send_balance(interaction)

    @tree.command(name="bal", description="Shortcut for /balance")
    async def slash_bal(interaction: discord.Interaction):
        await _send_balance(interaction)

    async def _send_profile_card(interaction: discord.Interaction, member: discord.Member | None = None):
        if not await _require_plugin(interaction, profile, "profile"):
            return
        await interaction.response.defer()
        target = member or interaction.user
        err, embed, file = await profile.build_profile_card_payload(
            target,
            bot_mention=_bot_tag(client),
            is_self=(target.id == interaction.user.id),
            guild_id=interaction.guild_id,
        )
        if err:
            await interaction.followup.send(err, ephemeral=True)
            return
        await interaction.followup.send(file=file) if file is not None else await interaction.followup.send(embed=embed)

    @tree.command(name="profile_card", description="View your visual profile card or another member's card")
    @app_commands.describe(member="Optional member to view")
    async def slash_profile_card(interaction: discord.Interaction, member: discord.Member | None = None):
        await _send_profile_card(interaction, member=member)

    @tree.command(name="pc", description="Shortcut for /profile_card")
    @app_commands.describe(member="Optional member to view")
    async def slash_pc(interaction: discord.Interaction, member: discord.Member | None = None):
        await _send_profile_card(interaction, member=member)

    @tree.command(name="pcc", description="Customize your profile card background and colors")
    @app_commands.describe(
        background="Choose card background",
        color="Name pill color (purple, blue, crimson, emerald, dark, or #HEX)",
        code_color="Unique ID text color (#HEX)",
    )
    @app_commands.choices(
        background=[
            app_commands.Choice(name=f"{index} - {name}", value=key)
            for index, (key, (name, _filename)) in enumerate(card.CARD_BACKGROUNDS.items(), start=1)
        ] if card is not None else []
    )
    async def slash_pcc(
        interaction: discord.Interaction,
        background: app_commands.Choice[str] | None = None,
        color: str | None = None,
        code_color: str | None = None,
    ):
        if not await _require_plugin(interaction, card, "card") or not await _require_plugin(interaction, db, "db"):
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
                f"- **ID Text Color:** `{user.get('card_code_color', '#111111')}`\n"
                "Frames, profile titles, and stickers are available from `/shop`.",
                view=card.PCCView(interaction.user.id),
                ephemeral=True,
            )
            return

        new_bg = background.value if background is not None else None
        new_color = card.resolve_color(color) if color is not None else None
        new_code_color = card.resolve_color(code_color) if code_color is not None else None
        if (color is not None and not new_color) or (code_color is not None and not new_code_color):
            await interaction.response.send_message(
                "Invalid color. Use purple, blue, crimson, emerald, dark, or `#RRGGBB`.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        db.set_card_prefs(str(interaction.user.id), bg=new_bg, color=new_color, code_color=new_code_color)
        updated = db.get_user(str(interaction.user.id))
        buf = await card.render_profile_card(interaction.user, updated)
        bg_name = card.CARD_BACKGROUNDS.get(updated.get("card_bg", "ink"), ("Ink Wash", ""))[0]
        await interaction.followup.send(
            content=(
                f"Updated card: background `{bg_name}` "
                f"| pill `{updated.get('card_color', '#360087')}` | ID text `{updated.get('card_code_color', '#111111')}`"
            ),
            file=discord.File(buf, filename="profile_card.png"),
            ephemeral=True,
        )


def _register_tracking_commands(tree: app_commands.CommandTree, client: discord.Client, logger=None) -> None:
    @tree.command(name="rank", description="View your leaderboard rank")
    async def slash_rank(interaction: discord.Interaction):
        if await _require_plugin(interaction, profile, "profile"):
            await interaction.response.send_message(profile.build_rank_text(interaction.user.id, _bot_tag(client)))

    @tree.command(name="leaderboard", description="View the top users leaderboard")
    async def slash_leaderboard(interaction: discord.Interaction):
        if not await _require_plugin(interaction, profile, "profile"):
            return
        err, embed = profile.build_leaderboard_embed()
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        await interaction.response.send_message(embed=embed)

    @tree.command(name="posts", description="View your recent tracked posts")
    async def slash_posts(interaction: discord.Interaction):
        if await _require_plugin(interaction, profile, "profile"):
            await interaction.response.send_message(profile.build_posts_text(interaction.user.id, _bot_tag(client)))

    @tree.command(name="projects", description="Show list of tracked projects")
    @app_commands.describe(member="Optional member to filter projects by")
    async def slash_projects(interaction: discord.Interaction, member: discord.Member | None = None):
        if not await _require_plugin(interaction, profile, "profile"):
            return
        err, embed = profile.build_projects_embed(
            guild_id=interaction.guild_id,
            member=member,
        )
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        await interaction.response.send_message(embed=embed)

    @tree.command(name="portfolio", description="Generate a document listing all built projects and descriptions")
    @app_commands.describe(
        member="Optional member whose portfolio to export",
        format="Document format (defaults to PDF)",
    )
    @app_commands.choices(
        format=[
            app_commands.Choice(name="PDF Document (.pdf)", value="pdf"),
            app_commands.Choice(name="Markdown (.md)", value="md"),
            app_commands.Choice(name="Plain Text (.txt)", value="txt"),
        ]
    )
    async def slash_portfolio(
        interaction: discord.Interaction,
        member: discord.Member | None = None,
        format: app_commands.Choice[str] | None = None,
    ):
        if not await _require_plugin(interaction, portfolio, "portfolio"):
            return
        await interaction.response.defer()
        target = member or interaction.user
        chosen_fmt = format.value if format is not None else "pdf"
        if taskq is not None and hasattr(taskq, "run_cpu"):
            err, summary, buf, filename = await taskq.run_cpu(
                portfolio.build_portfolio_payload,
                target.id,
                guild_id=interaction.guild_id,
                fmt=chosen_fmt,
                bot_mention=_bot_tag(client),
                is_self=(target.id == interaction.user.id),
            )
        else:
            err, summary, buf, filename = portfolio.build_portfolio_payload(
                target.id,
                guild_id=interaction.guild_id,
                fmt=chosen_fmt,
                bot_mention=_bot_tag(client),
                is_self=(target.id == interaction.user.id),
            )
        if err:
            await interaction.followup.send(err, ephemeral=True)
            return
        await interaction.followup.send(summary, file=discord.File(buf, filename=filename))

    @tree.command(name="buildclubid", description="Link or view your Pogo bot Build Club ID (e.g. BCL-AECWB-0154)")
    @app_commands.describe(
        build_club_id="Your Build Club ID (omit to view current link)",
        club_name="Optional Build Club display name",
        clear="Set True to unlink your Build Club ID",
    )
    async def slash_buildclubid(
        interaction: discord.Interaction,
        build_club_id: str | None = None,
        club_name: str | None = None,
        clear: bool = False,
    ):
        if not await _require_plugin(interaction, buildclub, "buildclub"):
            return
        prefix = (
            db.get_guild_settings(str(interaction.guild_id)).get("prefix", "!")
            if interaction.guild_id is not None and db is not None
            else "!"
        )
        embed = buildclub.handle_buildclubid(
            interaction.guild,
            interaction.user,
            prefix=prefix,
            raw_id=build_club_id,
            club_name=club_name,
            clear=clear,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @tree.command(name="roles", description="View Monarch verifier role, rank tiers, and your progress")
    async def slash_roles(interaction: discord.Interaction):
        if not await _require_plugin(interaction, roles_mgr, "roles"):
            return
        embed = roles_mgr.build_roles_embed(interaction.guild, member=interaction.user)
        await interaction.response.send_message(embed=embed)

    @tree.command(name="post", description="Submit a tracked build")
    @app_commands.describe(
        title="Post title",
        description="Describe what you built",
        unique_id="Build Club ID (BCL-...); uses your linked ID if omitted",
        tech_stack="Languages, frameworks, and tools used",
        attachment="Optional file attachment",
    )
    async def slash_post(
        interaction: discord.Interaction,
        title: str,
        description: str,
        unique_id: str | None = None,
        tech_stack: str | None = None,
        attachment: discord.Attachment | None = None,
    ):
        if await _require_plugin(interaction, tracker, "tracker"):
            await tracker.track_slash_post(
                interaction,
                title=title,
                description=description,
                unique_id=unique_id,
                tech_stack=tech_stack,
                attachment=attachment,
                logger=logger,
            )


def _register_message_and_utility_commands(tree: app_commands.CommandTree, client: discord.Client, logger=None) -> None:
    @tree.command(name="nickname", description="Set or clear your nickname")
    @app_commands.describe(name="Your new nickname (or 'clear' to remove)")
    async def slash_nickname(interaction: discord.Interaction, name: str):
        if await _require_plugin(interaction, msg_mgr, "msg"):
            await interaction.response.send_message(
                msg_mgr.apply_nickname(interaction.user.id, name, _bot_tag(client), logger=logger),
                ephemeral=True,
            )

    @tree.command(name="mute", description="Mute updates such as congratulations")
    async def slash_mute(interaction: discord.Interaction):
        if await _require_plugin(interaction, msg_mgr, "msg"):
            await interaction.response.send_message(
                msg_mgr.apply_mute(interaction.user.id, True, _bot_tag(client), logger=logger),
                ephemeral=True,
            )

    @tree.command(name="unmute", description="Unmute updates such as congratulations")
    async def slash_unmute(interaction: discord.Interaction):
        if await _require_plugin(interaction, msg_mgr, "msg"):
            await interaction.response.send_message(
                msg_mgr.apply_mute(interaction.user.id, False, _bot_tag(client), logger=logger),
                ephemeral=True,
            )

    @tree.command(name="dm", description="Route updates to your DMs instead of the server channel")
    @app_commands.describe(enabled="True to receive updates via DM, False for server channel")
    async def slash_dm(interaction: discord.Interaction, enabled: bool):
        if await _require_plugin(interaction, msg_mgr, "msg"):
            reply = await msg_mgr.apply_dm_mode(interaction.user, enabled, _bot_tag(client), logger=logger)
            await interaction.response.send_message(reply, ephemeral=True)

    @tree.command(name="settings", description="View your nickname, mute, and DM settings")
    async def slash_settings(interaction: discord.Interaction):
        if await _require_plugin(interaction, msg_mgr, "msg"):
            await interaction.response.send_message(
                msg_mgr.build_settings_text(interaction.user.id, _bot_tag(client)),
                ephemeral=True,
            )

    @tree.command(name="ping", description="Check bot responsiveness and latency")
    async def slash_ping(interaction: discord.Interaction):
        await interaction.response.send_message(cmd_mgr.build_ping_text(client) if cmd_mgr else "Pong!")

    @tree.command(name="invite", description="Get the bot invite link")
    async def slash_invite(interaction: discord.Interaction):
        if await _require_plugin(interaction, cmd_mgr, "commands"):
            await interaction.response.send_message(f"**Invite Bot:** {cmd_mgr.build_invite_url()}", ephemeral=True)

    @tree.command(name="resetall", description="Bot owner only: delete all user, post, rank, and shop records")
    async def slash_resetall(interaction: discord.Interaction):
        if await _require_plugin(interaction, cmd_mgr, "commands"):
            await cmd_mgr.handle_resetall_interaction(client, interaction, logger=logger)

    @tree.command(name="help", description="Show all bot commands and post tracking format")
    async def slash_help(interaction: discord.Interaction):
        if await _require_plugin(interaction, cmd_mgr, "commands"):
            prefix = (
                db.get_guild_settings(str(interaction.guild_id)).get("prefix", "!")
                if interaction.guild_id is not None and db is not None
                else "!"
            )
            embed, view = cmd_mgr.build_help_payload(_bot_tag(client), author_id=interaction.user.id, prefix=prefix)
            await interaction.response.send_message(embed=embed, view=view)
            view.message = await interaction.original_response()


def _register_admin_commands(tree: app_commands.CommandTree) -> None:
    @tree.command(name="set_channel", description="Restrict all bot commands to a specific channel")
    @app_commands.describe(channel="Channel where bot commands are allowed (defaults to current)")
    async def slash_set_channel(interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        if not await _require_admin_guild(interaction):
            return
        target = channel.id if channel is not None else interaction.channel_id
        db.set_guild_bot_channel(str(interaction.guild.id), str(target))
        await interaction.response.send_message(f"All bot commands are now restricted to <#{target}>.", ephemeral=True)

    @tree.command(name="clear_channel", description="Allow bot commands in all server channels")
    async def slash_clear_channel(interaction: discord.Interaction):
        if not await _require_admin_guild(interaction):
            return
        db.set_guild_bot_channel(str(interaction.guild.id), "")
        await interaction.response.send_message("Command channel restriction cleared.", ephemeral=True)

    @tree.command(name="set_role", description="Set the verifier role tagged on new posts (omit to reset to Monarch)")
    @app_commands.describe(role="Role to tag and allow verifying posts")
    async def slash_set_role(interaction: discord.Interaction, role: discord.Role | None = None):
        if not await _require_admin_guild(interaction):
            return
        if role is None:
            db.set_guild_verify_role(str(interaction.guild.id), "")
            if roles_mgr is not None:
                monarch, warn = await roles_mgr.ensure_monarch_role(interaction.guild)
                if monarch is not None:
                    await interaction.response.send_message(
                        f"Verifier role reset to default Monarch role ({monarch.mention}).",
                        ephemeral=True,
                    )
                    return
                if warn:
                    await interaction.response.send_message(
                        f"Verifier role reset to `Monarch` ({warn}).",
                        ephemeral=True,
                    )
                    return
            await interaction.response.send_message("Verifier role reset to default `Monarch` role.", ephemeral=True)
            return
        db.set_guild_verify_role(str(interaction.guild.id), str(role.id))
        await interaction.response.send_message(f"Verifier role set to {role.mention}.", ephemeral=True)

    @tree.command(name="setup_roles", description="Create or verify Monarch and rank roles on this server")
    async def slash_setup_roles(interaction: discord.Interaction):
        if not await _require_admin_guild(interaction):
            return
        if not await _require_plugin(interaction, cmd_mgr, "commands"):
            return
        await interaction.response.defer(ephemeral=True)
        summary = await cmd_mgr._cmd_setup_roles(interaction.guild)
        await interaction.followup.send(summary, ephemeral=True)

    @tree.command(name="role_options", description="Configure automatic rank role options and optionally sync members")
    @app_commands.describe(
        enabled="Enable or disable automatic rank roles",
        count_mode="Count Monarch-verified projects or all tracked posts",
        stack_roles="Keep lower rank roles when climbing instead of replacing them",
        sync_now="Immediately sync rank roles for all registered server members",
    )
    @app_commands.choices(
        count_mode=[
            app_commands.Choice(name="Monarch-Verified Only (Default)", value="verified"),
            app_commands.Choice(name="All Tracked Posts", value="all"),
        ]
    )
    async def slash_role_options(
        interaction: discord.Interaction,
        enabled: bool | None = None,
        count_mode: app_commands.Choice[str] | None = None,
        stack_roles: bool | None = None,
        sync_now: bool = False,
    ):
        if not await _require_admin_guild(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        db.set_guild_rank_options(
            str(interaction.guild.id),
            enabled=enabled,
            count_mode=count_mode.value if count_mode is not None else None,
            stack_roles=stack_roles,
        )
        notes = []
        if enabled is not None:
            notes.append(f"Auto rank roles: **{'Enabled' if enabled else 'Disabled'}**")
        if count_mode is not None:
            notes.append(f"Count mode: **{count_mode.value}**")
        if stack_roles is not None:
            notes.append(f"Stack roles: **{'On' if stack_roles else 'Off (replace)'}**")
        if sync_now and roles_mgr is not None:
            synced, warns = await roles_mgr.sync_all_guild_ranks(interaction.guild)
            notes.append(f"Synced **{synced}** member(s)")
            if warns:
                notes.append(f"Warnings: {'; '.join(warns)}")
        if not notes and cmd_mgr is not None:
            await interaction.followup.send(cmd_mgr.build_server_settings_text(interaction.guild), ephemeral=True)
            return
        await interaction.followup.send("Updated role options:\n- " + "\n- ".join(notes), ephemeral=True)

    @tree.command(name="set_rank_role", description="Customize a rank tier's Discord role, color, or project threshold")
    @app_commands.describe(
        rank="Which rank tier to update",
        role="Optional existing Discord role to bind",
        color="Optional hex color (e.g. #22C55E) or preset",
        threshold="Optional project count milestone",
    )
    @app_commands.choices(
        rank=[
            app_commands.Choice(name="Rising Builder (default 10)", value="rising"),
            app_commands.Choice(name="Skilled Builder (default 20)", value="skilled"),
            app_commands.Choice(name="Elite Builder (default 30)", value="elite"),
        ]
    )
    async def slash_set_rank_role(
        interaction: discord.Interaction,
        rank: app_commands.Choice[str],
        role: discord.Role | None = None,
        color: str | None = None,
        threshold: app_commands.Range[int, 1, 1000] | None = None,
    ):
        if not await _require_admin_guild(interaction):
            return
        if not await _require_plugin(interaction, cmd_mgr, "commands"):
            return
        parts = [rank.value]
        if role is not None:
            parts.append(role.mention)
        if color is not None:
            parts.append(color)
        if threshold is not None:
            parts.append(str(threshold))
        reply = await cmd_mgr._cmd_set_rank_role(interaction.guild, " ".join(parts))
        await interaction.response.send_message(reply, ephemeral=True)

    @tree.command(name="set_prefix", description="Change the bot command prefix for this server (default !)")
    @app_commands.describe(prefix="New command prefix (1-5 non-whitespace characters)")
    async def slash_set_prefix(interaction: discord.Interaction, prefix: str):
        if not await _require_admin_guild(interaction):
            return
        if not await _require_plugin(interaction, cmd_mgr, "commands"):
            return
        await interaction.response.send_message(cmd_mgr._cmd_set_prefix(interaction.guild, prefix), ephemeral=True)

    @tree.command(name="wom", description="Set the Wall of Monarch ranking & newcomer channel")
    @app_commands.describe(
        channel="Channel for Wall of Monarch ranking & join updates (defaults to current)",
        clear="Set True to clear the Wall of Monarch channel",
    )
    async def slash_wom(
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
        clear: bool = False,
    ):
        if not await _require_admin_guild(interaction):
            return
        if clear:
            db.set_guild_wom_channel(str(interaction.guild.id), "")
            await interaction.response.send_message("Wall of Monarch (`wom`) channel cleared.", ephemeral=True)
            return
        target = channel.id if channel is not None else interaction.channel_id
        db.set_guild_wom_channel(str(interaction.guild.id), str(target))
        await interaction.response.send_message(
            f"Wall of Monarch (`wom`) channel set to <#{target}>.",
            ephemeral=True,
        )

    @tree.command(name="buildclub", description="Admin: view, link, or unlink Build Club IDs")
    @app_commands.describe(
        action="Action to perform",
        member="Member to link or unlink",
        build_club_id="Build Club ID to assign or unlink",
        club_name="Optional club name",
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name="List Links", value="links"),
            app_commands.Choice(name="Link Member", value="link"),
            app_commands.Choice(name="Unlink", value="unlink"),
        ]
    )
    async def slash_buildclub_admin(
        interaction: discord.Interaction,
        action: app_commands.Choice[str],
        member: discord.Member | None = None,
        build_club_id: str | None = None,
        club_name: str | None = None,
    ):
        if not await _require_admin_guild(interaction):
            return
        if not await _require_plugin(interaction, buildclub, "buildclub"):
            return
        args: list[str] = []
        mentions = []
        if member is not None:
            args.append(member.mention)
            mentions.append(member)
        if build_club_id:
            args.append(build_club_id)
        if club_name:
            args.append(club_name)
        embed = buildclub.handle_buildclub_admin(interaction.guild, action.value, args, mentions=mentions)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @tree.command(name="set_verified_emoji", description="Set the verified tick emoji reaction (omit or 'clear' for default)")
    @app_commands.describe(emoji="Emoji or custom server emoji string")
    async def slash_set_verified_emoji(interaction: discord.Interaction, emoji: str | None = None):
        if not await _require_admin_guild(interaction):
            return
        cleaned = (emoji or "").strip()
        if not cleaned or cleaned.lower() in ("clear", "reset", "default"):
            db.set_guild_verified_emoji(str(interaction.guild.id), "")
            await interaction.response.send_message("Verified reaction emoji reset to default.", ephemeral=True)
            return
        db.set_guild_verified_emoji(str(interaction.guild.id), cleaned)
        await interaction.response.send_message(f"Verified reaction emoji set to {cleaned}.", ephemeral=True)

    @tree.command(name="server_settings", description="View this server's command channel, verifier role, and reaction settings")
    async def slash_server_settings(interaction: discord.Interaction):
        if await _require_plugin(interaction, cmd_mgr, "commands"):
            await interaction.response.send_message(cmd_mgr.build_server_settings_text(interaction.guild), ephemeral=True)


def setup_slash_commands(client: discord.Client, logger=None) -> app_commands.CommandTree:
    """Register all slash commands on a CommandTree bound to client."""
    tree = _ArchyTree(client, logger=logger)
    _register_profile_commands(tree, client, logger=logger)
    _register_tracking_commands(tree, client, logger=logger)
    _register_message_and_utility_commands(tree, client, logger=logger)
    _register_admin_commands(tree)

    @tree.error
    async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CheckFailure) and interaction.response.is_done():
            return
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
