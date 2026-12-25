"""SQLite storage layer for users, posts, and per-server settings."""

from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import sqlite3
import threading

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data.db"
DB_PATH = Path(os.environ["HIGHARCH_DB_PATH"]) if os.environ.get("HIGHARCH_DB_PATH") else _DEFAULT_DB
_DB_LOCK = threading.RLock()


class BuildClubError(Exception):
    """Raised when a Build Club ID link fails validation or conflicts."""


def normalize_build_club_id(raw: str) -> str:
    """Validate and normalize a Build Club ID (e.g. 'bcl-aot-0154' -> 'BCL-AOT-0154')."""
    clean = str(raw or "").strip().upper()
    if not clean or len(clean) < 2 or len(clean) > 64 or any(ch.isspace() for ch in clean):
        raise BuildClubError(
            "Build Club ID must be 2-64 non-whitespace characters (e.g. `BCL-AOT-0154`)."
        )
    return clean

_USER_MIGRATIONS = {
    "nickname": "TEXT NOT NULL DEFAULT ''",
    "updates_muted": "INTEGER NOT NULL DEFAULT 0",
    "dm_mode": "INTEGER NOT NULL DEFAULT 0",
    "card_bg": "TEXT NOT NULL DEFAULT 'ink'",
    "card_color": "TEXT NOT NULL DEFAULT '#360087'",
    "card_code_color": "TEXT NOT NULL DEFAULT '#111111'",
    "card_frame": "TEXT NOT NULL DEFAULT 'none'",
    "card_title": "TEXT NOT NULL DEFAULT ''",
    "card_sticker": "TEXT NOT NULL DEFAULT ''",
    "shop_tokens": "INTEGER NOT NULL DEFAULT 0",
}

_POST_MIGRATIONS = {
    "title": "TEXT NOT NULL DEFAULT ''",
    "attachments_count": "INTEGER NOT NULL DEFAULT 0",
    "guild_id": "TEXT NOT NULL DEFAULT ''",
    "message_id": "TEXT NOT NULL DEFAULT ''",
    "verified": "INTEGER NOT NULL DEFAULT 0",
    "verified_by": "TEXT NOT NULL DEFAULT ''",
    "verified_at": "TEXT",
    "tech_stack": "TEXT NOT NULL DEFAULT ''",
    "build_type": "TEXT NOT NULL DEFAULT ''",
}

_GUILD_MIGRATIONS = {
    "prefix": "TEXT NOT NULL DEFAULT '!'",
    "rank_roles_enabled": "INTEGER NOT NULL DEFAULT 1",
    "rank_count_mode": "TEXT NOT NULL DEFAULT 'verified'",
    "rank_stack_roles": "INTEGER NOT NULL DEFAULT 0",
    "wom_channel_id": "TEXT NOT NULL DEFAULT ''",
    "build_self_channel_id": "TEXT NOT NULL DEFAULT ''",
    "build_guided_channel_id": "TEXT NOT NULL DEFAULT ''",
    "rank_channel_id": "TEXT NOT NULL DEFAULT ''",
    "disabled_command_channels": "TEXT NOT NULL DEFAULT ''",
}

DEFAULT_RANK_TIERS = (
    ("rising", "Rising Builder", "#22C55E", 10),
    ("skilled", "Skilled Builder", "#3B82F6", 20),
    ("elite", "Elite Builder", "#A855F7", 30),
)
RANK_ARCHGEMS_REWARDS = {"rising": 1000, "skilled": 2000, "elite": 3000}
_AWARDED_RANK_MIGRATIONS = {"archgems_reward": "INTEGER NOT NULL DEFAULT 0"}

_ALLOWED_GUILD_COLUMNS = frozenset({
    "bot_channel_id",
    "verify_role_id",
    "verified_emoji",
    "prefix",
    "rank_roles_enabled",
    "rank_count_mode",
    "rank_stack_roles",
    "wom_channel_id",
    "build_self_channel_id",
    "build_guided_channel_id",
    "rank_channel_id",
    "disabled_command_channels",
})
_ALLOWED_CARD_COLUMNS = frozenset({"card_bg", "card_color", "card_code_color", "card_sticker"})
_ALLOWED_RANK_KEYS = frozenset({tier[0] for tier in DEFAULT_RANK_TIERS})


