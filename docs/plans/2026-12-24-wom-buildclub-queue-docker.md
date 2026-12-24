# Wave 2 Implementation Plan: WOM Channel, Surpass Points, Build Club ID, Async Queue & Docker

> For the executing agent: use godmode:inline-execution, strict test-first order.

**Goal:** Add `wom` channel ranking/join embeds with surpass XP, `buildclubid` linking copied from `arch2-discord-bot`, fast async queue + CPU executor + SQLite WAL, terminal invite link printing everywhere, and `Dockerfile`/PaaS support.
**Design:** `docs/plans/2026-12-24-wom-buildclub-queue-docker-design.md`

### Task 6: SQLite WAL Concurrency, `wom_channel_id`, `add_user_xp`, Ranked Snapshot & `build_club_links`
- Modify: `plugin/db.py`
- Test: `tests/test_db_wom_buildclub.py`
- [ ] Step 1: Write failing tests for WAL pragma, `HIGHARCH_DB_PATH`, `wom_channel_id`, `add_user_xp`, `get_all_ranked_users`, and `build_club_links` uniqueness/unlink.
- [ ] Step 2: Run `pytest tests/test_db_wom_buildclub.py` (expect FAIL).
- [ ] Step 3: Implement DB migrations, lock, WAL pragmas, and helpers in `plugin/db.py`.
- [ ] Step 4: Run `pytest tests/test_db_wom_buildclub.py` (expect PASS).
- [ ] Step 5: Commit.

### Task 7: Async Keyed Worker Queue & Thread-Pool Executor
- Create: `plugin/taskq.py`
- Modify: `plugin/card.py`, `plugin/portfolio.py`
- Test: `tests/test_taskq.py`
- [ ] Step 1: Write failing tests verifying `enqueue_keyed` serializes same-key tasks, runs distinct-key tasks concurrently, and `run_cpu` offloads blocking work off the event loop.
- [ ] Step 2: Run `pytest tests/test_taskq.py` (expect FAIL).
- [ ] Step 3: Implement `plugin/taskq.py` and wire `run_cpu` into `card.render_profile_card` and `portfolio.handle_portfolio`.
- [ ] Step 4: Run `pytest tests/test_taskq.py` (expect PASS).
- [ ] Step 5: Commit.

### Task 8: Wall of Monarch (`wom`) Surpass Ranking, Bonus XP & Join List Embeds
- Create: `plugin/wom.py`
- Modify: `plugin/tracker.py`, `plugin/register.py`, `plugin/dc.py`
- Test: `tests/test_wom.py`
- [ ] Step 1: Write failing tests for surpass detection, bonus XP award (`5 * surpassed_count`), embedded WOM leaderboard post, embedded member-join & registration roster post, and queued execution.
- [ ] Step 2: Run `pytest tests/test_wom.py` (expect FAIL).
- [ ] Step 3: Implement `plugin/wom.py` and integrate into `tracker.py`, `register.py`, and `dc.py` (including `on_member_join` and independent `members`/`message_content` intent fallback).
- [ ] Step 4: Run `pytest tests/test_wom.py` (expect PASS).
- [ ] Step 5: Commit.

### Task 9: Build Club ID (`buildclubid`/`buildclub`), `wom` Command & Profile/Portfolio Wiring
- Create: `plugin/buildclub.py`
- Modify: `plugin/commands.py`, `plugin/slash.py`, `plugin/profile.py`, `plugin/portfolio.py`
- Test: `tests/test_wom_and_buildclub.py`
- [ ] Step 1: Write failing tests for `!wom <id|#channel|clear>`, `/wom`, `!buildclubid <id|clear>`, `/buildclubid`, `!buildclub link|unlink|links`, and Build Club ID appearing in `profile`, `portfolio`, and `wom` embeds.
- [ ] Step 2: Run `pytest tests/test_wom_and_buildclub.py` (expect FAIL).
- [ ] Step 3: Implement `plugin/buildclub.py` and wire into `commands.py`, `slash.py`, `profile.py`, and `portfolio.py`.
- [ ] Step 4: Run `pytest tests/test_wom_and_buildclub.py` (expect PASS).
- [ ] Step 5: Commit.

### Task 10: Terminal Invite Link Everywhere, Cred Client ID Derivation, Render Port, Dockerfile & Docs
- Modify: `cred.py`, `main.py`, `plugin/dc.py`, `plugin/commands.py`, `README.md`
- Create: `Dockerfile`, `.dockerignore`
- Test: `tests/test_startup_and_docker.py`
- [ ] Step 1: Write failing tests for `cred.get_client_id()` token base64 fallback, `commands.build_invite_url()`, `main.log_invite_url()` terminal output, `PORT` healthcheck helper, and `Dockerfile` validity checks.
- [ ] Step 2: Run `pytest tests/test_startup_and_docker.py` (expect FAIL).
- [ ] Step 3: Implement `cred.py`, `main.py`, `dc.py`, `Dockerfile`, `.dockerignore`, and `README.md`.
- [ ] Step 4: Run full `pytest -v` and `ruff check .` (expect all PASS, exit 0).
- [ ] Step 5: Commit.
