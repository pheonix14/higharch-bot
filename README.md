# Higharch Bot

Plug-and-play Discord bot and modular plugin runner built with `discord.py`.

## Structure

- `main.py` - Supervisor + plug-and-play runner that auto-reloads on code/config edits and auto-restarts on crashes.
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
  - `profile.py` - Handles `profile`, `status`, `progress`, `profile card`, `rank`, `leaderboard`, and `posts`.
  - `card.py` - Renders PNG profile cards with selectable backgrounds (`assets/cards/`) and handles `pcc` customization.
  - `commands.py` - Routes `@bot` mention commands, `invite`, and `help`.
  - `slash.py` - Registers and handles `/` Discord slash commands.
  - `dc.py` - Discord client runner with slash-command sync and privileged-intent fallback.
  - `ghub.py`, `glab.py` - GitHub and GitLab plugin stubs.
- `sector/` - Optional drop-in plugin folder.

## Commands (Slash & Mention)

Use `/` slash commands or tag the bot before a command (for example `/register` or `@archy register`):

- `/register` | `@bot register` - Register with Name, College, and Course to get a Unique ID
- `/post` - Submit a tracked post (`title`, `description` > 60 chars, optional `unique_id` and `attachment`)
- `/posts` | `@bot posts` - View your recent tracked posts
- `/projects` | `@bot projects [@member]` - Show list of tracked projects
- `/p` | `/profile` | `@bot p` | `@bot profile` - View your profile (or another member via `/profile member`)
- `/status` | `@bot status` - View your account and last post status
- `/pr` | `/progress` | `@bot pr` | `@bot progress` - View your tracked posts, XP, and level
- `/pc` | `/profile_card` | `@bot pc` | `@bot profile card` - View your visual profile card
- `/pcc` | `@bot pcc` - Customize profile card background (`1` Halftone / `2` Ink Wash) and colors
- `/rank` | `@bot rank` - View your leaderboard rank
- `/leaderboard` | `@bot leaderboard` - View the top users leaderboard
- `/nickname <name>` | `@bot nickname <name>` - Set your nickname (or `clear`)
- `/mute` | `@bot mute` - Mute updates such as congratulations
- `/unmute` | `@bot unmute` - Unmute updates
- `/dm <enabled>` | `@bot dm on` / `dm off` - Wire updates to your DMs or server channel
- `/settings` | `@bot settings` - View your nickname, mute, and DM settings
- `/ping` | `@bot ping` - Check bot responsiveness and latency
- `/invite` | `@bot invite` - Get the bot invite link (with `applications.commands` scope)
- `/help` | `@bot help` - Show paginated command guide
- `/set_channel` | `@bot setchannel [#channel]` - Lock all commands to a single channel
- `/clear_channel` | `@bot clearchannel` - Allow commands in all channels
- `/set_role` | `@bot setrole [@role]` - Set verifier role tagged on new posts
- `/set_verified_emoji` | `@bot setemoji <emoji>` - Set verified tick emoji reaction
- `/server_settings` | `@bot serversettings` - View server channel/role/reaction settings

## Post Tracking Format

Posts are only tracked when they include a registered `id`, `title`, and `description` longer than 60 characters (attachments are optional):

```text
id: HA-1A2B
title: Your title
description: Your detailed description with more than 60 characters...
```

Comma-separated (`HA-1A2B, Your title, Your detailed description...`), multi-line, and `/post` slash submissions are all supported. Unmet criteria return an error message listing what is missing.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Add DISCORD_TOKEN, DISCORD_CLIENT_ID, and DISCORD_CLIENT_SECRET to .env
python main.py
```
