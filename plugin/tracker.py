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

UID_PATTERN = re.compile(r"\bHA-[A-Z0-9]{4,}\b", re.IGNORECASE)
_LABEL_PATTERN = re.compile(
    r"(?:^|[\n,])\s*(id|uid|title|description|desc)\s*[:=-]\s*",
    re.IGNORECASE,
)
MIN_DESCRIPTION_CHARS = 60  # Must be strictly > 60 characters (61+)

PENDING_TICK = "\u2611\ufe0f"
DEFAULT_VERIFIED_EMOJI = "\u2705"
TRIGGER_TICKS = frozenset({PENDING_TICK, DEFAULT_VERIFIED_EMOJI, "\u2714\ufe0f", "\u2714"})


def is_submission_attempt(text: str) -> bool:
    if not text:
        return False
    return bool(UID_PATTERN.search(text) or _LABEL_PATTERN.search(text))


def _parse_labeled_submission(text: str, matches: list[re.Match[str]]) -> tuple[str | None, str | None, str | None]:
    fields: dict[str, str] = {}
    for idx, match in enumerate(matches):
        key = match.group(1).lower()
        key = "id" if key == "uid" else ("description" if key == "desc" else key)
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        fields[key] = text[start:end].strip().rstrip(",").strip()

    uid_match = UID_PATTERN.search(fields.get("id", "")) or UID_PATTERN.search(text)
    return (
        uid_match.group(0).upper() if uid_match else None,
        fields.get("title") or None,
        fields.get("description") or None,
    )


