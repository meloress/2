/* Foydalanuvchilar: ro'yxat, shubhali o'tkazmalar va odam sahifasi (umumiy, balans, buyum va Pro, o'yinlar, pul harakati, jurnal). */
import { S, ROLE, h, add, fill, api, can, fmt, pct, money, ago, date, stamp, query } from "./core.js";
import { page, sheet, rows, row, load, list, note, empty, avatar, who, person, tag, icon, facts, field, input, number, select, toggle, seg, btn, busy, toast, wrong, sure, saver, draftOf, copy, finder, userRow, pager, role, roleName } from "./ui.js";
import { journal } from "./system.js";

const TABS = [["/users", "Hamma odamlar"], ["/suspicious", "Shubhali o'tkazmalar"]];
const FILTERS = [["all", "Hammasi"], ["active", "Faol, 7 kun"], ["banned", "Bloklangan"], ["rich", "Eng boylar"], ["games", "Ko'p o'ynagan"]];

/* To'rtta son: keng ekranda hammasi ustun bo'lib turadi, telefonda faqat tanlangan filtrga tegishlisi. */
const quad = (u, key) => ["dollars", "diamonds", "games", "wins"].map((k) => h("span", { class: `q${k === key ? " key" : ""}` }, h("b", { text: fmt(u[k]) }), h("small", { text: money[k] || (k === "games" ? "o'yin" : "g'alaba") })));
export function all() {
  const q = query({ q: "", filter: "all", page: 0 }), box = h("div");
  const p = page({ key: "people", sub: "Qidiring, balansini ko'ring, yordam bering yoki bloklang.", tabs: TABS });
  const run = () => load(box, q.url("/api/users"), (d) => {
    if (!q.st.q && q.st.filter === "all") p.sub.textContent = `Botga ${fmt(d.total)} kishi kirgan.`;
    const key = q.st.filter === "games" ? "games" : "dollars";
    return [d.items.length ? rows(d.items.map((u) => userRow(u, quad(u, key)))) : empty(q.st.q ? `«${q.st.q}» bo'yicha hech kim topilmadi. Ism, @username yoki ID yozing.` : "Bu yerda hali hech kim yo'q."),
      pager(d, (n) => { q.set({ page: n }); run(); })];
  });
  add(p.body, sheet(null, finder("Ism, @username yoki ID", q.st.q, (v) => { q.set({ q: v }); run(); }),
    h("div", { class: "chips" }, seg(FILTERS, q.st.filter, (v) => { q.set({ filter: v }); run(); }, "Filtr")), box));
  return run();
}