@contextmanager
def _connect():
    with _DB_LOCK:
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 10000")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _ensure_columns(conn: sqlite3.Connection, table: str, migrations: dict[str, str]) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for column, ddl in migrations.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def init_db() -> None:
    """Create database tables and apply any missing column migrations."""
    with _connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                discord_id TEXT PRIMARY KEY,
                unique_id TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                college TEXT NOT NULL,
                course TEXT NOT NULL,
                nickname TEXT NOT NULL DEFAULT '',
                updates_muted INTEGER NOT NULL DEFAULT 0,
                dm_mode INTEGER NOT NULL DEFAULT 0,
                card_bg TEXT NOT NULL DEFAULT 'ink',
                card_color TEXT NOT NULL DEFAULT '#360087',
                card_code_color TEXT NOT NULL DEFAULT '#111111',
                card_frame TEXT NOT NULL DEFAULT 'none',
                card_title TEXT NOT NULL DEFAULT '',
                card_sticker TEXT NOT NULL DEFAULT '',
                xp INTEGER NOT NULL DEFAULT 0,
                posts_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                last_post_at TEXT
            )
            """
        )
        user_columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        _ensure_columns(conn, "users", _USER_MIGRATIONS)
        if "shop_tokens" not in user_columns:
            # Credit existing builders with the ArchGems their tracked projects already earned.
            conn.execute("UPDATE users SET shop_tokens = posts_count * 10")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_shop_items (
                discord_id TEXT NOT NULL,
                item_id TEXT NOT NULL,
                purchased_at TEXT NOT NULL,
                PRIMARY KEY (discord_id, item_id)
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                discord_id TEXT NOT NULL,
                unique_id TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL,
                attachments_count INTEGER NOT NULL DEFAULT 0,
                channel_id TEXT NOT NULL,
                guild_id TEXT NOT NULL DEFAULT '',
                message_id TEXT NOT NULL DEFAULT '',
                verified INTEGER NOT NULL DEFAULT 0,
                verified_by TEXT NOT NULL DEFAULT '',
                verified_at TEXT,
                tech_stack TEXT NOT NULL DEFAULT '',
                build_type TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        _ensure_columns(conn, "posts", _POST_MIGRATIONS)

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS guild_settings (
                guild_id TEXT PRIMARY KEY,
                bot_channel_id TEXT NOT NULL DEFAULT '',
                verify_role_id TEXT NOT NULL DEFAULT '',
                verified_emoji TEXT NOT NULL DEFAULT '',
                prefix TEXT NOT NULL DEFAULT '!',
                rank_roles_enabled INTEGER NOT NULL DEFAULT 1,
                rank_count_mode TEXT NOT NULL DEFAULT 'verified',
                rank_stack_roles INTEGER NOT NULL DEFAULT 0,
                wom_channel_id TEXT NOT NULL DEFAULT '',
                build_self_channel_id TEXT NOT NULL DEFAULT '',
                build_guided_channel_id TEXT NOT NULL DEFAULT '',
                rank_channel_id TEXT NOT NULL DEFAULT '',
                disabled_command_channels TEXT NOT NULL DEFAULT ''
            )
            """
        )
        _ensure_columns(conn, "guild_settings", _GUILD_MIGRATIONS)

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS build_club_links (
                guild_id TEXT NOT NULL,
                discord_id TEXT NOT NULL,
                build_club_id TEXT NOT NULL,
                club_name TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, discord_id),
                UNIQUE (guild_id, build_club_id)
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS college_drive_links (
                guild_id TEXT NOT NULL,
                college_key TEXT NOT NULL,
                college_name TEXT NOT NULL,
                drive_url TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, college_key)
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rank_period_posts (
                guild_id TEXT NOT NULL,
                period TEXT NOT NULL,
                period_key TEXT NOT NULL,
                posted_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, period, period_key)
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sticky_format_messages (
                guild_id TEXT NOT NULL,
                channel_id TEXT NOT NULL,
                message_id TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, channel_id)
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS guild_rank_roles (
                guild_id TEXT NOT NULL,
                rank_key TEXT NOT NULL,
                role_name TEXT NOT NULL,
                role_id TEXT NOT NULL DEFAULT '',
                color_hex TEXT NOT NULL,
                threshold INTEGER NOT NULL,
                PRIMARY KEY (guild_id, rank_key)
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_awarded_ranks (
                guild_id TEXT NOT NULL,
                discord_id TEXT NOT NULL,
                rank_key TEXT NOT NULL,
                project_count INTEGER NOT NULL DEFAULT 0,
                awarded_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, discord_id, rank_key)
            )
            """
        )
        _ensure_columns(conn, "user_awarded_ranks", _AWARDED_RANK_MIGRATIONS)

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS first_rank_achievements (
                guild_id TEXT NOT NULL,
                rank_key TEXT NOT NULL,
                discord_id TEXT NOT NULL,
                project_count INTEGER NOT NULL,
                achieved_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, rank_key)
            )
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO first_rank_achievements (
                guild_id, rank_key, discord_id, project_count, achieved_at
            )
            SELECT guild_id, rank_key, discord_id, project_count, awarded_at
            FROM user_awarded_ranks
            ORDER BY awarded_at ASC, discord_id ASC
            """
        )

        # Credit rank milestones earned before ArchGems existed, exactly once.
        pending_rank_rewards = conn.execute(
            "SELECT guild_id, discord_id, rank_key FROM user_awarded_ranks WHERE archgems_reward = 0"
        ).fetchall()
        for awarded_rank in pending_rank_rewards:
            reward = RANK_ARCHGEMS_REWARDS.get(awarded_rank["rank_key"], 2000)
            conn.execute(
                "UPDATE user_awarded_ranks SET archgems_reward = ? WHERE guild_id = ? AND discord_id = ? AND rank_key = ?",
                (reward, awarded_rank["guild_id"], awarded_rank["discord_id"], awarded_rank["rank_key"]),
            )
            conn.execute(
                "UPDATE users SET shop_tokens = shop_tokens + ? WHERE discord_id = ?",
                (reward, awarded_rank["discord_id"]),
            )


