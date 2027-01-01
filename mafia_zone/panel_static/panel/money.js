/* To'lovlar (kutayotgan cheklar, hamma to'lovlar, tushum, bitta chek) va Do'kon (narxlar, mukofotlar). */
import { S, h, add, fill, api, can, fmt, ago, stamp, month, dayMonth, every, query, go } from "./core.js";
import { page, sheet, rows, row, load, note, empty, who, person, tag, icon, facts, number, select, seg, btn, busy, toast, sure, dialog, saver, draftOf, pager, role, badge } from "./ui.js";
import { columns } from "./charts.js";

// ---------- to'lovlar ----------
const STATUS = { paid: ["Javob kutyapti", "warn"], approved: ["Tasdiqlangan", "good"], rejected: ["Rad etilgan", "bad"], new: ["Chek kelmagan", ""], cancelled: ["Bekor qilingan", ""], expired: ["Vaqti o'tgan", ""] };
const WHY = { n: "Pul kelmadi", s: "Summa boshqa", c: "Chek emas" };
const KINDS = [["all", "Hamma to'lovlar"], ["approved", "Tasdiqlangan"], ["rejected", "Rad etilgan"], ["unpaid", "Chek kelmagan"], ["stars", "Telegram Stars"]];
const som = (n) => `${fmt(n)} so'm`;
const what = (o) => (o.pro_tier ? `Pro ${o.pro_tier}` : o.pro_days ? `Pro, ${o.pro_days} kun` : `${fmt(o.diamonds)} 💎`);
const TABS = (n) => [["/payments", "Kutayotganlar", n], ["/payments/all", "Hamma to'lovlar"], ["/payments/income", "Tushum"]];

export function payments(tab) {
  const p = page({ key: "payments", sub: "Karta cheklari va Telegram Stars.", tabs: TABS() });
  if (!can("payments")) { add(p.body, sheet(null, empty("To'lovlarni ko'rish uchun «To'lovlar» huquqi kerak. Uni bosh admin beradi."))); return null; }
  return { all: every_, income }[tab] ? { all: every_, income }[tab](p) : waiting(p);
}
const line = (wait) => (o) => row({ href: o.kind === "card" ? `/payments/${o.id}` : `/users/${o.payer.id}`, lead: h("span", { class: `mark ${o.kind === "stars" ? "star" : ""}`, text: o.kind === "stars" ? "⭐" : null }, o.kind === "stars" ? null : icon("receipt", 20)),
  title: [who(o.payer.name), o.status && !wait ? tag(...STATUS[o.status]) : null, o.dup ? tag("Chek takror", "bad") : null], sub: `${o.kind === "card" ? `TOP-${o.id}, ` : ""}${what(o)}`, end: [h("b", { text: o.kind === "stars" ? `${fmt(o.amount)} ⭐` : som(o.amount) }), h("small", { text: ago(o.at) })] });
