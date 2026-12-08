import aiohttp
from datetime import datetime, timezone
from typing import Optional


class GitHubTracker:
    """Async GitHub API client for tracking user commits and repositories."""

    BASE_URL = "https://api.github.com"

    def __init__(self, token: Optional[str] = None) -> None:
        self.headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "Higharch-Discord-Bot",
        }
        if token:
            self.headers["Authorization"] = f"Bearer {token}"

    async def fetch_user_profile(self, username: str) -> Optional[dict]:
        """Verify and fetch a GitHub user's public profile."""
        url = f"{self.BASE_URL}/users/{username}"
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(url) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None

    async def fetch_new_commits(self, username: str, since_iso: Optional[str] = None) -> int:
        """Count commits from public PushEvents after `since_iso`."""
        url = f"{self.BASE_URL}/users/{username}/events/public?per_page=100"
        since_dt: Optional[datetime] = None
        if since_iso:
            since_dt = datetime.fromisoformat(since_iso)
            if since_dt.tzinfo is None:
                since_dt = since_dt.replace(tzinfo=timezone.utc)

        commit_count = 0
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return 0
                events = await resp.json()

        for event in events:
            if event.get("type") != "PushEvent":
                continue
            created_at_str = event.get("created_at")
            if created_at_str and since_dt:
                event_dt = datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
                if event_dt <= since_dt:
                    continue
            payload = event.get("payload", {})
            commits = payload.get("commits", [])
            commit_count += len(commits) if commits else payload.get("size", 0)

        return commit_count

    async def fetch_repo_info(self, repo_url: str) -> Optional[dict]:
        """Fetch repository metadata from a GitHub URL (e.g. https://github.com/user/repo)."""
        parts = repo_url.rstrip("/").split("github.com/")
        if len(parts) != 2 or "/" not in parts[1]:
            return None
        owner_repo = "/".join(parts[1].split("/")[:2])
        url = f"{self.BASE_URL}/repos/{owner_repo}"
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(url) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