def get_user(discord_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE discord_id = ?", (str(discord_id),)).fetchone()
        return dict(row) if row else None


def get_user_by_uid(unique_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE UPPER(unique_id) = UPPER(?)", (unique_id,)
        ).fetchone()
        return dict(row) if row else None


def create_user(discord_id: str, unique_id: str, name: str, college: str, course: str) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO users (discord_id, unique_id, name, college, course, xp, posts_count, created_at)
            VALUES (?, ?, ?, ?, ?, 0, 0, ?)
            """,
            (str(discord_id), unique_id, name, college, course, now),
        )
    return get_user(discord_id)


def set_nickname(discord_id: str, nickname: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE users SET nickname = ? WHERE discord_id = ?", (nickname.strip(), str(discord_id)))


def set_updates_muted(discord_id: str, muted: bool) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE users SET updates_muted = ? WHERE discord_id = ?",
            (1 if muted else 0, str(discord_id)),
        )


def set_dm_mode(discord_id: str, dm_enabled: bool) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE users SET dm_mode = ? WHERE discord_id = ?",
            (1 if dm_enabled else 0, str(discord_id)),
        )


def get_display_name(user: dict) -> str:
    nick = (user.get("nickname") or "").strip()
    return nick if nick else user["name"]


def set_card_prefs(
    discord_id: str,
    bg: str | None = None,
    color: str | None = None,
    code_color: str | None = None,
    sticker: str | None = None,
) -> None:
    candidates = {
        "card_bg": bg,
        "card_color": color,
        "card_code_color": code_color,
        "card_sticker": sticker,
    }
    fields = {k: v for k, v in candidates.items() if v is not None and k in _ALLOWED_CARD_COLUMNS}
    if not fields:
        return
    assignments = ", ".join(f"{col} = ?" for col in fields)
    with _connect() as conn:
        conn.execute(
            f"UPDATE users SET {assignments} WHERE discord_id = ?",
            (*fields.values(), str(discord_id)),
        )


def get_shop_inventory(discord_id: str | int) -> set[str]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT item_id FROM user_shop_items WHERE discord_id = ?",
            (str(discord_id),),
        ).fetchall()
        return {row["item_id"] for row in rows}


def purchase_shop_item(
    discord_id: str | int,
    item_id: str,
    price: int,
    category: str,
    value: str,
) -> tuple[str, int]:
    """Spend ArchGems, record an owned cosmetic, and equip it atomically."""
    columns = {"frame": "card_frame", "title": "card_title", "sticker": "card_sticker"}
    column = columns.get(category)
    if column is None or int(price) < 0:
        raise ValueError("Invalid shop item configuration.")

    with _connect() as conn:
        user = conn.execute(
            "SELECT shop_tokens FROM users WHERE discord_id = ?", (str(discord_id),)
        ).fetchone()
        if user is None:
            return "unregistered", 0
        tokens = int(user["shop_tokens"])
        owned = conn.execute(
            "SELECT 1 FROM user_shop_items WHERE discord_id = ? AND item_id = ?",
            (str(discord_id), str(item_id)),
        ).fetchone()
        if owned:
            return "owned", tokens
        if tokens < int(price):
            return "insufficient", tokens

        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO user_shop_items (discord_id, item_id, purchased_at) VALUES (?, ?, ?)",
            (str(discord_id), str(item_id), now),
        )
        conn.execute(
            f"UPDATE users SET shop_tokens = shop_tokens - ?, {column} = ? WHERE discord_id = ?",
            (int(price), str(value), str(discord_id)),
        )
        return "purchased", tokens - int(price)


def equip_shop_item(
    discord_id: str | int,
    item_id: str,
    category: str,
    value: str,
) -> tuple[str, int]:
    """Equip a cosmetic already owned by the user."""
    columns = {"frame": "card_frame", "title": "card_title", "sticker": "card_sticker"}
    column = columns.get(category)
    if column is None:
        raise ValueError("Invalid shop item configuration.")

    with _connect() as conn:
        user = conn.execute(
            "SELECT shop_tokens FROM users WHERE discord_id = ?", (str(discord_id),)
        ).fetchone()
        if user is None:
            return "unregistered", 0
        owned = conn.execute(
            "SELECT 1 FROM user_shop_items WHERE discord_id = ? AND item_id = ?",
            (str(discord_id), str(item_id)),
        ).fetchone()
        if not owned:
            return "not_owned", int(user["shop_tokens"])
        conn.execute(
            f"UPDATE users SET {column} = ? WHERE discord_id = ?",
            (str(value), str(discord_id)),
        )
        return "equipped", int(user["shop_tokens"])


def reset_card_style(discord_id: str | int) -> tuple[str, int]:
    with _connect() as conn:
        user = conn.execute(
            "SELECT shop_tokens FROM users WHERE discord_id = ?", (str(discord_id),)
        ).fetchone()
        if user is None:
            return "unregistered", 0
        conn.execute(
            "UPDATE users SET card_frame = 'none', card_title = '', card_sticker = '' WHERE discord_id = ?",
            (str(discord_id),),
        )
        return "equipped", int(user["shop_tokens"])


def record_post(
    discord_id: str,
    unique_id: str,
    content: str,
    channel_id: str,
    title: str = "",
    attachments_count: int = 0,
    guild_id: str = "",
    message_id: str = "",
    tech_stack: str = "",
    build_type: str = "",
) -> int:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO posts (
                discord_id, unique_id, title, content, attachments_count,
                channel_id, guild_id, message_id, tech_stack, build_type, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(discord_id),
                unique_id,
                title[:200],
                content[:2000],
                int(attachments_count),
                str(channel_id),
                str(guild_id or ""),
                str(message_id or ""),
                str(tech_stack or "")[:500],
                str(build_type or ""),
                now,
            ),
        )
        conn.execute(
            """
            UPDATE users
            SET xp = xp + 10, shop_tokens = shop_tokens + 10,
                posts_count = posts_count + 1, last_post_at = ?
            WHERE discord_id = ?
            """,
            (now, str(discord_id)),
        )
        return int(cur.lastrowid)


def set_post_message_id(post_id: int, message_id: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE posts SET message_id = ? WHERE id = ?", (str(message_id), int(post_id)))


def get_post_by_message_id(message_id: str) -> dict | None:
    if not message_id:
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM posts WHERE message_id = ? ORDER BY id DESC LIMIT 1",
            (str(message_id),),
        ).fetchone()
        return dict(row) if row else None


def verify_post(post_id: int, verified_by: str) -> bool:
    """Atomically mark a pending post as verified; returns False if already verified."""
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            """
            UPDATE posts
            SET verified = 1, verified_by = ?, verified_at = ?
            WHERE id = ? AND verified = 0
            """,
            (str(verified_by), now, int(post_id)),
        )
        return cur.rowcount > 0


def get_rank(discord_id: str) -> tuple[int, int]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT discord_id FROM users ORDER BY xp DESC, posts_count DESC, created_at ASC"
        ).fetchall()
        total = len(rows)
        for idx, row in enumerate(rows, start=1):
            if row["discord_id"] == str(discord_id):
                return idx, total
        return 0, total


def get_leaderboard(limit: int = 10) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM users ORDER BY xp DESC, posts_count DESC, created_at ASC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]


def get_user_posts(discord_id: str, limit: int = 5) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM posts WHERE discord_id = ? ORDER BY id DESC LIMIT ?",
            (str(discord_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_user_posts(discord_id: str, guild_id: str | None = None) -> list[dict]:
    """Return every tracked post for a user in chronological order without truncation."""
    clauses = ["discord_id = ?"]
    params: list[object] = [str(discord_id)]
    if guild_id:
        clauses.append("guild_id = ?")
        params.append(str(guild_id))
    where_sql = " AND ".join(clauses)
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM posts WHERE {where_sql} ORDER BY id ASC",
            tuple(params),
        ).fetchall()
        return [dict(r) for r in rows]


def get_user_project_count(
    discord_id: str,
    guild_id: str | None = None,
    verified_only: bool = True,
) -> int:
    """Count a user's tracked projects, optionally scoped by guild and verification status."""
    clauses = ["discord_id = ?"]
    params: list[object] = [str(discord_id)]
    if guild_id:
        clauses.append("(guild_id = ? OR guild_id = '')")
        params.append(str(guild_id))
    if verified_only:
        clauses.append("verified = 1")
    where_sql = " AND ".join(clauses)
    with _connect() as conn:
        row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM posts WHERE {where_sql}",
            tuple(params),
        ).fetchone()
        return int(row["cnt"]) if row else 0


