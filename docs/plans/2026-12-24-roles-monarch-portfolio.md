# Higharch Bot: Rank Roles, Monarch Verification, Wall of Monarch Certificate & Portfolio Implementation Plan

> For the executing agent: use godmode:inline-execution or godmode:delegated-execution
> to run this plan task by task. Steps use checkboxes for tracking.

**Goal:** Add configurable colored rank roles (`Rising Builder` 10, `Skilled Builder` 20, `Elite Builder` 30), strict `Monarch` tick verification, embedded rank-climb congratulations with **"The Wall of Monarch"** PNG certificates, full notification muting & nickname support, prefix command routing, and the `portfolio` document command.
**Design:** `docs/plans/2026-12-24-roles-monarch-portfolio-design.md`
**Architecture:** Extend `higharch-bot`'s `plugin/*.py` architecture using SQLite storage (`plugin/db.py`), dedicated plugins for role sync (`plugin/roles.py`), certificate rendering (`plugin/certificate.py`), and portfolio generation (`plugin/portfolio.py`), wired through `tracker.py`, `dm.py`, `msg.py`, `dc.py`, `commands.py`, and `slash.py`.
**Stack:** Python 3.13.14, `discord.py` 2.7.1, `Pillow` 12.3.0, `aiohttp` 3.14.3, `fpdf2` 2.8.8, `pytest` 9.1.1, `ruff` 0.15.21.

## Global Constraints
- Follow `higharch-bot` `plugin/*.py` conventions: sibling imports via `_utils.optional_import`, `run(logger=None)` entry points, `DB_PATH`-overridable SQLite access in `plugin/db.py`, zero changes to unrelated comments/docstrings.
- Strict `test-first`: every production behaviour has a failing test watched fail before production code is written.
- Tests must isolate SQLite (`monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")`) and never touch real `data.db` or network Discord APIs.
- Preserve existing `@bot` mention and `/` slash workflows while adding prefix command routing.

## Review Focus
1. Guild Administrator without `Monarch` role reacts with a tick -> pinned to Task 2 (`tests/test_roles_and_monarch.py`).
2. `guild.create_role` / `member.add_roles` raises `discord.Forbidden` (missing `Manage Roles` or role hierarchy) -> pinned to Task 2 (`tests/test_roles_and_monarch.py`).
3. Member already awarded `Rising Builder` gets an 11th project verified -> no duplicate certificate/embed; pinned to Task 2 & Task 3.
4. User with `updates_muted = 1` receives post tracking, verification, and rank climb -> all automatic notifications suppressed while state & roles update; pinned to Task 3 (`tests/test_certificate_and_notifications.py`).
5. Project descriptions/nicknames with emojis/Unicode characters exported via `portfolio` PDF -> renders cleanly without `fpdf2` encoding crashes; pinned to Task 4 (`tests/test_portfolio.py`).

## Sources
- Local check (2026-12-24): `discord.py 2.7.1`, `Pillow 12.3.0`, `fpdf2 2.8.8`, `pytest 9.1.1`, `ruff 0.15.21`.
- `discord.py 2.7.1` signatures: `Guild.create_role`, `Role.edit`, `Member.add_roles`, `Member.remove_roles`, `discord.Embed`, permissions bitmask `275146460224`.

## File Map
| File | Action | Responsibility |
|---|---|---|
| `plugin/db.py` | Modify | Add guild prefix & rank config columns, `guild_rank_roles` & `user_awarded_ranks` tables, uncapped user posts & project count helpers |
| `plugin/roles.py` | Create | `Monarch` + rank role creation/resolution, rank sync engine, and options formatting |
| `plugin/tracker.py` | Modify | Strict Monarch-only verifier check, mute-aware verification notifications, rank sync trigger on post/verify |
| `plugin/certificate.py` | Create | Pillow PNG **"The Wall of Monarch"** certificate renderer and rank-climb embed builder |
| `plugin/dm.py` | Modify | Accept optional `embed` and `file` in `send_dm` |
| `plugin/msg.py` | Modify | Support `embed` + `file_factory` in `send_update` and mute-aware notification delivery |
| `plugin/portfolio.py` | Create | Build `.pdf` / `.md` / `.txt` portfolio documents listing all user projects and descriptions |
| `plugin/dc.py` | Modify | Dispatch prefix commands (`!` / guild prefix) and ensure guild `Monarch` + rank roles on ready/join |
| `plugin/commands.py` | Modify | Route `portfolio`, `roles`, `setup_roles`, `role_options`, `set_rank_role`, `set_prefix`; update help & invite URL (`275146460224`) |
| `plugin/slash.py` | Modify | Register `/portfolio`, `/roles`, `/setup_roles`, `/role_options`, `/set_rank_role`, `/set_prefix` |
| `requirements.txt` | Modify | Add `fpdf2>=2.8.0` |
| `README.md` | Modify | Document prefix commands, Monarch role, rank roles & options, Wall of Monarch certificates, and `/portfolio` |
| `tests/*.py` | Create | Isolated unit/integration test suite across all 5 tasks |

