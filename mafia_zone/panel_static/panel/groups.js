/* Guruhlar: jonli stollar, bitta stol (o'rinlar, rollar, to'xtatish), hamma guruhlar va guruh sahifasi (sozlamalar, o'yinchilar, o'yinlar). */
import { S, h, add, fill, api, can, fmt, pct, ago, stamp, dur, every, query, go } from "./core.js";
import { page, sheet, rows, row, load, list, note, empty, avatar, who, person, tag, icon, facts, select, btn, busy, toast, sure, saver, draftOf, finder, pager, role, roleName, clean, tableCard, places, until, phase, PHASE, KIND } from "./ui.js";
import { balance } from "./home.js";

const TABS = (live) => [["/live", "Jonli o'yinlar", live], ["/groups", "Hamma guruhlar"]];

// ---------- jonli ----------
export function live() {
  const q = query({ page: 0 }), size = 20, box = h("div"), p = page({ key: "groups", sub: "Hozir o'ynalayotgan stollar.", tabs: TABS() });
  add(p.body, sheet(null, box));
  const run = (quiet) => load(box, "/api/games", (d) => {
    const people = d.items.reduce((a, g) => a + (g.phase === "lobby" ? 0 : g.alive), 0);
    p.sub.textContent = d.items.length ? `${d.items.length} ta stol ochiq, ${fmt(people)} kishi tirik.` : "Hozir hamma stol bo'sh.";
    if (q.st.page * size >= d.items.length) q.set({ page: 0 }); // o'yinlar tugab, sahifa bo'shab qolgan
    const items = d.items.slice(q.st.page * size, (q.st.page + 1) * size);
    return items.length ? [h("div", { class: "tables all" }, items.map(tableCard)), pager({ items, page: q.st.page, size, total: d.items.length }, (n) => { q.set({ page: n }); run(true); })] : empty("Hozir hech qaysi guruhda o'yin ketmayapti. O'yin boshlansa, stoli shu yerda paydo bo'ladi.", h("a", { class: "btn", href: "#/groups", text: "Hamma guruhlar" }));
  }, { quiet });
  every(10000, () => run(true));
  return run(false);
}

