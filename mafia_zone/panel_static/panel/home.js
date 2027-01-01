/* Bosh sahifa: hozir nima bo'lyapti (e'tibor kerak, stollar, raqamlar, grafik, balans, amallar) va O'yin tahlili. */
import { S, h, api, fmt, pct, hour, every, dayName, dayMonth, go, add, fill } from "./core.js";
import { page, sheet, headRow, row, rows, icon, seg, load, note, tableCard, role, roleName, empty, badge, who, clean } from "./ui.js";
import { columns, shares, meter, TEAMS } from "./charts.js";
import { entry } from "./system.js";

const TABS = [["/", "Hozir"], ["/insights", "O'yin tahlili"]];
const PERIODS = [["today", "Bugun"], ["7", "7 kun"], ["30", "30 kun"], ["all", "Hammasi"]];
const WORD = { today: "bugun", 7: "7 kunda", 30: "30 kunda" };
const greet = () => { const t = hour(); return t < 5 ? "Xayrli tun" : t < 12 ? "Xayrli tong" : t < 18 ? "Xayrli kun" : "Xayrli kech"; };
const isDay = () => hour() >= 6 && hour() < 19;
let period = "today";

const headline = (n) => (n ? [`${fmt(n)} ta o'yin`, "ketyapti"] : ["Stollar", "bo'sh"]);