def list_users() -> list[dict]:
    """Return all registered users."""
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY created_at ASC").fetchall()
        return [dict(r) for r in rows]


def add_user_xp(discord_id: str, delta: int) -> dict | None:
    """Atomically add XP points to a user and return the updated record."""
    with _connect() as conn:
        conn.execute(
            "UPDATE users SET xp = MAX(0, xp + ?) WHERE discord_id = ?",
            (int(delta), str(discord_id)),
        )
        row = conn.execute("SELECT * FROM users WHERE discord_id = ?", (str(discord_id),)).fetchone()
        return dict(row) if row else None


def get_all_ranked_users() -> list[dict]:
    """Return all registered users ordered by leaderboard rank."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM users ORDER BY xp DESC, posts_count DESC, created_at ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_projects(
    guild_id: str | None = None,
    discord_id: str | None = None,
    limit: int = 10,
) -> list[dict]:
    clauses: list[str] = []
    params: list[object] = []
    if guild_id:
        clauses.append("p.guild_id = ?")
        params.append(str(guild_id))
    if discord_id:
        clauses.append("p.discord_id = ?")
        params.append(str(discord_id))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(int(limit))
    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT p.*, COALESCE(NULLIF(TRIM(u.nickname), ''), u.name, p.unique_id) AS display_name
            FROM posts p
            LEFT JOIN users u ON p.discord_id = u.discord_id
            {where_sql}
            ORDER BY p.id DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
        return [dict(r) for r in rows]


def get_guild_settings(guild_id: str) -> dict:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM guild_settings WHERE guild_id = ?", (str(guild_id),)).fetchone()
        if row:
            data = dict(row)
            data.setdefault("prefix", "!")
            data.setdefault("rank_roles_enabled", 1)
            data.setdefault("rank_count_mode", "verified")
            data.setdefault("rank_stack_roles", 0)
            data.setdefault("wom_channel_id", "")
            data.setdefault("build_self_channel_id", "")
            data.setdefault("build_guided_channel_id", "")
            data.setdefault("rank_channel_id", "")
            data.setdefault("disabled_command_channels", "")
            return data
    return {
        "guild_id": str(guild_id),
        "bot_channel_id": "",
        "verify_role_id": "",
        "verified_emoji": "",
        "prefix": "!",
        "rank_roles_enabled": 1,
        "rank_count_mode": "verified",
        "rank_stack_roles": 0,
        "wom_channel_id": "",
        "build_self_channel_id": "",
        "build_guided_channel_id": "",
        "rank_channel_id": "",
        "disabled_command_channels": "",
    }


def _upsert_guild_setting(guild_id: str, column: str, value: object) -> None:
    if column not in _ALLOWED_GUILD_COLUMNS:
        raise ValueError(f"Unsupported guild setting column: {column}")
    with _connect() as conn:
        conn.execute(
            f"""
            INSERT INTO guild_settings (guild_id, {column})
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET {column} = excluded.{column}
            """,
            (str(guild_id), value),
        )


def set_guild_bot_channel(guild_id: str, channel_id: str) -> None:
    _upsert_guild_setting(guild_id, "bot_channel_id", str(channel_id))


def set_guild_verify_role(guild_id: str, role_id: str) -> None:
    _upsert_guild_setting(guild_id, "verify_role_id", str(role_id))


def set_guild_verified_emoji(guild_id: str, emoji: str) -> None:
    _upsert_guild_setting(guild_id, "verified_emoji", str(emoji))


def set_guild_prefix(guild_id: str, prefix: str) -> None:
    cleaned = (prefix or "").strip() or "!"
    _upsert_guild_setting(guild_id, "prefix", cleaned)


def set_guild_wom_channel(guild_id: str, channel_id: str) -> None:
    _upsert_guild_setting(guild_id, "wom_channel_id", str(channel_id or ""))


def set_guild_build_channel(guild_id: str, kind: str, channel_id: str) -> None:
    columns = {"ub": "build_self_channel_id", "nb": "build_self_channel_id", "cb": "build_guided_channel_id"}
    key = str(kind or "").strip().lower()
    if key not in columns:
        raise ValueError(f"Unsupported build channel type: {kind}")
    _upsert_guild_setting(guild_id, columns[key], str(channel_id or ""))


def get_build_type_for_channel(guild_id: str, channel_id: str) -> str | None:
    """Return the configured build lane for a channel, or None when unrestricted."""
    cfg = get_guild_settings(str(guild_id))
    channel = str(channel_id)
    if cfg.get("build_self_channel_id") and channel == str(cfg["build_self_channel_id"]):
        return "self-built"
    if cfg.get("build_guided_channel_id") and channel == str(cfg["build_guided_channel_id"]):
        return "guided"
    return None


def set_college_drive_link(guild_id: str, college_name: str, drive_url: str) -> dict:
    name = " ".join(str(college_name or "").split())
    key = name.casefold()
    url = str(drive_url or "").strip()
    if not name:
        raise ValueError("College name cannot be empty.")
    url_lower = url.lower()
    if not url_lower.startswith(("https://drive.google.com/drive/folders/", "https://drive.google.com/open?id=")):
        raise ValueError("Use a Google Drive folder link beginning with https://drive.google.com/drive/folders/.")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO college_drive_links (guild_id, college_key, college_name, drive_url, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, college_key) DO UPDATE SET
                college_name = excluded.college_name,
                drive_url = excluded.drive_url,
                updated_at = excluded.updated_at
            """,
            (str(guild_id), key, name, url, now),
        )
        row = conn.execute(
            "SELECT * FROM college_drive_links WHERE guild_id = ? AND college_key = ?",
            (str(guild_id), key),
        ).fetchone()
        return dict(row)


