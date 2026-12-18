# "2026-yil siz bilan" Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Before the New Year box, `/gift` plays a stories-style recap of the user's 2026 in the bot.

**Architecture:** `db.year_stats(uid)` builds a plain dict from existing tables; `/api/gift` adds it as `year`
to status responses (`ready`/`taken`, and demo); `gift.js` renders the slides in a `#story` overlay, then hands over to the box.

**Tech Stack:** Python 3.12, SQLAlchemy 2 async, aiohttp; vanilla JS/CSS (CSP `script-src 'self'`, no inline styles).

**Spec:** `docs/superpowers/specs/2026-12-18-gift-year-story-design.md`

## Global Constraints
- Year window: `finished_at` in [2026-01-01 00:00, 2027-01-01 00:00) Asia/Tashkent; only `games.status == "finished"`; skip games with any `user_id >= runner.FAKE_BASE`.
- Slide texts exactly as in the spec; Uzbek month names `yanvar … dekabr`; numbers with a thin space thousands separator ("1 200").
- Untrusted names only via `textContent`; server passes them through `pro.short` with `emoji.USER` marks removed.
- Pictures only from `emojies/` keyed into `panel_static/gift/` (`p-r_tinch.webp`, `p-t_mafia|town|neutral.webp`).

## Review Focus
- User with 0 finished games → `{"games": 0}` and the 3-slide short story (test in Task 1).
- `/testgame` game with the owner in it → not counted (test in Task 1).
- A co-player or partner who renamed / has RTL or emoji name → shown plain, no marks (test in Task 1: no `\u2063` in output).
- Two pages opened at once / repeated status calls → cached, same result, no DB writes (Task 1 cache; Task 2 test calls twice).
- Short screens (360×640) → slide text never overlaps the progress bar or skip button (Task 3 screenshot check).

---

### Task 1: `db.year_stats`

**Files:** Modify `mafia_zone/db.py` (after `gift_status`); Test `tests/test_gift.py`

**Interfaces — Produces:** `async def year_stats(uid: int) -> dict` with keys
`games, wins, pct, better, minutes, role, role_n, roles, teams{mafia,town,neutral}, alive, days, group, group_n,
mate, mate_n, partner, place, rank, sent_d, sent_g, joined` ("12-noyabr"); `{"games": 0, "joined": ...}` when none.
In-memory cache `_YEAR[uid] = (time, dict)` TTL 600 s; `better` from a shared 600 s cache of all players' 2026 wins.

- [ ] Test `test_year_stats`: 3 real games in 2026 (one won, roles don/don/tinch, one alive) + one `/testgame` game + one 2025 game
  → `games == 3, wins == 1, role == "don", role_n == 2, roles == 2, teams["mafia"] == 2`, mate is the most frequent co-player,
  no `"\u2063"` in any string; a user with no games → `games == 0`.
- [ ] Implement, run `pytest tests/test_gift.py -q` → pass.

### Task 2: API + assets

**Files:** Modify `mafia_zone/panel.py` `api_gift`; add `panel_static/gift/p-r_tinch.webp`, `p-t_*.webp`; Test `tests/test_gift.py`

- [ ] Status response (no `open`) with status `ready`/`taken` includes `"year": await db.year_stats(uid)`; demo status too (owner's own stats).
- [ ] Extend the picture test: every `roles.ROLES` code has `gift/p-r_<code>.webp`, plus the three `p-t_*`.
- [ ] Generate the pictures with the scratchpad keying script; tests pass.

### Task 3: Story UI

**Files:** Modify `panel_static/gift.html` (`<section class="story" id="story" hidden>` with `#bars`, `#slide`, `#skip`),
`gift.css` (story styles + animations), `gift.js` (`story(year) -> Promise` resolved on finish/skip; `apply(j)` awaits it before showing the box).

- [ ] Slides built from `year` per spec, missing values skipped; 5 s auto-advance, tap right/left, skip button; count-up and `letters()` reused; team bars grow.
- [ ] `node --check`, screenshots at 390×780 and 360×640 for a few slides and the hand-over to the box.
- [ ] Update `CLAUDE.md` gift paragraph (one sentence).