export async function now() {
  const find = h("form", { class: "bigfind", role: "search", action: "#", onsubmit: (e) => { e.preventDefault(); go(`/search?q=${encodeURIComponent(e.target.q.value.trim())}`); } },
    icon("search", 22), h("input", { name: "q", type: "search", placeholder: "Odam, guruh yoki TOP-raqam", "aria-label": "Odam, guruh yoki to'lov raqamini qidirish", autocomplete: "off", maxlength: 64, enterkeyhint: "search" }));
  const first = clean(S.me.name).split(" ")[0];
  const p = page({ key: "home", lines: S.lines || headline(0), sub: `${greet()}, ${first}.`, tabs: TABS, fig: isDay() ? "kun" : "tun", low: find });
  const alerts = sheet(null), tables = sheet(null), nums = h("div", { class: "nums" }), chart = sheet("Oxirgi 14 kun"), wins = sheet(null), log = sheet(headRow("Oxirgi amallar", h("a", { class: "ln", href: "#/log", text: "Jurnal" })));
  const logBox = h("div"), chartBox = h("div", { class: "duo" });
  add(log, logBox); add(chart, chartBox);
  const numbers = sheet(headRow("Raqamlar"), seg(PERIODS, period, (v) => { period = v; run(true); }, "Davr"), nums);

  function draw(d) {
    S.lines = headline(d.live_count);
    p.lines(S.lines);
    const lobbies = d.live.filter((g) => g.phase === "lobby").length;
    p.sub.textContent = `${greet()}, ${first}. ${d.playing ? `Stollarda ${fmt(d.playing)} kishi` : "Hozir hech kim o'ynamayapti"}${lobbies ? `, ${lobbies} ta ro'yxat ochiq` : ""}.`;
    fill(alerts, h("h2", { text: "E'tibor kerak" }), d.attention.length ? rows(d.attention.map(attention)) : note([icon("check", 20), "Hammasi joyida: kutayotgan ish yo'q."], "calm"));
    const old = tables.querySelector(".tables"), x = old ? old.scrollLeft : 0;
    fill(tables, headRow("Jonli stollar", h("a", { class: "ln", href: "#/live", text: d.live_count > d.live.length ? `Hammasi, ${fmt(d.live_count)} ta` : "Hammasi" })),
      d.live.length ? h("div", { class: "tables" }, d.live.map(tableCard)) : empty("Hozir hech qaysi guruhda o'yin ketmayapti."));
    if (x) tables.querySelector(".tables").scrollLeft = x;
    const w = WORD[d.period], plus = (n) => (n ? `${w} +${fmt(n)}` : `${w} yangisi yo'q`), mean = d.avg_minutes ? `o'rtacha ${d.avg_minutes} daqiqa` : "";
    fill(nums, num("O'yinlar bugun", d.games_today, d.period === "today" ? mean : ""), num("O'yinlar, 7 kun", d.games_week, d.period === "7" ? mean : ""),
      d.period === "30" || d.period === "all" ? num(w ? `O'yinlar, ${w}` : "Jami o'yinlar", d.games, mean) : null,
      num("Foydalanuvchilar", d.users, w ? plus(d.users_new) : `${fmt(d.banned)} tasi bloklangan`),
      num(w ? `Faol, ${w}` : "Faol, 30 kunda", d.active, "botdan foydalangan"),
      num("Guruhlar", d.groups, w ? plus(d.groups_new) : "bot qo'shilgan"),
      num(w ? `O'ynagan guruh, ${w}` : "O'ynagan guruhlar", d.playing_groups, "kamida bitta o'yin"),
      num("Sirli so'z raundlari", d.croc.rounds, `${fmt(d.croc.guessed)} tasi topildi`),
      num("Odamlardagi dollar", d.money), num("Odamlardagi olmos", d.diamonds));
    const days = (k) => d.chart.map((r, i) => ({ v: r[k], title: dayMonth(r.date), tick: i % 3 === 1 ? r.date : "" }));
    fill(chartBox, h("div", null, h("h3", { text: `O'yinlar: ${fmt(d.chart.reduce((a, r) => a + r.games, 0))}` }), columns(days("games"), { unit: (v) => `${fmt(v)} o'yin`, label: "Kunlar bo'yicha o'yinlar" })),
      h("div", null, h("h3", { text: `Yangi odamlar: ${fmt(d.chart.reduce((a, r) => a + r.users, 0))}` }), columns(days("users"), { unit: (v) => `${fmt(v)} yangi odam`, label: "Kunlar bo'yicha yangi foydalanuvchilar" })));
    fill(wins, balance(d.teams, w));
    fill(logBox, d.log.length ? rows(d.log.map((l) => entry(l))) : empty("Adminlar hali hech narsa qilmagan."));
    const wait = d.attention.find((a) => a.kind === "receipts");
    badge("payments", wait ? wait.n : 0);
  }
  p.body.classList.add("dash");
  add(p.body, alerts, tables, numbers, chart, wins, log);
  const view = S.view;
  const run = async (loud) => {
    try { const d = await api(`/api/dashboard?period=${period}`); if (view === S.view && d.period === period) draw(d); } catch (e) { if (loud && view === S.view) fill(alerts, empty(e.message, h("button", { type: "button", class: "btn", text: "Qayta urinish", onclick: () => run(true) }))); }
  };
  await run(true);
  every(15000, run);
}
const num = (label, value, sub) => h("div", { class: "num" }, h("span", { text: label }), h("b", { text: fmt(value) }), sub ? h("small", { text: sub }) : null);

function attention(a) {
  const mark = h("span", { class: "mark" }, icon(a.kind === "receipts" ? "receipt" : a.kind === "broadcast" ? "send" : a.kind === "backup" ? "save" : "warn", 20));
  if (a.kind === "receipts") return row({ href: "/payments", lead: mark, title: `${fmt(a.n)} ta chek javob kutyapti`, sub: "Rasmini ko'rib, tasdiqlang yoki rad eting" });
  if (a.kind === "broadcast") return row({ href: "/messages/history", lead: mark, title: "Xabar yuborish uzilib qolgan", sub: [`«${a.text}». Qolganlarga davom ettirish mumkin`] });
  if (a.kind === "backup") return row({ href: "/settings/backup", lead: mark, title: "Bugungi zaxira nusxa kelmagan", sub: a.day ? `Oxirgisi: ${dayName(a.day)}` : "Hali birorta ham kelmagan" });
  return row({ href: "/groups?rights=lost", lead: mark, title: `${fmt(a.n)} ta o'ynaydigan guruhda bot admin emas`, sub: [a.items.map((g, i) => [i ? ", " : null, who(g.title)]), a.n > a.items.length ? " va boshqalar" : null] });
}

