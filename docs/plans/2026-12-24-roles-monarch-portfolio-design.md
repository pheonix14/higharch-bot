# Higharch Bot: Rank Roles, Monarch Verification, Wall of Monarch Certificate & Portfolio Design

Date: 2026-12-24. Status: direct-build requested by user on 2026-12-24; open design defaults marked **provisional**.

## Intent
Extend `higharch-bot` so server members earn automatic colored rank roles (`Rising Builder`, `Skilled Builder`, `Elite Builder`) as they complete project milestones (10, 20, 30 projects), receive an embedded congratulations message and a rendered **"The Wall of Monarch"** certificate upon each rank climb, gain strict **`Monarch`** role-gated tick verification for posts, control all bot notifications with prefix `mute` and display names with `nickname`, and export a full **`portfolio`** document containing every project they built and its description.

## Goals, non-goals, anti-goals
- **Goals:**
  - Auto-create and manage the **`Monarch`** verifier role and the 3 default colored rank roles (**`Rising Builder`** @ 10, **`Skilled Builder`** @ 20, **`Elite Builder`** @ 30).
  - Restrict tick reaction verification (`☑️` -> `✅`) strictly to holders of the **`Monarch`** (or configured verifier) role — no general Administrator bypass.
  - Provide server role configuration options (`roles`, `setup_roles`, `role_options`, `set_rank_role`) via slash, mention, and prefix commands.
  - Send a colored **Discord Embed** + **"The Wall of Monarch"** PNG certificate whenever a user climbs to a new rank, using their `nickname` if set.
  - Enforce `mute` across all automatic bot notifications (post-tracked updates, verification replies, rank-climb embeds/certificates) while still recording posts/verifications/roles silently.
  - Support prefix commands (default `!`, configurable via `set_prefix`) in addition to `@bot` mentions and `/` slash commands, including `portfolio` (`!portfolio`, `@bot portfolio`, `/portfolio`) returning a downloadable document of all built projects with full descriptions.
- **Non-goals:**
  - Retroactively deleting server roles if an admin raises thresholds or deletes posts.
  - Implementing GitHub/GitLab polling in `ghub.py`/`glab.py` (separate future feature).
- **Anti-goals:**
  - Awarding duplicate certificates/embeds for the same rank tier.
  - Crashing the Discord bot or failing post verification if the bot lacks `Manage Roles` or sits below the target roles in Discord's role hierarchy.
  - Letting non-Monarch administrators approve post ticks.

## Constraints
- Runtime: Python 3.13.14, `discord.py` `2.7.1`, `Pillow` `12.3.0`, `aiohttp` `3.14.3`, `fpdf2` `2.8.8` (checked locally on 2026-12-24).
- Architecture: Plug-and-play `plugin/*.py` modules loaded by `plugin.py` (`PluginManager`), SQLite persistence via `plugin/db.py`, dual routing through `plugin/commands.py` (mention/prefix) and `plugin/slash.py` (`_ArchyTree`).
- Discord API: Creating/assigning roles requires `Manage Roles` and the bot's top role positioned above rank/Monarch roles; invite bitmask `275146460224` grants `read_messages`, `send_messages`, `read_message_history`, `send_messages_in_threads`, `add_reactions`, `embed_links`, `attach_files`, and `manage_roles` (verified with `discord.py 2.7.1` on 2026-12-24).
- `Message Content Intent`: Prefix commands in servers require `Message Content Intent` enabled in the Discord Developer Portal (slash commands and `@bot` mentions continue working when it is off).

## Approach
Extend `higharch-bot`'s existing `plugin/` architecture directly rather than adding external dependencies or services:
- **Chosen:** Add focused, testable plugin modules (`plugin/roles.py`, `plugin/certificate.py`, `plugin/portfolio.py`) integrated with `db.py`, `tracker.py`, `dm.py`, `msg.py`, `dc.py`, `commands.py`, and `slash.py`.
- **Rejected alternative:** Using external Discord leveling bots (cannot inspect Higharch `HA-XXXX` submissions or Monarch-verified project counts) or shipping text-only rank messages without Discord roles/certificates.

## Design

### 1. Data Model (`plugin/db.py`)
- Extend `guild_settings` via `_ensure_columns`:
  - `prefix TEXT NOT NULL DEFAULT '!'`
  - `rank_roles_enabled INTEGER NOT NULL DEFAULT 1`
  - `rank_count_mode TEXT NOT NULL DEFAULT 'verified'` (`'verified'` or `'all'`)
  - `rank_stack_roles INTEGER NOT NULL DEFAULT 0` (`0` = replace lower tier with highest tier; `1` = keep all earned tiers)
