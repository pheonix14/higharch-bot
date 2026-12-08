import asyncio
import os
import discord
from discord.ext import commands
from dotenv import load_dotenv

from archy import Database
from github import GitHubTracker
from gitlab import GitLabTracker

load_dotenv()


class HigharchBot(commands.Bot):
    """Higharch Discord Bot — Progress Tracker, Project Publisher & Ranker."""

    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(command_prefix="!", intents=intents)

        self.db = Database(os.getenv("DB_PATH", "higharch.db"))
        self.github = GitHubTracker(os.getenv("GITHUB_TOKEN"))
        self.gitlab = GitLabTracker(os.getenv("GITLAB_TOKEN"))

    async def setup_hook(self) -> None:
        await self.db.init()
        for ext in ("seats.codegen", "seats.task", "seats.stargazer"):
            await self.load_extension(ext)
        await self.tree.sync()

    async def on_ready(self) -> None:
        print(f"Higharch Bot logged in as {self.user} (ID: {self.user.id})")


def main() -> None:
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN is not set in .env")
    bot = HigharchBot()
    asyncio.run(bot.start(token))


if __name__ == "__main__":
    main()
