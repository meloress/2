/* O'zak: DOM, so'rovlar, yozuv shakllari, manzillar va Telegram ko'prigi.
   innerHTML hech qayerda yo'q: har bir matn textContent orqali chiqadi (ismlarga ishonib bo'lmaydi). */
const start = new URLSearchParams(location.hash.slice(1)); // Telegram mini app shu yerga imzolangan ma'lumotini qo'yadi
export const S = { me: null, csrf: "", bot: "", view: 0, parent: "/", init: start.get("tgWebAppData") || "", render: () => {} };

// ---------- DOM ----------
const SVG = "http://www.w3.org/2000/svg";
const flat = (kids) => kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false);
export function h(tag, props, ...kids) {
  const svg = tag.startsWith("svg:");
  const el = svg ? document.createElementNS(SVG, tag.slice(4)) : document.createElement(tag);
  const { value, ...rest } = props || {};
  for (const [k, v] of Object.entries(rest)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") el.textContent = v;
    else if (k === "style") for (const [p, x] of Object.entries(v)) el.style.setProperty(p, x);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "checked") el.checked = true;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...flat(kids));
  if (value !== undefined && value !== null) el.value = value; // <select> uchun variantlardan keyin
  return el;
}
export const add = (el, ...kids) => { el.append(...flat(kids)); return el; };
export const fill = (el, ...kids) => { el.replaceChildren(...flat(kids)); return el; };

// ---------- ruxsat ----------
export const can = (perm) => !!S.me && (S.me.role === "owner" || S.me.perms.includes(perm)); // can("owner") - faqat bosh admin
export const ROLE = { owner: "Bosh admin", manager: "Menejer", moderator: "Moderator", cashier: "Kassir", viewer: "Kuzatuvchi" };

// ---------- so'rovlar ----------
export class ApiError extends Error { constructor(msg, status) { super(msg); this.status = status; } }
export async function api(path, { json, form, method } = {}) {
  const init = { method: method || (json !== undefined || form ? "POST" : "GET"), credentials: "same-origin", headers: {} };
  if (init.method !== "GET") init.headers["X-CSRF"] = S.csrf;
  if (json !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(json); }
  if (form) init.body = form;
  let res;
  try { res = await fetch(path, init); } catch (e) { throw new ApiError(init.method === "GET" ? "Serverga ulanib bo'lmadi. Internetni tekshiring." : "Server javobi kelmadi. Amal bajarilgan bo'lishi ham mumkin: avval natijasini tekshiring, keyin qayta bosing.", 0); }
  const data = await res.json().catch(() => ({}));
  if (res.ok) return data;
  if (S.me && res.status === 401) { S.me = null; S.ended = true; S.render(); }
  if (S.me && res.status === 403) refreshMe(); // ruxsati o'zgargan bo'lishi mumkin: menyu va tugmalar yangilansin
  throw new ApiError(data.error || `Xatolik (${res.status})`, res.status);
}
export async function loadMe() {
  const me = await api("/api/me");
  S.me = me; S.csrf = me.csrf; S.bot = me.bot; S.ended = false;
}
async function refreshMe() {
  const before = JSON.stringify([S.me.role, S.me.perms]);
  try { await loadMe(); } catch (e) { return; }
  if (S.me && JSON.stringify([S.me.role, S.me.perms]) !== before) S.render();
}