def get_college_drive_link(guild_id: str, college_name: str) -> dict | None:
    key = " ".join(str(college_name or "").split()).casefold()
    if not key:
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM college_drive_links WHERE guild_id = ? AND college_key = ?",
            (str(guild_id), key),
        ).fetchone()
        return dict(row) if row else None


def list_college_drive_links(guild_id: str) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM college_drive_links WHERE guild_id = ? ORDER BY college_name COLLATE NOCASE",
            (str(guild_id),),
        ).fetchall()
        return [dict(row) for row in rows]


def set_command_channel_disabled(guild_id: str, channel_id: str, disabled: bool = True) -> list[str]:
    cfg = get_guild_settings(str(guild_id))
    channels = {item for item in str(cfg.get("disabled_command_channels") or "").split(",") if item}
    if disabled:
        channels.add(str(channel_id))
    else:
        channels.discard(str(channel_id))
    stored = ",".join(sorted(channels))
    _upsert_guild_setting(guild_id, "disabled_command_channels", stored)
    return sorted(channels)


def is_command_channel_disabled(guild_id: str, channel_id: str) -> bool:
    cfg = get_guild_settings(str(guild_id))
    channels = {item for item in str(cfg.get("disabled_command_channels") or "").split(",") if item}
    return str(channel_id) in channels


