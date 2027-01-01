/* Grafiklar. Bitta qator - bitta rang; aniq son ustiga borilganda yoki bosilganda chiqadi, ekran o'quvchi hammasini o'qiydi.
   Jamoa ranglari ikkala mavzuda tekshirilgan (rang ajratolmaydiganlar uchun ham) - app.css: --t-*. */
import { h, fmt, pct } from "./core.js";

/* Ustunlar. data: [{v, title: "31-dekabr", tick: "31.12" | ""}]; unit(v) - "42 o'yin"; hot(d, i) - ajratib ko'rsatiladigan ustun. */
export function columns(data, { unit, label, hot = (d, i) => i === data.length - 1 }) {
  const max = Math.max(1, ...data.map((d) => d.v)), top = data.findIndex((d) => d.v === max);
  const tip = h("div", { class: "tip", hidden: true });
  const bars = data.map((d, i) => h("li", { class: hot(d, i) ? "hot" : "", "aria-label": `${d.title}: ${unit(d.v)}` },
    h("i", { style: { height: `${(d.v / max) * 100}%` } }, i === top && d.v ? h("b", { text: fmt(d.v) }) : null)));
  const plot = h("ol", { class: "cols", "aria-label": label }, bars);
  const show = (e) => {
    const box = plot.getBoundingClientRect(), i = Math.min(data.length - 1, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * data.length)));
    bars.forEach((b, k) => b.classList.toggle("on", k === i));
    tip.textContent = `${data[i].title}: ${unit(data[i].v)}`;
    tip.hidden = false;
    const x = ((i + 0.5) / data.length) * box.width, half = tip.offsetWidth / 2;
    tip.style.left = `${Math.min(box.width - half, Math.max(half, x))}px`;
  };
  const hide = (e) => { if (e.pointerType !== "mouse") return; tip.hidden = true; bars.forEach((b) => b.classList.remove("on")); };
  for (const t of ["pointermove", "pointerdown"]) plot.addEventListener(t, show);
  plot.addEventListener("pointerleave", hide);
  return h("div", { class: "chart" }, plot, tip, h("div", { class: "ticks", "aria-hidden": "true" }, data.map((d) => h("span", { text: d.tick || "" }))));
}

export const TEAMS = [["mafia", "Mafiya"], ["neutral", "Neytrallar"], ["town", "Tinch aholi"], ["mode", "Para va Oq-Qora"], ["draw", "Durang"]];
/* Ulushlar: bitta yaxlit chiziq va yonida sonlari. */
export function shares(teams) {
  const total = TEAMS.reduce((a, [k]) => a + (teams[k] || 0), 0);
  return h("div", { class: "shares" },
    h("div", { class: "line", "aria-hidden": "true" }, TEAMS.filter(([k]) => teams[k]).map(([k]) => h("i", { class: `t-${k}`, style: { "flex-grow": teams[k] } }))),
    h("ul", null, TEAMS.map(([k, name]) => h("li", null, h("i", { class: `dot t-${k}` }), h("span", { text: name }), h("b", { text: `${pct(teams[k] || 0, total)}%` }), h("small", { text: fmt(teams[k] || 0) })))));
}

/* Yotiq ustun: 0–100% va o'rtada 50% belgisi. */
export const meter = (value, team) => h("span", { class: "meter" }, h("i", { class: `t-${team}`, style: { width: `${value}%` } }));