---

### Task 1: Database Schema & Helpers for Prefix, Rank Tiers, Project Counts, and Uncapped Posts

**Files:**
- Modify: `plugin/db.py`
- Test: `tests/test_db_ranks.py`

**Covers:** Acceptance criterion 1 (DB schema, defaults, uncapped posts, project counting, awarded rank tracking).

**Interfaces:**
- Produces in `plugin/db.py`:
  - `DEFAULT_RANK_TIERS: tuple[tuple[str, str, str, int], ...]` (`rising`/`Rising Builder`/`#22C55E`/`10`, `skilled`/`Skilled Builder`/`#3B82F6`/`20`, `elite`/`Elite Builder`/`#A855F7`/`30`)
  - `set_guild_prefix(guild_id: str, prefix: str) -> None`
  - `set_guild_rank_options(guild_id: str, enabled: bool | None = None, count_mode: str | None = None, stack_roles: bool | None = None) -> None`
  - `get_rank_tiers(guild_id: str) -> list[dict]`
  - `upsert_rank_tier(guild_id: str, rank_key: str, role_name: str | None = None, role_id: str | None = None, color_hex: str | None = None, threshold: int | None = None) -> dict`
  - `get_user_project_count(discord_id: str, guild_id: str | None = None, verified_only: bool = True) -> int`
  - `get_all_user_posts(discord_id: str, guild_id: str | None = None) -> list[dict]`
  - `get_awarded_rank_keys(guild_id: str, discord_id: str) -> set[str]`
  - `record_awarded_rank(guild_id: str, discord_id: str, rank_key: str, project_count: int) -> bool`

- [ ] **Step 1: Write failing tests in `tests/test_db_ranks.py`**
  Test `init_db`, `get_guild_settings` defaults (`prefix='!'`, `rank_roles_enabled=1`, `rank_count_mode='verified'`, `rank_stack_roles=0`), `get_rank_tiers` default 3 tiers (10/20/30), `upsert_rank_tier`, `get_user_project_count` (verified vs all), `get_all_user_posts` returning >5 rows, and idempotent `record_awarded_rank`.
- [ ] **Step 2: Run test and confirm it fails**
  Run: `pytest tests/test_db_ranks.py`
  Expected: FAIL (`AttributeError` / missing functions in `db`).
- [ ] **Step 3: Implement schema migrations and helpers in `plugin/db.py`**
  Add `_GUILD_MIGRATIONS`, `guild_rank_roles` table, `user_awarded_ranks` table, and all produced helper functions.
- [ ] **Step 4: Run test and confirm it passes**
  Run: `pytest tests/test_db_ranks.py`
  Expected: PASS (all tests green).
- [ ] **Step 5: Commit**
  ```bash
  git add plugin/db.py tests/test_db_ranks.py
  git commit -m "Add DB tables and helpers for rank tiers, options, prefix, and uncapped posts"
  ```

---

### Task 2: Role Manager, Monarch Creation & Strict Tick Verification

**Files:**
- Create: `plugin/roles.py`
- Modify: `plugin/tracker.py`
- Test: `tests/test_roles_and_monarch.py`

**Covers:** Acceptance criteria 2, 3, and 4 (`Monarch` role creation, strict non-admin-bypass verification, rank role creation & sync at 10/20/30, permission error resilience).

