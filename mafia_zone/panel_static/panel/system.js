/* Jurnal, qidiruv, "Yana", Sozlamalar (adminlar, kartalar, so'zlar, sinov guruhlari, para qulfi, zaxira, ko'rinish) va kirish. */
import { S, ROLE, h, add, fill, api, can, fmt, time, stamp, dayName, debounce, query, here, go, themeChoice, setTheme } from "./core.js";
import { page, sheet, row, rows, icon, load, note, empty, avatar, who, clean, tag, field, input, select, toggle, seg, btn, busy, toast, wrong, dialog, sure, pager, userRow, SECTIONS, extra } from "./ui.js";

// ---------- jurnal ----------
const DID = {
  login: "panelga kirdi", balance: "balansni o'zgartirdi", item: "buyum sonini o'zgartirdi", pro: "Pro'ni o'zgartirdi", nickname: "nickname'ni o'chirdi", gift_demo: "sinov qutisi yubordi",
  ban: "blokladi", unban: "blokdan chiqardi", view_roles: "rollarni ko'rdi", stop_game: "o'yinni to'xtatdi", kick: "o'yindan chiqardi", testgame: "sinov o'yini ochdi",
  group_settings: "guruh sozlamalarini o'zgartirdi", leave_group: "botni guruhdan chiqardi", economy: "narx va mukofotlarni o'zgartirdi", cards: "to'lov kartalarini o'zgartirdi",
  couple_lock: "para qulfini o'zgartirdi", test_chats: "sinov guruhlarini o'zgartirdi", bad_words: "so'kinish so'zlarini o'zgartirdi", croc_words: "Sirli so'z so'zlarini o'zgartirdi",
  admin_set: "admin huquqini berdi", admin_remove: "adminlikdan oldi", payment: "to'lovni hal qildi", broadcast: "ko'pchilikka xabar yubordi", message: "bitta chatga xabar yubordi",
  broadcast_cancel: "xabar yuborishni to'xtatdi", broadcast_resume: "xabar yuborishni davom ettirdi", broadcast_recall: "xabarni qaytarib oldi", backup: "zaxira nusxa oldi", orders_chat: "cheklar keladigan joyni o'zgartirdi",
};
const PERM = { ban: ["Bloklash", "odamni bloklash va ochish, nickname o'chirish"], games: ["Jonli o'yinlar", "rollarni ko'rish va o'yinni to'xtatish"], groups: ["Guruhlar", "sozlamalar, botni guruhdan chiqarish"],
  balance: ["Balans", "pul, olmos, buyum va Pro berish"], messages: ["Xabarlar", "hammaga yoki bitta odamga xabar yuborish"], payments: ["To'lovlar", "cheklarni tasdiqlash, tushumni ko'rish"], shop: ["Do'kon", "narxlar va mukofotlar"] };