function waiting(p) {
  const q = query({ page: 0 }), box = h("div");
  add(p.body, sheet(null, box));
  const run = (quiet) => load(box, q.url("/api/payments?kind=wait"), (d) => {
    p.sub.textContent = d.total ? `${fmt(d.total)} ta chek javob kutyapti. Birinchi kelgani tepada.` : "Hamma cheklar ko'rib chiqilgan.";
    badge("payments", d.total);
    return d.items.length ? [rows(d.items.map(line(true))), pager(d, (n) => { q.set({ page: n }); run(); })] : empty("Kutayotgan chek yo'q. Yangisi kelsa, shu yerda chiqadi va botda ham xabar keladi.");
  }, { quiet });
  every(15000, () => run(true));
  return run(false);
}
function every_(p) {
  const q = query({ kind: "all", user: "", page: 0 }), box = h("div");
  const run = () => load(box, q.url("/api/payments?kind=all").replace("kind=all&kind=", "kind="), (d) => [d.items.length ? rows(d.items.map(line(false))) : empty("Bunday to'lov topilmadi."), pager(d, (n) => { q.set({ page: n }); run(); })]);
  add(p.body, sheet(null, select(KINDS, q.st.kind, (v) => { q.set({ kind: v }); run(); }, { "aria-label": "Qaysi to'lovlar" }),
    q.st.user ? h("p", { class: "note" }, "Faqat bitta odamniki: ", h("a", { class: "ln", href: `#/users/${q.st.user}`, text: `ID ${q.st.user}` }), ". ", h("a", { class: "ln", href: "#/payments/all", text: "Hammasini ko'rish" })) : null, box));
  return run();
}
function income(p) {
  const box = h("div", { class: "stack" });
  add(p.body, box);
  const WHEN = [["today", "Bugun"], ["week", "7 kun"], ["month", "Shu oy"], ["last_month", "O'tgan oy"], ["total", "Jami"]];
  const days = (d, k) => d.days.map((r, i) => ({ v: r[k], title: dayMonth(r.date), tick: i % 7 === 1 ? r.date : "" }));
  const part = (title, d, k, unit) => sheet(title, h("div", { class: "nums five" }, WHEN.map(([w, name]) => h("div", { class: "num" }, h("span", { text: name }), h("b", { text: fmt(d[k][w]) })))),
    d.days.some((r) => r[k]) ? columns(days(d, k), { unit: (v) => `${fmt(v)} ${unit}`, label: `${title}: oxirgi 30 kun` }) : note("Oxirgi 30 kunda tushum bo'lmagan."));
  return load(box, "/api/income", (d) => [part("Karta orqali, so'm", d, "som", "so'm"), part("Telegram Stars, ⭐", d, "stars", "⭐"),
    sheet("Oylar bo'yicha", h("div", { class: "scroll" }, h("table", { class: "grid" }, h("thead", null, h("tr", null, h("th", { text: "Oy" }), h("th", { text: "Karta, so'm" }), h("th", { text: "Stars" }))),
      h("tbody", null, [...d.months].reverse().map((m) => h("tr", null, h("th", { text: month(m.month) }), h("td", { text: fmt(m.som) }), h("td", { text: fmt(m.stars) }))))))),
    sheet(null, note("Tasdiqlangan cheklar va to'langan Stars hisoblanadi. So'm va Stars qo'shilmaydi: ular alohida pul."))]);
}

