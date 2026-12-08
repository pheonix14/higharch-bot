# Higharch Bot

A Discord progress tracker, GitHub commit ranker, and real-time project publisher built with `discord.py`.

## Features
- **Unique Higharch IDs**: `/register` generates a unique ID (e.g. `HA-0001`) for every new user.
- **GitHub Linking & Commit Tracking**: `/link_github` connects a user's GitHub account and periodically syncs public commits.
- **Real-Time Project Posts**: `/post_project` publishes project updates with optional GitHub repository metadata to your designated channel.
- **Daily, Weekly, Monthly & Yearly Leaderboards**: `/leaderboard` and automated scheduled posts rank users by tracked commits.

## Setup
```bash
pip install -r requirements.txt
cp .env.example .env
# Add your DISCORD_TOKEN (and optional GITHUB_TOKEN) to .env
python3 high.py
```
