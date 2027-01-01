/* Ko'rinadigan qismlar: bo'lim plakati, menyu, ro'yxat, tugma, oyna, xabarcha va "stol" (jonli o'yin). */
import { S, h, add, fill, api, can, fmt, clock, go, back, here, ROLE, tg, buzz, paint, debounce } from "./core.js";

// ---------- belgilar (24x24, chiziqli) ----------
const ICON = {
  home: "M4 11.5 12 4l8 7.5V20h-5.5v-5.5h-5V20H4z",
  people: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.3-3.9 2.9-6 6.5-6s6.2 2.1 6.5 6M16 4.3a3.5 3.5 0 0 1 0 6.5M18 14.6c2.1.8 3.3 2.6 3.5 5.4",
  table: "M12 16.5a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zM10.7 2.8a1.3 1.3 0 1 0 2.6 0 1.3 1.3 0 1 0-2.6 0M18.7 7.4a1.3 1.3 0 1 0 2.6 0 1.3 1.3 0 1 0-2.6 0M18.7 16.6a1.3 1.3 0 1 0 2.6 0 1.3 1.3 0 1 0-2.6 0M10.7 21.2a1.3 1.3 0 1 0 2.6 0 1.3 1.3 0 1 0-2.6 0M2.7 16.6a1.3 1.3 0 1 0 2.6 0 1.3 1.3 0 1 0-2.6 0M2.7 7.4a1.3 1.3 0 1 0 2.6 0 1.3 1.3 0 1 0-2.6 0",
  send: "M21 3.5 10.5 14M21 3.5 14.5 20.5l-4-6.5L3.5 10z",
  receipt: "M5 3h14v18l-2.3-1.7L14.3 21 12 19.3 9.7 21l-2.4-1.7L5 21zM9 8h6M9 12h6",
  shop: "M4 9h16l-1.2 11H5.2zM8.5 9V7a3.5 3.5 0 0 1 7 0v2",
  log: "M12 7v5l3.5 2M12 21a9 9 0 1 0-8.7-6.7M3 20v-5.5h5.5",
  gear: "M4 7h9M19 7h1M4 17h1M11 17h9M16 9.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM8 19.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  more: "M4 7h16M4 12h16M4 17h16",
  search: "M10.5 17.5a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20.5 20.5l-5-5",
  back: "M14.5 5.5 8 12l6.5 6.5", next: "M9.5 5.5 16 12l-6.5 6.5",
  plus: "M12 5v14M5 12h14", minus: "M5 12h14", x: "M6 6l12 12M18 6 6 18", check: "M4.5 12.5 10 18 19.5 7",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1", link: "M10 14 20 4M14 4h6v6M18 14v6H4V6h6",
  warn: "M12 4 2.5 20h19zM12 10v4.5M12 17.3v.1", clock: "M12 7v5l3.5 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z",
  image: "M4 4h16v16H4zM4 16l4.5-4.5L14 17M13 14.5l2.5-2.5 4.5 4.5M15.5 9v.1", out: "M10 20H5V4h5M15 16l4-4-4-4M19 12H10",
  sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 3v1.5M12 19.5V21M3 12h1.5M19.5 12H21M5.6 5.6l1.1 1.1M17.3 17.3l1.1 1.1M5.6 18.4l1.1-1.1M17.3 6.7l1.1-1.1",
  moon: "M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z", auto: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 3v18",
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  card: "M3 6h18v12H3zM3 10h18M7 14.5h3", book: "M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM9 8.5h6M9 12h6", flask: "M9 3h6M10 3v6l-5 9.5c-.6 1.3.2 2.5 1.6 2.5h10.8c1.4 0 2.2-1.2 1.6-2.5L14 9V3M7.5 15h9",
  ring: "M12 21a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM9 3h6l-3 5z", save: "M12 3v11M7.5 10 12 14.5 16.5 10M4 17v4h16v-4", key: "M8 16a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zM12.5 11.5H21V15M17.5 11.5V14.5",
};
export const icon = (name, size = 22) => h("svg:svg", { class: "ic", viewBox: "0 0 24 24", width: size, height: size, "aria-hidden": "true" }, h("svg:path", { d: ICON[name] }));

