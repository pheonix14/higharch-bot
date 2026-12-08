import aiosqlite
from datetime import datetime, timedelta, timezone
from typing import Optional


class Database:
    """Async SQLite database layer for Higharch Bot."""

    def __init__(self, db_path: str = "higharch.db") -> None:
        self.db_path = db_path

    async def init(self) -> None:
        """Initialize database tables if they do not exist."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    higharch_id TEXT UNIQUE NOT NULL,
                    discord_id INTEGER UNIQUE NOT NULL,
                    discord_name TEXT NOT NULL,
                    github_username TEXT,
                    registered_at TEXT NOT NULL,
                    total_commits INTEGER DEFAULT 0,
                    last_synced_at TEXT
                );

                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    discord_id INTEGER NOT NULL,
                    higharch_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    repo_url TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (discord_id) REFERENCES users (discord_id)
                );

                CREATE TABLE IF NOT EXISTS commit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    discord_id INTEGER NOT NULL,
                    commit_count INTEGER NOT NULL,
                    recorded_at TEXT NOT NULL,
                    FOREIGN KEY (discord_id) REFERENCES users (discord_id)
                );

                CREATE TABLE IF NOT EXISTS guild_settings (
                    guild_id INTEGER PRIMARY KEY,
                    leaderboard_channel_id INTEGER,
                    projects_channel_id INTEGER
                );
                """
            )
            await db.commit()

    async def register_user(
        self, discord_id: int, discord_name: str, github_username: Optional[str] = None
    ) -> tuple[dict, bool]:
        """Register a user and generate a unique Higharch ID (e.g., HA-0001).
        Returns (user_dict, created_bool).
        """
        existing = await self.get_user(discord_id)
        if existing:
            return existing, False

        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                INSERT INTO users (higharch_id, discord_id, discord_name, github_username, registered_at)
                VALUES ('TEMP', ?, ?, ?, ?)
                """,
                (discord_id, discord_name, github_username, now),
            )
            row_id = cursor.lastrowid
            higharch_id = f"HA-{row_id:04d}"
            await db.execute(
                "UPDATE users SET higharch_id = ? WHERE id = ?",
                (higharch_id, row_id),
            )
            await db.commit()

        user = await self.get_user(discord_id)
        return user, True

    async def get_user(self, discord_id: int) -> Optional[dict]:
        """Fetch a user by Discord ID."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM users WHERE discord_id = ?", (discord_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def link_github(self, discord_id: int, github_username: str) -> bool:
        """Link or update a registered user's GitHub username."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "UPDATE users SET github_username = ? WHERE discord_id = ?",
                (github_username, discord_id),
            )
            await db.commit()
            return cursor.rowcount > 0

    async def get_linked_users(self) -> list[dict]:
        """Return all users who have linked a GitHub username."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM users WHERE github_username IS NOT NULL AND github_username != ''"
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def record_commits(self, discord_id: int, new_commits: int) -> None:
        """Record newly detected commits and update user's total."""
        if new_commits <= 0:
            return
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO commit_logs (discord_id, commit_count, recorded_at) VALUES (?, ?, ?)",
                (discord_id, new_commits, now),
            )
            await db.execute(
                "UPDATE users SET total_commits = total_commits + ?, last_synced_at = ? WHERE discord_id = ?",
                (new_commits, now, discord_id),
            )
            await db.commit()

    async def update_last_synced(self, discord_id: int) -> None:
        """Update last_synced_at timestamp for a user."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET last_synced_at = ? WHERE discord_id = ?",
                (now, discord_id),
            )
            await db.commit()

    async def create_project(
        self, discord_id: int, higharch_id: str, title: str, description: str, repo_url: Optional[str] = None
    ) -> dict:
        """Create a new project post."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                INSERT INTO projects (discord_id, higharch_id, title, description, repo_url, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (discord_id, higharch_id, title, description, repo_url, now),
            )
            project_id = cursor.lastrowid
            await db.commit()
            async with db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)) as c:
                row = await c.fetchone()
                return dict(row)

    async def get_user_projects(self, discord_id: int, limit: int = 10) -> list[dict]:
        """Get recent projects for a user."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM projects WHERE discord_id = ? ORDER BY id DESC LIMIT ?",
                (discord_id, limit),
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def get_leaderboard(self, period: str = "weekly", limit: int = 10) -> list[dict]:
        """Get ranked users for a given period: daily, weekly, monthly, yearly, or all."""
        now = datetime.now(timezone.utc)
        deltas = {
            "daily": timedelta(days=1),
            "weekly": timedelta(days=7),
            "monthly": timedelta(days=30),
            "yearly": timedelta(days=365),
        }

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if period in deltas:
                since = (now - deltas[period]).isoformat()
                query = """
                    SELECT u.higharch_id, u.discord_id, u.discord_name, u.github_username,
                           COALESCE(SUM(c.commit_count), 0) AS commits
                    FROM users u
                    LEFT JOIN commit_logs c ON u.discord_id = c.discord_id AND c.recorded_at >= ?
                    GROUP BY u.discord_id
                    ORDER BY commits DESC, u.total_commits DESC
                    LIMIT ?
                """
                async with db.execute(query, (since, limit)) as cursor:
                    return [dict(r) for r in await cursor.fetchall()]
            else:
                query = """
                    SELECT higharch_id, discord_id, discord_name, github_username,
                           total_commits AS commits
                    FROM users
                    ORDER BY total_commits DESC
                    LIMIT ?
                """
                async with db.execute(query, (limit,)) as cursor:
                    return [dict(r) for r in await cursor.fetchall()]

    async def set_channel(self, guild_id: int, channel_type: str, channel_id: int) -> None:
        """Set leaderboard or projects channel for a guild."""
        col = "leaderboard_channel_id" if channel_type == "leaderboard" else "projects_channel_id"
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                f"""
                INSERT INTO guild_settings (guild_id, {col})
                VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET {col} = excluded.{col}
                """,
                (guild_id, channel_id),
            )
            await db.commit()

    async def get_guild_settings(self, guild_id: int) -> Optional[dict]:
        """Fetch channel settings for a guild."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM guild_settings WHERE guild_id = ?", (guild_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def get_all_guild_settings(self) -> list[dict]:
        """Fetch all configured guild settings."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM guild_settings") as cursor:
                return [dict(r) for r in await cursor.fetchall()]
