"""Submission validation, tracking, and admin reaction verification."""

import re

import discord

from _utils import optional_import

certificate = optional_import("certificate")
db = optional_import("db")
msg_mgr = optional_import("msg")
roles_mgr = optional_import("roles")
taskq = optional_import("taskq")
wom = optional_import("wom")

UID_PATTERN = re.compile(r"\b(?:HA-[A-Z0-9]{4,}|BCL-[A-Z0-9]+-\d{4})\b", re.IGNORECASE)
_LABEL_PATTERN = re.compile(
    r"(?:^|[\n,])\s*(id|uid|project\s+name|title|project|description|desc|tech[\s_-]*stack|tech)\s*(?:[:=-]\s*|\s+)",
    re.IGNORECASE,
)
PENDING_TICK = "\u2611\ufe0f"
DEFAULT_VERIFIED_EMOJI = "\u2705"
TRIGGER_TICKS = frozenset({PENDING_TICK, DEFAULT_VERIFIED_EMOJI, "\u2714\ufe0f", "\u2714"})


def is_submission_attempt(text: str) -> bool:
    if not text:
        return False
    return bool(UID_PATTERN.search(text) or _LABEL_PATTERN.search(text))


def _parse_labeled_submission(
    text: str,
    matches: list[re.Match[str]],
) -> tuple[str | None, str | None, str | None, str | None]:
    fields: dict[str, str] = {}
    for idx, match in enumerate(matches):
        key = match.group(1).lower()
        key = re.sub(r"[\s_-]+", " ", key)
        key = {
            "uid": "id",
            "project name": "title",
            "project": "title",
            "desc": "description",
            "tech": "tech stack",
            "tech stack": "tech stack",
        }.get(key, key)
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        fields[key] = text[start:end].strip().rstrip(",").strip()

    uid_match = UID_PATTERN.search(fields.get("id", "")) or UID_PATTERN.search(text)
    return (
        uid_match.group(0).upper() if uid_match else None,
        fields.get("title") or None,
        fields.get("description") or None,
        fields.get("tech stack") or None,
    )