- Add `guild_rank_roles` table:
  - `(guild_id TEXT, rank_key TEXT, role_name TEXT, role_id TEXT, color_hex TEXT, threshold INTEGER, PRIMARY KEY (guild_id, rank_key))`
  - Seeded defaults per guild:
    - `rising`: `Rising Builder`, `#22C55E`, `10`
    - `skilled`: `Skilled Builder`, `#3B82F6`, `20`
    - `elite`: `Elite Builder`, `#A855F7`, `30`
- Add `user_awarded_ranks` table:
  - `(guild_id TEXT, discord_id TEXT, rank_key TEXT, project_count INTEGER, awarded_at TEXT, PRIMARY KEY (guild_id, discord_id, rank_key))`
- New DB helpers: `set_guild_prefix`, `set_guild_rank_options`, `get_rank_tiers`, `upsert_rank_tier`, `get_user_project_count`, `get_all_user_posts`, `has_awarded_rank`, `record_awarded_rank`.

### 2. Monarch Role & Strict Tick Verification (`plugin/roles.py`, `plugin/tracker.py`)
- `ensure_monarch_role(guild)`:
  1. Checks `guild_settings.verify_role_id` in `guild.roles`.
  2. Otherwise searches `guild.roles` for name matching `"monarch"` (case-insensitive) and binds `verify_role_id`.
  3. Otherwise creates role `"Monarch"` with color `#F59E0B` (`mentionable=True`), stores `verify_role_id`, and returns `(role, status)`.
  4. Handles `discord.Forbidden` / `discord.HTTPException` cleanly without crashing.
- `is_authorized_verifier(member, guild_cfg)` in `plugin/tracker.py`:
  - Removes the general `administrator` permission bypass.
  - Authorizes a member **only** if they hold `guild_cfg["verify_role_id"]`, or (when `verify_role_id` is blank) a role named `"monarch"` (case-insensitive).
  - `resolve_verifier_mention(guild)` mentions the configured/Monarch role (falling back to `"@Monarch"` if not yet created).

### 3. Rank Role Assignment & Role Options (`plugin/roles.py`, `plugin/commands.py`, `plugin/slash.py`)
- `ensure_rank_roles(guild)` ensures each configured tier (`Rising Builder`, `Skilled Builder`, `Elite Builder`) maps to a role in `guild.roles` (reusing matching name if present, else creating with configured hex color).
- `sync_member_rank(guild, member, user_record, logger=None)`:
  - Checks `rank_roles_enabled`.
  - Queries `project_count` via `db.get_user_project_count(user_id, guild_id=..., verified_only=(mode == 'verified'))`.
  - Finds qualifying tiers ordered by threshold; determines `highest_tier` and any newly unlocked tiers not yet in `user_awarded_ranks`.
  - Assigns Discord role(s): if `rank_stack_roles == 0`, assigns `highest_tier` role and removes any other managed rank tier roles currently held by `member`; if `rank_stack_roles == 1`, assigns all qualifying tier roles.
  - Records newly awarded rank(s) in `user_awarded_ranks` and returns `RankSyncResult(newly_awarded=[...], current_tier=..., project_count=..., warning=...)`.
- Trigger points:
  - After `verify_post` succeeds in `tracker.handle_raw_reaction_add`.
  - After `record_post` succeeds in `tracker.process_submission` (fires rank climb immediately when guild `count_mode == 'all'`).
  - Manual admin sync via `/role_options` / `!roleoptions sync`.
- Guild lifecycle (`dc.py`): on `on_ready` and `on_guild_join`, ensure `Monarch` + rank roles exist (best-effort, logging permission warnings without halting bot startup).

### 4. Embedded Rank-Climb Congratulations & "The Wall of Monarch" Certificate (`plugin/certificate.py`, `plugin/msg.py`, `plugin/dm.py`)
- `render_wall_of_monarch_certificate(discord_user, user_record, tier, project_count, guild_name=None) -> io.BytesIO`:
  - Renders a `1000x600` PNG certificate using `Pillow` with gold/rank-accent framing, header **`THE WALL OF MONARCH`**, subtitle **`CERTIFICATE OF ACHIEVEMENT`**, recipient display name (`db.get_display_name(user_record)` so nickname is always used), Unique ID, achieved rank badge (`Rising Builder` / `Skilled Builder` / `Elite Builder`), project count, guild name, date, and Monarch verification seal.
- `build_rank_climb_embed(user_record, tier, role, project_count, next_tier=None) -> discord.Embed`:
  - Colored with the rank's hex color, congratulates `display_name` (nickname-aware), links `attachment://wall_of_monarch.png`, and shows rank, projects count, Unique ID, and next milestone.
- Notifications & `mute` enforcement (`plugin/msg.py`, `plugin/dm.py`, `plugin/tracker.py`):
  - Extend `dm.send_dm` and `msg.send_update` with `embed=` and `file_factory=` (callable producing fresh `discord.File` so DM-to-channel fallback never hits a closed/consumed stream).
  - When `user["updates_muted"]` is `1`: suppress post-tracked updates, verification reply notifications to the user, and rank-climb congratulations/certificate messages (while still saving DB records, ✅ reaction, and Discord role assignment silently).