def set_guild_rank_channel(guild_id: str, channel_id: str) -> None:
    _upsert_guild_setting(guild_id, "rank_channel_id", str(channel_id or ""))


def get_period_leaderboard(
    guild_id: str,
    start_at: str,
    end_at: str,
    limit: int = 10,
) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT u.discord_id, u.unique_id, u.name, u.nickname,
                   COUNT(p.id) AS projects, COUNT(p.id) * 10 AS xp
            FROM posts p JOIN users u ON u.discord_id = p.discord_id
            WHERE p.guild_id = ? AND p.created_at >= ? AND p.created_at < ?
            GROUP BY u.discord_id, u.unique_id, u.name, u.nickname
            ORDER BY projects DESC, u.created_at ASC
            LIMIT ?
            """,
            (str(guild_id), start_at, end_at, max(1, int(limit))),
        ).fetchall()
        return [dict(row) for row in rows]


def mark_rank_period_posted(guild_id: str, period: str, period_key: str) -> bool:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO rank_period_posts (guild_id, period, period_key, posted_at) VALUES (?, ?, ?, ?)",
            (str(guild_id), str(period), str(period_key), now),
        )
        return cur.rowcount > 0


def rank_period_was_posted(guild_id: str, period: str, period_key: str) -> bool:
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM rank_period_posts WHERE guild_id = ? AND period = ? AND period_key = ?",
            (str(guild_id), str(period), str(period_key)),
        ).fetchone()
        return row is not None


def get_sticky_format_message(guild_id: str, channel_id: str) -> str | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT message_id FROM sticky_format_messages WHERE guild_id = ? AND channel_id = ?",
            (str(guild_id), str(channel_id)),
        ).fetchone()
        return str(row["message_id"]) if row else None


def set_sticky_format_message(guild_id: str, channel_id: str, message_id: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO sticky_format_messages (guild_id, channel_id, message_id, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, channel_id) DO UPDATE SET
                message_id = excluded.message_id,
                updated_at = excluded.updated_at
            """,
            (str(guild_id), str(channel_id), str(message_id), now),
        )


