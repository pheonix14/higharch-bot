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
  - `tracker.py` - Validates and tracks submissions (`id`, `title`, non-empty description, optional attachments) and enforces Monarch tick verification.
  - `roles.py` - Auto-creates `Monarch` and colored rank roles (`Rising Builder`, `Skilled Builder`, `Elite Builder`) and syncs milestones.
  - `certificate.py` - Renders **The Wall of Monarch** PNG certificates and colored rank-climb embeds.
  - `portfolio.py` - Generates downloadable `.pdf`, `.md`, and `.txt` portfolio documents with self-built and guided counts, verification state, tech stack, dates, and attachment counts.
  - `wom.py` - Wall of Monarch (`wom`) live ranking, first-to-goal, rank milestone, and member-join announcements.
  - `buildclub.py` - Per-guild Build Club ID linking and admin controls.
  - `taskq.py` - Keyed async queue & thread-pool CPU offloading for concurrent users.
  - `profile.py` - Handles `profile`, `status`, `progress`, `profile card`, `rank`, `leaderboard`, `posts`, and `projects`.
  - `card.py` - Renders PNG profile cards with a profile header, ID, rank, XP, build count, and member details; supports selectable backgrounds (`assets/cards/`) and `pcc` customization.
  - `shop.py` - Sells profile card frames, titles, and stickers for ArchGems earned from tracked projects and rank-ups.
  - `commands.py` - Routes prefix (`!`) and `@bot` mention commands, `invite`, and `help`.
  - `slash.py` - Registers and handles `/` Discord slash commands.
  - `dc.py` - Discord client runner with slash-command sync and privileged-intent fallback.
  - `ghub.py`, `glab.py` - GitHub and GitLab plugin stubs.
- `sector/` - Optional drop-in plugin folder.

## Commands (Slash, Prefix & Mention)

Use `/` slash commands, the server prefix (default `!`, e.g. `!portfolio` or `!mute`), or tag the bot before a command (for example `/register` or `@archy register`):

- `/register` | `!register` - Register with Name, College, and Course to get a Unique ID
- `/post` - Submit a tracked build and publish its title, description, tech stack, and attachment link in the channel
- `/posts` | `!posts` - View your recent tracked posts
- `/projects` | `!projects [@member]` - Show list of tracked projects
- `/portfolio` | `!portfolio [@member] [pdf|md|txt]` - Generate a document listing all built projects with descriptions
- `/buildclubid` | `!set BCL-AECWB-0154` - Link the Build Club ID issued by your Pogo bot; this helper does not generate that ID
- `!myid` - Ask for your college and return its configured Google Drive ID folder
- `!format` - Show the required build submission format
- `!set ub #channel|id` | `!set cb #channel|id` - Track unique self-built and completed guided builds in their configured channels
- `!rank #channel` - Set the daily, weekly, and monthly ranking channel (UTC)
- `!stickformat <channel_id|all>` - Post or update and pin the format note in configured UB/CB channels
- `!disable [#channel]` | `!enable [#channel]` - Disable or restore bot commands in one channel
- `!set college <college name> <Google Drive folder URL>` - Admin: configure the folder used by `!myid`
- `/roles` | `!roles` - View Monarch verifier setup, rank role tiers (`Rising Builder` @ 10, `Skilled Builder` @ 20, `Elite Builder` @ 30), and progress
- `/p` | `/profile` | `!p` | `!profile` - View your profile (or another member via `/profile member`)
- `/status` | `!status` - View your account and last post status
- `/pr` | `/progress` | `!pr` | `!progress` - View your three rank goals and status in a progress image
- `/balance` | `/bal` | `!balance` | `!bal` - View your ArchGems balance
- Rank-ups award ArchGems: Rising Builder +1,000 AG, Skilled Builder +2,000 AG, and Elite Builder +3,000 AG (2,000 AG average per rank)
- `/pc` | `/profile_card` | `!pc` | `!profile card` - View your visual profile card
- `/pcc` | `!pcc` - Customize profile card background (six options) and colors
- `/shop` | `!shop` - Browse profile card frames, titles, and stickers with your ArchGems (AG)
- `/buy <item>` | `!buy <item>` - Unlock and equip a profile card style from the shop
- `/equip <item>` | `!equip <item>` - Equip an owned style, or use `standard` to reset the frame, title, and sticker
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
- `!autosetall` - Set up roles, prompt for any missing UB/CB, ranking, and WOM channels, then offer duplicate-role cleanup
- `/role_options` | `!roleoptions <enable|disable|mode verified|mode all|stack on|stack off|sync>` - Configure rank role behavior
- `/set_rank_role` | `!setrankrole <rising|skilled|elite> [@role] [#HEX] [threshold]` - Customize a rank tier
- `/set_prefix` | `!setprefix <prefix>` - Customize the server command prefix
- `/wom` | `!wom <#channel|channel_id|clear>` - Set the Wall of Monarch ranking & newcomer channel
- `/buildclub` | `!buildclub <links|link|unlink>` - Admin Build Club ID management
- `/set_channel` | `/clear_channel` | `/set_role` | `/set_verified_emoji` | `/server_settings` - Server admin configuration

ArchGems (AG) are separate from XP. Each tracked project earns 10 AG. Existing accounts receive AG for prior tracked projects and previously awarded ranks once when the database initializes.

## Post Tracking Format

Posts are tracked when they include a linked Pogo/Build Club ID, project name, and a description (attachments are optional):

```text
id: BCL-AECWB-0154
project name: Your project name
description: Example: A Discord bot that records project submissions, tracks builder progress, and lets moderators verify completed work.
tech stack: Python, Discord.py, SQLite
```

Replace the example details with your own project description.

Comma-separated, multi-line, and `/post` slash submissions are supported. Attach files to the Discord message to include attachments. Posts in the configured `ub` channel count as unique self-built; posts in the `cb` channel count as completed guided builds. Unmet criteria return an error message listing what is missing.

## Setup (Local, Docker, Render & Wispbyte)

On startup, the bot automatically prints its OAuth2 invite URL directly in the terminal (deriving `DISCORD_CLIENT_ID` from `DISCORD_TOKEN` automatically if omitted). If deployed on a web service with `PORT` set (such as Render Web Services), it also exposes an HTTP `200 ok` healthcheck on `0.0.0.0:$PORT`. Set `HIGHARCH_DB_PATH` to point SQLite to a persistent disk path (e.g. `/data/data.db`) when using containers.

### Local Python
```bash
pip install -r requirements.txt
cp .env.example .env
# Add DISCORD_TOKEN (DISCORD_CLIENT_ID is optional) to .env
python main.py
```

### Docker
```bash
docker build -t higharch-bot .
docker run --env-file .env -v higharch_data:/data -e HIGHARCH_DB_PATH=/data/data.db higharch-bot
```