/* Bitta stol. Rollar faqat so'ralganda ko'rsatiladi (jurnalga yoziladi), so'zi hech qachon. */
export function stol(chat) {
  const box = h("div", { class: "split" }), p = page({ key: "groups", slim: true, name: "Stol", up: "/live" });
  let roles = null; // {uid: {role, team}}
  add(p.body, box);
  const getRoles = async () => Object.fromEntries((await api(`/api/games/${chat}/players`)).players.map((x) => [x.id, x]));
  const run = (quiet) => load(box, `/api/games/${chat}`, draw, { quiet });
  function draw(g) {
    const lobby = g.phase === "lobby", croc = g.kind === "croc";
    p.head(g.title, KIND[g.kind] ? tag(KIND[g.kind]) : null, h("a", { class: "ln", href: `#/groups/${chat}`, text: "Guruh sahifasi" }));
    const acts = can("games") ? h("div", { class: "pair" }, croc || lobby ? null : btn(roles ? "Yashirish" : "Rollarni ko'rish", async (b) => {
      if (roles) { roles = null; fill(box, draw(g)); run(true); return; } // darhol yashiriladi, javob kutilmaydi
      if (await busy(b, async () => { roles = await getRoles(); })) run(true);
    }, "", "eye"), btn(lobby ? "Ro'yxatni yopish" : "To'xtatish", () => stop(g), "quiet")) : null;
    if (croc) return sheet(null, h("div", { class: "ring round" }, h("span", { class: "phase" }, h("small", { text: "Sirli so'z" }), until(g.left, "b"))),
      facts([["Boshlovchi", h("a", { class: "ln", href: `#/users/${g.host.id}` }, who(g.host.name))], ["Boshlandi", ago(g.started)]]), note("So'zning o'zi bu yerda ko'rsatilmaydi."), acts);
    const end = (x) => (roles && roles[x.id] ? h("span", { class: `rl t-${roles[x.id].team}` }, roleName(roles[x.id].role)) : x.side ? tag(x.side === "oq" ? "Oq" : "Qora") : null);
    const line = (x) => row({ href: `/users/${x.id}`, lead: roles && roles[x.id] ? role(roles[x.id].role) : h("span", { class: "no", text: x.num }), title: [roles && roles[x.id] ? `${x.num}. ` : null, who(x.name)], sub: x.pair ? [`❤️ `, who((g.players.find((y) => y.id === x.pair) || { name: "" }).name)] : null, end: end(x), cls: x.alive ? "" : "gone" });
    const alive = g.players.filter((x) => x.alive), dead = g.players.filter((x) => !x.alive);
    return [sheet(null, ring(g, roles), roles ? note("Rollar sir: o'yinchilarga aytmang. Ko'rganingiz jurnalga yozildi.", "hot") : null,
      facts([lobby ? null : ["Tirik", `${g.alive} / ${g.total}`], g.mafia === null ? null : ["Tirik mafiyalar", g.mafia], g.started ? ["Boshlandi", ago(g.started)] : ["Yozilganlar", fmt(g.total)]]), acts),
    sheet(lobby ? "Yozilganlar" : `Tiriklar, ${alive.length}`, alive.length ? rows(alive.map(line)) : empty("Hali hech kim yozilmagan.")),
    dead.length ? sheet(`O'lganlar, ${dead.length}`, rows(dead.map(line))) : null];
  }
  async function stop(g) {
    const reason = await sure({ title: g.phase === "lobby" ? "Ro'yxatni yopish" : "O'yinni to'xtatish", text: [who(g.title), g.phase === "lobby" ? ": ro'yxat yopiladi." : ": o'yin shu joyida tugaydi, hech kimga mukofot berilmaydi.", " Guruhga xabar boradi."],
      ask: ["Sabab (guruhga ham ko'rsatiladi)", "Masalan: o'yin osilib qoldi"], ok: "To'xtatish", bad: true });
    if (reason === null) return;
    await busy(null, async () => { await api(`/api/games/${chat}/stop`, { json: { reason } }); toast("To'xtatildi"); go(`/groups/${chat}`, { replace: true }); });
  }
  every(5000, async () => {
    if (roles) { const now = await getRoles().catch(() => null); if (roles) roles = now; } // so'rov yo'lda ekan yashirilgan bo'lsa, qaytib chiqmaydi
    run(true);
  });
  return run(false);
}
/* Katta stol: o'rinlar raqami bilan, rollar ochilsa - portretlar. */
function ring(g, roles) {
  const at = places(g.players.length, 152, 23, 14.5);
  return h("div", { class: `ring ${g.phase}` }, h("svg:svg", { viewBox: "-180 -180 360 360", role: "img", "aria-label": `${PHASE[g.phase]}: ${g.alive} tirik, jami ${g.total}` },
    h("svg:circle", { class: "felt", r: at.some(([x, y]) => Math.hypot(x, y) < 130) ? 62 : 104 }),
    at.map(([x, y, r], i) => {
      const u = g.players[i], known = roles && roles[u.id];
      return h("svg:a", { href: `#/users/${u.id}`, class: `seat${u.alive ? "" : " dead"}${known ? ` k-${known.team}` : ""}`, transform: `translate(${x.toFixed(1)} ${y.toFixed(1)})` }, h("svg:title", { text: `${u.num}. ${clean(u.name)}${known ? `, ${roleName(known.role)}` : ""}` }),
        h("svg:circle", { r: r.toFixed(1) }), known ? h("svg:image", { href: `/static/panel/art/r-${known.role}.webp`, x: -r, y: -r, width: 2 * r, height: 2 * r }) : h("svg:text", { y: r * 0.36, style: { "font-size": `${(r * 0.95).toFixed(1)}px` }, text: u.num }));
    })),
  h("span", { class: "phase" }, h("small", { text: phase(g) }), g.left === null ? h("b", { class: "dots", text: "..." }) : until(g.left, "b")));
}