// ---------- bo'limlar ----------
export const SECTIONS = {
  home: { name: "Bosh sahifa", short: "Bosh", path: "/", icon: "home" },
  people: { name: "Foydalanuvchilar", short: "Odamlar", path: "/users", icon: "people", fig: "komissar" },
  groups: { name: "Guruhlar", short: "Guruhlar", path: "/live", icon: "table", fig: "town" },
  messages: { name: "Xabarlar", short: "Xabar", path: "/messages", icon: "send", fig: "jurnalist" },
  payments: { name: "To'lovlar", path: "/payments", icon: "receipt", fig: "konchi", perm: "payments" }, // huquqi yo'qlarga menyuda chiqmaydi
  shop: { name: "Do'kon", path: "/shop", icon: "shop", fig: "aferist" },
  log: { name: "Jurnal", path: "/log", icon: "log", fig: "donishmand" },
  settings: { name: "Sozlamalar", path: "/settings", icon: "gear", fig: "qorovul" },
};
const allowed = (k) => !SECTIONS[k].perm || can(SECTIONS[k].perm);
export const extra = () => ["payments", "shop", "log", "settings"].filter(allowed); // telefonda "Yana" ichida
const badges = {}; // bo'lim -> kutayotgan ishlar soni (To'lovlar: cheklar)
export function badge(key, n) { badges[key] = n; drawMenus(); }

const $app = document.getElementById("app");
let els = null, section = null, tap = { x: innerWidth / 2, y: innerHeight };
addEventListener("pointerdown", (e) => { tap = { x: e.clientX, y: e.clientY }; }, { passive: true });

