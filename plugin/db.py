from contextlib import contextmanager
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data.db"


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


def init_db() -> None:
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
        user_cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "nickname" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN nickname TEXT NOT NULL DEFAULT ''")
        if "updates_muted" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN updates_muted INTEGER NOT NULL DEFAULT 0")
        if "dm_mode" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN dm_mode INTEGER NOT NULL DEFAULT 0")
        if "card_bg" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN card_bg TEXT NOT NULL DEFAULT 'ink'")
        if "card_color" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN card_color TEXT NOT NULL DEFAULT '#360087'")
        if "card_code_color" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN card_code_color TEXT NOT NULL DEFAULT '#111111'")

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
                created_at TEXT NOT NULL
            )
            """
        )
        post_cols = {row["name"] for row in conn.execute("PRAGMA table_info(posts)").fetchall()}
        if "title" not in post_cols:
            conn.execute("ALTER TABLE posts ADD COLUMN title TEXT NOT NULL DEFAULT ''")
        if "attachments_count" not in post_cols:
            conn.execute("ALTER TABLE posts ADD COLUMN attachments_count INTEGER NOT NULL DEFAULT 0")


def get_user(discord_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE discord_id = ?", (str(discord_id),)
        ).fetchone()
        return dict(row) if row else None


def get_user_by_uid(unique_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE UPPER(unique_id) = UPPER(?)", (unique_id,)
        ).fetchone()
        return dict(row) if row else None


def create_user(
    discord_id: str, unique_id: str, name: str, college: str, course: str
) -> dict:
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
        conn.execute(
            "UPDATE users SET nickname = ? WHERE discord_id = ?",
            (nickname.strip(), str(discord_id)),
        )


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
    updates = []
    params = []
    if bg is not None:
        updates.append("card_bg = ?")
        params.append(bg)
    if color is not None:
        updates.append("card_color = ?")
        params.append(color)
    if code_color is not None:
        updates.append("card_code_color = ?")
        params.append(code_color)
    if not updates:
        return
    params.append(str(discord_id))
    with _connect() as conn:
        conn.execute(
            f"UPDATE users SET {', '.join(updates)} WHERE discord_id = ?",
            tuple(params),
        )


def record_post(
    discord_id: str,
    unique_id: str,
    content: str,
    channel_id: str,
    title: str = "",
    attachments_count: int = 0,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO posts (discord_id, unique_id, title, content, attachments_count, channel_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (str(discord_id), unique_id, title[:200], content[:2000], int(attachments_count), str(channel_id), now),
        )
        conn.execute(
            """
            UPDATE users
            SET xp = xp + 10,
                posts_count = posts_count + 1,
                last_post_at = ?
            WHERE discord_id = ?
            """,
            (now, str(discord_id)),
        )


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
            """
            SELECT * FROM users
            ORDER BY xp DESC, posts_count DESC, created_at ASC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]


def get_user_posts(discord_id: str, limit: int = 5) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM posts
            WHERE discord_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (str(discord_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]


def run(logger=None) -> None:
    """Entry point for db management plugin."""
    init_db()
    log = logger.working if logger and hasattr(logger, "working") else print
    log("db: SQLite storage initialized")
