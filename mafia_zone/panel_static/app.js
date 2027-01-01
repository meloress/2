/* Admiral Mafia admin panel: manzillar jadvali va ishga tushirish. O'zak va sahifalar - panel/*.js */
import { S, api, can, loadMe, here, go, stopTimers, setTheme, tg } from "./panel/core.js";
import { badge, shell } from "./panel/ui.js";
import * as home from "./panel/home.js";
import * as people from "./panel/people.js";
import * as groups from "./panel/groups.js";
import * as messages from "./panel/messages.js";
import * as money from "./panel/money.js";
import * as system from "./panel/system.js";

const ROUTES = [
  [/^\/$/, home.now], [/^\/insights$/, home.insights],
  [/^\/users$/, people.all], [/^\/suspicious$/, people.suspicious], [/^\/users\/(\d+)(?:\/(\w+))?$/, people.profile],
  [/^\/live$/, groups.live], [/^\/live\/(-?\d+)$/, groups.stol], [/^\/groups$/, groups.all], [/^\/groups\/(-?\d+)(?:\/(\w+))?$/, groups.group],
  [/^\/messages$/, messages.compose], [/^\/messages\/history$/, messages.history],
  [/^\/payments(?:\/(all|income))?$/, money.payments], [/^\/payments\/(\d+)$/, money.receipt],
  [/^\/shop(?:\/(rewards))?$/, money.shop],
  [/^\/log$/, system.log], [/^\/search$/, system.search], [/^\/more$/, system.more],
  [/^\/settings(?:\/([\w-]+))?$/, system.settings],
  [/^\/login$/, () => go("/", { replace: true })], // eskirgan havola bosildi, lekin sessiya hali bor
];

S.render = async (y = 0) => {
  const view = (S.view += 1), { path } = here();
  stopTimers();
  document.querySelectorAll("dialog[open]").forEach((d) => d.close());
  if (!S.me) { system.login(); return; }
  const [m, draw] = ROUTES.map(([re, fn]) => [re.exec(path), fn]).find(([hit]) => hit) || [[], system.missing];
  const ready = draw(...m.slice(1));
  scrollTo(0, 0);
  await ready;
  if (y && view === S.view) scrollTo(0, y);
};

/* Kutayotgan cheklar soni menyuda doim ko'rinadi. */
async function receipts() {
  if (document.visibilityState !== "visible" || !can("payments")) return;
  try { badge("payments", (await api("/api/payments?kind=wait")).total); } catch (e) { /* keyingi daqiqada */ }
}

(async () => {
  setTheme();
  tg("web_app_ready");
  tg("web_app_expand");
  if (S.init) { // botdagi pastki "Admin panel" tugmasi: Telegram imzolagan ma'lumot bilan avtomatik kirish
    history.replaceState(null, "", "#/");
    try { await api("/api/tg-auth", { json: { init: S.init } }); } catch (e) { S.refused = e.status === 403; }
  }
  const font = document.fonts.load("900 20px Big").catch(() => {}); // sarlavha o'lchami shu shriftda hisoblanadi
  try { await loadMe(); shell(); } catch (e) { S.offline = e.status !== 401; }
  await Promise.race([font, new Promise((ok) => setTimeout(ok, 1500))]);
  S.render();
  receipts();
  setInterval(receipts, 60000);
})();
