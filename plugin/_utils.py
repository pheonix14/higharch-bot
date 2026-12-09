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