function device(ua) { // kirish: brauzer satri o'rniga qisqa nom
  if (ua === "mini app") return "Telegram ichidan";
  const os = [["Android", /Android/i], ["iPhone", /iPhone|iPad/i], ["Windows", /Windows/i], ["Mac", /Mac OS/i], ["Linux", /Linux/i]].find(([, re]) => re.test(ua));
  const br = [["Telegram", /Telegram/i], ["Edge", /Edg\//], ["Opera", /OPR\/|Opera/], ["Yandex", /YaBrowser/], ["Chrome", /Chrome\//], ["Firefox", /Firefox\//], ["Safari", /Safari\//]].find(([, re]) => re.test(ua));
  return `${br ? br[0] : "Brauzer"}${os ? `, ${os[0]}` : ""}`;
}
function said(l) { // tafsilot: kodlar o'rniga odam o'qiydigan so'zlar
  let t = l.details || "";
  if (l.action === "login") return device(t);
  if (l.action === "admin_set") { const [now, ...more] = t.split("; "), [r, p] = now.split(": "); return [`${ROLE[r] || r}${p ? `, ruxsatlari: ${p.split(", ").map((x) => (PERM[x] ? PERM[x][0] : x)).join(", ")}` : ""}`, ...more].join("; "); }
  if (l.action === "item") return t.replace(/^(\S+) (\S+) -> (\S+)$/, (m, c, d, n) => `${(S.me.items[c] || { name: c }).name} ${d}, endi ${n} ta`);
  return t.replace(" · ", ", ").replace(/ dollars\b/g, " 💵").replace(/ diamonds\b/g, " 💎");
}
function target(l) {
  if (!l.target) return null;
  if (l.action === "payment") return h("a", { class: "ln", href: `#/payments/${l.target}`, text: `TOP-${l.target}` });
  if (l.action.startsWith("broadcast")) return null;
  if (l.target_name) return h("a", { class: "ln", href: `#/${l.target.startsWith("-") ? "groups" : "users"}/${l.target}` }, who(l.target_name));
  return h("span", { text: l.target.replace(",", " va ") });
}
/* Bitta amal: kim, nima qildi, kimga. */
export const entry = (l, when = "day") => row({ cls: "log", lead: avatar(l.admin_id, l.admin), title: [who(l.admin), " ", h("span", { text: DID[l.action] || l.action })],
  sub: [target(l), target(l) && said(l) ? ": " : null, said(l)], end: h("time", { datetime: l.at, title: stamp(l.at), text: when === "time" ? time(l.at) : `${dayName(l.at)}, ${time(l.at)}` }) });

export function log() {
  const p = page({ key: "log", sub: "Kim, qachon, nima qilgan: panelda ham, botda ham." });
  const q = query({ admin: "", action: "", from: "", to: "", target: "", page: 0 }), box = h("div"), filters = h("div", { class: "filters" });
  const pick = (k) => (v) => { q.set({ [k]: v }); run(); };
  let filled = false;
  add(p.body, sheet(null, filters), sheet(null, box));
  const day = (k, label) => field(label, input({ type: "date", value: q.st[k], onchange: (e) => pick(k)(e.target.value) }));
  const reset = btn("Filtrlarni tozalash", () => go("/log", { replace: true }), "ghost");
  const run = () => load(box, q.url("/api/log"), (d) => {
    if (!filled) {
      filled = true;
      fill(filters, field("Admin", select([["", "Hammasi"], ...d.admins.map((a) => [String(a.id), clean(a.name)])], q.st.admin, pick("admin"))),
        field("Amal", select([["", "Hammasi"], ...d.actions.map((a) => [a, DID[a] ? DID[a][0].toUpperCase() + DID[a].slice(1) : a])], q.st.action, pick("action"))), day("from", "Shu kundan"), day("to", "Shu kungacha"), reset);
    }
    reset.hidden = !["admin", "action", "from", "to", "target"].some((k) => q.st[k]);
    return journal(d, q, run, "Bunday amal topilmadi. Filtrni yengillashtiring.");
  });
  return run();
}
/* Kunlarga ajratilgan jurnal (odam profilida ham shu). */
export function journal(d, q, run, none) {
  const days = [];
  for (const l of d.items) { const name = dayName(l.at); if (!days.length || days[days.length - 1][0] !== name) days.push([name, []]); days[days.length - 1][1].push(l); }
  return [d.items.length ? days.map(([name, ls]) => [h("h3", { class: "day", text: name }), rows(ls.map((l) => entry(l, "time")))]) : empty(none), pageBar(d, q, run)];
}
export const pageBar = (d, q, run) => pager(d, (n) => { q.set({ page: n }); run(); });

// ---------- umumiy qidiruv ----------
export function search() {
  const q = query({ q: "" }), box = h("div", { class: "stack" });
  const inp = input({ type: "search", class: "in", value: q.st.q, placeholder: "Ism, @username, ID, guruh, TOP-12", "aria-label": "Qidirish", maxlength: 64, enterkeyhint: "search", oninput: debounce(() => run()) });
  const p = page({ key: "home", lines: ["Qidiruv"], sub: "Bitta joydan odam, guruh yoki to'lov topiladi.", up: "/", fig: null, low: h("label", { class: "bigfind" }, icon("search", 22), inp) });
  add(p.body, box);
  const run = () => {
    const v = inp.value.trim(); q.set({ q: v });
    if (!v) { fill(box, sheet(null, empty("Yozishni boshlang: natija shu yerda chiqadi."))); return null; }
    return load(box, `/api/search?q=${encodeURIComponent(v)}`, (d) => {
      const out = [d.users.length ? sheet("Odamlar", rows(d.users.map((u) => userRow(u)))) : null,
        d.groups.length ? sheet("Guruhlar", rows(d.groups.map((g) => row({ href: `/groups/${g.chat_id}`, lead: avatar(g.chat_id, g.title), title: who(g.title), sub: String(g.chat_id) })))) : null,
        d.payments.length ? sheet("To'lovlar", rows(d.payments.map((o) => row({ href: `/payments/${o.id}`, lead: h("span", { class: "mark" }, icon("receipt", 20)), title: `TOP-${o.id}`, sub: [who(o.payer.name), `, ${fmt(o.amount)} so'm`] })))) : null];
      return out.some(Boolean) ? out : sheet(null, empty(`«${v}» bo'yicha hech narsa topilmadi.`));
    });
  };
  if (!q.st.q) setTimeout(() => inp.focus(), 60);
  return run();
}

// ---------- "Yana" va kirish ----------
const themes = () => seg([["light", "Kun"], ["dark", "Tun"], ["auto", "Avto"]], themeChoice(), (v) => setTheme(v), "Ko'rinish");
export function more() {
  const p = page({ key: "more", lines: ["Yana"], sub: "Qolgan bo'limlar va o'zingiz.", fig: null, up: "/" });
  const mine = S.me.role === "owner" ? "Hamma huquq" : S.me.perms.map((k) => PERM[k][0]).join(", ") || "Faqat ko'rish";
  add(p.body, sheet(null, rows(extra().map((k) => row({ href: SECTIONS[k].path, lead: h("span", { class: "mark", "data-s": k }, icon(SECTIONS[k].icon, 22)), title: SECTIONS[k].name })))),
    sheet("Siz", rows(row({ href: `/users/${S.me.id}`, lead: avatar(S.me.id, S.me.name), title: who(S.me.name), sub: `${ROLE[S.me.role]}. ${mine}` }))),
    sheet("Ko'rinish", themes()),
    sheet("Bot", rows(S.bot ? row({ href: `https://t.me/${S.bot}`, out: true, lead: h("span", { class: "mark" }, icon("send", 20)), title: `@${S.bot}`, sub: "Ishlayapti. Telegramda ochish" }) : null,
      row({ onclick: logout, lead: h("span", { class: "mark bad" }, icon("out", 20)), title: "Paneldan chiqish" }))));
}
async function logout() {
  if (await sure({ title: "Paneldan chiqasizmi?", text: "Qayta kirish uchun botdagi «Admin panel» tugmasini bosasiz.", ok: "Chiqish" }) === null) return;
  try { await api("/api/logout", { method: "POST" }); } catch (e) { /* baribir chiqamiz */ }
  S.me = null; S.render();
}
export async function login() {
  const q = here().q, old = q.get("err") === "link";
  document.body.dataset.s = "home";
  const text = S.offline ? "Server javob bermayapti. Internetni tekshirib, qayta urinib ko'ring." : old ? "Kirish havolasi eskirgan yoki ishlatilgan. Botdan yangisini oling."
    : S.refused ? "Siz panel adminlari ro'yxatida yo'qsiz. Huquqni bosh admin beradi." : S.ended ? "Sessiya tugadi yoki huquqingiz olib tashlandi. Qaytadan kiring." : "Parol yo'q: kimligingizni Telegram tasdiqlaydi.";
  const link = h("div");
  fill(document.getElementById("app"), h("main", { class: "gate" }, h("img", { src: "/static/panel/art/qorovul.webp", alt: "" }), h("h1", { class: "big" }, h("span", { text: "Panel" }), h("span", { text: "qulflangan" })), h("p", { text }), link));
  if (S.offline) { fill(link, btn("Qayta urinish", () => location.reload(), "main")); return; }
  if (!S.bot) try { S.bot = (await api("/api/public")).bot; } catch (e) { /* pastda aytiladi */ }
  if (S.me) return;
  fill(link, S.bot ? [h("a", { class: "btn main", href: `https://t.me/${S.bot}?start=panel`, target: "_blank", rel: "noopener noreferrer" }, icon("send", 20), "Botni ochish"),
    h("ol", null, h("li", { text: "Bot chatida pastdagi «Admin panel» tugmasini bosing" }), h("li", { text: "Kompyuterda: botga /panel yozing va kelgan tugmani bosing. Havola 5 daqiqa, sessiya 12 soat ishlaydi" }))]
    : h("p", { text: "Bot hali ishga tushmagan. Bir ozdan keyin sahifani yangilang." }));
}
export function missing() {
  const p = page({ key: "home", lines: ["Sahifa", "yo'q"], sub: "Manzil noto'g'ri yoki eskirgan.", fig: null, up: "/" });
  add(p.body, sheet(null, h("a", { class: "btn main", href: "#/", text: "Bosh menyuga qaytish" })));
}

// ---------- sozlamalar ----------
const PAGES = {
  admins: ["Adminlar", "Kimga qanday huquq berilgan", "key", admins], cards: ["To'lov kartalari", "O'yinchilar pul o'tkazadigan kartalar", "card", cards],
  "bad-words": ["So'kinish so'zlari", "Guruhlarda o'chiriladigan qo'shimcha so'zlar", "book", badWords], "croc-words": ["Sirli so'z so'zlari", "O'yinda chiqadigan so'zlar ro'yxati", "book", crocWords],
  "test-chats": ["Sinov guruhlari", "Tarqatmani o'zingizda sinash uchun", "flask", testChats], "couple-lock": ["Para qulfi", "Hazil: para /uncouple qila olmaydi", "ring", coupleLock],
  backup: ["Zaxira nusxa", "Baza har kuni botga fayl bo'lib keladi", "save", backup], look: ["Ko'rinish", "Kun, Tun yoki avtomatik", "sun", look],
};
export function settings(name) {
  if (name && (!PAGES[name] || (name !== "look" && !can("owner")))) return missing();
  if (!name) {
    const p = page({ key: "settings", sub: can("owner") ? "Faqat bosh admin ko'radigan sozlamalar." : "Qolgan sozlamalarni bosh admin boshqaradi.", up: "/" });
    add(p.body, sheet(null, rows(Object.entries(PAGES).filter(([k]) => k === "look" || can("owner")).map(([k, [title, sub, ic]]) => row({ href: `/settings/${k}`, lead: h("span", { class: "mark" }, icon(ic, 22)), title, sub })))));
    return null;
  }
  const [title, sub, , draw] = PAGES[name], p = page({ key: "settings", slim: true, name: title, sub, up: "/settings" });
  return draw(p.body);
}
function look(body) { add(body, sheet(null, themes(), note("Avto: Telegram yoki qurilmangiz mavzusiga qarab almashadi. Tanlov shu qurilmada saqlanadi."))); }

function admins(body) {
  const box = h("div");
  add(body, sheet(null, box));
  const draw = (d) => [rows(d.items.map((a) => { const o = a.role === "owner"; return row({ onclick: o ? null : () => edit(d, a), href: o ? `/users/${a.id}` : null, lead: avatar(a.id, a.name), title: [who(a.name || String(a.id)), tag(ROLE[a.role], o ? "good" : "")],
    sub: o ? "Hamma huquq" : a.perms.map((k) => PERM[k][0]).join(", ") || "Faqat ko'rish" }); })),
  btn("Admin qo'shish", () => edit(d, null), "main wide", "plus"), note("Kimga huquq bersangiz, uning bot chatida pastda «Admin panel» tugmasi chiqadi. O'chirilgan admin 15 soniya ichida paneldan chiqadi.")];
  const put = (d) => fill(box, draw(d)), stopped = (d) => (d.stopped ? `, kutayotgan ${d.stopped} ta xabari bekor qilindi` : "");
  function edit(d, a) { // rol tanlansa kalitlar standartga qaytadi, keyin har birini alohida o'zgartirsa bo'ladi
    let r = a ? a.role : "moderator", perms = new Set(a ? a.perms : d.presets[r]);
    const kim = a ? null : input({ placeholder: "Telegram ID yoki @username", maxlength: 64 }), keys = h("div"), about = h("small");
    const drawKeys = () => { fill(keys, Object.entries(PERM).map(([k, [label, hint]]) => toggle(label, perms.has(k), (on) => { if (on) perms.add(k); else perms.delete(k); }, { hint }))); };
    const had = new Set(a ? a.perms : []), yes = (on) => (on ? "bor" : "yo'q");
    const save = btn("Davom etish", async () => {
      const v = kim ? kim.value.trim() : String(a.id);
      if (!/^(@[A-Za-z0-9_]{3,32}|\d{3,18})$/.test(v)) { wrong(kim, "Raqamli ID yoki @username yozing"); return; }
      const changes = [["Rol", a ? ROLE[a.role] : "yo'q", ROLE[r]], ...(a ? Object.keys(PERM).map((k) => [PERM[k][0], yes(had.has(k)), yes(perms.has(k))])
        : [["Huquqlar", "yo'q", Object.keys(PERM).filter((k) => perms.has(k)).map((k) => PERM[k][0]).join(", ") || "faqat ko'rish"]])].filter(([, x, y]) => x !== y);
      dlg.close(); // xabarcha oynaning ostida qolmasin
      if (!changes.length) { toast("O'zgarish yo'q"); return; }
      const ok = await sure({ title: a ? [who(a.name || String(a.id)), ": huquqlar"] : `${v}: yangi admin`, ok: "Saqlash",
        text: !a ? "Bu odam panelga kira oladi." : had.has("messages") && !perms.has("messages") ? "Vaqtini belgilab qo'ygan xabarlari bo'lsa, bekor qilinadi." : "", changes });
      if (ok === null) return;
      await busy(null, async () => { const d2 = await api("/api/admins", { json: { who: v, role: r, perms: [...perms] } }); put(d2); toast(`Saqlandi${stopped(d2)}`); });
    }, "main");
    const drop = a ? btn("Adminlikdan olish", async () => {
      dlg.close();
      if (await sure({ title: "Adminlikdan olish", text: [who(a.name || String(a.id)), " panelga boshqa kira olmaydi. Vaqtini belgilab qo'ygan xabarlari bo'lsa, ular ham bekor qilinadi."], ok: "Adminlikdan olish", bad: true }) === null) return;
      await busy(null, async () => { const d2 = await api(`/api/admins/${a.id}`, { method: "DELETE" }); put(d2); toast(`Adminlikdan olindi${stopped(d2)}`); });
    }, "quiet") : null;
    const dlg = dialog(h("h2", null, a ? who(a.name || String(a.id)) : "Yangi admin"), kim ? field("Kim", kim, "U avval botga /start yozgan bo'lishi kerak") : null,
      field("Rol", select(Object.keys(d.presets).map((k) => [k, ROLE[k]]), r, (v) => { r = v; perms = new Set(d.presets[v]); drawKeys(); })), about, keys, h("div", { class: "pair" }, drop || btn("Orqaga", () => dlg.close()), save));
    drawKeys();
  }
  return load(box, "/api/admins", draw);
}

const SLOTS = [["uz", "O'zbekistondan to'lovlar", "Humo yoki Uzcard: O'zbekistondagi o'yinchilar shu kartaga to'laydi"], ["xorij", "Chet eldan to'lovlar", "Rossiya va boshqa davlatlar, masalan Uzum Bank Visa. Chet el banki bankka ulangan telefon raqamini ham so'raydi"]];
const SHORT = { uz: "O'zbekiston", xorij: "Chet el" }; // tasdiqlash jadvalida
const CARD = [["n", "Karta raqami", "8600 1234 5678 9012", 23, "numeric"], ["o", "Karta egasi", "Ali Valiyev", 40, "text"], ["t", "Bankka ulangan telefon", "+998 90 123 45 67", 20, "tel"], ["b", "Bank", "Uzum Bank", 30, "text"]];
function cards(body) {
  const box = h("div", { class: "stack" });
  add(body, box);
  const view = (k, v) => (k === "n" ? (v || "").replace(/\D/g, "").replace(/(.{4})(?=.)/g, "$1 ") : k === "t" ? (v || "").replace(/\D/g, "").replace(/^(998)(\d\d)(\d{3})(\d\d)(\d\d)$/, "$1 $2 $3 $4 $5").replace(/^(?=.)/, "+") : (v || "").replace(/\s+/g, " ").trim()) || "yo'q"; // server ham shunday tozalaydi
  return load(box, "/api/cards", (d) => {
    const inp = {};
    const blocks = SLOTS.map(([slot, title, hint]) => {
      const c = d.cards[slot] || {}; inp[slot] = {};
      return sheet(title, note(hint), h("div", { class: "form" }, CARD.map(([k, label, ph, max, mode]) => field(label, inp[slot][k] = input({ value: c[k] || "", placeholder: ph, maxlength: max, inputmode: mode }))),
        field("Karta turi", inp[slot].k = select([["", "Tanlanmagan"], ...d.types.map((t) => [t, t])], c.k || ""))));
    });
    const save = btn("Kartalarni saqlash", async (b) => {
      const out = {};
      for (const [slot] of SLOTS) {
        out[slot] = Object.fromEntries(Object.entries(inp[slot]).map(([k, el]) => [k, el.value.trim()]));
        const n = out[slot].n.replace(/\D/g, "").length;
        if (out[slot].n && (n < 13 || n > 19)) { wrong(inp[slot].n, "Karta raqami 16 ta raqamdan iborat"); return; }
      }
      const changes = SLOTS.flatMap(([slot]) => [...CARD, ["k", "Karta turi"]].map(([k, label]) => [[h("small", { text: `${SHORT[slot]}: ` }), label], view(k, (d.cards[slot] || {})[k]), view(k, out[slot][k])])).filter(([, was, now]) => was !== now);
      if (!changes.length) { toast("O'zgarish yo'q"); return; }
      if (await sure({ title: "Kartalarni saqlash", text: "O'yinchilar yangi to'lovlarda shu kartalarni ko'radi. Raqamni yana bir bor tekshiring.", changes, ok: "Saqlash" }) === null) return;
      await busy(b, async () => { await api("/api/cards", { json: out }); toast("Kartalar saqlandi"); S.render(); });
    }, "main wide");
    return [blocks, sheet(null, save, note(`Ikkalasi to'ldirilsa, to'lov oynasida «O'zbekistondan / Chet eldan» tanlovi chiqadi. Bo'sh qoldirilgan karta o'chadi.${d.env ? " O'zbekiston kartasi bo'sh bo'lsa, serverdagi CARD_NUMBER ishlatiladi." : ""}`))];
  });
}

/* Har qatorga bitta so'z: uchala ro'yxat sahifasi bir xil. */
function wordsPage(body, path, key, { label, about, rows: n, placeholder, done }) {
  const box = h("div");
  add(body, sheet(null, note(about), box));
  const split = (t) => new Set(t.split(/[\n,]/).map((x) => x.trim()).filter(Boolean));
  const draw = (d) => {
    const old = new Set(d[key].map(String)), area = h("textarea", { class: "in", rows: n, placeholder, spellcheck: "false", value: d[key].join("\n") });
    const save = btn("Saqlash", async (b) => {
      const now = split(area.value), plus = [...now].filter((w) => !old.has(w)), minus = [...old].filter((w) => !now.has(w)), some = (a) => (a.length ? `${a.length} ta: ${a.slice(0, 6).join(", ")}${a.length > 6 ? " va yana" : ""}` : "yo'q");
      if (!plus.length && !minus.length) { toast("O'zgarish yo'q"); return; }
      if (await sure({ title: "O'zgarishlarni saqlash", ok: "Saqlash", bad: minus.length > 20, text: [h("b", { text: "Qo'shiladi: " }), some(plus), h("br"), h("b", { text: "O'chadi: " }), some(minus)] }) === null) return;
      await busy(b, async () => { const r = await api(path, { json: { [key]: area.value } }); toast(done(r)); fill(box, draw(r)); });
    }, "main wide");
    return [field(`${label} (${fmt(old.size)} ta)`, area), save];
  };
  return load(box, path, draw);
}
function badWords(body) {
  return wordsPage(body, "/api/bad-words", "words", { label: "Qo'shimcha so'zlar", rows: 8, placeholder: "har qatorga bitta so'z", done: () => "Saqlandi, darhol ishlaydi",
    about: "Asosiy o'zbekcha va ruscha lug'at botning o'zida bor. Bu yerga qo'shimchalarini yozing: 3–40 harf, so'z boshi bo'yicha ushlanadi, lotin, kirill va yashirib yozilgani ham. Faqat so'kinish filtri yoqilgan guruhlarda ishlaydi." });
}
function crocWords(body) {
  return wordsPage(body, "/api/croc-words", "words", { label: "Faol so'zlar", rows: 16, placeholder: "har qatorga bitta so'z yoki ibora", done: (r) => `Saqlandi: +${r.added}, −${r.removed}, jami ${fmt(r.words.length)}`,
    about: "Boshlovchiga shu ro'yxatdan tasodifiy so'z chiqadi. Lotin harflari, o' va g' uchun oddiy apostrof. Qatorni o'chirsangiz so'z o'yindan chiqadi, yangi qator darhol qo'shiladi." });
}
function testChats(body) {
  return wordsPage(body, "/api/test-chats", "chats", { label: "Guruh ID'lari", rows: 4, placeholder: "-1001234567890", done: () => "Saqlandi, darhol ishlaydi",
    about: "Bu guruhlarda «1 soniyadan tez bosgan ololmaydi» qoidasi faqat siz uchun o'chadi. Ko'pi bilan 5 ta guruh, har qatorga bitta ID." });
}
function coupleLock(body) {
  const box = h("div");
  add(body, sheet(null, note("Hazil uchun, ikkalasi rozi bo'lsa. Qulflangan para /uncouple qila olmaydi. Bir vaqtda bitta para; hali para bo'lmasa, shu zahoti para qilinadi va eski paralari uziladi."), box));
  const draw = (d) => {
    const a = input({ inputmode: "numeric", placeholder: "Telegram ID", maxlength: 16 }), b = input({ inputmode: "numeric", placeholder: "Telegram ID", maxlength: 16 });
    const names = d.lock.map((u, i) => [i ? " va " : null, who(u.name), ` (${u.id})`]);
    const send = async (el, json, q, done) => { if (await sure(q) !== null) await busy(el, async () => { fill(box, draw(await api("/api/couple-lock", { json }))); toast(done); }); };
    return [d.lock.length ? [rows(d.lock.map((u) => userRow(u))), btn("Qulfni olib tashlash", (el) => send(el, { clear: true }, { title: "Qulfni olib tashlash", text: [names, " endi /uncouple qila oladi."], ok: "Olib tashlash" }, "Qulf olib tashlandi"), "wide")] : note("Hozir hech kim qulflanmagan."),
      h("h3", { text: d.lock.length ? "Boshqa parani qulflash" : "Parani qulflash" }), h("div", { class: "form" }, field("1-o'yinchi", a), field("2-o'yinchi", b)),
      btn("Qulflash", (el) => {
        for (const i of [a, b]) if (!/^\d+$/.test(i.value.trim())) { wrong(i, "ID raqamlardan iborat"); return null; }
        return send(el, { a: a.value.trim(), b: b.value.trim() }, { title: "Parani qulflash", text: `${a.value.trim()} va ${b.value.trim()} para bo'ladi va qulflanadi. Eski paralari uziladi.`, ok: "Qulflash", bad: true }, "Para qulflandi");
      }, "main wide")];
  };
  return load(box, "/api/couple-lock", draw);
}
function backup(body) {
  const box = h("div");
  add(body, sheet(null, box));
  return load(box, "/api/backup", (d) => [h("p", { class: "lead-text" }, d.day ? ["Oxirgi nusxa: ", h("b", { text: dayName(d.day) })] : "Hali birorta nusxa kelmagan."),
    note(`Bot har kuni soat ${d.hour}:00 dan keyin butun bazani fayl qilib, shaxsiy chatingizga yuboradi. Fayl sizda turgani uchun server buzilsa ham ma'lumot yo'qolmaydi.`),
    btn("Hozir nusxa olish", async (b) => {
      if (await sure({ title: "Zaxira nusxa", text: "Baza fayli botdagi shaxsiy chatingizga keladi. Katta bazada bir necha daqiqa ketadi.", ok: "Nusxa olish" }) === null) return;
      await busy(b, async () => { await api("/api/backup", { method: "POST" }); toast("Tayyorlanyapti: fayl botda keladi"); });
    }, "main wide", "save")]);
}
