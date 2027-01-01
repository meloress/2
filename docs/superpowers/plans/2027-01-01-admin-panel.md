# Admin panel (noldan) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the admin panel's frontend from zero and extend its backend (permissions, payments, insights, broadcast scheduling/recall, temporary bans) without losing any existing function.

**Architecture:** Same process, same aiohttp app and login. `panel.py` keeps HTTP + auth; broadcast logic moves to `broadcast.py` (shared with the bot's `/broadcast`); read-only panel queries live in `panel_stats.py`. Frontend = ES modules in `panel_static/panel/`, no build step.

**Tech Stack:** Python 3.12, aiohttp, aiogram 3.34, SQLAlchemy 2 async (SQLite / Postgres), vanilla JS/CSS.

**Spec:** `docs/superpowers/specs/2027-01-01-admin-panel-design.md`

## Global Constraints
- UI texts and code comments in Uzbek (Latin). No new dependencies.
- CSP: `script-src 'self'; style-src 'self'; font-src 'self'`; no `innerHTML`, no inline `<script>`/`style=""`.
- DB: only additive changes through `db.COLUMNS` / `create_all`. Money only through single atomic `UPDATE … WHERE`.
- Permission keys: `ban, games, groups, balance, messages, payments, shop`; presets as in the spec. Existing moderator/viewer rights unchanged.
- Every mutating endpoint: permission check → validation → action → `audit()`.
- `/gift`, `/api/gift` and `GIFT_CSP` keep working. Panel entry (blue menu button, `/panel`) unchanged.
- Never run repo code with the real `.env`: override `BOT_TOKEN`, `ADMIN_IDS`, `DATABASE_URL`. No push, no deploy.
- Lists are paged by 20 (log too), times shown in Asia/Tashkent.

## Review Focus
- An admin opens the panel after being removed or demoted → 401/403 and a clear message, never a half-empty page (Task 1 matrix test).
- The same receipt decided in the bot and in the panel at once → one decision, one credit, second gets "allaqachon" (Task 4 test).
- A broadcast interrupted by a redeploy and resumed → nobody gets it twice, counters stay right (Task 5 test).
- Names with HTML, RTL, 128 characters or only emoji in lists, titles and dialogs → plain text, no horizontal scroll (Task 9 screenshot check with hostile demo names).
- Old database opened by the new code, then by the old code again → nothing lost, old panel still works (Task 2 migration test, SQLite and Postgres).

---

### Task 1: Permissions
**Files:** `db.py` (`PanelAdmin.perms`, `ROLES_PANEL`, `panel_access`), `panel.py`; test `tests/test_panel.py`.
**Interfaces — produces:** `panel.PERMS: tuple[str, ...]`, `panel.PRESETS: dict[str, frozenset]`; `db.panel_access(uid) -> tuple[str, list | None] | None`; `need(req, perm)` where `perm` is a key of `PERMS` or `"owner"`; `req["perms"]: frozenset`; `/api/me` returns `perms`; `POST /api/admins {who, role, perms?}`.
- [ ] Test: matrix of every `/api/` route × every role × expected 403/not 403 (built from `make_app().router`, so a new route without a rule fails the test).
- [ ] Test: custom perms override the preset; equal to the preset is stored as NULL; unknown key → 400; manager cannot change own balance/item/Pro (403), owner can.
- [ ] Implement; run; commit.

### Task 2: Schema, temporary ban, balance fix
**Files:** `db.py`, `panel.py`, `handlers.py` (log of `/ban /unban /give /backup /cheklar /kick /testgame /giftdemo`); tests `tests/test_panel.py`, `tests/test_migrate.py`.
**Produces:** columns `users.ban_until`, `panel_admins.perms`, `broadcasts.media`, `broadcasts.send_at`, `broadcasts.recalled`; table `broadcast_msgs`; `db.set_banned(uid, banned, until=None) -> bool`; `db.unban_expired() -> list[int]`; `db.change_balance` allows any positive `delta`.
- [ ] Test: balance −369, +100 → −269; −1 from −269 refused.
- [ ] Test: `{"banned": true, "days": 1}` sets `ban_until`; after it passes `unban_expired()` opens it once and logs with `admin_id=0`; permanent ban stays.
- [ ] Test: a database created by the old schema (tables without the new columns) gets them from `db.init()`, rows intact; the old `main` code reads the migrated file.
- [ ] Implement; run; commit.

### Task 3: Log filters, unified search, paged history
**Files:** `panel_stats.py` (create), `panel.py`; tests `tests/test_panel.py`.
**Produces:** `GET /api/log?page&admin&action&target&from&to` → items with `target_name`; `GET /api/search?q` → `{users, groups, payments}`; `GET /api/users/{uid}/games?page`, `/transfers?page`; `GET /api/groups/{chat}/games?page`, `/players?page`; `GET /api/suspicious?days`.
- [ ] Tests: each filter alone and combined, bad dates → 400; search finds a user, a group and TOP-N (payments only with the key); page beyond the end → empty list, right total; suspicious: 4 accounts → 1 recipient is flagged, two friends are not.
- [ ] Implement; run; commit.

### Task 4: Payments
**Files:** `handlers.py` (`decide_order(bot, oid, admin_id, admin_name, why) -> str | None`), `panel_stats.py`, `panel.py`; tests `tests/test_panel.py`, existing card tests stay green.
**Produces:** `GET /api/payments?kind=wait|all|approved|rejected|stars&page&user`, `GET /api/payments/{oid}/check` (image bytes), `POST /api/payments/{oid}/check` (bot sends it to me), `POST /api/payments/{oid} {decision: "1"|"n"|"s"|"c"}`, `GET /api/income`.
- [ ] Tests: approve credits once and logs; second press → 400 «allaqachon»; missing recipient → 400 and the order stays `paid`; cashier cannot approve an order he paid for or receives; non-image receipt → 415; income sums so'm and Stars separately and skips gifts/admin grants.
- [ ] Implement; run; commit.

### Task 5: Broadcast module
**Files:** `broadcast.py` (create, code moved from `panel.py`), `panel.py`, `handlers.py` (`/broadcast` preview), `__main__.py` (tick loop); tests `tests/test_broadcast.py`.
**Produces:** `broadcast.validate(text, photo, buttons) -> (text, buttons)`, `broadcast.launch(bot, admin, audience, text, buttons, media, send_at=None) -> int`, `broadcast.resume(bid)`, `broadcast.recall(bid)`, `broadcast.cancel(bid)`, `broadcast.tick(bot)`, `broadcast.loop(bot)`; `POST /api/broadcast` also takes `audience=<chat id>` and `send_at` (Tashkent, `YYYY-MM-DDTHH:MM`); `POST /api/broadcast/{bid}/cancel|resume|recall`; `GET /api/broadcast?page`.
- [ ] Tests: schedule in the past → 400, due one runs from `tick`, more than 1 h late → `interrupted`; resume skips everyone already reached (also blocked ones) and counters add up; recall deletes only messages younger than 48 h and is refused later; single message to a user/group lands in history; bot `/broadcast` sends nothing before «✅ Yuborish».
- [ ] Implement; run; commit.

### Task 6: Dashboard, attention, insights, live games with Sirli so'z, full group settings, backup page
**Files:** `panel.py`, `panel_stats.py`, `db.py`; tests `tests/test_panel.py`.
**Produces:** `/api/dashboard` adds `attention`, `croc`, `playing_groups`; `/api/insights?period`; `live_games()` adds `kind` and `left` (seconds) and croc rounds (no word); `GET /api/games/{chat}`; stop works for croc rounds; settings endpoint takes all 20 keys; `GET/POST /api/backup`.
- [ ] Tests: role win % on a hand-made set of games (mode games and `/testgame` excluded); hours in Tashkent time; every settings key accepted/rejected at its limits, `game_mode` refused while a game runs, `moderation.forget` called; croc round visible without its word and stoppable; attention items appear and disappear.
- [ ] Implement; run; commit.

### Task 7: Assets
**Files:** `panel_static/panel/` — `art/*.webp` (30 role portraits 104 px, 9 band figures ≤ 400 px high), `fonts/*.woff2` + licences; `panel.py` (CSP, `no-cache` for panel files).
- [ ] Test: every `ROLES` code has its portrait; CSP has no Google hosts; `/gift` headers unchanged in meaning.
- [ ] Build; commit.

### Task 8: Frontend core
**Files:** `panel_static/index.html`, `app.css`, `app.js`, `panel/core.js`, `panel/ui.js`, `panel/charts.js`.
**Produces:** `h, api, state, can, fmt…` (core), `page, tabs, list, pager, field, confirm, toast, sheet, seats…` (ui), `columns, bars` (charts). Router: hash routes, in-app back stack, scroll restore, Telegram back button, themes.
- [ ] Shell, login, navigation, search; `node --check`; screenshots phone + desktop, both themes; commit.

### Task 9: Pages
**Files:** `panel/home.js`, `panel/people.js`, `panel/groups.js`, `panel/messages.js`, `panel/money.js`, `panel/system.js`.
- [ ] Every row of the spec's inventory and every new function, page by page; after each page screenshots at 390 px and 1280 px with the demo server (hostile names included), no console/CSP errors.
- [ ] Test: static checks (no `innerHTML`, no raw array append, every `/api/` path used in JS exists in the router and the other way round).
- [ ] Commit per page group.

### Task 10: Whole-suite run, Postgres check, docs
- [ ] `test_year_stats` fixed (games dated inside 2026).
- [ ] Full suite; migration on a temporary Postgres cluster; panel smoke test on Postgres.
- [ ] `CLAUDE.md` updated; fresh review of the whole branch; fixes; commit. No push.
