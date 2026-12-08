import aiohttp
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote_plus


class GitLabTracker:
    """Async GitLab API client for tracking user commits and repositories."""

    BASE_URL = "https://gitlab.com/api/v4"

    def __init__(self, token: Optional[str] = None) -> None:
        self.headers = {"User-Agent": "Higharch-Discord-Bot"}
        if token:
            self.headers["PRIVATE-TOKEN"] = token

    async def fetch_user_profile(self, username: str) -> Optional[dict]:
        """Verify and fetch a GitLab user's public profile."""
        url = f"{self.BASE_URL}/users?username={quote_plus(username)}"
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(url) as resp:
                if resp.status == 200:
                    users = await resp.json()
                    return users[0] if users else None
                return None

    async def fetch_new_commits(self, username: str, since_iso: Optional[str] = None) -> int:
        """Count commits from public push events after `since_iso`."""
        profile = await self.fetch_user_profile(username)
        if not profile:
            return 0
        user_id = profile["id"]
        url = f"{self.BASE_URL}/users/{user_id}/events?action=pushed&per_page=100"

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
            created_at_str = event.get("created_at")
            if created_at_str and since_dt:
                event_dt = datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
                if event_dt <= since_dt:
                    continue
            push_data = event.get("push_data", {})
            commit_count += push_data.get("commit_count", 0)

        return commit_count

    async def fetch_repo_info(self, repo_url: str) -> Optional[dict]:
        """Fetch project metadata from a GitLab URL (e.g. https://gitlab.com/user/repo)."""
        parts = repo_url.rstrip("/").split("gitlab.com/")
        if len(parts) != 2 or "/" not in parts[1]:
            return None
        project_path = quote_plus(parts[1])
        url = f"{self.BASE_URL}/projects/{project_path}"
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(url) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