function navLink(key, text, size) {
  const s = SECTIONS[key], n = badges[key];
  return h("a", { href: `#${s.path}`, "aria-current": key === section ? "page" : null }, icon(s.icon, size), h("span", { text }), n ? h("i", { class: "badge", text: fmt(n) }) : null);
}
function drawMenus() {
  if (!els) return;
  fill(els.nav, Object.keys(SECTIONS).filter(allowed).map((k) => navLink(k, SECTIONS[k].name, 22)));
  const rest = extra(), inMore = rest.includes(section) || section === "more", n = rest.reduce((a, k) => a + (badges[k] || 0), 0);
  fill(els.dock, ["home", "people", "groups", "messages"].map((k) => navLink(k, SECTIONS[k].short, 24)),
    h("a", { href: "#/more", "aria-current": inMore ? "page" : null }, icon("more", 24), h("span", { text: "Yana" }), n ? h("i", { class: "badge", text: fmt(n) }) : null));
}
export function shell() {
  const q = h("input", { class: "in", type: "search", id: "find", placeholder: "Qidirish", "aria-label": "Odam, guruh yoki to'lov raqamini qidirish", autocomplete: "off", maxlength: 64 });
  q.addEventListener("keydown", (e) => { if (e.key === "Enter" && q.value.trim()) { go(`/search?q=${encodeURIComponent(q.value.trim())}`); q.value = ""; } });
  const nav = h("nav", { class: "nav", "aria-label": "Bo'limlar" }), dock = h("nav", { class: "dock", "aria-label": "Bo'limlar" }), main = h("main", { id: "main" });
  els = { nav, dock, main };
  section = null;
  fill($app, h("div", { class: "app" },
    h("aside", { class: "rail" }, h("a", { class: "brand", href: "#/" }, "Admiral", h("br"), "Mafia"),
      h("label", { class: "railfind" }, icon("search", 18), q, h("kbd", { text: "/" })), nav,
      h("a", { class: "me", href: "#/more" }, avatar(S.me.id, S.me.name), h("span", null, who(S.me.name), h("small", { text: ROLE[S.me.role] })))),
    main, dock));
}
document.addEventListener("keydown", (e) => { // "/" - qidiruv
  if (e.key !== "/" || e.ctrlKey || e.metaKey || !els || document.querySelector("dialog[open]") || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
  e.preventDefault();
  const f = document.getElementById("find");
  if (f.offsetParent) f.focus(); else go("/search");
});

const pen = document.createElement("canvas").getContext("2d");
const ems = (lines) => { pen.font = "900 100px Big"; return (Math.max(...lines.map((l) => pen.measureText(l).width)) / 100).toFixed(2); }; // eng uzun qator kengligi (em): yozuv qahramonga tegmaydigan o'lchamda chiqadi
/* Sahifa: tepada plakat (orqaga, bosh menyu, qidiruv, sarlavha), ostida varaqlar va mazmun.
   lines - ulkan yozuv qatorlari; slim - ichki sahifa (odam, guruh, chek): ism oddiy shriftda, qahramonsiz. */
export function page({ key, lines, name, sub, tabs, fig, slim, up, low }) {
  if (!els) shell();
  const s = SECTIONS[key] || SECTIONS.home, before = section && section !== key ? getComputedStyle(document.body).getPropertyValue("--band") : null;
  section = key;
  S.parent = up || (here().path === s.path ? "/" : s.path);
  document.body.dataset.s = key;
  paint();
  const atHome = here().path === "/";
  tg("web_app_setup_back_button", { is_visible: !atHome });
  drawMenus();
  const subEl = h("p", { class: "sub" }, sub), body = h("div", { class: "body" });
  const title = slim ? h("h1", { class: "name" }, h("bdi", { text: clean(name) })) : h("h1", { class: "big" }, lines ? lines.map((l) => h("span", { text: l })) : [h("span", { class: "wide", text: s.name }), h("span", { class: "narrow", text: s.short || s.name })]);
  const setLines = (ls) => { fill(title, ls.map((l) => h("span", { text: l }))); title.style.setProperty("--n", ems(ls)); };
  if (!slim) { if (lines) setLines(lines); else { title.style.setProperty("--n", ems([s.short || s.name])); title.style.setProperty("--nw", ems([s.name])); } }
  const say = h("div", { class: "say" }, title, subEl);
  const band = h("header", { class: `band${slim ? " slim" : ""}` },
    h("div", { class: "acts" }, atHome ? h("span", { class: "logo", text: "Admiral Mafia" }) : [
      h("button", { type: "button", class: "ab", onclick: back }, icon("back", 20), "Orqaga"),
      h("a", { class: "ab", href: "#/" }, icon("home", 20), "Bosh menyu")],
    atHome ? null : h("a", { class: "ab find", href: "#/search", "aria-label": "Qidirish" }, icon("search", 22))),
    say,
    fig !== null && !slim ? h("img", { class: `fig ${fig || s.fig}`, src: `/static/panel/art/${fig || s.fig}.webp`, alt: "" }) : null, low);
  if (before) { // yangi bo'lim rangi barmoq tekkan joydan yoyiladi
    const box = els.main.getBoundingClientRect();
    for (const [k, v] of [["--was", before], ["--x", `${tap.x - box.left}px`], ["--y", `${Math.min(tap.y, 320)}px`]]) band.style.setProperty(k, v);
    band.classList.add("flood");
  }
  const bar = tabs ? h("nav", { class: "tabs", "aria-label": "Varaqlar" }, tabs.map(([path, label, n]) =>
    h("a", { href: `#${path}`, "aria-current": here().path === path ? "page" : null }, label, n ? h("i", { class: "badge", text: fmt(n) }) : null))) : null;
  fill(els.main, band, bar, body);
  if (bar) { const on = bar.querySelector("[aria-current]"); if (on) bar.scrollLeft = on.offsetLeft - 60; }
  document.title = `${name ? clean(name) : s.name} | Admiral Mafia`;
  const head = (text, ...under) => { // ichki sahifaning sarlavhasi: ma'lumot kelganda va har yangilanishda
    fill(say, h("h1", { class: "name" }, h("bdi", { text: clean(text) })), h("div", { class: "sub" }, under));
    document.title = `${clean(text)} | Admiral Mafia`;
  };
  return { body, sub: subEl, lines: setLines, head };
}

// ---------- holatlar ----------
export const sheet = (title, ...kids) => h("section", { class: "sheet" }, title ? (title instanceof Node ? title : h("h2", { text: title })) : null, kids);
export const headRow = (title, extra) => h("div", { class: "headrow" }, h("h2", { text: title }), extra);
export const note = (text, kind = "") => h("p", { class: `note ${kind}` }, text);
export const empty = (text, ...more) => h("div", { class: "empty" }, h("p", { text }), more);
const wait = (n = 4) => h("div", { class: "wait", "aria-label": "Yuklanmoqda" }, Array.from({ length: n }, () => h("i")));
/* So'rov natijasini box ichiga chizadi. Eskirgan javob (boshqa sahifa yoki yangi so'rov) tashlab yuboriladi.
   quiet - o'zi yangilanish: uzilishlar ko'rsatilmaydi, lekin narsaning o'zi yo'qolgan bo'lsa (o'yin tugadi) aytiladi. */
export async function load(box, path, draw, { quiet = false } = {}) {
  const view = S.view, turn = (box._turn = (box._turn || 0) + 1), fresh = () => view === S.view && turn === box._turn;
  if (!quiet) fill(box, wait());
  try {
    const d = await api(path);
    if (fresh()) fill(box, draw(d));
  } catch (e) {
    if (!(e.status >= 0)) console.error(e); // so'rov emas, chizishdagi xato: jim yutilmasin
    if (fresh() && (!quiet || e.status === 404)) fill(box, e.status >= 0 ? failed(e, () => load(box, path, draw)) : failed(new Error("Sahifani chizib bo'lmadi")));
  }
}
export const failed = (e, retry) => empty(e.message, retry ? h("button", { type: "button", class: "btn", text: "Qayta urinish", onclick: retry }) : null);

// ---------- ro'yxat ----------
/* Ko'rinmas va yozuv yo'nalishini buzadigan belgilarsiz: ismdagi U+202E butun gapni teskari qilib qo'yadi. */
export const clean = (name) => (name || "").replace(/[\u061c\u200b\u200c\u200e\u200f\u2028-\u202f\u2060-\u206f\u3164\ufeff]/g, "").trim() || "Ismsiz";
const NAME = (name) => { const s = [...clean(name)]; return s.length > 40 ? `${s.slice(0, 39).join("")}…` : s.join(""); }; // juda uzun ism qatorni buzmasin
export const avatar = (id, name) => h("span", { class: "ava", "data-c": Math.abs(Number(id) || 0) % 6, "aria-hidden": "true", text: (NAME(name).match(/[\p{L}\p{N}]/u) || ["?"])[0].toUpperCase() });
export const who = (name) => h("bdi", { class: "who", text: NAME(name) });
export const person = (u) => h("a", { class: "ln", href: `#/users/${u.id}` }, who(u.name));
/* Qator: lead | sarlavha va izoh | o'ng tomondagi qiymat. href bo'lsa havola, onclick bo'lsa tugma. */
export function row({ href, onclick, lead, title, sub, end, cls = "", out }) {
  const tag = href ? "a" : onclick ? "button" : "div";
  return h(tag, { class: `row ${cls}`, href: href ? (out ? href : `#${href}`) : null, target: out ? "_blank" : null, rel: out ? "noopener noreferrer" : null, type: onclick ? "button" : null, onclick },
    lead ? h("span", { class: "lead" }, lead) : null, h("span", { class: "mid" }, h("b", null, title), sub ? h("small", null, sub) : null),
    end !== undefined && end !== null ? h("span", { class: "end" }, end) : null, href || onclick ? icon(out ? "link" : "next", 18) : null);
}
export const rows = (...items) => h("div", { class: "rows" }, items);
export const userRow = (u, end) => row({ href: `/users/${u.id}`, lead: avatar(u.id, u.name), title: [who(u.name), u.status === "banned" ? tag("Bloklangan", "bad") : u.status === "playing" ? tag("O'ynayapti", "good") : u.status === "new" ? tag("Yangi") : null],
  sub: u.username ? `@${u.username}` : `ID ${u.id}`, end });
export const facts = (pairs) => h("dl", { class: "facts" }, pairs.filter(Boolean).map(([k, v]) => h("div", null, h("dt", { text: k }), h("dd", null, v === null || v === undefined || v === "" ? "–" : v))));
export const tag = (text, kind = "") => h("i", { class: `tag ${kind}`, text });
export const role = (code, size = 40) => h("img", { class: "por", src: `/static/panel/art/r-${code}.webp`, width: size, height: size, alt: "", loading: "lazy" });
export const roleName = (code) => ((S.me.roles[code] || {}).name || code || "–").replace(/^\S+\s/, ""); // emojisiz: yonida portreti bor
export function pager(d, on) {
  const from = d.page * d.size, to = Math.min(d.total, from + d.size);
  if (d.total <= d.size && !d.page) return null;
  const btn = (dir, name, label, off) => h("button", { type: "button", class: "btn", disabled: off, onclick: () => { on(d.page + dir); document.querySelector(".tabs, .body").scrollIntoView(); } }, dir < 0 ? icon(name, 18) : null, label, dir > 0 ? icon(name, 18) : null);
  return h("nav", { class: "pager", "aria-label": "Sahifalar" }, btn(-1, "back", "Oldingi", !d.page), h("span", { text: d.items.length ? `${fmt(from + 1)}–${fmt(to)} / ${fmt(d.total)}` : `0 / ${fmt(d.total)}` }), btn(1, "next", "Keyingi", to >= d.total));
}
/* Sahifalangan ro'yxat: st - query(...) holati; draw(item, d) - bitta qator. */
export function list(box, url, st, draw, none, wrap = rows) {
  const run = () => load(box, st.url(url), (d) => [d.items.length ? wrap(d.items.map((x, i) => draw(x, d, i))) : empty(d.page ? "Bu sahifada hech narsa yo'q." : none), pager(d, (p) => { st.set({ page: p }); run(); })]);
  return run();
}

// ---------- kiritish maydonlari ----------
let ids = 0;
export function field(label, input, hint, quiet) { // quiet - yozuv faqat ekran o'quvchi uchun (tepada sarlavhasi bor)
  input.id = input.id || `f${++ids}`;
  const err = h("span", { class: "err", role: "alert" }), box = h("div", { class: "field" }, h("label", { class: quiet ? "sr" : null, for: input.id, text: label }), input, hint ? h("small", { text: hint }) : null, err);
  input._err = err;
  input.addEventListener("input", () => wrong(input, ""));
  return box;
}
export function wrong(input, msg) { if (input._err) input._err.textContent = msg; input.toggleAttribute("aria-invalid", !!msg); if (msg) input.focus(); return false; }
export const input = (props) => h("input", { class: "in", autocomplete: "off", ...props });
export const number = (props) => input({ type: "number", inputmode: "numeric", step: 1, ...props });
export const select = (options, value, on, props) => h("select", { class: "in", value, onchange: on ? (e) => on(e.target.value) : null, ...props }, options.map(([v, t]) => h("option", { value: v, text: t })));
export const toggle = (label, on, change, { hint, disabled } = {}) => h("label", { class: "toggle" }, h("span", null, label, hint ? h("small", { text: hint }) : null),
  h("input", { type: "checkbox", role: "switch", checked: on, disabled, onchange: (e) => change(e.target.checked) }));
export const seg = (options, value, on, label) => h("div", { class: "seg", role: "group", "aria-label": label }, options.map(([v, t]) => h("button", { type: "button", "aria-pressed": String(v === value), text: t, onclick: (e) => {
  for (const b of e.currentTarget.parentNode.children) b.setAttribute("aria-pressed", String(b === e.currentTarget));
  on(v);
} })));
export const btn = (text, onclick, cls = "", ic) => { const b = h("button", { type: "button", class: `btn ${cls}` }, ic ? icon(ic, 20) : null, text); b.addEventListener("click", () => onclick(b)); return b; };
/* Tugma ishi: ikki marta bosilmaydi, xato bo'lsa aytiladi. true - bajarildi. */
export async function busy(b, fn, err) {
  if (b && b.disabled) return false;
  if (b) { b.disabled = true; b.classList.add("busy"); }
  try { await fn(); return true; } catch (e) { if (e instanceof TypeError) console.error(e); if (err) err.textContent = e.message; else toast(e.message, "bad"); return false; } finally { if (b) { b.disabled = false; b.classList.remove("busy"); } }
}
/* Yuqoridagi qidiruv maydoni: yozish to'xtagach ishlaydi. */
export const finder = (placeholder, value, on) => h("label", { class: "finder" }, icon("search", 20), input({ type: "search", placeholder, "aria-label": placeholder, value, maxlength: 64, oninput: debounce((e) => on(e.target.value.trim())) }));

// ---------- xabarcha va oyna ----------
export function toast(msg, kind = "ok") {
  const t = h("div", { class: `toast ${kind}` }, icon(kind === "bad" ? "warn" : "check", 20), h("span", { text: msg }));
  add(document.getElementById("toasts"), t);
  buzz(kind === "bad" ? "error" : "success");
  setTimeout(() => t.remove(), kind === "bad" ? 7000 : 3800);
}
/* Oyna (<dialog>): fokus ichkarida qoladi, Esc yopadi. */
export function dialog(...kids) {
  const d = h("dialog", { onclick: (e) => { if (e.target === d) d.close(); } }, h("div", { class: "box" }, kids));
  d.addEventListener("close", () => d.remove());
  add(document.body, d);
  d.showModal();
  return d;
}
S.onBack = () => { const d = document.querySelector("dialog[open]"); if (d) d.close(); else back(); }; // Telegramning "orqaga" tugmasi
/* Tasdiqlash: title va text - matn yoki qismlar ro'yxati (ism gapga who() bilan kiradi), changes - [nima, eski, yangi],
   ask - [yozuv, namuna, uzunligi]. So'ralgan matn, aks holda "" qaytadi; orqaga qaytilsa null. */
export function sure({ title, text, changes, extra, ok, bad, ask, need }) {
  return new Promise((done) => {
    let answer = null;
    const inp = ask ? input({ maxlength: ask[2] || 200, placeholder: ask[1] || "" }) : null;
    const form = h("form", { method: "dialog", onsubmit: (e) => { if (inp && need && !inp.value.trim()) { e.preventDefault(); wrong(inp, "To'ldiring"); return; } answer = inp ? inp.value.trim() : ""; } },
      h("h2", null, title), text ? h("p", null, text) : null,
      changes && changes.length ? h("table", { class: "diff" }, h("tbody", null, changes.map(([k, a, b]) => h("tr", null, h("th", null, k), h("td", null, a), h("td", { class: "to" }, b))))) : null,
      extra, inp ? field(ask[0], inp) : null,
      h("div", { class: "pair" }, h("button", { type: "button", class: "btn", text: "Orqaga", onclick: () => d.close() }), h("button", { type: "submit", class: `btn ${bad ? "bad" : "main"}`, text: ok })));
    const d = dialog(form);
    d.addEventListener("close", () => done(answer));
  });
}
/* Saqlanmagan o'zgarishlar xotirada: boshqa bo'limga o'tib qaytsa ham turadi. */
const drafts = {};
export const draftOf = (key) => (drafts[key] = drafts[key] || {});
const unsaved = () => Object.values(drafts).some((d) => Object.keys(d).length);
addEventListener("beforeunload", (e) => { if (unsaved()) e.preventDefault(); }); // brauzerda; Telegramda - web_app_setup_closing_behavior
/* Pastdagi "saqlash" tasmasi: o'zgarish bo'lsa chiqadi. changes() - [nima, eski, yangi]; save() - so'rov; redraw() - bekor qilingandan keyin maydonlarni eski holiga qaytaradi. */
export function saver(box, draft, { changes, save, redraw, check }) {
  const bar = h("div", { class: "saver", hidden: true }); add(box, bar);
  const clear = () => { for (const k of Object.keys(draft)) delete draft[k]; draw(); };
  const draw = () => {
    const list_ = changes();
    bar.hidden = !list_.length;
    tg("web_app_setup_closing_behavior", { need_confirmation: unsaved() });
    if (list_.length) fill(bar, h("span", { text: `${list_.length} ta o'zgarish` }), btn("Bekor qilish", () => { clear(); redraw(); }, "ghost"),
      btn("Saqlash", async (b) => {
        if (check && !check()) return;
        if (await sure({ title: "O'zgarishlarni saqlash", changes: changes(), ok: "Saqlash" }) === null) return;
        if (await busy(b, save)) clear();
      }, "main"));
  };
  draw();
  return draw;
}
export async function copy(text, done = "Nusxalandi") { try { await navigator.clipboard.writeText(String(text)); toast(done); } catch (e) { toast("Nusxalab bo'lmadi", "bad"); } }

// ---------- stol: jonli o'yin ----------
export const PHASE = { night: "Tun", day: "Kun", voting: "Ovoz berish", confirm: "Osish tasdig'i", lobby: "Ro'yxat", round: "Sirli so'z" };
export const phase = (g, names = PHASE) => (g.phase === "night" || g.phase === "day" ? `${g.day}-${names[g.phase].toLowerCase()}` : names[g.phase]); // "3-tun": botning o'zida ham shunday
const SHORT = { ...PHASE, voting: "Ovoz", confirm: "Tasdiq", round: "So'z" };
export const KIND = { couple: "Para o'yini", teams: "Oq-Qora", croc: "Sirli so'z" };
/* Qolgan vaqt: serverning soniyasi bitta umumiy soat bilan har soniyada kamayadi. */
export const until = (left, tagName = "span", props) => h(tagName, { ...props, "data-until": left === null || left === undefined ? null : Date.now() + left * 1000, text: left === null || left === undefined ? "" : clock(left) });
setInterval(() => { for (const el of document.querySelectorAll("[data-until]")) el.textContent = clock((el.dataset.until - Date.now()) / 1000); }, 1000);
/* O'rinlar aylanada: n ta o'rin nechta halqaga sig'sa - shuncha. [x, y, r] ro'yxati, markaz (0,0). */
export function places(n, outer, big, small) {
  const room = (Rs, r) => Rs.reduce((a, R) => a + Math.floor((2 * Math.PI * R) / (r * 2.25)), 0);
  let r = Math.min(big, n ? (Math.PI * outer) / n / 1.12 : big), rings = [[outer, n]];
  if (r < small) {
    r = small;
    const Rs = [outer];
    while (room(Rs, r) < n && Rs[Rs.length - 1] > r * 5) Rs.push(Rs[Rs.length - 1] - r * 2.6);
    const sum = Rs.reduce((a, R) => a + R, 0);
    let left = n;
    rings = Rs.map((R, i) => { const k = i === Rs.length - 1 ? left : Math.round((n * R) / sum); left -= k; return [R, k]; });
  }
  return rings.flatMap(([R, k], ri) => Array.from({ length: k }, (_, i) => { const a = -Math.PI / 2 + ((i + (ri % 2) / 2) / k) * 2 * Math.PI; return [Math.cos(a) * R, Math.sin(a) * R, r]; }));
}
export function table(g) { // kichik stol: nuqtalar - o'yinchilar
  const dots = places(g.seats.length, 54, 5.5, 3.4);
  return h("svg:svg", { class: `stol ${g.phase}`, viewBox: "-62 -62 124 124", role: "img", "aria-label": `${PHASE[g.phase]}, tirik ${g.alive}, jami ${g.total}` },
    h("svg:circle", { class: "felt", r: g.seats.length > 31 ? 32 : 40 }),
    dots.map(([x, y, r], i) => h("svg:circle", { class: g.seats[i] ? "seat" : "seat dead", cx: x.toFixed(1), cy: y.toFixed(1), r: (g.seats[i] ? r : r * 0.8).toFixed(1) })),
    h("svg:text", { class: "ph", y: g.left === null ? 4 : -9 }, phase(g, SHORT)),
    until(g.left, "svg:text", { class: "cl", y: 15 }));
}
export function tableCard(g) {
  const sub = g.kind === "croc" ? [who(g.host.name), " tushuntiryapti"] : g.phase === "lobby" ? `${fmt(g.total)} kishi yozildi` : `${g.alive} tirik, ${g.total - g.alive} o'lgan`;
  return h("a", { class: "tcard", href: `#/live/${g.chat_id}` }, table(g), who(g.title), h("small", null, sub), KIND[g.kind] && g.kind !== "croc" ? tag(KIND[g.kind]) : null);
}