**Interfaces:**
- Consumes: `db.get_guild_settings`, `db.set_guild_verify_role`, `db.get_rank_tiers`, `db.upsert_rank_tier`, `db.get_user_project_count`, `db.get_awarded_rank_keys`, `db.record_awarded_rank` from Task 1 (`plugin/db.py`).
- Produces in `plugin/roles.py`:
  - `MONARCH_ROLE_NAME = "Monarch"`, `MONARCH_COLOR_HEX = "#F59E0B"`
  - `RankSyncResult` dataclass (`newly_awarded: list[dict]`, `current_tier: dict | None`, `next_tier: dict | None`, `project_count: int`, `assigned_role: object | None`, `warning: str | None`)
  - `async ensure_monarch_role(guild, logger=None) -> tuple[object | None, str | None]`
  - `async ensure_rank_roles(guild, logger=None) -> tuple[dict[str, object], list[str]]`
  - `async sync_member_rank(guild, member, user_record: dict, logger=None) -> RankSyncResult`
  - `build_roles_embed(guild, member=None) -> discord.Embed`
- Modifies in `plugin/tracker.py`:
  - `is_authorized_verifier(member, guild_cfg: dict) -> bool` (strict Monarch/configured role only — NO `administrator` bypass)
  - `resolve_verifier_mention(guild) -> str` (mentions `Monarch` / configured role)
  - `handle_raw_reaction_add` calls `roles.ensure_monarch_role` if needed, enforces `is_authorized_verifier`, triggers `roles.sync_member_rank` on verification.
  - `process_submission` triggers `roles.sync_member_rank` when `rank_count_mode == 'all'`.

- [ ] **Step 1: Write failing tests in `tests/test_roles_and_monarch.py`**
  Test:
  1. `ensure_monarch_role` creates `"Monarch"` with `#F59E0B` and persists `verify_role_id`, or reuses existing `"Monarch"` case-insensitively.
  2. `is_authorized_verifier` returns `False` for an `Administrator` who lacks `"Monarch"` role and `True` for a member holding `"Monarch"`.
  3. `sync_member_rank` awards `Rising Builder` at 10 verified projects, replaces `Rising Builder` with `Skilled Builder` at 20, replaces with `Elite Builder` at 30, and stacks when `rank_stack_roles=True`.
  4. Re-running `sync_member_rank` at 11 projects returns `newly_awarded == []` (no duplicate unlock).
  5. `discord.Forbidden` during role creation/assignment is caught gracefully, returning warning string without raising.
  6. `handle_raw_reaction_add` rejects non-Monarch admin and verifies + triggers rank sync for Monarch.
- [ ] **Step 2: Run test and confirm it fails**
  Run: `pytest tests/test_roles_and_monarch.py`
  Expected: FAIL (`ModuleNotFoundError: No module named 'roles'` and `is_authorized_verifier` allowing admin).
- [ ] **Step 3: Create `plugin/roles.py` and update `plugin/tracker.py`**
  Implement `roles.py` and integrate strict Monarch verification + rank sync trigger into `tracker.py`.
- [ ] **Step 4: Run tests and confirm all pass**
  Run: `pytest tests/test_db_ranks.py tests/test_roles_and_monarch.py`
  Expected: PASS.
- [ ] **Step 5: Commit**
  ```bash
  git add plugin/roles.py plugin/tracker.py tests/test_roles_and_monarch.py
  git commit -m "Add Monarch verifier role, strict verification, and colored rank role sync"
  ```

---

### Task 3: "The Wall of Monarch" Certificate Renderer, Embedded Rank-Climb Messages & Universal Mute

**Files:**
- Create: `plugin/certificate.py`
- Modify: `plugin/dm.py`
- Modify: `plugin/msg.py`
- Modify: `plugin/tracker.py`
- Test: `tests/test_certificate_and_notifications.py`

**Covers:** Acceptance criteria 5 and 6 (PNG `"THE WALL OF MONARCH"` certificate, embedded congratulations using nickname, DM/server routing with `embed` + `file_factory`, and universal `updates_muted` suppression).

**Interfaces:**
- Consumes: `db.get_display_name`, `db.get_user` (`plugin/db.py`), `RankSyncResult` (`plugin/roles.py`).
- Produces in `plugin/certificate.py`:
  - `render_wall_of_monarch_certificate(discord_user, user_record: dict, tier: dict, project_count: int, guild_name: str = "") -> io.BytesIO`
  - `build_rank_climb_embed(user_record: dict, tier: dict, role=None, project_count: int = 0, next_tier: dict | None = None) -> discord.Embed`