const sums = (r) => [r.dollars ? `${fmt(r.dollars)} 💵` : "", r.diamonds ? `${fmt(r.diamonds)} 💎` : ""].filter(Boolean).join(" ");
export function suspicious() {
  const q = query({ days: "7", page: 0 }), box = h("div");
  const p = page({ key: "people", sub: "Bitta odamga ko'p hisobdan kelgan pul va olmos.", tabs: TABS });
  add(p.body, sheet(null, seg([["7", "7 kun"], ["30", "30 kun"]], q.st.days, (v) => { q.set({ days: v }); run(); }, "Davr"),
    note("Kamida uch kishidan olganlar. 3 tadan kam o'yini borlar «deyarli o'ynamagan» hisoblanadi: bitta odamning qo'shimcha hisoblari odatda shunday ko'rinadi."), box));
  const run = () => list(box, "/api/suspicious", q, (x) => h("details", { class: "sus" },
    h("summary", { class: "row" }, h("span", { class: "lead" }, avatar(x.id, x.name)), h("span", { class: "mid" }, h("b", null, who(x.name), x.weak > 2 ? tag("Shubhali", "bad") : null),
      h("small", { text: `${x.senders} kishidan, ${x.weak} tasi deyarli o'ynamagan${x.invited ? `, ${x.invited} tasini o'zi taklif qilgan` : ""}` })), h("span", { class: "end" }, sums(x)), icon("next", 18)),
    rows(row({ href: `/users/${x.id}`, lead: h("span", { class: "mark" }, icon("people", 20)), title: "Oluvchining sahifasini ochish" }), x.from.map((f) => row({ href: `/users/${f.id}`, lead: avatar(f.id, f.name), title: who(f.name), sub: `${fmt(f.games)} o'yin`, end: sums(f) })))),
  "Shubhali o'tkazma yo'q: hech kim ko'p hisobdan pul olmagan.");
  return run();
}

// ---------- bitta odam ----------
const PAGES = [["", "Umumiy"], ["money", "Balans"], ["items", "Buyum va Pro"], ["games", "O'yinlar"], ["transfers", "Pul harakati"], ["log", "Jurnal"]];
const STATE = { banned: ["Bloklangan", "bad"], playing: ["O'ynayapti", "good"], new: ["Yangi", "good"], active: ["Faol", "good"], idle: ["Ko'rinmay qolgan", ""] };
let last = null; // oxirgi ochilgan odam: varaqdan varaqqa o'tganda qayta kutilmaydi

export function profile(id, tab = "") {
  const draw = { "": main, money: balance, items: things, games: played, transfers: moved, log: acts }[tab];
  const seen = last && String(last.id) === id ? last : null, base = `/users/${id}`;
  const p = page({ key: "people", slim: true, name: seen ? seen.name || "Ismsiz" : `ID ${id}`, up: "/users", tabs: draw ? PAGES.map(([k, t]) => [k ? `${base}/${k}` : base, t]) : null });
  const box = h("div", { class: "stack" });
  add(p.body, box);
  const top = (u) => {
    last = u;
    p.head(u.name || "Ismsiz", tag(...STATE[u.status]), u.admin_role ? tag(ROLE[u.admin_role], "good") : null,
      u.username ? h("a", { class: "ln", href: `https://t.me/${encodeURIComponent(u.username)}`, target: "_blank", rel: "noopener noreferrer", text: `@${u.username}` }) : null,
      h("button", { type: "button", class: "copy", title: "ID'ni nusxalash", onclick: () => copy(u.id, "ID nusxalandi") }, `ID ${u.id}`, icon("copy", 16)));
  };
  if (!draw) { fill(box, sheet(null, empty("Bunday sahifa yo'q."))); return null; }
  if (seen) { // balans va buyumlar faqat yangi javobdan: eskisi ustidan yozib turganda sahifa qayta chizilib, yozgani yo'qolmasin
    top(seen); if (draw !== balance && draw !== things) fill(box, draw(seen, run));
    if (draw === played || draw === moved || draw === acts) return null;
  }
  function run() { return load(box, `/api/users/${id}`, (u) => { top(u); return draw(u, run); }, { quiet: box.childElementCount > 0 }); }
  return run();
}
const mine = (u) => u.id === S.me.id && !can("owner"); // o'ziga pul berishni faqat bosh admin qiladi
const proText = (u) => (u.pro_title ? `${u.pro_title}: cheksiz Pro 3` : u.pro_until ? `Pro ${u.pro_tier}, ${stamp(u.pro_until)} gacha` : "Pro yo'q");

function main(u, again) {
  const acting = [];
  if (can("messages")) acting.push(row({ href: `/messages?to=${u.id}`, lead: h("span", { class: "mark" }, icon("send", 20)), title: "Xabar yozish", sub: "Bot nomidan shaxsiy xabar" }));
  if (can("payments")) acting.push(row({ href: `/payments/all?user=${u.id}`, lead: h("span", { class: "mark" }, icon("receipt", 20)), title: "To'lovlari", sub: "Karta va Stars orqali" }));
  if (u.nickname && can("ban")) acting.push(row({ onclick: () => dropNick(u, again), lead: h("span", { class: "mark" }, icon("x", 20)), title: "Nickname'ni o'chirish", sub: who(u.nickname) }));
  if (can("owner")) acting.push(row({ onclick: () => giftDemo(u), lead: h("span", { class: "mark", text: "🎁" }), title: "Sinov qutisini yuborish", sub: "Yangi yil sovg'asi, hisobga tushmaydi" }));
  if (can("ban") && !u.admin_role) acting.push(u.banned ? row({ onclick: () => unban(u, again), lead: h("span", { class: "mark good" }, icon("check", 20)), title: "Blokdan chiqarish", sub: "Yana o'ynay oladi" })
    : row({ onclick: () => ban(u, again), lead: h("span", { class: "mark bad" }, icon("warn", 20)), title: "Bloklash", sub: "1 kunga, 7 kunga yoki butunlay" }));
  return [
    u.ban ? sheet(u.ban.until ? `Bloklangan, ${stamp(u.ban.until)} gacha` : "Butunlay bloklangan", note([u.ban.admin ? [who(u.ban.admin), `, ${stamp(u.ban.at)}. `] : null, u.ban.details || "Sababi yozilmagan."], "hot")) : null,
    sheet(null, h("div", { class: "nums" }, [["Dollar", u.dollars], ["Olmos", u.diamonds], ["O'yinlar", u.games], ["G'alabalar", u.wins, u.games ? `${pct(u.wins, u.games)}%` : ""]].map(([k, v, s]) => h("div", { class: "num" }, h("span", { text: k }), h("b", { text: fmt(v) }), s ? h("small", { text: s }) : null)))),
    sheet(null, facts([["Unvon", u.rank], ["Pro", proText(u)], u.nickname ? ["Nickname", who(u.nickname)] : null, ["Para", u.partner ? person(u.partner) : "yo'q"], ["Botga kirgan", stamp(u.created_at)], ["Oxirgi marta", ago(u.last_seen)]])),
    acting.length ? sheet("Amallar", rows(acting), u.admin_role && can("ban") ? note("Adminni bloklab bo'lmaydi: avval Sozlamalar > Adminlar bo'limida adminlikdan olinadi.") : null) : null,
  ];
}
async function dropNick(u, again) {
  if (await sure({ title: "Nickname'ni o'chirish", text: ["«", who(u.nickname), "» o'chadi, o'yinlarda Telegramdagi ismi ko'rinadi."], ok: "O'chirish", bad: true }) === null) return;
  await busy(null, async () => { await api(`/api/users/${u.id}/nickname`, { json: {} }); toast("Nickname o'chirildi"); again(); });
}
async function giftDemo(u) {
  if (await sure({ title: "Sinov qutisi", text: [who(u.name), " ga botdan Yangi yil qutisi boradi. Haqiqiydek ochiladi, lekin sovg'a hisobga tushmaydi. 7 kun ishlaydi."], ok: "Yuborish" }) === null) return;
  await busy(null, async () => { await api(`/api/users/${u.id}/gift-demo`, { json: {} }); toast("Sinov qutisi yuborildi"); });
}
async function ban(u, again) {
  let days = 1;
  const reason = await sure({ title: "Bloklash", text: [who(u.name), " o'yinga qo'shila olmaydi, buyruqlari ishlamaydi."], extra: seg([[1, "1 kun"], [7, "7 kun"], [0, "Butunlay"]], days, (v) => { days = v; }, "Muddat"), ask: ["Sabab (jurnalga yoziladi)", "Masalan: spam, haqorat"], ok: "Bloklash", bad: true });
  if (reason === null) return;
  await busy(null, async () => { await api(`/api/users/${u.id}/ban`, { json: { banned: true, days, reason } }); toast(days ? `${days} kunga bloklandi, keyin o'zi ochiladi` : "Butunlay bloklandi"); again(); });
}
async function unban(u, again) {
  if (await sure({ title: "Blokdan chiqarish", text: [who(u.name), " yana botdan foydalana oladi."], ok: "Blokdan chiqarish" }) === null) return;
  await busy(null, async () => { await api(`/api/users/${u.id}/ban`, { json: { banned: false } }); toast("Blokdan chiqarildi"); again(); });
}

function balance(u, again) {
  const now = sheet(null, h("div", { class: "nums" }, h("div", { class: "num" }, h("span", { text: "Dollar" }), h("b", { text: fmt(u.dollars) })), h("div", { class: "num" }, h("span", { text: "Olmos" }), h("b", { text: fmt(u.diamonds) }))));
  if (!can("balance") || mine(u)) return [now, sheet(null, note(can("balance") ? "O'z hisobingizni o'zgartira olmaysiz: buni bosh admin qiladi." : "Siz faqat ko'ra olasiz: o'zgartirish uchun «Balans» huquqi kerak."))];
  let cur = "dollars", tell = true;
  const amount = number({ min: 1, max: 1e9, placeholder: "500" }), why = input({ maxlength: 200, placeholder: "Masalan: konkurs g'olibi" });
  const change = (sign) => async (b) => {
    const n = Number(amount.value), had = u[cur];
    if (!Number.isInteger(n) || n < 1 || n > 1e9) { wrong(amount, "1 dan 1 000 000 000 gacha butun son yozing"); return; }
    if (sign < 0 && had - n < 0) { wrong(amount, had > 0 ? `Hisobida ${fmt(had)} ${money[cur]} bor, undan ko'p ayirib bo'lmaydi` : "Ayiradigan narsa yo'q"); return; }
    if (await sure({ title: sign > 0 ? "Hisobga qo'shish" : "Hisobdan ayirish", text: [who(u.name), why.value.trim() ? `. Sabab: ${why.value.trim()}` : ". Sabab yozilmagan."], changes: [[cur === "dollars" ? "Dollar" : "Olmos", fmt(had), fmt(had + sign * n)]],
      ok: `${sign > 0 ? "+" : "−"}${fmt(n)} ${money[cur]}`, bad: sign < 0 }) === null) return;
    await busy(b, async () => { const r = await api(`/api/users/${u.id}/balance`, { json: { currency: cur, delta: sign * n, reason: why.value.trim(), notify: tell } }); toast(`Yangi balans: ${fmt(r.value)} ${money[cur]}`); again(); });
  };
  return [now, sheet("Balansni o'zgartirish", h("div", { class: "form" }, h("div", { class: "field all" }, seg([["dollars", "Dollar 💵"], ["diamonds", "Olmos 💎"]], cur, (v) => { cur = v; }, "Valyuta")),
    field("Miqdor", amount), field("Sabab (jurnalga yoziladi)", why)), toggle("Botda xabar borsin", tell, (v) => { tell = v; }, { hint: "Odam o'zgarishni va sababni ko'radi" }),
  h("div", { class: "pair" }, btn("Ayirish", change(-1), "", "minus"), btn("Qo'shish", change(1), "main", "plus")))];
}

function things(u, again) {
  const free = can("balance") && !mine(u), draft = draftOf(`items:${u.id}`), box = sheet("Buyumlar");
  for (const it of u.items) if (draft[it.code] < -it.qty) { if (it.qty) draft[it.code] = -it.qty; else delete draft[it.code]; } // orada odamning o'zi ishlatib qo'ygan
  const line = (it) => {
    const out = h("output", { text: fmt(it.qty + (draft[it.code] || 0)) });
    const step = (d) => { draft[it.code] = Math.max(-it.qty, (draft[it.code] || 0) + d); if (!draft[it.code]) delete draft[it.code]; out.textContent = fmt(it.qty + (draft[it.code] || 0)); save(); };
    return h("div", { class: "row item" }, h("span", { class: "mid" }, h("b", { text: it.name }), it.qty && !it.enabled ? h("small", { text: "O'yinchi o'chirib qo'ygan" }) : null),
      free ? h("span", { class: "stepper" }, h("button", { type: "button", "aria-label": `${it.name}: kamaytirish`, onclick: () => step(-1) }, icon("minus", 18)), out, h("button", { type: "button", "aria-label": `${it.name}: ko'paytirish`, onclick: () => step(1) }, icon("plus", 18))) : h("span", { class: "end" }, out));
  };
  const shown = (it) => !it.code.startsWith("r_") || it.qty || draft[it.code]; // ~30 ta rol tanlash: yo'qlari yig'ilgan turadi
  const rest = u.items.filter((it) => !shown(it));
  add(box, h("div", { class: "rows" }, u.items.filter(shown).map(line)), rest.length && free ? h("details", { class: "fold" }, h("summary", { text: `Rol tanlashlar: yana ${rest.length} ta` }), h("div", { class: "rows" }, rest.map(line))) : null);
  const wrap = h("div", { class: "stack" }, proBox(u, again, free), box);
  const save = saver(wrap, draft, { redraw: again,
    changes: () => u.items.filter((it) => draft[it.code]).map((it) => [it.name, fmt(it.qty), fmt(it.qty + draft[it.code])]),
    save: async () => {
      try { for (const [item, delta] of Object.entries(draft)) { await api(`/api/users/${u.id}/item`, { json: { item, delta } }); delete draft[item]; } toast("Buyumlar saqlandi"); } finally { again(); } // yarmida uzilsa ham saqlanganlari ko'rinadi
    } });
  return wrap;
}
function proBox(u, again, free) {
  const box = sheet("Pro", h("p", { class: "lead-text", text: proText(u) }));
  if (!free) return box;
  if (u.pro_title) add(box, note("Bu egalik unvoni, muddati yo'q. «Olib tashlash» unvonni ham o'chiradi."));
  let tier = u.pro_tier || 3;
  const days = number({ min: 1, max: 3650, value: 7 });
  const set = async (b, n) => {
    const ok = n ? await sure({ title: u.pro_until ? "Pro'ni uzaytirish" : "Pro berish", text: who(u.name), changes: [["Pro", u.pro_until ? `Pro ${u.pro_tier}, ${date(u.pro_until)} gacha` : "yo'q", `Pro ${tier}, +${n} kun`]], ok: "Berish" })
      : await sure({ title: "Pro'ni olib tashlash", text: [who(u.name), " Pro imkoniyatlaridan shu zahoti mahrum bo'ladi."], ok: "Olib tashlash", bad: true });
    if (ok === null) return;
    await busy(b, async () => { const r = await api(`/api/users/${u.id}/pro`, { json: { days: n, tier: Number(tier), notify: n > 0 } }); toast(r.pro_until ? `Pro ${stamp(r.pro_until)} gacha` : "Pro olib tashlandi"); again(); });
  };
  return add(box, h("div", { class: "form" }, field("Daraja", select([[1, "Pro 1"], [2, "Pro 2"], [3, "Pro 3"]], tier, (v) => { tier = v; })), field("Necha kun", days, "Muddati bo'lsa ustiga qo'shiladi, odamga xabar boradi")),
    h("div", { class: "pair" }, u.pro_until ? btn("Olib tashlash", (b) => set(b, 0), "quiet") : null, btn(u.pro_until ? "Uzaytirish" : "Pro berish", (b) => {
      const n = Number(days.value);
      return Number.isInteger(n) && n >= 1 && n <= 3650 ? set(b, n) : wrong(days, "1 dan 3650 gacha butun son yozing");
    }, "main")));
}

/* O'yinlar, pul harakati va jurnal: sahifalangan ro'yxatlar. */
function paged(url, draw, none) {
  const q = query({ page: 0 }), box = h("div");
  list(box, url, q, draw, none);
  return sheet(null, box);
}
const played = (u) => paged(`/api/users/${u.id}/games`, (g) => row({ lead: role(g.role), title: roleName(g.role), sub: [who(g.group), `, ${ago(g.at)}`], end: tag(g.won ? "Yutdi" : "Yutqazdi", g.won ? "good" : "") }), "Hali birorta o'yin o'ynamagan.");
const moved = (u) => paged(`/api/users/${u.id}/transfers`, (t) => {
  const out = t.src.id === u.id, other = out ? t.dst : t.src;
  return row({ href: `/users/${other.id}`, lead: avatar(other.id, other.name), title: [out ? "Berdi: " : "Oldi: ", who(other.name)], sub: `${t.kind === "giveaway" ? "Guruhdagi tarqatma" : "O'tkazma"}, ${ago(t.at)}`, end: h("b", { class: out ? "minus" : "plus", text: `${out ? "−" : "+"}${fmt(t.amount)} ${money[t.currency]}` }) });
}, "Hech kimga pul bermagan va olmagan.");
function acts(u) {
  const q = query({ page: 0 }), box = h("div"), run = () => load(box, q.url(`/api/log?target=${u.id}`), (d) => journal(d, q, run, "Adminlar bu odam bilan hali hech narsa qilmagan."));
  run();
  return sheet(null, box);
}
