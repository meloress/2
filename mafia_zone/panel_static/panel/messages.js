/* Xabarlar: yangi xabar (kimga > matn > ko'rish > yuborish) va tarix (to'xtatish, davom ettirish, qaytarib olish). */
import { S, h, add, fill, api, can, fmt, ago, time, stamp, dayName, dayKey, every, query, go } from "./core.js";
import { page, sheet, rows, row, load, note, empty, avatar, who, person, tag, icon, field, input, seg, btn, busy, toast, wrong, sure, finder, pager } from "./ui.js";

const TABS = [["/messages", "Yangi xabar"], ["/messages/history", "Tarix"]];
const AUD = { users: ["Hamma foydalanuvchilar", "Botga kirgan hamma odamning shaxsiy chatiga"], active: ["Faol foydalanuvchilar", "Oxirgi 7 kunda botdan foydalanganlarga"], groups: ["Hamma guruhlar", "Bot qo'shilgan guruhlarning o'ziga"] };
const LINK = /^(https?:\/\/|tg:\/\/)[^\s<>"']{1,500}$/i, PHOTO = ["image/jpeg", "image/png", "image/webp"];
const people = (n, groups) => `${fmt(n)} ${groups ? "guruhga" : "kishiga"}`;
const inTashkent = (at) => new Date(`${at}:00+05:00`);

// ---------- Telegram ko'rinishi ----------
const TAGS = "blockquote|tg-spoiler|strike|strong|code|del|ins|pre|em|a|b|i|s|u";
const MAP = { B: "b", STRONG: "b", I: "i", EM: "i", U: "u", INS: "u", S: "s", STRIKE: "s", DEL: "s", CODE: "code", PRE: "pre", BLOCKQUOTE: "blockquote" };
/* Matnni xavfsiz chizadi: DOMParser skript ishlatmaydi, faqat ruxsat etilgan teglar yangidan yasaladi. Begona «<» - oddiy belgi (serverdagi normalize_html bilan bir xil). */
function tgText(src) {
  const safe = src.replace(/&(?!(#\d+|#x[0-9a-fA-F]+|[a-zA-Z]+);)/g, "&amp;").replace(new RegExp(`<(?!/?(${TAGS})(\\s[^<>]*)?>)`, "g"), "&lt;");
  const walk = (from) => [...from.childNodes].map((n) => {
    if (n.nodeType === 3) return n.textContent;
    if (n.nodeType !== 1) return null;
    if (n.tagName === "A") { const href = n.getAttribute("href") || ""; return h(LINK.test(href) ? "a" : "span", LINK.test(href) ? { href, target: "_blank", rel: "noopener noreferrer" } : null, walk(n)); }
    if (n.tagName === "TG-SPOILER") return h("span", { class: "spoiler" }, walk(n));
    return MAP[n.tagName] ? h(MAP[n.tagName], null, walk(n)) : walk(n);
  });
  return h("div", { class: "txt" }, walk(new DOMParser().parseFromString(`<!doctype html><body>${safe}</body>`, "text/html").body));
}
const plain = (src) => tgText(src).textContent.replace(/\s+/g, " ").trim();
const bubble = ({ text, url, photo, buttons, at }) => h("div", { class: "tgchat" }, h("div", { class: "bubble" },
  url ? h("img", { src: url, alt: "Xabardagi rasm" }) : photo ? h("div", { class: "nopic" }, icon("image", 24), "Rasm") : null,
  text.trim() ? tgText(text) : url || photo ? null : h("div", { class: "txt dim", text: "Matn shu yerda ko'rinadi" }), h("time", { text: time(at || Date.now()) })),
buttons.filter((b) => b.text.trim()).map((b) => h("div", { class: "kb", text: b.text })));

// ---------- yangi xabar ----------
const blank = () => ({ kind: "users", to: null, text: "", file: null, url: null, buttons: [], later: false, at: "" });
let D = blank(); // qoralama: boshqa bo'limga o'tib qaytsa ham turadi
const step = (n, title) => h("h2", { class: "step" }, h("i", { text: n }), title);

export function compose() {
  if (!can("messages")) return history();
  const p = page({ key: "messages", sub: "Yuborishdan oldin qanday ko'rinishini ko'rasiz.", tabs: TABS });
  const to = h("div"), view = h("div"), sendBox = h("div", { class: "stack tight" }), wrap = h("div", { class: "compose" });
  let info = null, taken = false; // taken - boshqa xabar ketyapti: navbat bitta
  const limit = () => (D.file ? 1024 : 4096), one = () => D.kind === "one", total = () => (one() ? (D.to ? 1 : 0) : info ? info.counts[D.kind] : 0);

  // 1. kimga
  const pickOne = (x) => { D.to = x; drawTo(); drawSend(); }, ends = {}; // ends: sonlar keyin keladi, qidiruv maydoni qayta chizilmaydi
  function drawTo() {
    const found = h("div");
    fill(to, h("div", { class: "picks", role: "radiogroup", "aria-label": "Kimga" }, [...Object.entries(AUD), ["one", ["Bitta odam yoki guruh", "Ism, @username, ID yoki guruh nomi bo'yicha topasiz"]]].map(([k, [name, about]]) =>
      h("label", { class: "pick" }, h("input", { type: "radio", name: "aud", value: k, checked: D.kind === k, onchange: () => { D.kind = k; drawTo(); drawSend(); } }),
        h("span", null, h("b", { text: name }), h("small", { text: about })), k === "one" ? null : ends[k] = h("span", { class: "end", text: info ? fmt(info.counts[k]) : "" })))),
    !one() ? null : D.to ? rows(row({ onclick: () => pickOne(null), lead: avatar(D.to.id, D.to.name), title: who(D.to.name), sub: `${D.to.id < 0 ? "Guruh" : "Odam"}, ID ${D.to.id}. Boshqasini tanlash uchun bosing` }))
      : [finder("Odam yoki guruhni qidiring", "", (v) => {
        if (!v) { found._turn = (found._turn || 0) + 1; fill(found); return; }
        load(found, `/api/search?q=${encodeURIComponent(v)}`, (d) => { const all = [...d.users.map((u) => [u.id, u.name, u.username ? `@${u.username}` : `ID ${u.id}`]), ...d.groups.map((g) => [g.chat_id, g.title, "Guruh"])];
          return all.length ? rows(all.map(([id, name, sub]) => row({ onclick: () => pickOne({ id, name: name || String(id) }), lead: avatar(id, name), title: who(name), sub }))) : empty(`«${v}» bo'yicha hech kim topilmadi.`); });
      }), found]);
  }

  // 2. matn, rasm, tugmalar
  const count = h("small", { class: "count" }), photo = h("div"), links = h("div", { class: "stack tight" });
  const area = h("textarea", { class: "in", rows: 7, maxlength: 8000, value: D.text, placeholder: "Masalan: Bugun soat 20:00 da turnir boshlanadi!", oninput: () => { D.text = area.value; drawView(); } });
  const wrapSel = (open, close) => { const a = area.selectionStart, b = area.selectionEnd, v = area.value; area.value = D.text = v.slice(0, a) + open + v.slice(a, b) + close + v.slice(b); area.focus(); area.setSelectionRange(a + open.length, b + open.length); drawView(); };
  const mark = (label, name, open, close) => h("button", { type: "button", title: name, "aria-label": name, onclick: () => wrapSel(open, close) }, label);
  const addLink = async () => {
    const href = await sure({ title: "Havola qo'shish", ask: ["Manzil", "https://t.me/kanal", 512], need: true, ok: "Qo'shish" });
    if (href === null) return;
    if (!LINK.test(href)) { toast("Havola https:// yoki tg:// bilan boshlansin", "bad"); return; }
    wrapSel(`<a href="${href}">`, "</a>");
  };
  const tools = h("div", { class: "tools", role: "toolbar", "aria-label": "Matnni bezash" }, mark(h("b", { text: "B" }), "Qalin", "<b>", "</b>"), mark(h("i", { text: "I" }), "Kursiv", "<i>", "</i>"), mark(h("u", { text: "U" }), "Tagiga chizilgan", "<u>", "</u>"),
    mark(h("s", { text: "S" }), "Ustidan chizilgan", "<s>", "</s>"), mark("Spoiler", "Yashirin matn", "<tg-spoiler>", "</tg-spoiler>"), mark("Kod", "Kod (bosilsa nusxalanadi)", "<code>", "</code>"), h("button", { type: "button", title: "Havola", "aria-label": "Havola", onclick: addLink }, icon("link", 18)));
  const setPhoto = (f) => { if (D.url) URL.revokeObjectURL(D.url); D.file = f; D.url = f ? URL.createObjectURL(f) : null; drawPhoto(); drawView(); };
  function drawPhoto() {
    const file = h("input", { type: "file", class: "sr", accept: PHOTO.join(","), onchange: () => {
      const f = file.files[0];
      if (!f) return;
      if (!PHOTO.includes(f.type)) toast("Rasm JPG, PNG yoki WEBP bo'lsin", "bad"); else if (f.size > 10 * 1024 * 1024) toast("Rasm 10 MB dan katta", "bad"); else setPhoto(f);
    } });
    fill(photo, D.url ? h("div", { class: "pic" }, h("img", { src: D.url, alt: "Tanlangan rasm" }), h("span", { text: `${D.file.name}, ${fmt(Math.ceil(D.file.size / 1024))} KB` }), btn("Olib tashlash", () => setPhoto(null), "quiet", "x"))
      : h("label", { class: "btn" }, icon("image", 20), "Rasm qo'shish", file));
  }
  function drawLinks() {
    fill(links, D.buttons.map((b, i) => h("div", { class: "linkrow" }, field(`${i + 1}-tugma yozuvi`, b.a = input({ value: b.text, maxlength: 64, placeholder: "O'yinni guruhga qo'shish", oninput: (e) => { b.text = e.target.value; drawView(); } })),
      field("Havolasi", b.u = input({ value: b.url, maxlength: 512, inputmode: "url", placeholder: "https://t.me/...", oninput: (e) => { b.url = e.target.value.trim(); } })),
      h("button", { type: "button", class: "btn quiet only", "aria-label": `${i + 1}-tugmani o'chirish`, onclick: () => { D.buttons.splice(i, 1); drawLinks(); drawView(); } }, icon("x", 20)))),
    D.buttons.length < 6 ? btn("Tugma qo'shish", () => { D.buttons.push({ text: "", url: S.bot ? `https://t.me/${S.bot}?startgroup=true` : "" }); drawLinks(); D.buttons[D.buttons.length - 1].a.focus(); }, "", "plus") : note("Ko'pi bilan 6 ta tugma."));
  }

  // 3. ko'rinish
  function drawView() {
    const n = tgText(D.text).textContent.length, over = n > limit();
    count.textContent = `${fmt(n)} / ${fmt(limit())} belgi${D.file ? " (rasm bilan)" : ""}`;
    count.classList.toggle("over", over);
    fill(view, bubble(D));
  }
  function good() { // xato bo'lsa aytadi va o'sha joyga olib boradi
    const n = tgText(D.text).textContent.length;
    if (!D.text.trim() && !D.file) return wrong(area, "Matn yozing yoki rasm qo'shing");
    if (n > limit()) return wrong(area, `Matn ${fmt(limit())} belgidan oshmasin${D.file ? ": rasm bilan Telegram shuncha qo'yadi" : ""}`);
    for (const b of D.buttons) {
      if (!b.text.trim()) return wrong(b.a, "Yozuvini kiriting yoki tugmani o'chiring");
      if (!LINK.test(b.url)) return wrong(b.u, "https:// yoki tg:// bilan boshlansin");
    }
    return true;
  }
  const body = (more) => {
    const fd = new FormData();
    for (const [k, v] of Object.entries({ audience: one() ? String(D.to ? D.to.id : "") : D.kind, text: D.text, buttons: JSON.stringify(D.buttons.map((b) => ({ text: b.text.trim(), url: b.url }))), ...more })) fd.set(k, v);
    if (D.file) fd.set("photo", D.file, D.file.name || "photo.jpg");
    return fd;
  };
  const test = btn("Avval o'zimga yuborish", async (b) => { if (good()) await busy(b, async () => { await api("/api/broadcast", { form: body({ audience: "users", test: "1" }) }); toast("Botda o'zingizga yuborildi: qanday chiqqanini ko'ring"); }); }, "wide", "send");

  // 4. vaqti va yuborish
  function drawSend() {
    const n = total();
    taken = !!info && info.running !== null && !one() && !D.later;
    const local = (ms) => `${dayKey(ms)}T${time(ms)}`;
    const word = h("span"), go_ = btn(word, send, "main wide", "send");
    const sync = () => { // vaqt yozilayotganda maydonning o'zi qayta chizilmaydi: kursor joyida qoladi
      word.textContent = one() && !D.to ? "Kimgaligini tanlang" : D.later ? (D.at ? `${dayName(inTashkent(D.at))}, ${D.at.slice(11)} ga belgilash` : "Vaqtni tanlang") : one() ? "Yuborish" : `${people(n, D.kind === "groups")} yuborish`;
      go_.disabled = !n || taken || (D.later && !D.at);
    };
    const at = input({ type: "datetime-local", value: D.at, min: local(Date.now() + 6e4), max: local(Date.now() + 30 * 864e5), onchange: () => { D.at = at.value; sync(); } });
    sync();
    fill(sendBox, seg([[false, "Hozir"], [true, "Vaqtini belgilash"]], D.later, (v) => { D.later = v; drawSend(); }, "Qachon"), D.later ? field("Kun va soat (Toshkent vaqti)", at, "30 kungacha oldinga. Vaqti kelguncha Tarixda bekor qilsa bo'ladi.") : null,
      taken ? note(["Hozir boshqa xabar yuborilmoqda. ", h("a", { class: "ln", href: "#/messages/history", text: "Tarixda ko'rish" })], "hot") : null, go_,
      one() ? null : note("Sekundiga 20 tacha ketadi, o'yinlar sekinlashmaydi. Yuborilganini 48 soat ichida qaytarib olsa bo'ladi."));
  }
  async function send(b) {
    if (!good()) return;
    const whom = one() ? who(D.to.name) : `${AUD[D.kind][0]}, ${fmt(total())} ta`, when = D.later ? `${dayName(inTashkent(D.at))}, ${D.at.slice(11)} (Toshkent)` : "Hozir";
    if (await sure({ title: "Shu xabar yuborilsinmi?", changes: [["Kimga", "", whom], ["Qachon", "", when]], extra: bubble(D), ok: D.later ? "Belgilash" : "Yuborish" }) === null) return;
    await busy(b, async () => {
      const r = await api("/api/broadcast", { form: body({ send_at: D.later ? D.at : "" }) });
      toast(D.later ? "Vaqti belgilandi" : one() ? "Yuborildi" : `Yuborish boshlandi: ${people(r.total, D.kind === "groups")}`);
      if (D.url) URL.revokeObjectURL(D.url);
      D = blank();
      go("/messages/history");
    });
  }

  add(wrap, sheet(step(1, "Kimga"), to), sheet(step(2, "Matn"), tools, field("Xabar matni", area, null, true), count, photo, links), sheet(step(3, "Ko'rib chiqing"), view, test), sheet(step(4, "Yuboring"), sendBox));
  add(p.body, wrap);
  drawTo(); drawPhoto(); drawLinks(); drawView(); drawSend();
  const view_ = S.view;
  const refresh = async (quiet) => { try { info = await api("/api/broadcast"); } catch (e) { if (!quiet) toast(e.message, "bad"); return; } if (view_ !== S.view) return; for (const k of Object.keys(AUD)) ends[k].textContent = fmt(info.counts[k]); drawSend(); };
  const ask = query({ to: "" }).st.to; // odam yoki guruh sahifasidagi "Xabar yozish"
  if (/^-?\d+$/.test(ask) && !(D.to && String(D.to.id) === ask)) {
    D.kind = "one"; D.to = { id: Number(ask), name: ask }; drawTo();
    api(ask.startsWith("-") ? `/api/groups/${ask}` : `/api/users/${ask}`).then((x) => { if (D.to && String(D.to.id) === ask) { D.to.name = x.title || x.name || ask; if (view_ === S.view) drawTo(); } }, (e) => { if (view_ === S.view) { toast(e.message, "bad"); pickOne(null); } });
  }
  every(5000, () => { if (taken) refresh(true); }); // boshqasi tugagach «Yuborish» o'zi ochiladi
  return refresh();
}

// ---------- tarix ----------
const STATUS = { scheduled: ["Vaqti belgilangan", "warn"], running: ["Yuborilmoqda", "good"], done: ["Yuborildi", "good"], cancelled: ["To'xtatildi", ""], interrupted: ["Uzilib qolgan", "bad"], recalled: ["Qaytarib olingan", ""] };
export function history() {
  const p = page({ key: "messages", sub: "Yuborilganlar, kutayotganlar va uzilib qolganlar.", tabs: can("messages") ? TABS : null });
  const q = query({ page: 0 }), box = h("div"), open = new Set();
  let live = false, n = 0;
  add(p.body, box);
  const act = (path, ask, done) => async (b) => { if (await sure(ask) !== null) await busy(b, async () => { await api(path, { method: "POST" }); toast(done); run(true); }); };
  const run = (quiet) => load(box, q.url("/api/broadcast"), (d) => {
    live = d.running !== null;
    return d.items.length ? [h("div", { class: "stack" }, d.items.map((b) => cast(b, d))), sheet(null, pager(d, (x) => { q.set({ page: x }); run(); }) || note(`Jami ${fmt(d.total)} ta xabar.`))]
      : sheet(null, empty("Hali hech kimga xabar yuborilmagan.", can("messages") ? h("a", { class: "btn main", href: "#/messages", text: "Birinchisini yozish" }) : null));
  }, { quiet });
  function cast(b, d) {
    const back = d.running === b.id && d.job === "recall", tried = b.sent + b.blocked + b.failed, groups = b.audience === "groups" || (b.to && b.to.id < 0), part = (x) => ({ "flex-grow": x });
    const acts = !can("messages") ? [] : [
      b.status === "running" || b.can_resume ? btn("To'xtatish", act(`/api/broadcast/${b.id}/cancel`, { title: "Yuborishni to'xtatish", text: `Hali ${people(Math.max(0, b.total - tried), groups)} ketmagan, ularga bormaydi. Borganlari o'z joyida qoladi.`, ok: "To'xtatish", bad: true }, b.can_resume ? "To'xtatildi" : "To'xtatilyapti"), "quiet") : null,
      b.status === "scheduled" ? btn("Bekor qilish", act(`/api/broadcast/${b.id}/cancel`, { title: "Belgilangan xabarni bekor qilish", text: `${dayName(b.send_at)}, ${time(b.send_at)} da hech kimga bormaydi.`, ok: "Bekor qilish", bad: true }, "Bekor qilindi"), "quiet") : null,
      b.can_resume ? btn("Davom ettirish", act(`/api/broadcast/${b.id}/resume`, { title: "Yuborishni davom ettirish", text: `Qolgan ${people(Math.max(0, b.total - tried), groups)} boradi. Olganlarga ikkinchi marta bormaydi.`, ok: "Davom ettirish" }, "Davom etyapti"), "main") : null,
      b.can_recall && !back ? btn("Qaytarib olish", act(`/api/broadcast/${b.id}/recall`, { title: "Xabarni qaytarib olish", text: `Xabar ${people(b.sent - b.recalled, groups)} borgan: hammasidan o'chiriladi. Ko'rib ulgurganlar bo'lishi mumkin.`, ok: "Hammadan o'chirish", bad: true }, "O'chirilyapti"), "quiet") : null].filter(Boolean);
    return h("section", { class: "sheet cast" }, h("div", { class: "casthead" }, h("b", { text: plain(b.text).slice(0, 140) || "Rasm" }), back ? tag("Qaytarib olinmoqda", "warn") : tag(...STATUS[b.status])),
      b.to || b.status === "scheduled" ? null : h("div", { class: "sent", role: "img", "aria-label": `${fmt(tried)} / ${fmt(b.total)}` }, h("i", { class: "ok", style: part(b.sent) }), h("i", { class: "off", style: part(b.blocked) }), h("i", { class: "no", style: part(b.failed) }), h("i", { style: part(Math.max(0, b.total - tried)) })),
      b.to ? null : h("ul", { class: "legend" }, b.status === "scheduled" ? h("li", null, `${people(b.total, groups)} boradi`) : [["ok", "yetib bordi", b.sent], ["off", "botni bloklagan", b.blocked], ["no", "xato", b.failed]].map(([c, t, v]) => h("li", null, h("i", { class: `dot ${c}` }), `${t}: `, h("b", { text: fmt(v) }))), b.recalled ? h("li", null, "o'chirildi: ", h("b", { text: fmt(b.recalled) })) : null),
      h("p", { class: "castinfo" }, b.to ? [person1(b.to), ", "] : `${AUD[b.audience][0]}, `, b.status === "scheduled" ? `${dayName(b.send_at)}, ${time(b.send_at)} da ketadi` : h("time", { title: stamp(b.created_at), text: ago(b.send_at || b.created_at) }), ", yozgan: ", who(b.admin.name)),
      h("details", { class: "fold", open: open.has(b.id), ontoggle: (e) => { if (e.target.open) open.add(b.id); else open.delete(b.id); } }, h("summary", { text: "Xabarning o'zi" }), bubble({ ...b, at: b.send_at || b.created_at })),
      b.recalled && b.can_recall && !back ? note("Hammadan o'chmay qoldi (internet uzilgan bo'lishi mumkin): «Qaytarib olish»ni yana bosing.", "hot") : null,
      acts.length ? h("div", { class: "pair left" }, acts) : null);
  }
  every(2500, () => { n += 1; if (live || n % 8 === 0) run(true); });
  return run(false);
}
const person1 = (x) => (x.id < 0 ? h("a", { class: "ln", href: `#/groups/${x.id}` }, who(x.name)) : person(x));