// ---------- yozuv shakllari ----------
const NF = new Intl.NumberFormat("ru-RU");
export const fmt = (n) => (n === null || n === undefined ? "–" : NF.format(n));
export const pct = (a, b) => (b ? Math.round((a / b) * 100) : 0);
const TZ = { timeZone: "Asia/Tashkent" };
const TIME = new Intl.DateTimeFormat("ru-RU", { ...TZ, hour: "2-digit", minute: "2-digit" });
const DATE = new Intl.DateTimeFormat("ru-RU", { ...TZ, day: "2-digit", month: "2-digit", year: "numeric" });
const DAY = new Intl.DateTimeFormat("en-CA", TZ); // 2027-01-31
const MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"];
export const time = (iso) => TIME.format(new Date(iso));
export const date = (iso) => (iso ? DATE.format(new Date(iso)) : "–");
export const stamp = (iso) => (iso ? `${date(iso)}, ${time(iso)}` : "–");
export const dayKey = (d = new Date()) => DAY.format(new Date(d));
export const hour = () => Number(new Intl.DateTimeFormat("en-GB", { ...TZ, hour: "2-digit", hourCycle: "h23" }).format(new Date()));
export const month = (key) => { const [y, m] = key.split("-"); return `${MONTHS[m - 1]} ${y}`; }; // "2027-01" -> "yanvar 2027"
export const dayMonth = (s) => { const [d, m] = s.split("."); return `${Number(d)}-${MONTHS[m - 1]}`; }; // "31.12" -> "31-dekabr"
export function dayName(iso, year = true) {
  const key = dayKey(iso);
  if (key === dayKey()) return "Bugun";
  if (key === dayKey(Date.now() - 864e5)) return "Kecha";
  const [y, m, d] = key.split("-");
  return `${Number(d)}-${MONTHS[m - 1]}${!year || y === dayKey().slice(0, 4) ? "" : ` ${y}`}`;
}
export function ago(iso) {
  if (!iso) return "–";
  const s = Math.max(0, (Date.now() - new Date(iso)) / 1000);
  if (s < 60) return "hozirgina";
  if (s < 3600) return `${Math.floor(s / 60)} daqiqa oldin`;
  if (s < 86400) return `${Math.floor(s / 3600)} soat oldin`;
  return s < 7 * 86400 ? `${dayName(iso, false)}, ${time(iso)}` : date(iso);
}
export function dur(sec) { // 95 -> "1 daqiqa 35 soniya"
  const d = Math.floor(sec / 86400), hr = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60), s = Math.round(sec % 60);
  return [d && `${d} kun`, hr && `${hr} soat`, m && `${m} daqiqa`, s && `${s} soniya`].filter(Boolean).slice(0, 2).join(" ") || "0 soniya";
}
export const clock = (sec) => { const s = Math.max(0, Math.round(sec)); return s < 3600 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` : `${Math.floor(s / 3600)} soat`; };
export const money = { dollars: "💵", diamonds: "💎" };

// ---------- Telegram mini app ----------
export function tg(type, data) {
  try {
    if (window.TelegramWebviewProxy) window.TelegramWebviewProxy.postEvent(type, JSON.stringify(data || {}));
    else if (window.external && "notify" in window.external) window.external.notify(JSON.stringify({ eventType: type, eventData: data || {} }));
  } catch (e) { /* Telegram'dan tashqarida */ }
}
export const buzz = (type) => tg("web_app_trigger_haptic_feedback", { type: "notification", notification_type: type });

// ---------- mavzu: kun / tun / auto (Telegram yoki qurilma mavzusi) ----------
const night = matchMedia("(prefers-color-scheme: dark)");
let tgDark = null;
function readTheme(p) {
  const c = /^#?([0-9a-f]{6})$/i.exec((p && p.bg_color) || "");
  if (c) { const n = parseInt(c[1], 16); tgDark = (n >> 16) * 0.3 + ((n >> 8) & 255) * 0.59 + (n & 255) * 0.11 < 128; }
}
try { readTheme(JSON.parse(start.get("tgWebAppThemeParams") || "{}")); } catch (e) { /* bo'sh */ }
export const themeChoice = () => { try { return localStorage.getItem("theme") || "auto"; } catch (e) { return "auto"; } };
export function setTheme(v) {
  if (v) try { localStorage.setItem("theme", v); } catch (e) { /* xotira yopiq */ }
  const want = themeChoice();
  document.documentElement.dataset.theme = want === "auto" ? ((tgDark === null ? night.matches : tgDark) ? "dark" : "light") : want;
  paint();
}
export function paint() { // Telegram oynasining tepasi va pasti ham shu rangda
  const css = getComputedStyle(document.body), c = (k) => css.getPropertyValue(k).trim();
  const head = c("--band") || "#E3121F";
  document.querySelector("meta[name=theme-color]").content = head;
  tg("web_app_set_header_color", { color: head });
  tg("web_app_set_background_color", { color: c("--page") });
  tg("web_app_set_bottom_bar_color", { color: c("--sheet") });
}
night.addEventListener("change", () => setTheme());

// ---------- manzillar: #/users/12?page=2 ----------
let at = (history.state && history.state.i) || 0; // ilova ichida nechanchi qadam: 0 bo'lsa "Orqaga" ota-sahifaga olib boradi
const scrolls = {};
history.scrollRestoration = "manual";
export function here() {
  const raw = location.hash.slice(1) || "/", i = raw.indexOf("?");
  return { path: (i < 0 ? raw : raw.slice(0, i)) || "/", q: new URLSearchParams(i < 0 ? "" : raw.slice(i + 1)) };
}
export function go(path, { replace = false } = {}) {
  scrolls[at] = scrollY;
  if (!replace) at += 1;
  history[replace ? "replaceState" : "pushState"]({ i: at }, "", `#${path}`);
  S.render();
}
export function back() { if (at > 0) history.back(); else go(S.parent, { replace: true }); }
addEventListener("popstate", () => {
  scrolls[at] = scrollY;
  at = (history.state && history.state.i) || 0;
  S.render(scrolls[at] || 0);
});
document.addEventListener("click", (e) => { // ichki havolalar: sahifa qayta yuklanmaydi, qadam hisoblanadi
  const a = e.target.closest && e.target.closest('a[href^="#/"]');
  if (!a || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  go(a.getAttribute("href").slice(1));
});
/* Ro'yxat holati manzilda turadi: "Orqaga" bosilganda o'sha qidiruv, filtr va sahifa qaytadi. */
export function query(defaults) {
  const { path, q } = here(), st = { ...defaults };
  for (const k of Object.keys(defaults)) if (q.has(k)) st[k] = typeof defaults[k] === "number" ? Math.max(0, Math.floor(Number(q.get(k))) || 0) : q.get(k);
  const str = () => new URLSearchParams(Object.entries(st).filter(([k, v]) => v !== defaults[k]).map(([k, v]) => [k, String(v)])).toString();
  return { st, url: (api_) => { const s = str(); return s ? `${api_}${api_.includes("?") ? "&" : "?"}${s}` : api_; },
    set(change) {
      if (here().path !== path) return; // sahifa almashib bo'lgan: kechikkan qidiruv yangi sahifaning manzilini buzmasin
      Object.assign(st, "page" in change || !("page" in st) ? change : { ...change, page: 0 });
      const s = str(); history.replaceState({ i: at }, "", `#${path}${s ? `?${s}` : ""}`); } };
}

// ---------- vaqt bo'yicha yangilash ----------
let timers = [];
export const stopTimers = () => { timers.forEach(clearInterval); timers = []; };
export function every(ms, fn) { timers.push(setInterval(() => { if (document.visibilityState === "visible" && !document.querySelector("dialog[open]")) fn(); }, ms)); }
export function debounce(fn, ms = 300) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

// Telegram hodisalari: o'zining "orqaga" tugmasi va mavzu almashishi
S.onBack = back;
const receiveEvent = (type, d) => {
  if (type === "back_button_pressed") S.onBack();
  if (type === "theme_changed") { readTheme(d && d.theme_params); setTheme(); }
};
window.Telegram = { WebView: { receiveEvent } };
window.TelegramGameProxy = { receiveEvent };
window.TelegramGameProxy_receiveEvent = receiveEvent;
