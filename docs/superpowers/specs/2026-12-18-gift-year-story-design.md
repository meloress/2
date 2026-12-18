# "2026-yil siz bilan" — sovg'a qutisidan oldingi shaxsiy hikoya

## Nima va nega
Owner's request 2026-12-18: the New Year mini app (`/gift`) first plays a short, animated, Instagram-stories-like
recap of the user's 2026 in the bot, then shows the existing gift box. Goal: make people feel good and seen
before they get the prize. Framing is "2026-yilda", not "3 oy" (owner's call).

## Approaches
- **A (picked): stats computed on demand in `/api/gift`** (status call, not `open`), cached in memory per user
  for 10 min; story rendered client-side in `gift.js`. Small, no new tables, data already in the DB.
- B: precompute every user's stats into a table at `GIFT_AT`. More moving parts, nothing gained at 1500 users.
- C: new action log (kills/checks/saves). Rejected: old games don't keep per-night actions (`Game.actions` is
  cleared each night), so it would only cover the last two weeks.

## Slides (owner-approved texts; a slide whose value is 0/missing is skipped)
1. «{ism}, 2026-yil siz uchun qanday o'tdi? Keling, eslaymiz…»
2. «Siz Admiral Mafia'ga {12-noyabr} kuni qo'shildingiz» (`users.created_at`, Tashkent)
3. «2026-yilda siz {N} ta o'yin o'ynadingiz» + «Shaharda jami {37 soat / 45 daqiqa} o'tkazdingiz»
4. «Shundan {W} tasida g'alaba qozondingiz — {P}%» + «Bu o'yinchilarning {X}% idan yaxshi natija!»
   (X = share of 2026 players with fewer wins; line shown only if X ≥ 10)
5. «Sizning rolingiz: {rol}, {k} marta» + «Jami {r} xil rolda o'ynadingiz» (role picture)
6. «Siz qaysi tarafdasiz?» — three growing bars Mafiya / Tinch aholi / Neytral (team pictures)
7. «{a} marta o'yin oxirigacha tirik qoldingiz» + «O'yinlarda jami {d} kun omon qoldingiz» (`Player.days` from state)
8. «Sevimli guruhingiz: {guruh}, {n} o'yin»
9. «Eng ko'p birga o'ynagan sherigingiz: {ism}, {n} o'yin»
10. «Parangiz: {ism} ❤️»
11. «Umumiy reytingda {o'rin}-o'rin» + «Unvoningiz: {unvon}» (`db.place`, `texts.rank`)
12. «Do'stlaringizga {1 200 💵 / 30 💎} sovg'a qildingiz» (transfers + giveaways sent in 2026)
13. «2026-yilda biz bilan bo'lganingiz uchun rahmat! Endi esa — sizning sovg'angiz…» → the box.
- 0 games: slide 1, «Siz hali birorta o'yin o'ynamadingiz. 2027-yilda shaharda kutamiz!», slide 13.

## Rules
- Counted: finished games (`games.status = finished`) with `finished_at` in 2026 Tashkent, `/testgame` games
  (any player uid ≥ `FAKE_BASE`) excluded; co-players exclude fake uids.
- Story shows only for status `ready` / `taken` (and demo); `none` / `wait` / `late` unchanged.
- Stories UX: progress bars on top, no auto-advance (changed 2026-12-18, owner: let people read it fully) — tap right = next, left = back, «O'tkazib yuborish».
  Music starts on the first tap (existing `kick`). Count-up numbers, letter-by-letter titles (existing helpers).
- Pictures only from the bot's own `emojies/` (keyed like `p-*.webp`): every role `p-r_<role>.webp`
  (adds the missing `p-r_tinch`), teams `p-t_mafia|town|neutral.webp`. No hand-made art.
- Names (group title, partner, co-player) are untrusted: `textContent` only; via `pro.short` with USER marks stripped.
- Demo (`/giftdemo`) shows the owner's real stats.
