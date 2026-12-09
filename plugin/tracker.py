import re

try:
    import db
except ImportError:
    db = None

try:
    import msg as msg_mgr
except ImportError:
    msg_mgr = None

UID_PATTERN = re.compile(r"\bHA-[A-Z0-9]{4,}\b", re.IGNORECASE)
_LABEL_PATTERN = re.compile(
    r"(?:^|[\n,])\s*(id|uid|title|description|desc)\s*[:=-]\s*",
    re.IGNORECASE,
)
MIN_DESCRIPTION_CHARS = 60  # Must be strictly > 60 characters (61+)


def is_submission_attempt(text: str) -> bool:
    if not text:
        return False
    if UID_PATTERN.search(text):
        return True
    return bool(_LABEL_PATTERN.search(text))


def parse_submission(text: str) -> tuple[str | None, str | None, str | None]:
    """Parse (unique_id, title, description) from labeled, comma, or multi-line format."""
    text = (text or "").strip()
    if not text:
        return None, None, None

    label_matches = list(_LABEL_PATTERN.finditer(text))
    if label_matches:
        fields: dict[str, str] = {}
        for idx, match in enumerate(label_matches):
            key = match.group(1).lower()
            if key == "uid":
                key = "id"
            elif key == "desc":
                key = "description"

            start = match.end()
            end = label_matches[idx + 1].start() if idx + 1 < len(label_matches) else len(text)
            value = text[start:end].strip().rstrip(",").strip()
            fields[key] = value

        uid_raw = fields.get("id", "")
        uid_match = UID_PATTERN.search(uid_raw) or UID_PATTERN.search(text)
        uid = uid_match.group(0).upper() if uid_match else None
        title = fields.get("title") or None
        description = fields.get("description") or None
        return uid, title, description

    # Comma-separated format: id, title, description
    if "," in text:
        parts = [p.strip() for p in text.split(",", 2)]
        uid_match = UID_PATTERN.search(parts[0])
        if uid_match:
            uid = uid_match.group(0).upper()
            title = parts[1] if len(parts) >= 2 and parts[1] else None
            description = parts[2] if len(parts) >= 3 and parts[2] else None
            return uid, title, description

    # Multi-line format: line 1 = id, line 2 = title, lines 3+ = description
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if lines:
        uid_match = UID_PATTERN.search(lines[0])
        if uid_match:
            uid = uid_match.group(0).upper()
            title = lines[1] if len(lines) >= 2 else None
            description = "\n".join(lines[2:]).strip() if len(lines) >= 3 else None
            return uid, title, description or None

    uid_match = UID_PATTERN.search(text)
    return (uid_match.group(0).upper() if uid_match else None), None, None


async def track_message(message, logger=None, text_override: str | None = None) -> bool:
    """Validate and track a submission in (id, title, description) format (> 60 char description)."""
    if db is None:
        return False

    raw_text = message.content if text_override is None else text_override
    if not is_submission_attempt(raw_text):
        return False

    uid, title, description = parse_submission(raw_text)
    errors: list[str] = []

    user = None
    if not uid:
        errors.append("Missing valid Unique ID (example: `HA-1A2B`).")
    else:
        user = db.get_user_by_uid(uid)
        if not user:
            errors.append(f"Unique ID `{uid}` is not registered.")
        elif user["discord_id"] != str(message.author.id):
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

    if errors:
        reasons = "\n".join(f"- {err}" for err in errors)
        await message.reply(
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
        if logger:
            logger.warn(f"tracker: rejected submission from {message.author.id} ({len(errors)} unmet criteria)")
        return False

    attachments_count = len(getattr(message, "attachments", None) or [])
    db.record_post(
        discord_id=str(message.author.id),
        unique_id=user["unique_id"],
        title=title.strip(),
        content=desc_text,
        attachments_count=attachments_count,
        channel_id=str(message.channel.id),
    )

    if logger:
        logger.working(
            f"tracker: recorded post for {user['unique_id']} | title='{title.strip()}' | attachments={attachments_count}"
        )

    att_note = f" | **Attachments:** {attachments_count}" if attachments_count else ""
    display_name = db.get_display_name(user) if hasattr(db, "get_display_name") else user["name"]
    update_text = (
        f"Congratulations, **{display_name}**! Post tracked (`{user['unique_id']}`)\n"
        f"- **Title:** {title.strip()}{att_note}\n"
        f"- **Progress:** +10 XP (Total Posts: {user['posts_count'] + 1} | XP: {user['xp'] + 10})"
    )
    if msg_mgr is not None:
        await msg_mgr.send_update(user, message, update_text, logger=logger)
    else:
        await message.reply(update_text)
    return True


def run(logger=None) -> None:
    """Entry point for post & progress tracking plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("tracker: unique ID post & progress tracker ready")