// ---------- hamma guruhlar ----------
const RIGHTS = { full: ["Bot to'liq admin", "good"], partial: ["Huquqi yetarli emas", "warn"], member: ["Bot admin emas", "bad"], none: ["Bot chiqarilgan", ""], unknown: ["Huquqi noma'lum", ""] };
export function all() {
  const q = query({ q: "", sort: "week", rights: "", page: 0 }), box = h("div"), p = page({ key: "groups", sub: "Bot qo'shilgan hamma guruhlar.", tabs: TABS() });
  const pick = (k) => (v) => { q.set({ [k]: v }); run(); };
  add(p.body, sheet(null, finder("Guruh nomi yoki ID", q.st.q, pick("q")), h("div", { class: "duo tight" },
    select([["week", "Shu hafta faol"], ["total", "Eng ko'p o'yin"], ["new", "Yangilari"]], q.st.sort, pick("sort"), { "aria-label": "Saralash" }),
    select([["", "Hamma huquq"], ["lost", "Endi admin emas"], ["bad", "Huquqi kam"], ["none", "Chiqarilgan"]], q.st.rights, pick("rights"), { "aria-label": "Bot huquqi" })), box));
  const run = () => load(box, q.url("/api/groups"), (d) => {
    if (!q.st.q && !q.st.rights) p.sub.textContent = `Bot ${fmt(d.total)} ta guruhga qo'shilgan.`;
    return [d.items.length ? rows(d.items.map((g) => row({ href: `/groups/${g.chat_id}`, lead: avatar(g.chat_id, g.title), title: [who(g.title), g.live ? tag("O'yin ketyapti", "good") : null, g.rights === "full" ? null : tag(...RIGHTS[g.rights])],
      sub: `${g.members === null ? "" : `${fmt(g.members)} a'zo, `}haftada ${fmt(g.week)} o'yin`, end: [h("b", { text: fmt(g.total) }), h("small", { text: "jami o'yin" })] }))) : empty(q.st.q || q.st.rights ? "Hech narsa topilmadi. Qidiruv yoki filtrni o'zgartiring." : "Bot hali hech qaysi guruhga qo'shilmagan."), pager(d, (n) => { q.set({ page: n }); run(); })];
  });
  return run();
}

// ---------- bitta guruh ----------
const PAGES = [["", "Umumiy"], ["settings", "Sozlamalar"], ["players", "O'yinchilar"], ["games", "O'yinlar"]];
const SIDE = { town: ["Tinch aholi", "t-town"], mafia: ["Mafiya", "t-mafia"], neutral: ["Neytral", "t-neutral"], mode: ["Para / Oq-Qora", "t-mode"], draw: ["Durang", "t-draw"] };
let last = null;
export function group(id, tab = "") {
  const draw = { "": about, settings: tune, players, games }[tab], base = `/groups/${id}`, seen = last && String(last.chat_id) === id ? last : null, box = h("div", { class: "stack" });
  const p = page({ key: "groups", slim: true, name: seen ? seen.title : `Guruh ${id}`, up: "/groups", tabs: draw ? PAGES.map(([k, t]) => [k ? `${base}/${k}` : base, t]) : null });
  add(p.body, box);
  if (!draw) { fill(box, sheet(null, empty("Bunday sahifa yo'q."))); return null; }
  const top = (g) => {
    last = g;
    p.head(g.title || "Nomsiz guruh", tag(...RIGHTS[g.rights]), g.live ? h("a", { class: "ln", href: `#/live/${id}`, text: "O'yin ketyapti, stolni ochish" }) : null);
  };
  if (seen) { // sozlamalar faqat yangi javobdan: orada /settings yoki boshqa admin o'zgartirgan bo'lishi mumkin
    top(seen); if (draw !== tune) fill(box, draw(seen, run));
    if (draw === players || draw === games) return null;
  }
  function run() { return load(box, `/api/groups/${id}`, (g) => { top(g); return draw(g, run); }, { quiet: box.childElementCount > 0 }); }
  return run();
}
function about(g) {
  const link = /^https:\/\/t\.me\//.test(g.link || "") ? g.link : "", acts = [];
  if (link) acts.push(row({ href: link, out: true, lead: h("span", { class: "mark" }, icon("link", 20)), title: "Guruhni Telegramda ochish" }));
  if (can("messages") && g.rights !== "none") acts.push(row({ href: `/messages?to=${g.chat_id}`, lead: h("span", { class: "mark" }, icon("send", 20)), title: "Guruhga xabar yozish", sub: "Bot nomidan" }));
  acts.push(row({ href: `/log?target=${g.chat_id}`, lead: h("span", { class: "mark" }, icon("log", 20)), title: "Shu guruh jurnali", sub: "Adminlar nima qilgan" }));
  if (can("groups") && g.rights !== "none") acts.push(row({ onclick: () => leave(g), lead: h("span", { class: "mark bad" }, icon("out", 20)), title: "Botni guruhdan chiqarish", sub: "Qaytarish uchun guruh admini botni qayta qo'shadi" }));
  return [
    sheet(null, h("div", { class: "nums" }, [["O'yinlar, 7 kun", g.week, `30 kunda ${fmt(g.month)}`], ["Jami o'yinlar", g.total, g.avg_minutes ? `o'rtacha ${g.avg_minutes} daqiqa` : ""], ["A'zolar", g.members, `${fmt(g.players)} tasi o'ynagan`], ["TOP guruhlarda", g.place ? `${g.place}-o'rin` : null, `${fmt(g.points)} ball`]]
      .map(([k, v, s]) => h("div", { class: "num" }, h("span", { text: k }), h("b", { text: typeof v === "string" ? v : fmt(v) }), s ? h("small", { text: s }) : null)))),
    sheet(null, facts([["Egasi", g.owner ? (g.owner.known ? person(g.owner) : who(g.owner.name)) : "noma'lum"], ["Bot qo'shilgan", stamp(g.created_at)], ["Sirli so'z raundlari", `${fmt(g.croc.total)}, haftada ${fmt(g.croc.week)}`], ["Donat qilingan olmos", `${fmt(g.gems)} 💎`], ["Guruh ID", h("bdi", { text: g.chat_id })]])),
    sheet(null, balance(g.teams, "", "Kim ko'p yutadi")),
    sheet("Donatlar", g.donors.length ? rows(g.donors.map((u) => row({ href: `/users/${u.id}`, lead: avatar(u.id, u.name), title: who(u.name), sub: `oxirgisi ${ago(u.at)}`, end: h("b", { text: `${fmt(u.gems)} 💎` }) }))) : empty("Bu guruhga hali hech kim olmos donat qilmagan.")),
    sheet("Amallar", rows(acts)),
  ];
}
async function leave(g) {
  if (await sure({ title: "Botni guruhdan chiqarish", text: [who(g.title), `: bot chiqib ketadi${g.live ? ", ketayotgan o'yin to'xtaydi" : ""}. Qaytarish uchun guruh admini botni qayta qo'shishi kerak.`], ok: "Chiqarish", bad: true }) === null) return;
  await busy(null, async () => { await api(`/api/groups/${g.chat_id}/leave`, { json: {} }); toast("Bot guruhdan chiqdi"); last = null; S.render(); });
}
function paged(url, draw, none) { const q = query({ page: 0 }), box = h("div"); list(box, url, q, draw, none); return sheet(null, box); }
const players = (g) => paged(`/api/groups/${g.chat_id}/players`, (u, d, i) => row({ href: `/users/${u.id}`, lead: h("span", { class: "no", text: fmt(d.page * d.size + i + 1) }), title: who(u.name), sub: `${fmt(u.games)} o'yin, ${pct(u.wins, u.games)}% g'alaba`, end: [h("b", { text: fmt(u.wins) }), h("small", { text: "g'alaba" })] }), "Bu guruhda hali tugagan o'yin yo'q.");
const games = (g) => paged(`/api/groups/${g.chat_id}/games`, (x) => row({ lead: h("i", { class: `dot big ${SIDE[x.team][1]}` }), title: `${SIDE[x.team][0]}${x.team === "draw" ? "" : " yutdi"}`, sub: `${fmt(x.players)} o'yinchi${x.minutes === null ? "" : `, ${x.minutes} daqiqa`}`, end: h("time", { text: ago(x.at) }) }), "Bu guruhda hali tugagan o'yin yo'q.");

/* Sozlamalar: ro'yxat, nomlar va chegaralar serverdan (S.me.settings) keladi. */
const PARTS = [["O'yin", ["game_mode", "confirm", "items", "afk", "rank_tag", "role_emoji"]], ["Vaqtlar", ["lobby", "night", "day", "vote"]], ["Moderatsiya", ["mod_ads", "mod_ads_act", "mod_swear", "mod_swear_act", "mod_swear_min", "mod_warn_max", "mod_report", "mod_bots", "admins_owner"]], ["O'chirilgan rollar", ["disabled"]]];
const TIMES = [30, 60, 120, 180, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400]; // ko'p tanlanadigan vaqtlar; oradagisi − va + bilan
const same = (a, b) => JSON.stringify(Array.isArray(a) ? [...a].sort() : a) === JSON.stringify(Array.isArray(b) ? [...b].sort() : b);
function shown(f, v) { // qiymatning odam o'qiydigan ko'rinishi
  if (f.kind === "bool") return v ? "yoqilgan" : "o'chiq";
  if (f.kind === "time") return dur(v);
  if (f.kind === "pick") return f.options[v] || String(v);
  return f.kind === "roles" ? v.map(roleName).join(", ") || "yo'q" : String(v);
}
function tune(g) {
  const schema = S.me.settings, free = can("groups"), draft = draftOf(`group:${g.chat_id}`), parts = h("div", { class: "stack" }), wrap = h("div", { class: "stack" }, parts);
  const now = (k) => (k in draft ? draft[k] : g.settings[k]);
  const put = (k, v) => { if (same(v, g.settings[k])) delete draft[k]; else draft[k] = v; save(); };
  const control = (k) => {
    const f = schema[k], text = [h("b", { text: f.label }), f.about ? h("small", { text: f.about }) : null];
    if (f.kind === "bool") return h("label", { class: "toggle" }, h("span", null, text), h("input", { type: "checkbox", role: "switch", checked: !!now(k), disabled: !free, onchange: (e) => put(k, e.target.checked) }));
    if (f.kind === "pick") return h("div", { class: "opt" }, h("span", null, text), select(Object.entries(f.options), String(now(k)), (v) => put(k, typeof g.settings[k] === "number" ? Number(v) : v), { "aria-label": f.label, disabled: !free }));
    if (f.kind === "roles") return h("div", { class: "pickroles" }, f.roles.map((c) => h("button", { type: "button", disabled: !free, "aria-pressed": String(now(k).includes(c)), onclick: (e) => {
      const off = now(k).includes(c) ? now(k).filter((x) => x !== c) : [...now(k), c]; put(k, off); e.currentTarget.setAttribute("aria-pressed", String(off.includes(c)));
    } }, role(c, 48), h("span", { text: roleName(c) }))));
    const timer = f.kind === "time", out = timer ? h("select", { class: "in", disabled: !free, "aria-label": f.label, onchange: (e) => set(Number(e.target.value)) }) : h("output");
    const show = () => { // vaqt: ro'yxatdan bir bosishda; 24 soatgacha − va + bilan yetib borish uzoq
      if (!timer) { out.textContent = shown(f, now(k)); return; }
      fill(out, [...new Set([...TIMES.filter((x) => x >= f.lo && x <= f.hi), now(k)])].sort((a, b) => a - b).map((x) => h("option", { value: x, text: dur(x) })));
      out.value = now(k);
    };
    const set = (v) => { put(k, Math.min(f.hi, Math.max(f.lo, v))); show(); };
    const step = (d) => { const v = now(k), big = !timer ? 1 : v + d >= 3600 ? 600 : v + d >= 300 ? 60 : f.step; set(Math.round((v + d * big) / big) * big); }; // qadam kattalashib boradi (/settings dagidek)
    show();
    return h("div", { class: timer ? "opt time" : "opt" }, h("span", null, text), h("span", { class: "stepper wide" }, h("button", { type: "button", disabled: !free, "aria-label": `${f.label}: kamaytirish`, onclick: () => step(-1) }, icon("minus", 18)), out, h("button", { type: "button", disabled: !free, "aria-label": `${f.label}: ko'paytirish`, onclick: () => step(1) }, icon("plus", 18))));
  };
  const draw = () => fill(parts, free ? null : sheet(null, note("Siz faqat ko'ra olasiz: o'zgartirish uchun «Guruhlar» huquqi kerak.")), PARTS.map(([title, keys]) => sheet(title, title === "O'chirilgan rollar" ? note("Bosib belgilangan rollar shu guruhda tushmaydi.") : null, keys.map(control))), sheet(null, note("O'yin turi, rol rasmlari va moderatsiya darhol kuchga kiradi, qolganlari keyingi o'yindan. Guruhda /settings bilan ham o'zgartirsa bo'ladi.")));
  draw();
  const save = saver(wrap, draft, { redraw: draw,
    changes: () => Object.keys(draft).map((k) => [schema[k].label, shown(schema[k], g.settings[k]), shown(schema[k], draft[k])]),
    save: async () => { g.settings = (await api(`/api/groups/${g.chat_id}/settings`, { json: draft })).settings; toast("Saqlandi"); },
  });
  return wrap;
}
