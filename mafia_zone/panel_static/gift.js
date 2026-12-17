// 🎁 Yangi yil qutisi - mini ilova (CSP script-src 'self': hamma fayl o'zimizdan). Telegram bilan postEvent orqali gaplashadi.
// Kutubxonalar: three.js (MIT), canvas-confetti (ISC), fireworks-js (MIT). Fayllar manbasi har bo'lim boshida.
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const INIT = new URLSearchParams(location.hash.slice(1)).get("tgWebAppData") || "";
  const DEMO = new URLSearchParams(location.search).get("demo") === "1";
  let USER = {};
  try { USER = JSON.parse(new URLSearchParams(INIT).get("user") || "{}"); } catch (e) { /* bo'sh */ }
  const SRC = document.currentScript && document.currentScript.src;
  const BASE = SRC ? new URL(".", SRC) : new URL("static/", location.href);
  const VER = SRC ? new URL(SRC).search : "";
  const asset = (f) => new URL(f + VER, BASE).href;
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* yo'q */ } } };

  // ---------- Telegram ----------
  function tg(type, data) {
    try {
      if (window.TelegramWebviewProxy) return window.TelegramWebviewProxy.postEvent(type, JSON.stringify(data || {}));
      if (window.external && "notify" in window.external) return window.external.notify(JSON.stringify({ eventType: type, eventData: data }));
      if (window.parent !== window) window.parent.postMessage(JSON.stringify({ eventType: type, eventData: data }), "https://web.telegram.org");
    } catch (e) { /* Telegram'dan tashqarida */ }
  }
  const impact = (s) => tg("web_app_trigger_haptic_feedback", { type: "impact", impact_style: s });
  const notify = (t) => tg("web_app_trigger_haptic_feedback", { type: "notification", notification_type: t });
  const INK = "#070A18";
  tg("web_app_ready");
  tg("web_app_expand");
  tg("web_app_set_header_color", { color: INK });
  tg("web_app_set_background_color", { color: INK });
  tg("web_app_set_bottom_bar_color", { color: INK });
  tg("web_app_setup_swipe_behavior", { allow_vertical_swipe: false });

  async function api(open) {
    const r = await fetch("/api/gift", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ init: INIT, open, demo: DEMO }),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(j.error || "xato"), { status: r.status });
    return j;
  }
  const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
  const pick = (a) => a[Math.floor(Math.random() * a.length)];
  const rnd = (a, b) => a + Math.random() * (b - a);

  // ---------- ovoz: fon musiqasi va effektlar (yozib olingan fayllar) ----------
  // Musiqa: "Jingle Bells (Calm)" - Kevin MacLeod (incompetech.com), CC BY 3.0 (Wikimedia Commons).
  // Qo'ng'iroqchalar: Wikimedia Commons "Sleigh bells.wav" (The Midnite Wolf, CC0). Ochilish va karta: Kenney "Music Jingles", "Interface Sounds" (CC0).
  const FILES = { music: "gift/music.mp3", tap1: "gift/tap1.mp3", tap2: "gift/tap2.mp3", charge: "gift/charge.mp3", reveal: "gift/reveal.mp3", flip: "gift/flip.mp3" };
  const raw = {};
  for (const [k, f] of Object.entries(FILES)) {
    raw[k] = fetch(asset(f)).then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(k))));
    raw[k].catch(() => {});
  }
  const Sound = (() => {
    let ac = null, master, music, lp, playing = false;
    let muted = store.get("gift-mute") === "1";
    const bufs = {};
    function ctx() {
      if (ac) return ac;
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      ac = new AC();
      master = ac.createGain(); master.gain.value = muted ? 0 : 1;
      master.connect(ac.destination);
      music = ac.createGain(); music.gain.value = 0;
      lp = ac.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = 16000;
      music.connect(lp).connect(master);
      for (const k of Object.keys(FILES)) { bufs[k] = raw[k].then((ab) => ac.decodeAudioData(ab)); bufs[k].catch(() => {}); }
      document.addEventListener("visibilitychange", () => { if (document.hidden) ac.suspend(); else ac.resume(); });
      return ac;
    }
    function play(k, vol = 1) {
      bufs[k].then((b) => {
        const s = ac.createBufferSource(), g = ac.createGain();
        s.buffer = b; g.gain.value = vol;
        s.connect(g).connect(master); s.start();
      }).catch(() => { /* fayl kelmadi */ });
    }
    function duck(to, sec) { // charge paytida musiqa bo'g'iladi, ochilganda qaytadi
      const t = ac.currentTime;
      lp.frequency.cancelScheduledValues(t); lp.frequency.setValueAtTime(lp.frequency.value, t); lp.frequency.exponentialRampToValueAtTime(to, t + sec);
    }
    function start() {
      if (playing || !ctx()) return;
      ac.resume();
      playing = true;
      bufs.music.then((buf) => {
        const src = ac.createBufferSource();
        src.buffer = buf; src.loop = true;
        src.connect(music); src.start();
        music.gain.setTargetAtTime(0.85, ac.currentTime, 0.8);
      }).catch(() => { /* musiqasiz ham ishlaydi */ });
      paint();
    }
    const btn = $("mute");
    function paint() {
      btn.classList.toggle("on", playing && !muted);
      btn.setAttribute("aria-label", muted ? "Musiqani yoqish" : "Musiqani o'chirish");
    }
    btn.onclick = (ev) => {
      ev.stopPropagation();
      muted = playing ? !muted : false; store.set("gift-mute", muted ? "1" : "0");
      if (!playing) start();
      if (master) master.gain.setTargetAtTime(muted ? 0 : 1, ac.currentTime, 0.15);
      paint();
    };
    paint();
    const sfx = (fn) => { if (!muted && ctx()) { ac.resume(); fn(); } };
    return {
      start,
      tap: (n) => sfx(() => play(n === 1 ? "tap1" : "tap2", 0.9)),
      charge: () => sfx(() => { duck(420, 0.9); play("charge", 0.9); }),
      reveal: () => sfx(() => { duck(16000, 1.8); play("reveal", 0.8); }),
      flip: () => sfx(() => play("flip", 0.6)),
    };
  })();
  // fon musiqasi birinchi teginishda boshlanadi (brauzerlar ovozni faqat shundan keyin beradi)
  const kick = (e) => { if (e.target.closest("#mute")) return; Sound.start(); window.removeEventListener("pointerdown", kick, true); };
  window.addEventListener("pointerdown", kick, true);

  // ---------- qor va konfetti: canvas-confetti, mushaklar: fireworks-js ----------
  let fire = null, FW = null;
  const at = (x, y) => ({ x: x / innerWidth, y: y / innerHeight });
  const burst = (x, y, o) => fire && fire(Object.assign({ origin: at(x, y), disableForReducedMotion: true }, o));
  import(asset("vendor/confetti.js")).then((m) => {
    fire = m.default.create($("fx"), { resize: true, useWorker: false });
    if (REDUCE) return;
    const snow = m.default.create($("snow"), { resize: true, useWorker: false });
    let n = 0;
    const tick = () => { // kutubxona hujjatidagi "snow" usuli: har kadrda bitta parcha
      if (!document.hidden && n++ % 3 === 0) {
        snow({ particleCount: 1, startVelocity: 0, ticks: 650, origin: { x: Math.random(), y: Math.random() * 0.2 - 0.15 },
          colors: ["#ffffff"], shapes: ["circle"], gravity: rnd(0.25, 0.45), scalar: rnd(0.35, 0.9), drift: rnd(-0.4, 0.4) });
      }
      requestAnimationFrame(tick);
    };
    tick();
  }).catch(() => { /* effektsiz ham ishlaydi */ });
  import(asset("vendor/fireworks.js")).then((m) => {
    FW = new m.Fireworks($("fw"), {
      autoresize: true, opacity: 0.4, acceleration: 1.03, friction: 0.97, gravity: 1.4, particles: 80, traceLength: 3, traceSpeed: 9,
      explosion: 6, flickering: 50, lineStyle: "round", rocketsPoint: { min: 15, max: 85 }, brightness: { min: 55, max: 85 },
      decay: { min: 0.015, max: 0.028 }, lineWidth: { explosion: { min: 1, max: 3 }, trace: { min: 1, max: 2 } },
      mouse: { click: false, move: false, max: 1 }, sound: { enabled: false },
    });
  }).catch(() => {});
  function rocket(legend) { // portlash ekranning yuqori choragida, karta ustida emas
    if (!FW || REDUCE) return;
    FW.updateOptions({ hue: legend ? { min: 36, max: 52 } : { min: 0, max: 360 }, boundaries: { x: 40, y: 30, width: innerWidth, height: innerHeight * 0.5 } });
    FW.launch(1);
    setTimeout(() => impact("soft"), 900);
  }

  // ---------- archa o'yinchoqlari ----------
  function baubles() {
    const g = $("baubles");
    g.textContent = "";
    const SET = [ // x %, ip uzunligi, o'lcham, rasm (mint.gg modellarining renderlari, CC0)
      [5, 40, 58, "gold"],
      [14, 10, 44, "red"],
      [23, 0, 50, "star"],
      [78, 4, 44, "heart"],
      [87, 42, 58, "teardrop"],
      [96, 12, 46, "silver"],
    ];
    for (const [x, len, r, name] of SET) {
      const b = document.createElement("span");
      b.className = "bb";
      b.style.left = `${x}%`;
      b.style.setProperty("--len", `${len}px`);
      b.style.setProperty("--r", `${r}px`);
      b.style.setProperty("--a", `${rnd(2.5, 5)}deg`);
      b.style.setProperty("--t", `${rnd(2.6, 3.8)}s`);
      b.style.setProperty("--d", `${rnd(-3, 0)}s`);
      const img = document.createElement("img");
      img.alt = ""; img.decoding = "async"; img.src = asset(`gift/orn-${name}.webp`);
      b.append(img);
      g.append(b);
    }
  }

  // ---------- 3D quti (gift3d.js); yuklanmasa shu modelning rasmi ----------
  const box = $("box"), stage = $("stage");
  let G = null, locked = false;
  const canGL = (() => { try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch (e) { return false; } })();
  if (canGL) {
    document.body.classList.add("gl3d");
    const give = setTimeout(() => G || document.body.classList.remove("gl3d"), 12000);
    import(asset("gift3d.js")).then((m) => m.mount($("gl"), { reduce: REDUCE, asset })).then((g) => {
      if (box.classList.contains("gone")) { g.dispose(); return; }
      G = g;
      G.lock(locked);
      clearTimeout(give);
      document.body.classList.add("gl3d");
    }).catch(() => { clearTimeout(give); document.body.classList.remove("gl3d"); });
  }
  const lock = (on) => { locked = on; box.classList.toggle("locked", on); if (G) G.lock(on); };
  function setGlow(v) { stage.style.setProperty("--glow", v); box.style.setProperty("--glow", v); }

  // ---------- karta egilishi (barmoq, giroskop yoki o'zi sekin) ----------
  const card = $("card");
  let tiltOn = false, tx = 0, ty = 0, aimX = 0, aimY = 0, lastInput = 0;
  window.addEventListener("pointermove", (e) => {
    if (!tiltOn) return;
    const r = card.getBoundingClientRect();
    aimY = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / r.width)) * 18;
    aimX = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / r.height)) * -14;
    lastInput = performance.now();
  });
  window.addEventListener("deviceorientation", (e) => {
    if (!tiltOn || e.gamma == null) return;
    aimY = Math.max(-18, Math.min(18, e.gamma * 0.6));
    aimX = Math.max(-14, Math.min(14, (e.beta - 45) * -0.4));
    lastInput = performance.now();
  });
  function drawCard(t) {
    if (!tiltOn) return;
    if (t - lastInput > 2500) { aimY = Math.sin(t * 0.0009) * 9; aimX = Math.cos(t * 0.0007) * 5; }
    tx += (aimX - tx) * 0.08; ty += (aimY - ty) * 0.08;
    card.style.transform = `rotateX(${tx.toFixed(2)}deg) rotateY(${ty.toFixed(2)}deg)`;
    card.style.setProperty("--mx", `${(50 + ty * 2.6).toFixed(1)}%`);
    card.style.setProperty("--my", `${(30 - tx * 2.6).toFixed(1)}%`);
  }

  function loop(t) { drawCard(t); requestAnimationFrame(loop); }

  // ---------- sovg'a ----------
  const RARE = {
    legend: { t: "Afsonaviy sovg'a", c: "#F6C85F", s: 4, codes: ["d2027", "pro3", "g5"] },
    epic: { t: "Epik sovg'a", c: "#C79BFF", s: 3, codes: ["pro2", "pro1"] },
    rare: { t: "Noyob sovg'a", c: "#6FD0FF", s: 2, codes: ["g3", "maskv", "prot", "d600"] },
    common: { t: "Bayram sovg'asi", c: "#8FE3BE", s: 1, codes: [] },
  };
  const PIC = { "💵": "money", "🎆": "money", "💎": "gem", "🛡": "shield", "🌿": "verbena", "📄": "doc", "⚖": "votesave", "👑": "crown", "🎭": "mask" };
  const rarityOf = (code) => code.startsWith("r_") ? "epic" : Object.keys(RARE).find((k) => RARE[k].codes.includes(code)) || "common";
  const WISHES = [
    "2027-yil sizga omad, baraka va ko'p g'alabalar olib kelsin!",
    "Yangi yilda har bir o'yiningiz g'alaba bilan tugasin!",
    "Bu yil mafiya sizni topa olmasin, siz esa hammani topib oling!",
    "Komissarning ko'zi o'tkir, Doktorning qo'li yengil bo'lsin!",
    "Yangi yil xonadoningizga tinchlik, quvonch va baraka olib kelsin!",
    "Omad shu qutidan boshlansin va butun yil davom etsin!",
  ];
  const hint = $("hint"), taps = $("taps"), actions = $("actions"), app = document.querySelector(".app");
  let state = "load", tapped = 0, bot = "", got = null;

  function say(text) {
    if (hint.textContent === text) return;
    hint.textContent = text;
    hint.classList.remove("pop"); void hint.offsetWidth; hint.classList.add("pop");
  }
  // ---------- yozuvlar ----------
  function letters(el, text) { // har harf alohida span: CSS harfma-harf chiqaradi va to'lqin qiladi
    el.textContent = "";
    el.setAttribute("aria-label", text);
    [...text].forEach((c, i) => {
      const s = document.createElement("span");
      s.className = "ch"; s.textContent = c; s.setAttribute("aria-hidden", "true");
      s.style.setProperty("--i", i);
      el.append(s);
    });
  }
  const TEASE = ["Sizga sovg'a qutisi keldi!", "Ichida nima bor ekan?", "Balki 2027 dollar?", "Yoki Pro obuna?", "Omadingizni sinab ko'ring!"];
  const tease = $("tease");
  let teaseN = 0;
  function nextTease() {
    if (state === "done") return;
    tease.classList.remove("in"); tease.classList.add("out");
    setTimeout(() => {
      tease.textContent = TEASE[teaseN++ % TEASE.length];
      tease.classList.remove("out"); void tease.offsetWidth; tease.classList.add("in");
    }, tease.textContent ? 400 : 0);
  }
  letters($("greet"), "Yangi yil muborak!");
  setTimeout(nextTease, REDUCE ? 0 : 1600);
  const teaseId = setInterval(nextTease, 3400);

  function countUp(el, to, ms) {
    if (REDUCE) { el.textContent = to; return; }
    const t0 = performance.now();
    const step = (t) => {
      const k = Math.min(1, (t - t0) / ms);
      el.textContent = Math.round(to * (1 - Math.pow(1 - k, 3)));
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  let countTo = null;
  function fillCard(j) {
    const key = rarityOf(j.prize), r = RARE[key];
    const root = document.documentElement.style;
    root.setProperty("--rare", r.c);
    root.setProperty("--tint", r.c + "40");
    $("stars").textContent = "★".repeat(r.s);
    $("rarity").textContent = r.t;
    const icons = $("icons");
    icons.textContent = "";
    icons.classList.toggle("many", j.parts.length > 1);
    j.parts.forEach(([e], i) => {
      // ikonka - botning o'z emoji rasmlari (emojies/); Maska - mint.gg "Venetian Carnival Mask" (CC0)
      const pic = j.prize.startsWith("r_") ? j.prize : PIC[e.replace(/\uFE0F/g, "")];
      const s = document.createElement(pic ? "img" : "span");
      if (pic) { s.src = asset(`gift/p-${pic}.webp`); s.alt = ""; s.draggable = false; s.classList.toggle("role", pic.startsWith("r_")); }
      else s.textContent = e.includes("\uFE0F") ? e : e + "\uFE0F";
      s.style.setProperty("--d", `${1.2 + i * 0.16}s`);
      icons.append(s);
    });
    const title = $("title");
    title.textContent = "";
    const label = j.parts.map((p) => p[1]).join(" + ");
    const m = j.parts.length === 1 && /^(\d+)\s*(.*)$/.exec(label);
    countTo = null;
    if (m) {
      const n = document.createElement("span");
      n.className = "num"; n.textContent = "0";
      title.append(n, m[2]);
      countTo = [n, +m[1]];
    } else title.textContent = label;
    $("note").hidden = !j.note; $("note").textContent = j.note || "";
    $("wish").textContent = pick(WISHES);
  }
  function fit() { // past ekranda karta sahnaga sig'masa kichrayadi (yozuvlar va tugmalar ustiga chiqmasin)
    if (card.hidden) return;
    const k = Math.min(1, ($("stage").getBoundingClientRect().height - 8) / card.offsetHeight);
    card.style.setProperty("--fit", k < 1 ? k.toFixed(3) : 1);
  }
  window.addEventListener("resize", fit);
  function showActions() {
    actions.style.visibility = "";
    actions.hidden = false; actions.classList.add("show");
    $("again").hidden = !DEMO;
  }

  async function reveal(j) {
    state = "done"; got = j;
    clearInterval(teaseId);
    taps.hidden = true;
    fillCard(j);
    const legend = rarityOf(j.prize) === "legend";
    const rect = box.getBoundingClientRect(), cx = rect.left + rect.width / 2, cy = rect.top + rect.height * 0.45;
    box.classList.remove("charge", "t1", "t2", "hit");
    box.classList.add("open");
    if (G) G.open();
    setGlow(1);
    $("flash").classList.remove("go"); void $("flash").offsetWidth; $("flash").classList.add("go");
    $("beam").classList.add("on");
    $("rays").classList.add("on");
    impact("heavy");
    Sound.reveal();
    const colors = legend ? ["#F6C85F", "#FFF1BF", "#FFE08A", "#F4F7FF", "#D9A441"] : ["#E9C46A", "#FFF1BF", "#C21F45", "#F4F7FF", "#D9A441", "#7FD8C5"];
    const count = legend ? 260 : 180; // canvas-confetti hujjatidagi "realistic" to'plami
    [[0.25, { spread: 26, startVelocity: 55 }], [0.2, { spread: 60 }], [0.35, { spread: 100, decay: 0.91, scalar: 0.8 }],
      [0.1, { spread: 120, startVelocity: 25, decay: 0.92, scalar: 1.2 }], [0.1, { spread: 120, startVelocity: 45 }]]
      .forEach(([k, o]) => burst(cx, cy, Object.assign({ particleCount: Math.floor(count * k), colors }, o)));
    say(j.status === "taken" ? "Bu qutini avval ochgansiz" : "Sovg'a hisobingizga tushdi!");
    await sleep(420);
    app.classList.add("done");
    $("greet").classList.add("won");
    letters($("greet"), "Tabriklaymiz!");
    actions.hidden = false; actions.style.visibility = "hidden"; // tugmalar joyi oldindan: karta shunga qarab o'lchanadi
    card.hidden = false; card.classList.add("show");
    fit(); setTimeout(fit, 950); // sarlavha kichrayib bo'lgach yana
    await sleep(REDUCE ? 50 : 1050);
    box.classList.add("gone");
    card.classList.add("turn");
    Sound.flip();
    notify("success");
    await sleep(REDUCE ? 20 : 420);
    const cr = card.getBoundingClientRect();
    burst(cr.left + cr.width / 2, cr.top + cr.height * 0.35, { particleCount: legend ? 60 : 36, spread: 360, startVelocity: 22, ticks: 80,
      gravity: 0.35, scalar: 0.9, shapes: ["star"], colors: [RARE[rarityOf(j.prize)].c, "#FFFFFF"] });
    if (countTo) countUp(countTo[0], countTo[1], countTo[1] > 100 ? 1700 : 900);
    await sleep(REDUCE ? 20 : 650);
    tiltOn = true; lastInput = 0;
    const shots = REDUCE ? 0 : legend ? 9 : 5;
    for (let i = 0; i < shots; i++) setTimeout(() => rocket(legend), i * (legend ? 380 : 600));
    setTimeout(showActions, 500);
    if (!REDUCE) setTimeout(() => { // keyin ham vaqti-vaqti bilan bitta mushak
      const id = setInterval(() => document.hidden || rocket(legend), legend ? 2200 : 3400);
      window.addEventListener("pagehide", () => clearInterval(id));
    }, 6000);
  }

  function apply(j) {
    bot = j.bot || bot;
    if (j.status === "ready") {
      state = "ready"; box.disabled = false; taps.hidden = false;
      say("Qutini ochish uchun 3 marta bosing");
    } else if (j.status === "taken" || j.status === "ok") {
      reveal(j);
    } else {
      state = "closed"; box.disabled = j.status !== "wait"; lock(j.status !== "wait");
      say({ none: "Sizga sovg'a qutisi yo'q. Qutilar 1-yanvargacha botga kirganlarga berildi.",
        late: "Qutini ochish muddati 7-yanvarda tugadi.",
        wait: "Sovg'alar hammaga tarqatilmoqda. Bir daqiqadan keyin qutini bosing." }[j.status] || "Quti topilmadi.");
    }
  }

  async function onTap() {
    if (state === "closed") { // wait: qayta tekshirish
      say("Tekshirilmoqda…");
      try { apply(await api(false)); } catch (e) { say("Internet bilan muammo. Qutini yana bosing."); }
      return;
    }
    if (state !== "ready") return;
    tapped++;
    [...taps.children].forEach((d, i) => d.classList.toggle("on", i < tapped));
    const rect = box.getBoundingClientRect(), cx = rect.left + rect.width / 2, cy = rect.top + rect.height * 0.4;
    const st = $("stage"); st.classList.remove("hop"); void st.offsetWidth; st.classList.add("hop"); // qor odam sakraydi
    if (tapped < 3) {
      box.classList.remove("hit"); void box.offsetWidth;
      box.classList.add("hit", `t${tapped}`);
      if (G) G.tap(tapped);
      setGlow(tapped === 1 ? 0.35 : 0.7);
      impact(tapped === 1 ? "light" : "medium");
      Sound.tap(tapped);
      burst(cx, cy, { particleCount: tapped * 18, spread: 360, startVelocity: 18, ticks: 60, gravity: 0.4, scalar: 0.7, shapes: ["star"], colors: ["#FFE08A", "#FFF1BF", "#F6C85F"] });
      say(tapped === 1 ? "Yana ikki marta…" : "Yana bir marta!");
      return;
    }
    state = "opening";
    box.classList.remove("hit");
    box.classList.add("charge");
    if (G) G.charge();
    setGlow(1);
    impact("rigid");
    Sound.charge();
    say("Ochilmoqda…");
    const shake = setInterval(() => {
      impact("light");
      burst(cx, cy + 30, { particleCount: 4, angle: 90, spread: 70, startVelocity: 14, gravity: 0.5, scalar: 0.5, ticks: 50, shapes: ["circle"], colors: ["#FFE08A"] });
    }, 140);
    try {
      const [j] = await Promise.all([api(true), sleep(REDUCE ? 200 : 1250)]);
      clearInterval(shake);
      if (j.status === "ok" || j.status === "taken") reveal(j);
      else { box.classList.remove("charge"); if (G) G.cancel(); setGlow(0); apply(j); }
    } catch (e) {
      clearInterval(shake);
      box.classList.remove("charge"); if (G) G.cancel();
      state = "ready"; tapped = 2; setGlow(0.7);
      notify("error");
      say("Internet bilan muammo. Qutini yana bosing.");
    }
  }

  function again() { // faqat sinov rejimida: sahifani qaytadan
    location.reload();
  }
  function share() {
    if (!got) return;
    const link = `https://t.me/${bot}` + (USER.id ? `?start=ref${USER.id}` : "");
    const what = got.parts.map((p) => p.join(" ")).join(" + ");
    const text = `🎁 Admiral Mafia yangi yil qutisidan menga ${what} chiqdi! Sen ham qo'shil 👇`;
    const q = `url=${encodeURIComponent(link)}&text=${encodeURIComponent(text)}`;
    if (INIT) tg("web_app_open_tg_link", { path_full: `/share/url?${q}` });
    else window.open(`https://t.me/share/url?${q}`, "_blank");
  }

  box.addEventListener("click", onTap);
  $("share").onclick = share;
  $("close").onclick = () => tg("web_app_close");
  $("again").onclick = again;

  baubles(); requestAnimationFrame(loop);
  if (!INIT) { state = "closed"; lock(true); say("Bu sahifa Telegram'dagi sovg'a xabaridan ochiladi."); return; }
  api(false).then(apply).catch((e) => {
    state = "closed"; lock(true);
    say(e.status === 403 ? "Sahifani sovg'a xabaridagi tugma orqali qayta oching." : "Internet bilan muammo. Sahifani qayta oching.");
  });
})();
