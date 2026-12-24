# Higharch Bot: WOM Channel, Surpass Points, Build Club ID, Async Queue & Docker Design

Date: 2026-12-24. Status: direct-build requested by user on 2026-12-24; open design defaults marked **provisional**.

## Intent
Extend `higharch-bot` with:
1. A **`wom`** (Wall of Monarch) channel command (`!wom <channel_id|#channel>`, `/wom`) that posts **embedded** live leaderboard rankings whenever one builder surpasses another (awarding bonus surpass XP) and posts an **embedded** builder roster/welcome list whenever a new user joins or registers.
2. **`buildclubid`** linking (`!buildclubid <id|clear>`, `/buildclubid`, plus admin `buildclub` controls), adapted directly from `arch2-discord-bot/pogo_link`, persisting per-guild unique Build Club IDs and showing them in profiles, portfolios, and Wall of Monarch embeds.
3. An **async queue + worker pool** (`plugin/taskq.py`) and SQLite WAL concurrency so multiple users can run commands, submit posts, verify ticks, and generate PNG/PDF artifacts simultaneously without blocking the Discord event loop.
4. **Always-on terminal invite link + Docker/Render/Wispbyte readiness**: automatic client ID derivation from `DISCORD_TOKEN` when `DISCORD_CLIENT_ID` is absent, printing the OAuth2 invite URL at startup and `on_ready`, optional `PORT` health check binding for PaaS web services, `HIGHARCH_DB_PATH` override for persistent volumes, and `Dockerfile` + `.dockerignore`.

## Reference Inspected
- `C:\Users\Roset\Desktop\arch2-discord-bot\pogo_link\store.py`, `watcher.py`, `commands/pogo\pogoidset.py`, `slash_commands\pogo\pogoidset.py`, `Dockerfile` (inspected 2026-12-24): borrowed per-guild unique ID normalization (`2-64` non-whitespace uppercase), conflict error handling (`UNIQUE(guild_id, build_club_id)`), self-link/clear/admin-link/unlink embed UX, and `python:3.13-slim` + `fonts-dejavu-core` Dockerfile baseline.

## Provisional Decisions
- **Surpass Bonus (`SURPASS_BONUS_PER_USER = 5` XP):** When a user's rank position improves (`new_rank < old_rank`), award `5 * (old_rank - new_rank)` XP once per triggering event (no recursive chain re-triggers).
- **Join List Triggers:** Post the embedded Wall of Monarch list on both `on_member_join` (with graceful `intents.members` fallback in `dc.py` if Server Members Intent is disabled in Discord Portal) and new user registration (`register.py`).
- **Queue Sizing:** `max_workers = 8` keyed async lanes (`guild:<id>` serialized for rank/WOM fairness; separate guilds and read commands run concurrently) + `ThreadPoolExecutor(max_workers = 4)` for Pillow/PDF CPU renders.
- **Render Health Port:** Only binds `0.0.0.0:$PORT` if the `PORT` environment variable is set to a valid integer (zero impact locally, on Wispbyte, or on background workers).

## Acceptance Criteria
- [ ] `db.py` enables SQLite WAL + `busy_timeout`, adds `wom_channel_id`, `build_club_links`, `add_user_xp`, and `get_all_ranked_users`.
- [ ] `taskq.py` serializes jobs sharing the same lane key while running distinct keys and CPU renders concurrently off the event loop.
- [ ] `wom.py` detects leaderboard overtakes, awards surpass XP, posts an embedded Wall of Monarch ranking update to `wom_channel_id`, and posts an embedded roster list when a new user joins or registers.
- [ ] `buildclub.py` links/clears/lists unique per-guild Build Club IDs and surfaces them in `profile`, `portfolio`, and `wom` embeds.
- [ ] `cred.py`, `main.py`, and `dc.py` derive client ID from `DISCORD_TOKEN` if needed, print the live invite URL in the terminal at startup and `on_ready`, and `Dockerfile` + `.dockerignore` build cleanly for Docker/Render/Wispbyte.
