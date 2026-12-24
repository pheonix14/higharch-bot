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
  - `tracker.py` - Validates and tracks submissions (`id`, `title`, `description` > 60 characters, optional attachments) and enforces Monarch tick verification.
  - `roles.py` - Auto-creates `Monarch` and colored rank roles (`Rising Builder`, `Skilled Builder`, `Elite Builder`) and syncs milestones.
  - `certificate.py` - Renders **The Wall of Monarch** PNG certificates and colored rank-climb embeds.
  - `portfolio.py` - Generates downloadable `.pdf`, `.md`, and `.txt` project portfolio documents.
  - `profile.py` - Handles `profile`, `status`, `progress`, `profile card`, `rank`, `leaderboard`, `posts`, and `projects`.
  - `card.py` - Renders PNG profile cards with selectable backgrounds (`assets/cards/`) and handles `pcc` customization.
  - `commands.py` - Routes prefix (`!`) and `@bot` mention commands, `invite`, and `help`.
  - `slash.py` - Registers and handles `/` Discord slash commands.
  - `dc.py` - Discord client runner with slash-command sync and privileged-intent fallback.
  - `ghub.py`, `glab.py` - GitHub and GitLab plugin stubs.
- `sector/` - Optional drop-in plugin folder.

## Commands (Slash, Prefix & Mention)

Use `/` slash commands, the server prefix (default `!`, e.g. `!portfolio` or `!mute`), or tag the bot before a command (for example `/register` or `@archy register`):

- `/register` | `!register` - Register with Name, College, and Course to get a Unique ID
- `/post` - Submit a tracked post (`title`, `description` > 60 chars, optional `unique_id` and `attachment`)
- `/posts` | `!posts` - View your recent tracked posts
- `/projects` | `!projects [@member]` - Show list of tracked projects
- `/portfolio` | `!portfolio [@member] [pdf|md|txt]` - Generate a document listing all built projects with descriptions
- `/roles` | `!roles` - View Monarch verifier setup, rank role tiers (`Rising Builder` @ 10, `Skilled Builder` @ 20, `Elite Builder` @ 30), and progress
- `/p` | `/profile` | `!p` | `!profile` - View your profile (or another member via `/profile member`)
- `/status` | `!status` - View your account and last post status
- `/pr` | `/progress` | `!pr` | `!progress` - View your tracked posts, XP, and level
- `/pc` | `/profile_card` | `!pc` | `!profile card` - View your visual profile card
- `/pcc` | `!pcc` - Customize profile card background (`1` Halftone / `2` Ink Wash) and colors
- `/rank` | `!rank` - View your leaderboard rank
- `/leaderboard` | `!leaderboard` - View the top users leaderboard
- `/nickname <name>` | `!nickname <name>` - Set your nickname (used across embeds, cards, certificates, and portfolios)
- `/mute` | `!mute` - Mute all bot notifications, updates, and rank-climb certificates
- `/unmute` | `!unmute` - Unmute notifications
- `/dm <enabled>` | `!dm on` / `dm off` - Wire updates to your DMs or server channel
- `/settings` | `!settings` - View your nickname, mute, and DM settings
- `/ping` | `!ping` - Check bot responsiveness and latency
- `/invite` | `!invite` - Get the bot invite link (includes `Manage Roles` and `Add Reactions`)
- `/help` | `!help` - Show paginated command guide
- `/setup_roles` | `!setuproles` - Create/verify `Monarch` and the 3 colored rank roles
- `/role_options` | `!roleoptions <enable|disable|mode verified|mode all|stack on|stack off|sync>` - Configure rank role behavior
- `/set_rank_role` | `!setrankrole <rising|skilled|elite> [@role] [#HEX] [threshold]` - Customize a rank tier
- `/set_prefix` | `!setprefix <prefix>` - Customize the server command prefix
- `/set_channel` | `/clear_channel` | `/set_role` | `/set_verified_emoji` | `/server_settings` - Server admin configuration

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