- Modifies in `plugin/dm.py` and `plugin/msg.py`:
  - `send_dm(discord_user, content=None, embed=None, file=None, logger=None) -> bool`
  - `send_update(user_record, message, content=None, embed=None, file_factory=None, logger=None, author=None, reply_fn=None) -> str`
- Modifies in `plugin/tracker.py`:
  - On `newly_awarded` rank climb, renders `"wall_of_monarch.png"`, builds rank-climb embed, and dispatches through `msg_mgr.send_update`.
  - When `author` has `updates_muted == 1`, suppresses verification reply notification to the user as well as post-tracked and rank-climb notifications.

- [ ] **Step 1: Write failing tests in `tests/test_certificate_and_notifications.py`**
  Test:
  1. `render_wall_of_monarch_certificate` returns valid PNG bytes (`PIL.Image.open` succeeds, dimensions `1000x600`), works without avatar network calls, and uses `nickname` when set.
  2. `build_rank_climb_embed` returns a `discord.Embed` colored with the rank color, containing nickname/display name, rank name, project count, and `attachment://wall_of_monarch.png`.
  3. `msg.send_update` sends `embed` + fresh `discord.File` via DM when `dm_mode=1`, falls back cleanly with a fresh `discord.File` if DM fails, and suppresses everything (`"muted"`) when `updates_muted=1`.
  4. `tracker.handle_raw_reaction_add` sends embedded congrats + `wall_of_monarch.png` when hitting rank 10 (not muted), and stays silent on notifications when `updates_muted=1`.
- [ ] **Step 2: Run test and confirm it fails**
  Run: `pytest tests/test_certificate_and_notifications.py`
  Expected: FAIL (`ModuleNotFoundError: No module named 'certificate'`).
- [ ] **Step 3: Implement `plugin/certificate.py` and update `plugin/dm.py`, `plugin/msg.py`, `plugin/tracker.py`**
  Implement PNG renderer, embed builder, `embed`/`file_factory` support in `dm.py`/`msg.py`, and rank-climb + mute dispatch in `tracker.py`.
- [ ] **Step 4: Run tests and confirm all pass**
  Run: `pytest tests/test_db_ranks.py tests/test_roles_and_monarch.py tests/test_certificate_and_notifications.py`
  Expected: PASS.
- [ ] **Step 5: Commit**
  ```bash
  git add plugin/certificate.py plugin/dm.py plugin/msg.py plugin/tracker.py tests/test_certificate_and_notifications.py
  git commit -m "Add Wall of Monarch certificate, rank-climb embeds, and mute-aware notifications"
  ```

---

### Task 4: Portfolio Document Command (`portfolio`)

**Files:**
- Create: `plugin/portfolio.py`
- Modify: `requirements.txt`
- Test: `tests/test_portfolio.py`

**Covers:** Acceptance criterion 7 (`portfolio` command produces `.pdf` / `.md` / `.txt` document containing user info using nickname and all projects with full descriptions, including safe Unicode handling).

**Interfaces:**
- Consumes: `db.get_user`, `db.get_all_user_posts`, `db.get_display_name`, `db.get_rank_tiers` (`plugin/db.py`).
- Produces in `plugin/portfolio.py`:
  - `build_portfolio_markdown(user_record: dict, posts: list[dict], rank_label: str = "Builder") -> str`
  - `build_portfolio_pdf(user_record: dict, posts: list[dict], rank_label: str = "Builder") -> io.BytesIO`
  - `build_portfolio_payload(target_id: str | int, guild_id: str | int | None = None, fmt: str = "pdf", bot_mention: str = "@bot", is_self: bool = True) -> tuple[str | None, str | None, io.BytesIO | None, str | None]`
  - `async handle_portfolio(message, target_member=None, fmt: str = "pdf", bot_mention: str = "@bot") -> None`

- [ ] **Step 1: Write failing tests in `tests/test_portfolio.py`**
  Test:
  1. Unregistered user gets clear registration message.
  2. Registered user with 0 projects gets friendly message.
  3. Registered user with 12 projects (exceeding old 5-row limit), custom `nickname`, and Unicode/emoji in descriptions generates valid `.pdf` bytes (`%PDF-`), valid `.md`, and `.txt` containing all 12 titles, full descriptions, and the user's nickname.