/* Bitta chek: rasm, kimdan-kimga, qaror. Qarordan keyin navbatdagisi ochiladi. */
export function receipt(id) {
  const p = page({ key: "payments", slim: true, name: `TOP-${id}`, up: "/payments" }), box = h("div", { class: "stack" });
  add(p.body, box);
  return load(box, `/api/payments/${id}`, (d) => {
    const o = d.item, self = [o.payer.id, o.target.id].includes(S.me.id) && !can("owner"), gift = o.payer.id !== o.target.id;
    fill(p.sub, tag(...STATUS[o.status]), ` ${som(o.amount)}`);
    const open = btn("Chekni botda ochish", (b) => busy(b, async () => { await api(`/api/payments/${id}/check`, { method: "POST" }); toast("Chek botda shaxsiy chatingizga yuborildi"); }), "wide", "send");
    const pic = h("div", { class: "check" });
    if (o.has_check) {
      const src = `/api/payments/${id}/check`, img = h("img", { src, alt: "To'lov cheki", onerror: () => fill(pic, empty("Chek bu yerda ochilmadi (PDF bo'lishi mumkin). Uni botda oching.")) });
      fill(pic, h("button", { type: "button", "aria-label": "Chekni kattalashtirish", onclick: () => dialog(h("img", { class: "zoom", src, alt: "To'lov cheki" }), btn("Yopish", () => document.querySelector("dialog[open]").close(), "wide")) }, img));
    } else fill(pic, empty("Chek yuborilmagan."));
    const decide = async (b, decision, ok) => {
      if (ok === null) return;
      await busy(b, async () => {
        const r = await api(`/api/payments/${id}`, { json: { decision } }).catch((e) => { if (e.status === 400) S.render(); throw e; }); // boshqa admin ulgurgan: sahifa haqiqiy holatni ko'rsatsin
        toast(decision === "1" ? `Tasdiqlandi: ${what(o)} berildi` : "Rad etildi, odamga sababi yozildi");
        if (r.next) go(`/payments/${r.next}`, { replace: true }); else go("/payments", { replace: true });
      });
    };
    const yes = btn("Tasdiqlash", async (b) => decide(b, "1", await sure({ title: "To'lovni tasdiqlash", text: "Pul kartaga tushganini bank ilovasida tekshirdingizmi?", changes: [["Tushishi kerak", "", som(o.amount)], ["Oladi", "", [who(o.target.name), `, ${what(o)}`]]], ok: "Ha, tasdiqlash" })), "main", "check");
    const no = btn("Rad etish", async (b) => {
      let why = "n";
      const ok = await sure({ title: "To'lovni rad etish", text: "Sababi odamga yoziladi.", extra: seg(Object.entries(WHY), why, (v) => { why = v; }, "Sabab"), ok: "Rad etish", bad: true });
      return decide(b, why, ok);
    }, "quiet", "x");
    return [o.dup ? sheet(null, note(["Shu chek avval ham yuborilgan: ", h("a", { class: "ln", href: `#/payments/${o.dup}`, text: `TOP-${o.dup}` }), ". Bitta chek bilan ikki marta to'lab bo'lmaydi."], "hot")) : null,
      h("div", { class: "split" }, sheet(null, pic, o.has_check ? open : null),
        sheet(null, facts([["To'lagan", person(o.payer)], gift ? ["Kimga", person(o.target)] : null, ["Nima uchun", o.pro_tier ? `${what(o)}, 7 kunga` : what(o)], ["Summa", h("b", { text: som(o.amount) })], ["Buyurtma vaqti", stamp(o.at)], ["Avvalgi to'lovlari", o.paid_before ? `${fmt(o.paid_before)} ta` : "yo'q, birinchisi"],
          o.reason ? ["Rad sababi", WHY[o.reason]] : null, o.admin ? ["Hal qilgan", who(o.admin.name)] : null]),
        o.status === "paid" && self ? note("O'zingizning to'lovingizni bosh admin hal qiladi.") : null),
        o.status === "paid" ? (self ? null : h("div", { class: "pair stick" }, no, yes)) : d.next ? h("div", { class: "pair stick" }, h("a", { class: "btn main", href: `#/payments/${d.next}`, text: "Navbatdagi chek" })) : null)];
  });
}

// ---------- do'kon ----------
const ECON = [["reward_win", "G'alaba mukofoti", "O'yinda yutgan har bir o'yinchiga", 0, 1e5, "💵"], ["reward_play", "Ishtirok mukofoti", "Yutqazganga ham beriladi. 0 bo'lsa, faqat yutganlar oladi", 0, 1e5, "💵"],
  ["ref_bonus", "Taklif bonusi", "Do'sti havola orqali botga kirishi bilan taklif qilganga", 0, 1e5, "💵"], ["diamond_rate", "Olmos kursi", "1 olmos necha dollarga almashadi", 1, 1e6, "💵"]];
const GROUPS = { shop: [1e6, "💵"], shop_gems: [1000, "💎"], role_picks: [1000, "💎"] };
const itemName = (k) => (S.me.items[k] || { name: k }).name;