def set_build_club_id(
    guild_id: str,
    discord_id: str,
    build_club_id: str,
    club_name: str | None = None,
    display_name: str | None = None,
) -> dict:
    """Link a unique per-guild Build Club ID to a Discord account."""
    gid = str(guild_id)
    uid = str(discord_id)
    clean_id = normalize_build_club_id(build_club_id)
    clean_name = club_name.strip() if club_name and club_name.strip() else ""
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        owner = conn.execute(
            "SELECT discord_id FROM build_club_links WHERE guild_id = ? AND build_club_id = ?",
            (gid, clean_id),
        ).fetchone()
        if owner and owner["discord_id"] != uid:
            raise BuildClubError(
                f"Build Club ID `{clean_id}` is already linked to <@{owner['discord_id']}>."
            )
        account = conn.execute("SELECT discord_id FROM users WHERE discord_id = ?", (uid,)).fetchone()
        if account is None:
            local_id = clean_id
            id_owner = conn.execute("SELECT discord_id FROM users WHERE unique_id = ?", (local_id,)).fetchone()
            while id_owner is not None and id_owner["discord_id"] != uid:
                local_id = f"HA-{secrets.token_hex(3).upper()}"
                id_owner = conn.execute("SELECT discord_id FROM users WHERE unique_id = ?", (local_id,)).fetchone()
            name = " ".join(str(display_name or "").split()) or f"Member {uid}"
            conn.execute(
                """
                INSERT INTO users (discord_id, unique_id, name, college, course, created_at)
                VALUES (?, ?, ?, '', '', ?)
                """,
                (uid, local_id, name[:100], now),
            )
        existing = conn.execute(
            "SELECT build_club_id, club_name FROM build_club_links WHERE guild_id = ? AND discord_id = ?",
            (gid, uid),
        ).fetchone()
        if not clean_name and existing and existing["build_club_id"] == clean_id:
            clean_name = existing["club_name"]

        conn.execute(
            """
            INSERT INTO build_club_links (guild_id, discord_id, build_club_id, club_name, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, discord_id) DO UPDATE SET
                build_club_id = excluded.build_club_id,
                club_name = excluded.club_name,
                updated_at = excluded.updated_at
            """,
            (gid, uid, clean_id, clean_name, now),
        )
        row = conn.execute(
            "SELECT * FROM build_club_links WHERE guild_id = ? AND discord_id = ?",
            (gid, uid),
        ).fetchone()
        return dict(row)


def clear_build_club_id(guild_id: str, discord_id: str) -> bool:
    with _connect() as conn:
        cur = conn.execute(
            "DELETE FROM build_club_links WHERE guild_id = ? AND discord_id = ?",
            (str(guild_id), str(discord_id)),
        )
        return cur.rowcount > 0


def admin_unlink_build_club(
    guild_id: str,
    *,
    discord_id: str | None = None,
    build_club_id: str | None = None,
) -> int:
    gid = str(guild_id)
    with _connect() as conn:
        if discord_id is not None:
            cur = conn.execute(
                "DELETE FROM build_club_links WHERE guild_id = ? AND discord_id = ?",
                (gid, str(discord_id)),
            )
            return cur.rowcount
        if build_club_id is not None:
            cur = conn.execute(
                "DELETE FROM build_club_links WHERE guild_id = ? AND build_club_id = ?",
                (gid, build_club_id.strip().upper()),
            )
            return cur.rowcount
    return 0


def get_build_club_link(guild_id: str, discord_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM build_club_links WHERE guild_id = ? AND discord_id = ?",
            (str(guild_id), str(discord_id)),
        ).fetchone()
        return dict(row) if row else None


def get_link_by_build_club_id(guild_id: str, build_club_id: str) -> dict | None:
    clean = str(build_club_id or "").strip().upper()
    if not clean:
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM build_club_links WHERE guild_id = ? AND build_club_id = ?",
            (str(guild_id), clean),
        ).fetchone()
        return dict(row) if row else None


def list_build_club_links(guild_id: str) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM build_club_links WHERE guild_id = ? ORDER BY build_club_id ASC",
            (str(guild_id),),
        ).fetchall()
        return [dict(r) for r in rows]


def set_guild_rank_options(
    guild_id: str,
    enabled: bool | None = None,
    count_mode: str | None = None,
    stack_roles: bool | None = None,
) -> None:
    if enabled is not None:
        _upsert_guild_setting(guild_id, "rank_roles_enabled", 1 if enabled else 0)
    if count_mode is not None:
        mode = count_mode.strip().lower()
        if mode not in ("verified", "all"):
            raise ValueError(f"Unsupported count mode: {count_mode}")
        _upsert_guild_setting(guild_id, "rank_count_mode", mode)
    if stack_roles is not None:
        _upsert_guild_setting(guild_id, "rank_stack_roles", 1 if stack_roles else 0)


def _seed_rank_tiers_conn(conn: sqlite3.Connection, guild_id: str) -> None:
    for rank_key, role_name, color_hex, threshold in DEFAULT_RANK_TIERS:
        conn.execute(
            """
            INSERT OR IGNORE INTO guild_rank_roles (
                guild_id, rank_key, role_name, role_id, color_hex, threshold
            )
            VALUES (?, ?, ?, '', ?, ?)
            """,
            (str(guild_id), rank_key, role_name, color_hex, int(threshold)),
        )