def parse_submission_details(text: str) -> tuple[str | None, str | None, str | None, str | None]:
    """Parse ID, project name, description, and optional tech stack."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None, None, None, None

    label_matches = list(_LABEL_PATTERN.finditer(cleaned))
    if label_matches:
        return _parse_labeled_submission(cleaned, label_matches)

    if "," in cleaned:
        parts = [p.strip() for p in cleaned.split(",", 3)]
        uid_match = UID_PATTERN.search(parts[0])
        if uid_match:
            return (
                uid_match.group(0).upper(),
                parts[1] if len(parts) >= 2 and parts[1] else None,
                parts[2] if len(parts) >= 3 and parts[2] else None,
                parts[3] if len(parts) >= 4 and parts[3] else None,
            )

    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    if lines:
        uid_match = UID_PATTERN.search(lines[0])
        if uid_match:
            desc = "\n".join(lines[2:-1] if len(lines) > 3 else lines[2:]).strip() if len(lines) >= 3 else ""
            tech = lines[-1] if len(lines) > 3 else None
            if tech and tech.lower().startswith(("tech stack", "tech:")):
                tech = re.sub(r"^tech(?:\s+stack)?\s*[:=-]?\s*", "", tech, flags=re.IGNORECASE)
            return uid_match.group(0).upper(), lines[1] if len(lines) >= 2 else None, desc or None, tech or None

    uid_match = UID_PATTERN.search(cleaned)
    return (uid_match.group(0).upper() if uid_match else None), None, None, None


def parse_submission(text: str) -> tuple[str | None, str | None, str | None]:
    """Compatibility wrapper returning ID, project name, and description."""
    uid, title, description, _tech_stack = parse_submission_details(text)
    return uid, title, description


def resolve_verifier_mention(guild) -> str:
    """Resolve the configured Monarch/verifier role mention."""
    if guild is None or db is None:
        return "@Monarch"

    cfg = db.get_guild_settings(str(guild.id))
    role_id = cfg.get("verify_role_id") or ""
    if role_id:
        role = guild.get_role(int(role_id)) if hasattr(guild, "get_role") else None
        return role.mention if role is not None else f"<@&{role_id}>"

    guild_roles = getattr(guild, "roles", []) or []
    for r in guild_roles:
        if getattr(r, "name", "").strip().lower() == "monarch":
            return r.mention
    return "@Monarch"


def is_authorized_verifier(member, guild_cfg: dict) -> bool:
    """Return True ONLY if member holds the configured verifier / Monarch role."""
    if member is None or getattr(member, "bot", False):
        return False
    role_id = guild_cfg.get("verify_role_id") or ""
    member_roles = getattr(member, "roles", []) or []
    if role_id:
        return any(str(getattr(r, "id", "")) == str(role_id) for r in member_roles)
    return any(getattr(r, "name", "").strip().lower() == "monarch" for r in member_roles)


async def _safe_react(message, emoji: str, logger=None) -> None:
    if message is None or not hasattr(message, "add_reaction"):
        return
    try:
        await message.add_reaction(emoji)
    except discord.Forbidden as exc:
        if logger:
            logger.warn(f"tracker: could not add pending reaction; check Add Reactions permission ({exc})")
    except discord.HTTPException as exc:
        if logger:
            logger.warn(f"tracker: Discord rejected the pending reaction ({exc})")


async def _notify_verifiers(
    channel,
    guild,
    author,
    unique_id: str,
    reply_target=None,
    logger=None,
    user_record: dict | None = None,
):
    if guild is None:
        return None
    if roles_mgr is not None and hasattr(roles_mgr, "ensure_monarch_role"):
        await roles_mgr.ensure_monarch_role(guild, logger=logger)
    role_tag = resolve_verifier_mention(guild)
    if user_record and user_record.get("updates_muted"):
        author_label = db.get_display_name(user_record) if db is not None and hasattr(db, "get_display_name") else getattr(author, "display_name", "Member")
        allowed = discord.AllowedMentions(roles=True, users=False, replied_user=False, everyone=False)
    else:
        author_label = author.mention
        allowed = discord.AllowedMentions(roles=True, users=True)
    notice = f"{role_tag} User {author_label} has posted (`{unique_id}`). Please check and react to verify."
    if reply_target is not None and hasattr(reply_target, "reply"):
        return await reply_target.reply(notice, allowed_mentions=allowed)
    if channel is not None and hasattr(channel, "send"):
        return await channel.send(notice, allowed_mentions=allowed)
    return None


async def _send_rank_climb_notifications(
    sync_result,
    user_record: dict | None,
    author,
    guild,
    reply_fn,
    logger=None,
) -> None:
    if sync_result is None or not getattr(sync_result, "newly_awarded", None):
        return
    if db is not None:
        user_record = db.get_user(str(author.id)) or user_record
    if user_record is None:
        return

    if wom is not None and hasattr(wom, "post_wom_rank_achievements"):
        await wom.post_wom_rank_achievements(
            guild,
            author,
            user_record,
            sync_result.newly_awarded,
            sync_result.project_count,
            archgems_awarded=getattr(sync_result, "archgems_awarded", 0),
            logger=logger,
        )

    if user_record.get("updates_muted") or certificate is None:
        return

    tier = sync_result.newly_awarded[-1]
    embed = certificate.build_rank_climb_embed(
        user_record=user_record,
        tier=tier,
        role=sync_result.assigned_role,
        project_count=sync_result.project_count,
        next_tier=sync_result.next_tier,
        archgems_awarded=getattr(sync_result, "archgems_awarded", 0),
    )
    guild_name = getattr(guild, "name", "")
    verified_only = True
    if guild is not None and db is not None:
        verified_only = db.get_guild_settings(str(guild.id)).get("rank_count_mode", "verified") == "verified"

    if taskq is not None and hasattr(taskq, "run_cpu"):
        png_buf = await taskq.run_cpu(
            certificate.render_wall_of_monarch_certificate,
            author,
            user_record,
            tier,
            sync_result.project_count,
            guild_name,
            verified_only=verified_only,
        )
    else:
        png_buf = certificate.render_wall_of_monarch_certificate(
            discord_user=author,
            user_record=user_record,
            tier=tier,
            project_count=sync_result.project_count,
            guild_name=guild_name,
            verified_only=verified_only,
        )
    png_bytes = png_buf.getvalue()

    def _make_cert_file():
        import io
        return discord.File(io.BytesIO(png_bytes), filename="wall_of_monarch.png")

    if msg_mgr is not None:
        await msg_mgr.send_update(
            user_record,
            None,
            None,
            logger=logger,
            author=author,
            reply_fn=reply_fn,
            embed=embed,
            file_factory=_make_cert_file,
        )
    elif reply_fn is not None:
        await reply_fn(embed=embed, file=_make_cert_file())


def _validate_submission(
    author_id: str | int,
    uid: str | None,
    title: str | None,
    description: str | None,
    guild_id: str | int | None = None,
) -> tuple[dict | None, list[str]]:
    errors: list[str] = []
    user = None
    if not uid:
        errors.append("Missing valid Build Club ID (example: `BCL-AECWB-0154`); link it with `!set <id>` first.")
    else:
        linked = None
        if guild_id is not None and hasattr(db, "get_link_by_build_club_id"):
            linked = db.get_link_by_build_club_id(str(guild_id), uid)
        user = db.get_user(str(linked["discord_id"])) if linked else db.get_user_by_uid(uid)
        if not user:
            errors.append(f"Unique ID `{uid}` is not registered.")
        elif user["discord_id"] != str(author_id):
            errors.append(f"Unique ID `{uid}` does not belong to your account.")

    if not title or not title.strip():
        errors.append("Missing `title`.")

    desc_text = (description or "").strip()
    if not desc_text:
        errors.append("Missing `description`.")
    return user, errors


def _format_validation_error(errors: list[str]) -> str:
    reasons = "\n".join(f"- {err}" for err in errors)
    return (
        f"**Submission failed because of unmet criteria:**\n"
        f"{reasons}\n\n"
        f"**Required format** (include a description; attachments optional):\n"
        f"```\n"
        f"id: BCL-AECWB-0154\n"
        f"project name: Your project name\n"
        f"description: Example: A Discord bot that records project submissions, tracks builder progress, and lets moderators verify completed work.\n"
        f"tech stack: Python, Discord.py, SQLite\n"
        f"```\n"
        f"Replace the example details with your own project description.\n"
        f"You can also use `HA-XXXX` if you have a Higharch ID. Attach files to the Discord message to include attachments."
    )


async def process_submission(
    author,
    channel_id: str | int,
    uid: str | None,
    title: str | None,
    description: str | None,
    attachments_count: int,
    reply_fn,
    guild=None,
    source_message=None,
    tech_stack: str | None = None,
    logger=None,
) -> tuple[bool, int | None]:
    """Validate and record a submission from either a message or slash command."""
    if db is None:
        await reply_fn("Storage plugin (`db.py`) is unavailable.")
        return False, None

    guild_id = str(guild.id) if guild is not None else ""
    build_type = ""
    if guild is not None:
        cfg = db.get_guild_settings(guild_id)
        configured_channels = {
            str(cfg.get("build_self_channel_id") or ""),
            str(cfg.get("build_guided_channel_id") or ""),
        } - {""}
        if configured_channels and str(channel_id) not in configured_channels:
            allowed = [f"<#{channel}>" for channel in sorted(configured_channels)]
            await reply_fn("Build submissions are only tracked in the configured build channels: " + ", ".join(allowed))
            return False, None
        build_type = db.get_build_type_for_channel(guild_id, str(channel_id)) or ""

    user, errors = _validate_submission(author.id, uid, title, description, guild_id=guild_id)
    if errors:
        await reply_fn(_format_validation_error(errors))
        if logger:
            logger.warn(f"tracker: rejected submission from {author.id} ({len(errors)} unmet criteria)")
        return False, None

    desc_text = description.strip()
    lane_key = f"guild:{guild.id}" if guild is not None else f"user:{author.id}"

    async def _record_and_rank():
        before_ranks = wom.capture_rank_snapshot() if wom is not None else {}
        pid = db.record_post(
            discord_id=str(author.id),
            unique_id=user["unique_id"],
            title=title.strip(),
            content=desc_text,
            attachments_count=attachments_count,
            channel_id=str(channel_id),
            guild_id=str(guild.id) if guild is not None else "",
            message_id=str(source_message.id) if source_message is not None else "",
            tech_stack=(tech_stack or "").strip(),
            build_type=build_type,
        )
        surpass_info = None
        if guild is not None and wom is not None:
            surpass_info = await wom.evaluate_and_post_surpass(
                guild, str(author.id), before_ranks, logger=logger
            )
        return pid, surpass_info

    if taskq is not None and hasattr(taskq, "enqueue_keyed"):
        post_id, surpass_info = await taskq.enqueue_keyed(lane_key, _record_and_rank)
    else:
        post_id, surpass_info = await _record_and_rank()

    if logger:
        logger.working(
            f"tracker: recorded post for {user['unique_id']} | title='{title.strip()}' | attachments={attachments_count}"
        )

    if source_message is not None:
        await _safe_react(source_message, PENDING_TICK, logger=logger)

    updated_user = db.get_user(str(author.id)) or user
    att_note = f" | **Attachments:** {attachments_count}" if attachments_count else ""
    build_label = {"self-built": "Unique Self-Built", "guided": "Completed Guided"}.get(build_type, "")
    build_note = f" | **Build Type:** {build_label}" if build_label else ""
    surpass_note = (
        f" | **Surpass Bonus:** +{surpass_info['bonus_xp']} XP (#{surpass_info['new_rank']})"
        if surpass_info
        else ""
    )
    display_name = db.get_display_name(updated_user) if hasattr(db, "get_display_name") else updated_user["name"]
    update_text = (
        f"Congratulations, **{display_name}**! Post tracked (`{updated_user['unique_id']}`)\n"
        f"- **Title:** {title.strip()}{build_note}{att_note}\n"
        f"- **Progress:** +10 XP{surpass_note} (Total Posts: {updated_user['posts_count']} | XP: {updated_user['xp']})"
    )
    if source_message is not None:
        if msg_mgr is not None:
            await msg_mgr.send_update(updated_user, None, update_text, logger=logger, author=author, reply_fn=reply_fn)
        else:
            await reply_fn(update_text)

    if source_message is not None and guild is not None:
        await _notify_verifiers(
            getattr(source_message, "channel", None),
            guild,
            author,
            updated_user["unique_id"],
            reply_target=source_message,
            logger=logger,
            user_record=updated_user,
        )

    if guild is not None and roles_mgr is not None:
        cfg = db.get_guild_settings(str(guild.id))
        if cfg.get("rank_count_mode", "verified") == "all":
            async def _sync():
                return await roles_mgr.sync_member_rank(guild, author, user_record=updated_user, logger=logger)
            sync_result = (
                await taskq.enqueue_keyed(lane_key, _sync)
                if taskq is not None and hasattr(taskq, "enqueue_keyed")
                else await _sync()
            )
            await _send_rank_climb_notifications(
                sync_result, updated_user, author, guild, reply_fn, logger=logger
            )

    return True, post_id


async def track_message(message, logger=None, text_override: str | None = None) -> bool:
    """Validate and track a submission from a Discord message."""
    if db is None:
        return False

    raw_text = message.content if text_override is None else text_override
    if not is_submission_attempt(raw_text):
        return False

    uid, title, description, tech_stack = parse_submission_details(raw_text)
    ok, _ = await process_submission(
        author=message.author,
        channel_id=message.channel.id,
        uid=uid,
        title=title,
        description=description,
        attachments_count=len(getattr(message, "attachments", None) or []),
        reply_fn=message.reply,
        guild=getattr(message, "guild", None),
        source_message=message,
        tech_stack=tech_stack,
        logger=logger,
    )
    return ok


async def track_slash_post(
    interaction,
    title: str,
    description: str,
    unique_id: str | None = None,
    tech_stack: str | None = None,
    attachment=None,
    logger=None,
) -> bool:
    """Validate and track a submission from the /post slash command."""
    if db is None:
        await interaction.response.send_message("Storage plugin (`db.py`) is unavailable.", ephemeral=True)
        return False

    if hasattr(interaction.response, "defer"):
        await interaction.response.defer(ephemeral=True)

    uid = unique_id.strip().upper() if unique_id else None
    if uid is None:
        user = db.get_user(str(interaction.user.id))
        uid = user["unique_id"] if user else None

    async def _slash_reply(content: str | None = None, *, embed=None, file=None) -> None:
        send_kwargs: dict = {}
        if content is not None:
            send_kwargs["content"] = content
        if embed is not None:
            send_kwargs["embed"] = embed
        if file is not None:
            send_kwargs["file"] = file
        if interaction.response.is_done():
            await interaction.followup.send(wait=True, ephemeral=True, **send_kwargs)
        else:
            await interaction.response.send_message(ephemeral=True, **send_kwargs)

    async def _send_ephemeral(content: str) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(content, ephemeral=True)
        else:
            await interaction.response.send_message(content, ephemeral=True)

    ok, post_id = await process_submission(
        author=interaction.user,
        channel_id=interaction.channel_id or 0,
        uid=uid,
        title=title,
        description=description,
        attachments_count=1 if attachment is not None else 0,
        reply_fn=_slash_reply,
        guild=getattr(interaction, "guild", None),
        source_message=None,
        tech_stack=tech_stack,
        logger=logger,
    )
    if not ok or post_id is None:
        return ok

    guild = getattr(interaction, "guild", None)
    channel = getattr(interaction, "channel", None)
    post_user = db.get_user(str(interaction.user.id))
    if channel is None or not hasattr(channel, "send"):
        await _send_ephemeral("Your build was tracked, but I couldn't publish it because this channel is unavailable.")
        return True

    embed = discord.Embed(
        title=title.strip()[:256],
        description=description.strip()[:4096],
        color=discord.Color.blurple(),
    )
    embed.add_field(name="ID", value=f"`{uid}`", inline=True)
    build_type = db.get_build_type_for_channel(str(guild.id), str(interaction.channel_id)) if guild is not None else None
    if build_type:
        build_label = "Unique Self-Built" if build_type == "self-built" else "Completed Guided"
        embed.add_field(name="Build Type", value=build_label, inline=True)
    if (tech_stack or "").strip():
        embed.add_field(name="Tech Stack", value=tech_stack.strip()[:1024], inline=False)
    if attachment is not None:
        embed.add_field(name="Attachment", value=f"[{attachment.filename}]({attachment.url})", inline=False)
    embed.set_footer(text="Pending Monarch verification")

    try:
        public_post = await channel.send(
            content=f"**New build posted by {interaction.user.mention}**",
            embed=embed,
            allowed_mentions=discord.AllowedMentions(users=False, roles=False, everyone=False),
        )
    except discord.HTTPException as exc:
        if logger:
            logger.error(f"tracker: slash submission saved but public post failed ({exc})")
        await _send_ephemeral(
            "Your build was tracked, but I couldn't show it in this channel. Check that I can send messages and embeds here."
        )
        return True

    db.set_post_message_id(post_id, str(public_post.id))
    await _safe_react(public_post, PENDING_TICK, logger=logger)
    if guild is not None:
        await _notify_verifiers(
            channel,
            guild,
            interaction.user,
            uid,
            reply_target=public_post,
            logger=logger,
            user_record=post_user,
        )

    status = f"Your build is posted in <#{channel.id}> and is awaiting verification."
    if getattr(public_post, "jump_url", None):
        status += f" [View post]({public_post.jump_url})"
    await _send_ephemeral(status)
    return True


async def _resolve_guild_member(client, guild_id: int, user_id: int):
    guild = client.get_guild(guild_id)
    if guild is None and hasattr(client, "fetch_guild"):
        guild = await client.fetch_guild(guild_id)
    if guild is None:
        return None, None
    member = guild.get_member(user_id) if hasattr(guild, "get_member") else None
    if member is None and hasattr(guild, "fetch_member"):
        member = await guild.fetch_member(user_id)
    return guild, member


async def _resolve_verifier_member(client, payload):
    member = getattr(payload, "member", None)
    if member is not None:
        return member
    _, member = await _resolve_guild_member(client, payload.guild_id, payload.user_id)
    return member


async def handle_raw_reaction_add(client, payload, logger=None) -> bool:
    """Handle Monarch tick reactions on tracked posts and trigger rank sync."""
    if db is None or client.user is None:
        return False
    if payload.user_id == client.user.id or payload.guild_id is None:
        return False

    post = db.get_post_by_message_id(str(payload.message_id))
    if not post or post.get("verified"):
        return False

    async def _process_reaction() -> bool:
        fresh_post = db.get_post_by_message_id(str(payload.message_id))
        if not fresh_post or fresh_post.get("verified"):
            return False

        guild = client.get_guild(payload.guild_id) if hasattr(client, "get_guild") else None
        guild_cfg = db.get_guild_settings(str(payload.guild_id))
        if not guild_cfg.get("verify_role_id") and guild is not None and roles_mgr is not None:
            await roles_mgr.ensure_monarch_role(guild, logger=logger)
            guild_cfg = db.get_guild_settings(str(payload.guild_id))

        verified_emoji = guild_cfg.get("verified_emoji") or DEFAULT_VERIFIED_EMOJI
        emoji_str = str(payload.emoji)
        emoji_name = getattr(payload.emoji, "name", "")
        if emoji_str not in TRIGGER_TICKS and emoji_str != verified_emoji and emoji_name != verified_emoji:
            return False

        try:
            member = await _resolve_verifier_member(client, payload)
        except discord.HTTPException as exc:
            if logger:
                logger.warn(f"tracker: could not resolve verifier member for reaction ({exc})")
            return False

        if not is_authorized_verifier(member, guild_cfg):
            return False
        if not db.verify_post(fresh_post["id"], str(payload.user_id)):
            return False

        try:
            channel = client.get_channel(payload.channel_id) or await client.fetch_channel(payload.channel_id)
            target_msg = await channel.fetch_message(payload.message_id)
        except discord.HTTPException as exc:
            if logger:
                logger.warn(f"tracker: could not load verified message {payload.message_id} ({exc})")
            return False

        await _safe_react(target_msg, verified_emoji, logger=logger)
        post_author = db.get_user(str(fresh_post["discord_id"]))
        is_muted = bool(post_author and post_author.get("updates_muted"))
        if not is_muted:
            try:
                await target_msg.reply(
                    f"Verified by <@{payload.user_id}> (Unique ID: `{fresh_post['unique_id']}`)",
                    allowed_mentions=discord.AllowedMentions(users=True),
                )
            except discord.HTTPException as exc:
                if logger:
                    logger.warn(f"tracker: could not post verification reply ({exc})")

        if roles_mgr is not None:
            try:
                resolved_guild, author_member = await _resolve_guild_member(
                    client, payload.guild_id, int(fresh_post["discord_id"])
                )
                if resolved_guild is not None and author_member is not None:
                    sync_result = await roles_mgr.sync_member_rank(
                        resolved_guild, author_member, user_record=post_author, logger=logger
                    )
                    await _send_rank_climb_notifications(
                        sync_result,
                        post_author,
                        author_member,
                        resolved_guild,
                        target_msg.reply,
                        logger=logger,
                    )
            except discord.HTTPException:
                pass

        if logger:
            logger.working(f"tracker: post {fresh_post['id']} ({fresh_post['unique_id']}) verified by {payload.user_id}")
        return True

    if taskq is not None and hasattr(taskq, "enqueue_keyed"):
        return await taskq.enqueue_keyed(f"guild:{payload.guild_id}", _process_reaction)
    return await _process_reaction()


def run(logger=None) -> None:
    """Entry point for post & verification tracker."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("tracker: unique ID post & verification tracker ready")