### 5. `portfolio` Document Command (`plugin/portfolio.py`)
- Queries `db.get_user(target_id)` and `db.get_all_user_posts(target_id)` (ordered chronologically/reverse-chronologically without the 5-row limit).
- Formats header with `db.get_display_name(user)` (nickname if set), Unique ID, College, Course, current rank title, Total Projects, Verified Projects, and XP, followed by every project entry (`#N`, Title, `[Verified]`/`[Pending]`, Date, Attachments count, and full Description).
- Generates `.pdf` via `fpdf2` (sanitizing/normalizing unsupported glyphs cleanly for built-in Helvetica fonts or using TTF if available so Unicode punctuation/emojis never crash PDF export), and supports `.md` / `.txt` if requested or if `fpdf2` is missing.
- Filename: `portfolio_<unique_id>.pdf` (or `.md` / `.txt`).

### 6. Prefix Routing & Commands (`plugin/dc.py`, `plugin/commands.py`, `plugin/slash.py`)
- `dc.py`: In `on_message`, if not registering and not a bot mention, inspect guild prefix (default `!`, DM fallback `!`). If message starts with prefix followed by a recognized command name (`portfolio`, `mute`, `unmute`, `nickname`, `roles`, `setuproles`, `roleoptions`, `setrankrole`, `setprefix`, `help`, `register`, `profile`, `p`, `status`, `progress`, `pr`, `profilecard`, `pc`, `pcc`, `rank`, `leaderboard`, `posts`, `projects`, `dm`, `settings`, `ping`, `invite`, `setchannel`, `clearchannel`, `setrole`, `setemoji`, `serversettings`), strip prefix and route to `commands.handle_command`.
- New commands:
  - `portfolio [member] [format]` / `/portfolio`
  - `roles` / `/roles` (shows server rank tiers, Monarch role, options, and caller's rank progress)
  - `setuproles` / `/setup_roles` (Admin: creates/verifies `Monarch` + 3 rank roles)
  - `roleoptions <enable|disable|mode verified|mode all|stack on|stack off|sync>` / `/role_options` (Admin)
  - `setrankrole <rising|skilled|elite> [@role] [#HEX] [threshold]` / `/set_rank_role` (Admin)
  - `setprefix <prefix>` / `/set_prefix` (Admin)

## Specification

### Inputs
| Input | Type | Required | Constraints | Default |
|---|---|---|---|---|
| Rank tier key | string | Yes (for config) | `rising`, `skilled`, `elite` | — |
| Rank threshold | integer | No | `>= 1` | `10`, `20`, `30` |
| Role hex color | string | No | `#RRGGBB` or preset | `#22C55E`, `#3B82F6`, `#A855F7`, `#F59E0B` (Monarch) |
| Prefix | string | No | 1–5 non-whitespace chars | `!` |
| Portfolio target / format | member / string | No | `pdf`, `md`, `txt` | self / `pdf` |

### Outputs
| Case | Result | Shape |
|---|---|---|
| Rank climbed (not muted) | Role assigned + Embedded congrats + PNG certificate | `discord.Embed` + `wall_of_monarch.png` |
| Rank climbed (muted) | Role assigned + DB recorded, no notification sent | Silent |
| Non-Monarch reacts tick | Verification ignored | `False` |
| Monarch reacts tick | `verified = 1`, `✅` added, rank synced | Reply (unless muted) + rank climb check |
| `portfolio` (registered) | Downloadable document with all projects & descriptions | `discord.File` (`portfolio_<UID>.pdf`) |
| `portfolio` (no projects) | Friendly message or empty-state document note | Text reply |

### Edge cases
| Case | Input | Expected behaviour |
|---|---|---|
| Bot lacks `Manage Roles` or role hierarchy too low | `guild.create_role` / `member.add_roles` raises `Forbidden` | Catch `HTTPException`/`Forbidden`, log warning, return human-readable warning without failing post/verification |
| User already awarded `rising` | Second verification at 11 projects | Role checked/ensured, NO duplicate congratulation embed or certificate |
| User jumps multiple thresholds on bulk/sync | Sync at 25 projects with no prior roles | Assigns highest rank (`Skilled Builder`), records `rising` + `skilled`, awards highest achieved rank notification once |
| Unicode/emojis in project description | `"Built 🚀 AI app — v2"` in PDF portfolio | Sanitizes/transliterates safely so `fpdf2` never raises encoding error |
| User has nickname set | `nickname = "Ace"` | Congratulations embed, Wall of Monarch certificate, and Portfolio header all display `"Ace"` |
| User muted notifications | `updates_muted = 1` | No post-tracked message, no verification message, no rank-climb embed/certificate sent |
| Bare `!` or `"!wow!"` in chat | `"!wow that is cool"` | Ignored by prefix dispatcher (only known command words trigger prefix routing) |

### Acceptance criteria
- [ ] `db.py` persists `prefix`, rank options, custom rank tiers (`Rising Builder` 10 `#22C55E`, `Skilled Builder` 20 `#3B82F6`, `Elite Builder` 30 `#A855F7`), awarded ranks, and returns full uncapped project lists.
- [ ] `roles.ensure_monarch_role` finds or creates `Monarch` (`#F59E0B`) and binds `verify_role_id`.
- [ ] `tracker.is_authorized_verifier` rejects server Administrators without the `Monarch`/configured verifier role and accepts holders of `Monarch`/configured verifier role.
- [ ] `roles.sync_member_rank` creates/assigns colored rank roles at 10/20/30 projects, replaces lower rank roles by default (or stacks if configured), and triggers once per unlocked rank.
- [ ] `certificate.render_wall_of_monarch_certificate` returns a valid PNG containing `"THE WALL OF MONARCH"`, user nickname/display name, Unique ID, rank name, and project count; `build_rank_climb_embed` produces a colored `discord.Embed` referencing the attachment.
- [ ] `updates_muted=1` suppresses automatic post-tracked, verification, and rank-climb/certificate notifications while keeping verification and role assignment working.
- [ ] `portfolio` produces a valid `.pdf` (and `.md`/`.txt`) document containing all user projects and full descriptions, using nickname when set.
- [ ] Prefix commands (`!portfolio`, `!mute`, `!nickname`, `!roles`, etc.) route through `dc.py` -> `commands.py` without breaking `@bot` mentions or `/` slash commands.

### Out of scope
- GitHub/GitLab API syncing in `ghub.py`/`glab.py`.
- Slash/UI interactive paginator for the portfolio document (handled by the downloadable document file itself).

## Decisions
- **Provisional — Count Mode default (`verified`):** Rank milestones (10/20/30) default to counting **Monarch-verified** posts (`verified = 1`) so unverified submissions cannot bypass Monarch approval to unlock `Elite Builder` & certificates; admins can toggle to `all` via `/role_options` / `!roleoptions mode all`.
- **Provisional — Role Stacking (`stack_roles = False`):** Climbing from `Rising Builder` -> `Skilled Builder` -> `Elite Builder` replaces the lower rank role by default so Discord shows the member's highest rank color cleanly; admins can toggle `stack on` via `/role_options`.
- **Provisional — Default Prefix (`!`):** Standard `!` prefix added per guild (customizable via `/set_prefix` / `!setprefix`), matching the author's convention in sibling Discord bots while avoiding false triggers on casual `!` chat messages.
- **Provisional — Portfolio Document Format (`.pdf`):** Uses `fpdf2` (installed in environment, added to `requirements.txt`) to generate a clean `.pdf` portfolio by default, with optional `md` / `txt` format selection and graceful fallback to `.md` if `fpdf2` is unavailable.
- **Provisional — Default Colors:** `Monarch` `#F59E0B`, `Rising Builder` `#22C55E`, `Skilled Builder` `#3B82F6`, `Elite Builder` `#A855F7` (all customizable via `/set_rank_role` / `/set_role`).
- **Builder-check calls (agent's call):**
  - When a user verifies via `handle_raw_reaction_add`, if `guild_id` on legacy `posts` is empty, count across `(guild_id = ? OR guild_id = '')` or user's guild posts consistently so legacy `data.db` posts aren't lost if needed (Wait: filtering `guild_id = ?` when `guild_id` is non-empty, and in `portfolio` showing all projects the user built regardless of guild — or scoped? Wait: user asked for *"all the project user build adn with description"* — returning all user's projects via `get_all_user_posts(discord_id)` guarantees none are omitted).
  - Use `verify_role_id` in `guild_settings` as the Monarch/verifier role pointer so existing `/set_role` and `/server_settings` continue working seamlessly without duplicate columns.

## Sources
- Local dependency check (2026-12-24): Python `3.13.14`, `discord.py` `2.7.1`, `Pillow` `12.3.0`, `fpdf2` `2.8.8`, `pytest` `9.1.1`, `ruff` `0.15.21`.
- `discord.py` `2.7.1` inspected signatures (2026-12-24): `Guild.create_role`, `Role.edit`, `Member.add_roles`, `Member.remove_roles`, `discord.Embed`, `discord.Permissions` bitmask `275146460224`.
- Internal codebase precedents: `plugin/db.py`, `plugin/tracker.py`, `plugin/card.py`, `plugin/msg.py`, `plugin/dm.py`, `plugin/commands.py`, `plugin/slash.py`, `plugin/dc.py`.