def parse_submission(text: str) -> tuple[str | None, str | None, str | None]:
    """Parse (unique_id, title, description) from labeled, comma, or multi-line format."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None, None, None

    label_matches = list(_LABEL_PATTERN.finditer(cleaned))
    if label_matches:
        return _parse_labeled_submission(cleaned, label_matches)

    if "," in cleaned:
        parts = [p.strip() for p in cleaned.split(",", 2)]
        uid_match = UID_PATTERN.search(parts[0])
        if uid_match:
            return (
                uid_match.group(0).upper(),
                parts[1] if len(parts) >= 2 and parts[1] else None,
                parts[2] if len(parts) >= 3 and parts[2] else None,
            )

    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    if lines:
        uid_match = UID_PATTERN.search(lines[0])
        if uid_match:
            desc = "\n".join(lines[2:]).strip() if len(lines) >= 3 else ""
            return uid_match.group(0).upper(), lines[1] if len(lines) >= 2 else None, desc or None

    uid_match = UID_PATTERN.search(cleaned)
    return (uid_match.group(0).upper() if uid_match else None), None, None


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


async def _safe_react(message, emoji: str) -> None:
    if message is None or not hasattr(message, "add_reaction"):
        return
    try:
        await message.add_reaction(emoji)
    except discord.HTTPException:
        pass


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
    if user_record and user_record.get("updates_muted"):
        return
    if certificate is None or user_record is None:
        return

    tier = sync_result.newly_awarded[-1]
    embed = certificate.build_rank_climb_embed(
        user_record=user_record,
        tier=tier,
        role=sync_result.assigned_role,
        project_count=sync_result.project_count,
        next_tier=sync_result.next_tier,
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
) -> tuple[dict | None, list[str]]:
    errors: list[str] = []
    user = None
    if not uid:
        errors.append("Missing valid Unique ID (example: `HA-1A2B`).")
    else:
        user = db.get_user_by_uid(uid)
        if not user:
            errors.append(f"Unique ID `{uid}` is not registered.")
        elif user["discord_id"] != str(author_id):
            errors.append(f"Unique ID `{uid}` does not belong to your account.")

    if not title or not title.strip():
        errors.append("Missing `title`.")

    desc_text = (description or "").strip()
    if not desc_text:
        errors.append("Missing `description`.")
    elif len(desc_text) <= MIN_DESCRIPTION_CHARS:
        errors.append(
            f"`description` must be more than {MIN_DESCRIPTION_CHARS} characters "
            f"(got {len(desc_text)}, need {MIN_DESCRIPTION_CHARS + 1}+)."
        )
    return user, errors


def _format_validation_error(errors: list[str]) -> str:
    reasons = "\n".join(f"- {err}" for err in errors)
    return (
        f"**Submission failed because of unmet criteria:**\n"
        f"{reasons}\n\n"
        f"**Required format** (attachments optional):\n"
        f"```\n"
        f"id: HA-XXXX\n"
        f"title: Your title\n"
        f"description: Your detailed description (more than 60 characters)...\n"
        f"```\n"
        f"Or comma-separated: `HA-XXXX, Your title, Your detailed description (> 60 chars)...`"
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
    logger=None,
) -> tuple[bool, int | None]:
    """Validate and record a submission from either a message or slash command."""
    if db is None:
        await reply_fn("Storage plugin (`db.py`) is unavailable.")
        return False, None

    user, errors = _validate_submission(author.id, uid, title, description)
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
        await _safe_react(source_message, PENDING_TICK)

    updated_user = db.get_user(str(author.id)) or user
    att_note = f" | **Attachments:** {attachments_count}" if attachments_count else ""
    surpass_note = (
        f" | **Surpass Bonus:** +{surpass_info['bonus_xp']} XP (#{surpass_info['new_rank']})"
        if surpass_info
        else ""
    )
    display_name = db.get_display_name(updated_user) if hasattr(db, "get_display_name") else updated_user["name"]
    update_text = (
        f"Congratulations, **{display_name}**! Post tracked (`{updated_user['unique_id']}`)\n"
        f"- **Title:** {title.strip()}{att_note}\n"
        f"- **Progress:** +10 XP{surpass_note} (Total Posts: {updated_user['posts_count']} | XP: {updated_user['xp']})"
    )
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

    uid, title, description = parse_submission(raw_text)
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
        logger=logger,
    )
    return ok


async def track_slash_post(
    interaction,
    title: str,
    description: str,
    unique_id: str | None = None,
    attachment=None,
    logger=None,
) -> bool:
    """Validate and track a submission from the /post slash command."""
    if db is None:
        await interaction.response.send_message("Storage plugin (`db.py`) is unavailable.", ephemeral=True)
        return False

    uid = unique_id.strip().upper() if unique_id else None
    if uid is None:
        user = db.get_user(str(interaction.user.id))
        uid = user["unique_id"] if user else None

    sent_holder = {"msg": None}

    async def _slash_reply(content: str | None = None, *, embed=None, file=None) -> None:
        send_kwargs: dict = {}
        if content is not None:
            send_kwargs["content"] = content
        if embed is not None:
            send_kwargs["embed"] = embed
        if file is not None:
            send_kwargs["file"] = file
        if interaction.response.is_done():
            sent = await interaction.followup.send(wait=True, **send_kwargs)
            if sent_holder["msg"] is None:
                sent_holder["msg"] = sent
        else:
            await interaction.response.send_message(**send_kwargs)
            if sent_holder["msg"] is None:
                try:
                    sent_holder["msg"] = await interaction.original_response()
                except discord.HTTPException:
                    sent_holder["msg"] = None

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
        logger=logger,
    )
    if not ok or post_id is None:
        return ok

    guild = getattr(interaction, "guild", None)
    channel = getattr(interaction, "channel", None)
    post_user = db.get_user(str(interaction.user.id))
    if not interaction.response.is_done():
        await interaction.response.send_message("Post tracked!", ephemeral=True)
        if guild is not None and channel is not None:
            verify_msg = await _notify_verifiers(
                channel, guild, interaction.user, uid, logger=logger, user_record=post_user
            )
            if verify_msg is not None:
                db.set_post_message_id(post_id, str(verify_msg.id))
                await _safe_react(verify_msg, PENDING_TICK)
    elif sent_holder["msg"] is not None:
        db.set_post_message_id(post_id, str(sent_holder["msg"].id))
        await _safe_react(sent_holder["msg"], PENDING_TICK)
        await _notify_verifiers(
            channel, guild, interaction.user, uid, reply_target=sent_holder["msg"], logger=logger, user_record=post_user
        )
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
        except discord.HTTPException:
            return False

        if not is_authorized_verifier(member, guild_cfg):
            return False
        if not db.verify_post(fresh_post["id"], str(payload.user_id)):
            return False

        try:
            channel = client.get_channel(payload.channel_id) or await client.fetch_channel(payload.channel_id)
            target_msg = await channel.fetch_message(payload.message_id)
        except discord.HTTPException:
            return False

        await _safe_react(target_msg, verified_emoji)
        post_author = db.get_user(str(fresh_post["discord_id"]))
        is_muted = bool(post_author and post_author.get("updates_muted"))
        if not is_muted:
            try:
                await target_msg.reply(
                    f"Verified by <@{payload.user_id}> (Unique ID: `{fresh_post['unique_id']}`)",
                    allowed_mentions=discord.AllowedMentions(users=True),
                )
            except discord.HTTPException:
                pass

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