- [ ] **Step 2: Run test and confirm it fails**
  Run: `pytest tests/test_portfolio.py`
  Expected: FAIL (`ModuleNotFoundError: No module named 'portfolio'`).
- [ ] **Step 3: Create `plugin/portfolio.py` and add `fpdf2>=2.8.0` to `requirements.txt`**
  Implement `portfolio.py` with safe text normalization for built-in PDF fonts and `.md`/`.txt` support.
- [ ] **Step 4: Run tests and confirm all pass**
  Run: `pytest tests/test_portfolio.py`
  Expected: PASS.
- [ ] **Step 5: Commit**
  ```bash
  git add plugin/portfolio.py requirements.txt tests/test_portfolio.py
  git commit -m "Add portfolio document generator for all built projects"
  ```

---

### Task 5: Prefix Routing, Role Options Commands, Invite Permissions, Lifecycle & Docs

**Files:**
- Modify: `plugin/dc.py`
- Modify: `plugin/commands.py`
- Modify: `plugin/slash.py`
- Modify: `README.md`
- Test: `tests/test_prefix_and_commands.py`

**Covers:** Acceptance criterion 8 (prefix command routing in `dc.py` + `commands.py`, role options & portfolio commands in `commands.py` & `slash.py`, `Monarch`/rank role auto-setup in `dc.py`, updated invite URL `275146460224`, updated help & README).

**Interfaces:**
- Consumes: `roles`, `portfolio`, `db`, `msg` plugins.
- Modifies `plugin/commands.py`:
  - `extract_prefix_command(content: str, prefix: str) -> str | None`
  - `build_invite_url()` uses `permissions=275146460224`
  - Routes `portfolio`, `roles`, `setuproles`, `roleoptions`, `setrankrole`, `setprefix`
  - Updates `build_help_pages` & `build_server_settings_text` (shows `Prefix`, `Monarch / Verifier Role`, `Rank Roles` status)
- Modifies `plugin/dc.py`:
  - Dispatches prefix commands via `commands.extract_prefix_command`
  - Calls `roles.ensure_monarch_role` + `roles.ensure_rank_roles` on `on_ready` and `on_guild_join`
- Modifies `plugin/slash.py`:
  - Adds `/portfolio`, `/roles`, `/setup_roles`, `/role_options`, `/set_rank_role`, `/set_prefix`

- [ ] **Step 1: Write failing tests in `tests/test_prefix_and_commands.py`**
  Test:
  1. `extract_prefix_command("!portfolio", "!")` -> `"portfolio"`; `"!mute"` -> `"mute"`; `"!nickname Ace"` -> `"nickname Ace"`; `"!wow cool"` -> `None`; custom prefix `"?>portfolio"` with `prefix="?>"` -> `"portfolio"`.
  2. `_dispatch_message` in `dc.py` routes `!portfolio`, `!mute`, and `!nickname Ace` without requiring `@bot` mention, while still skipping when `register.is_registering` is True and still tracking `HA-XXXX` posts.
  3. `handle_command` handles `portfolio`, `roles`, `setuproles`, `roleoptions`, `setrankrole`, and `setprefix` (checking admin guard on admin commands).
  4. `build_invite_url()` includes `permissions=275146460224` (`manage_roles` + `add_reactions`).
  5. `setup_slash_commands` registers `portfolio`, `roles`, `setup_roles`, `role_options`, `set_rank_role`, `set_prefix`.
- [ ] **Step 2: Run test and confirm it fails**
  Run: `pytest tests/test_prefix_and_commands.py`
  Expected: FAIL (`AttributeError: module 'commands' has no attribute 'extract_prefix_command'`).
- [ ] **Step 3: Implement updates in `plugin/commands.py`, `plugin/dc.py`, `plugin/slash.py`, and `README.md`**
- [ ] **Step 4: Run full test suite & linter**
  Run: `pytest -v` and `ruff check .`
  Expected: All tests PASS, `ruff check .` exits `0`.
- [ ] **Step 5: Commit**
  ```bash
  git add plugin/commands.py plugin/dc.py plugin/slash.py README.md tests/test_prefix_and_commands.py
  git commit -m "Add prefix routing, role option commands, portfolio slash/prefix, and docs"
  ```
