"""SQLite storage layer for users, posts, and per-server settings."""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

DB_PATH = Path(__file__).resolve().parent.parent / "data.db"

_USER_MIGRATIONS = {
    "nickname": "TEXT NOT NULL DEFAULT ''",
    "updates_muted": "INTEGER NOT NULL DEFAULT 0",
    "dm_mode": "INTEGER NOT NULL DEFAULT 0",
    "card_bg": "TEXT NOT NULL DEFAULT 'ink'",
    "card_color": "TEXT NOT NULL DEFAULT '#360087'",
    "card_code_color": "TEXT NOT NULL DEFAULT '#111111'",
}

_POST_MIGRATIONS = {
    "title": "TEXT NOT NULL DEFAULT ''",
    "attachments_count": "INTEGER NOT NULL DEFAULT 0",
    "guild_id": "TEXT NOT NULL DEFAULT ''",
    "message_id": "TEXT NOT NULL DEFAULT ''",
    "verified": "INTEGER NOT NULL DEFAULT 0",
    "verified_by": "TEXT NOT NULL DEFAULT ''",
    "verified_at": "TEXT",
}

_ALLOWED_GUILD_COLUMNS = frozenset({"bot_channel_id", "verify_role_id", "verified_emoji"})
_ALLOWED_CARD_COLUMNS = frozenset({"card_bg", "card_color", "card_code_color"})


@contextmanager
def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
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
                xp INTEGER NOT NULL DEFAULT 0,
                posts_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                last_post_at TEXT
            )
            """
        )
        _ensure_columns(conn, "users", _USER_MIGRATIONS)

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
                verified_emoji TEXT NOT NULL DEFAULT ''
            )
            """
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
) -> None:
    candidates = {"card_bg": bg, "card_color": color, "card_code_color": code_color}
    fields = {k: v for k, v in candidates.items() if v is not None and k in _ALLOWED_CARD_COLUMNS}
    if not fields:
        return
    assignments = ", ".join(f"{col} = ?" for col in fields)
    with _connect() as conn:
        conn.execute(
            f"UPDATE users SET {assignments} WHERE discord_id = ?",
            (*fields.values(), str(discord_id)),
        )


def record_post(
    discord_id: str,
    unique_id: str,
    content: str,
    channel_id: str,
    title: str = "",
    attachments_count: int = 0,
    guild_id: str = "",
    message_id: str = "",
) -> int:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO posts (
                discord_id, unique_id, title, content, attachments_count,
                channel_id, guild_id, message_id, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                now,
            ),
        )
        conn.execute(
            """
            UPDATE users
            SET xp = xp + 10, posts_count = posts_count + 1, last_post_at = ?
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
            return dict(row)
    return {
        "guild_id": str(guild_id),
        "bot_channel_id": "",
        "verify_role_id": "",
        "verified_emoji": "",
    }


def _upsert_guild_setting(guild_id: str, column: str, value: str) -> None:
    if column not in _ALLOWED_GUILD_COLUMNS:
        raise ValueError(f"Unsupported guild setting column: {column}")
    with _connect() as conn:
        conn.execute(
            f"""
            INSERT INTO guild_settings (guild_id, {column})
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET {column} = excluded.{column}
            """,
            (str(guild_id), str(value)),
        )


def set_guild_bot_channel(guild_id: str, channel_id: str) -> None:
    _upsert_guild_setting(guild_id, "bot_channel_id", channel_id)


def set_guild_verify_role(guild_id: str, role_id: str) -> None:
    _upsert_guild_setting(guild_id, "verify_role_id", role_id)


def set_guild_verified_emoji(guild_id: str, emoji: str) -> None:
    _upsert_guild_setting(guild_id, "verified_emoji", emoji)


def run(logger=None) -> None:
    """Entry point for db management plugin."""
    init_db()
    log = logger.working if logger and hasattr(logger, "working") else print
    log("db: SQLite storage initialized")
