"""Shared internal utilities for plug-and-play modules."""

import importlib

_UNSET_VALUES = frozenset({"", "-", "none", "null", "n/a", "na", "nil", "(not set)", "not set"})


def optional_import(name: str):
    """Import a sibling plugin if present and healthy, returning None otherwise."""
    try:
        return importlib.import_module(name)
    except Exception:
        return None


def is_set(value: object) -> bool:
    """Return True if a profile field holds a meaningful, non-placeholder value."""
    text = str(value).strip().lower() if value is not None else ""
    return text not in _UNSET_VALUES


def bot_mention(client) -> str:
    """Return the live @mention string for the bot user, or '@bot' before login."""
    user = getattr(client, "user", None)
    if user is not None and hasattr(user, "mention"):
        return user.mention
    return "@bot"


def is_guild_admin(member) -> bool:
    """Return True if member holds Administrator or Manage Server permission."""
    perms = getattr(member, "guild_permissions", None)
    return bool(
        perms and (getattr(perms, "administrator", False) or getattr(perms, "manage_guild", False))
    )


async def check_bot_owner(client, user, logger=None) -> tuple[bool, str | None]:
    """Verify strictly whether user owns the Discord bot application.

    Returns (is_owner, error_message). Fails closed with an explicit error
    message if application ownership cannot be verified.
    """
    uid = str(getattr(user, "id", "") or "")
    if not uid.isdigit():
        return False, None

    owner_ids: set[str] = set()
    app_info_fn = getattr(client, "application_info", None)
    if callable(app_info_fn):
        try:
            app = await app_info_fn()
        except Exception as exc:
            if logger and hasattr(logger, "error"):
                logger.error(f"auth: failed checking application_info: {exc}")
            return False, "Could not verify bot ownership right now. Please try again."

        team = getattr(app, "team", None)
        if team is not None:
            if getattr(team, "owner_id", None):
                owner_ids.add(str(team.owner_id))
        else:
            owner = getattr(app, "owner", None)
            if owner is not None and getattr(owner, "id", None):
                owner_ids.add(str(owner.id))
    elif getattr(client, "owner_id", None):
        owner_ids.add(str(client.owner_id))

    return (uid in owner_ids), None


async def is_bot_owner(client, user, logger=None) -> bool:
    """Return True only if user is verified as the Discord application owner."""
    ok, _ = await check_bot_owner(client, user, logger=logger)
    return ok