export function shop(tab) {
  const free = can("shop"), p = page({ key: "shop", sub: free ? "O'zgarish darhol ishlaydi, botni qayta yoqish shart emas." : "Narxlarni ko'rasiz. O'zgartirish uchun «Do'kon» huquqi kerak.", tabs: [["/shop", "Narxlar"], ["/shop/rewards", "Mukofotlar"]] });
  const box = h("div", { class: "stack" }), draft = draftOf("shop"), cells = {}; // kalit: "shop.shield", "off.shield", "reward_win"
  add(p.body, box);
  return load(box, "/api/economy", ({ values: v }) => {
    const was = (key) => { const [g, k] = key.split("."); return k === undefined ? v[g] : g === "off" ? v.shop_off.includes(k) : v[g][k]; };
    const put = (key, now) => { if (String(now) === String(was(key))) delete draft[key]; else draft[key] = now; save(); };
    const bounds = (key) => { const g = key.split(".")[0], e = ECON.find(([k]) => k === g); return e ? [e[3], e[4]] : [1, GROUPS[g][0]]; };
    const good = (key, x) => { const [lo, hi] = bounds(key); return /^\d+$/.test(x) && Number(x) >= lo && Number(x) <= hi; };
    const price = (key, label, unit) => {
      const [lo, hi] = bounds(key), el = cells[key] = number({ value: key in draft ? draft[key] : was(key), min: lo, max: hi, disabled: !free, "aria-label": `${label}: narx`, oninput: () => { const x = el.value.trim(); el.toggleAttribute("aria-invalid", !good(key, x)); put(key, x); } });
      return h("span", { class: "price" }, el, h("span", { text: unit, "aria-hidden": "true" }));
    };
    const item = (g) => ([k]) => h("div", { class: "opt ware" }, h("span", null, h("b", { text: itemName(k) }), h("small", { text: (S.me.items[k] || {}).about || "" })),
      g === "shop" ? h("label", { class: "sold" }, h("input", { type: "checkbox", role: "switch", checked: !("off." + k in draft ? draft["off." + k] : was("off." + k)), disabled: !free, "aria-label": `${itemName(k)}: sotuvda`, onchange: (e) => put(`off.${k}`, !e.target.checked) }), h("small", { text: "Sotuvda" })) : null, price(`${g}.${k}`, itemName(k), GROUPS[g][1]));
    const parts = h("div", { class: "stack" }), wrap = h("div", { class: "stack" }, parts);
    const draw = () => fill(parts, tab === "rewards" ? sheet("Mukofotlar va kurs", ECON.map(([k, name, about, , , unit]) => h("div", { class: "opt" }, h("span", null, h("b", { text: name }), h("small", { text: about })), price(k, name, unit))))
      : [sheet("Dollarga sotiladi", note("Pro o'yinchilarga darajasiga qarab 5, 10 yoki 15% arzonroq."), Object.entries(v.shop).map(item("shop"))),
        sheet("Olmosga sotiladi", note("Olmos narxlarida Pro chegirmasi yo'q."), Object.entries(v.shop_gems).map(item("shop_gems"))),
        sheet("Rol tanlash", note("Keyingi o'yinda shu rol tushadi. Narxi olmosda."), h("div", { class: "picksgrid" }, Object.keys(v.role_picks).map((k) => h("div", { class: "pickrole" }, role(k, 48), h("b", { text: itemName(`r_${k}`).replace(/^\S+\s/, "") }), price(`role_picks.${k}`, itemName(`r_${k}`), "💎")))))]);
    draw();
    const label = (key) => { const [g, k] = key.split("."); return k === undefined ? ECON.find(([x]) => x === g)[1] : g === "role_picks" ? itemName(`r_${k}`) : itemName(k); };
    const shown = (key, x) => { const g = key.split(".")[0]; return g === "off" ? (x ? "sotilmaydi" : "sotuvda") : `${/^\d+$/.test(x) ? fmt(Number(x)) : x || "bo'sh"} ${GROUPS[g] ? GROUPS[g][1] : "💵"}`; };
    const save = saver(wrap, draft, { redraw: draw,
      changes: () => Object.keys(draft).map((k) => [label(k), shown(k, was(k)), shown(k, draft[k])]),
      check: () => { const bad = Object.keys(draft).find((k) => !k.startsWith("off.") && !good(k, draft[k])); if (!bad) return true; const [lo, hi] = bounds(bad); toast(`${label(bad)}: ${fmt(lo)} dan ${fmt(hi)} gacha butun son yozing`, "bad"); if (cells[bad]) cells[bad].focus(); return false; },
      save: async () => {
        const out = {}, off = new Set(v.shop_off);
        for (const [key, x] of Object.entries(draft)) { const [g, k] = key.split("."); if (k === undefined) out[g] = Number(x); else if (g === "off") off[x ? "add" : "delete"](k); else (out[g] = out[g] || {})[k] = Number(x); }
        if (Object.keys(draft).some((k) => k.startsWith("off."))) out.shop_off = [...off];
        Object.assign(v, (await api("/api/economy", { json: out })).values);
        toast("Saqlandi, bot darhol ishlatadi");
      },
    });
    return wrap;
  });
}