/* Kim ko'p yutyapti va maslahat (guruh sahifasida ham). */
export function balance(teams, word, title = "G'alaba balansi") {
  const total = TEAMS.reduce((a, [k]) => a + (teams[k] || 0), 0);
  const head = h("h2", { text: word ? `${title}, ${word}` : title });
  if (!total) return [head, empty("Bu davrda tugagan o'yin yo'q.")];
  const [k, name] = TEAMS.slice(0, 3).reduce((best, t) => ((teams[t[0]] || 0) > (teams[best[0]] || 0) ? t : best)), share = pct(teams[k] || 0, total);
  return [head, shares(teams), total < 20 ? note("Xulosa uchun kamida 20 ta o'yin kerak.") : share > 55 ? note(`${name} juda ko'p yutyapti: ${share}%. Rollar balansini ko'rib chiqing.`, "hot") : note("Balans yaxshi: hech bir jamoa 55% dan oshmagan.")];
}

// ---------- O'yin tahlili ----------
const SPAN = [["7", "7 kun"], ["30", "30 kun"], ["all", "Hammasi"]], ORDER = [["pct", "Foiz"], ["games", "O'yin soni"]];
let span = "30", order = "pct";
export function insights() {
  const p = page({ key: "home", lines: ["O'yin", "tahlili"], sub: "Qaysi rol ko'p yutadi va odamlar qachon o'ynaydi.", tabs: TABS, fig: isDay() ? "kun" : "tun" });
  const box = h("div", { class: "stack" });
  add(p.body, sheet(null, seg(SPAN, span, (v) => { span = v; run(); }, "Davr")), box);
  const run = () => load(box, `/api/insights?period=${span}`, (d) => {
    const peak = d.hours.indexOf(Math.max(...d.hours)), rolesBox = h("div", { class: "roles" }), few = d.roles.some((r) => r.games < 20);
    const drawRoles = () => fill(rolesBox, [...d.roles].sort((a, b) => b[order] - a[order] || b.games - a.games).map((r) => h("div", { class: `rolebar${r.games < 20 ? " few" : ""}` },
      role(r.code), h("span", { class: "rn" }, h("b", { text: roleName(r.code) }), h("small", { text: `${fmt(r.wins)} g'alaba, ${fmt(r.games)} o'yin` })), h("b", { class: "pc", text: `${r.pct}%` }), meter(r.pct, (S.me.roles[r.code] || {}).team))));
    drawRoles();
    return [
      sheet("Qaysi soatda o'ynashadi", d.games ? [note(`Eng gavjum payt: ${String(peak).padStart(2, "0")}:00–${String((peak + 1) % 24).padStart(2, "0")}:00. Toshkent vaqti, ${fmt(d.games)} o'yin.`),
        columns(d.hours.map((v, i) => ({ v, title: `${String(i).padStart(2, "0")}:00`, tick: i % 6 ? "" : `${i}:00` })), { unit: (v) => `${fmt(v)} o'yin`, label: "Soatlar bo'yicha o'yinlar", hot: (x, i) => i === peak })] : empty("Bu davrda o'yin bo'lmagan.")),
      sheet("Har kuni nechta odam o'ynaydi", note("Oxirgi 30 kun, kamida bitta o'yin o'ynaganlar."),
        columns(d.active.map((r, i) => ({ v: r.n, title: dayMonth(r.date), tick: i % 7 === 1 ? r.date : "" })), { unit: (v) => `${fmt(v)} kishi`, label: "Kunlar bo'yicha o'yinchilar" })),
      sheet(headRow("Rollar qanchalik yutadi", seg(ORDER, order, (v) => { order = v; drawRoles(); }, "Saralash")),
        d.roles.length ? [note(`Para, Oq-Qora va sinov o'yinlari kirmaydi.${few ? " Xira qatorlarda 20 tadan kam o'yin: foizga hali ishonmang." : ""}`), rolesBox] : empty("Bu davrda o'yin bo'lmagan.")),
    ];
  });
  return run();
}