def get_rank_tiers(guild_id: str) -> list[dict]:
    """Return configured rank tiers for a guild sorted by ascending threshold."""
    with _connect() as conn:
        _seed_rank_tiers_conn(conn, str(guild_id))
        rows = conn.execute(
            "SELECT * FROM guild_rank_roles WHERE guild_id = ? ORDER BY threshold ASC",
            (str(guild_id),),
        ).fetchall()
        return [dict(r) for r in rows]


def upsert_rank_tier(
    guild_id: str,
    rank_key: str,
    role_name: str | None = None,
    role_id: str | None = None,
    color_hex: str | None = None,
    threshold: int | None = None,
) -> dict:
    """Update a guild rank tier configuration, seeding defaults first if absent."""
    key = rank_key.strip().lower()
    if key not in _ALLOWED_RANK_KEYS:
        raise ValueError(f"Unsupported rank key: {rank_key}")

    with _connect() as conn:
        _seed_rank_tiers_conn(conn, str(guild_id))
        updates: list[str] = []
        params: list[object] = []
        if role_name is not None:
            updates.append("role_name = ?")
            params.append(role_name.strip())
        if role_id is not None:
            updates.append("role_id = ?")
            params.append(str(role_id))
        if color_hex is not None:
            updates.append("color_hex = ?")
            params.append(color_hex.strip().upper())
        if threshold is not None:
            if int(threshold) < 1:
                raise ValueError("Rank threshold must be at least 1")
            updates.append("threshold = ?")
            params.append(int(threshold))

        if updates:
            params.extend([str(guild_id), key])
            conn.execute(
                f"UPDATE guild_rank_roles SET {', '.join(updates)} WHERE guild_id = ? AND rank_key = ?",
                tuple(params),
            )

        row = conn.execute(
            "SELECT * FROM guild_rank_roles WHERE guild_id = ? AND rank_key = ?",
            (str(guild_id), key),
        ).fetchone()
        return dict(row)


def get_awarded_rank_keys(guild_id: str, discord_id: str) -> set[str]:
    """Return rank keys already awarded to a user in a guild."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT rank_key FROM user_awarded_ranks WHERE guild_id = ? AND discord_id = ?",
            (str(guild_id), str(discord_id)),
        ).fetchall()
        return {row["rank_key"] for row in rows}


def record_awarded_rank(
    guild_id: str,
    discord_id: str,
    rank_key: str,
    project_count: int,
    archgems_reward: int | None = None,
) -> bool:
    """Atomically record a new rank and credit its ArchGems once."""
    rank = rank_key.strip().lower()
    reward = RANK_ARCHGEMS_REWARDS.get(rank, 2000) if archgems_reward is None else max(0, int(archgems_reward))
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO user_awarded_ranks (
                guild_id, discord_id, rank_key, project_count, awarded_at, archgems_reward
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (str(guild_id), str(discord_id), rank, int(project_count), now, reward),
        )
        if cur.rowcount > 0 and reward > 0:
            conn.execute(
                "UPDATE users SET shop_tokens = shop_tokens + ? WHERE discord_id = ?",
                (reward, str(discord_id)),
            )
        return cur.rowcount > 0


def claim_first_rank_achievement(
    guild_id: str | int,
    rank_key: str,
    discord_id: str | int,
    project_count: int,
) -> bool:
    """Atomically claim the first completion of a rank goal in a guild."""
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        prior = conn.execute(
            """
            SELECT discord_id, project_count, awarded_at
            FROM user_awarded_ranks
            WHERE guild_id = ? AND rank_key = ?
            ORDER BY awarded_at ASC, discord_id ASC
            LIMIT 1
            """,
            (str(guild_id), str(rank_key).strip().lower()),
        ).fetchone()
        first_id = str(prior["discord_id"]) if prior else str(discord_id)
        first_count = int(prior["project_count"]) if prior else int(project_count)
        first_at = prior["awarded_at"] if prior else now
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO first_rank_achievements (
                guild_id, rank_key, discord_id, project_count, achieved_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (str(guild_id), str(rank_key).strip().lower(), first_id, first_count, first_at),
        )
        return cur.rowcount > 0 and first_id == str(discord_id)


def reset_user_records() -> dict[str, int]:
    """Delete all user, post, link, rank, shop, and period records while keeping guild config."""
    tables = (
        "user_shop_items",
        "user_awarded_ranks",
        "first_rank_achievements",
        "build_club_links",
        "rank_period_posts",
        "posts",
        "users",
    )
    deleted: dict[str, int] = {}
    with _connect() as conn:
        for table in tables:
            cur = conn.execute(f"DELETE FROM {table}")
            deleted[table] = int(cur.rowcount)
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'").fetchone():
            conn.execute("DELETE FROM sqlite_sequence WHERE name = 'posts'")
    return deleted


def run(logger=None) -> None:
    """Entry point for db management plugin."""
    init_db()
    log = logger.working if logger and hasattr(logger, "working") else print
    log("db: SQLite storage initialized")
