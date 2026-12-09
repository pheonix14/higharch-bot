# Higharch Bot

Plug-and-play Discord bot and modular plugin runner built with `discord.py`.

## Structure

- `main.py` - Connects the logger and plugin manager; handles missing or failing modules gracefully.
- `log.py` - Terminal logger printing `LOADING`, `PROCESSING`, `WORKING`, `INFO`, `WARN`, `ERROR`, and `DONE` stages.
- `plugin.py` - Discovers and executes core modules and plugins inside `plugin/` and `sector/`.
- `hengine.py` - Core engine module.
- `cred.py` - Loads credentials from `.env` and environment variables.
- `plugin/` - Specialized plug-and-play modules:
  - `db.py` - SQLite storage for users, preferences, and tracked posts.
  - `dm.py` - Direct Message delivery manager.
  - `msg.py` - Message manager for update routing (DM vs server), muting congratulations/updates, and user nicknames.
  - `register.py` - Interactive registration (`Name`, `College`, `Course`) and Unique ID (`HA-XXXX`) generation.
  - `tracker.py` - Validates and tracks submissions (`id`, `title`, `description` > 60 characters, optional attachments).
  - `profile.py` - Handles `profile`, `status`, `progress`, `profile card`, and `rank`.
  - `commands.py` - Routes `@bot` mention commands, `invite`, and `help`.
  - `dc.py` - Discord client runner with privileged-intent fallback.
  - `ghub.py`, `glab.py` - GitHub and GitLab plugin stubs.
- `sector/` - Optional drop-in plugin folder.

## Commands

Tag the bot before any command (for example `@archy register`):

- `@bot register` - Register with Name, College, and Course to get a Unique ID
- `@bot profile` - View your profile
- `@bot status` - View your account and last post status
- `@bot progress` - View your tracked posts and XP
- `@bot profile card` - View your visual profile card
- `@bot rank` - View your leaderboard rank
- `@bot nickname <name>` - Set your nickname (or `nickname clear`)
- `@bot mute` - Mute updates such as congratulations
- `@bot unmute` - Unmute updates
- `@bot dm on` - Wire updates to your DMs instead of server channel
- `@bot dm off` - Wire updates back to server channel
- `@bot settings` - View your nickname, mute, and DM settings
- `@bot invite` - Get the bot invite link
- `@bot help` - Show all commands and submission format

## Post Tracking Format

Posts are only tracked when they include a registered `id`, `title`, and `description` longer than 60 characters (attachments are optional):

```text
id: HA-1A2B
title: Your title
description: Your detailed description with more than 60 characters...
```

Comma-separated (`HA-1A2B, Your title, Your detailed description...`) and multi-line formats are also supported. Unmet criteria return an error message listing what is missing.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Add DISCORD_TOKEN, DISCORD_CLIENT_ID, and DISCORD_CLIENT_SECRET to .env
python main.py
```
