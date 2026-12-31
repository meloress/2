// 🎁 Yangi yil qutisi - mini ilova (CSP script-src 'self': hamma fayl o'zimizdan). Telegram bilan postEvent orqali gaplashadi.
// Kutubxonalar: three.js (MIT), canvas-confetti (ISC). Fayllar manbasi har bo'lim boshida.
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const INIT = new URLSearchParams(location.hash.slice(1)).get("tgWebAppData") || "";
  const DEMO = new URLSearchParams(location.search).get("demo") || ""; // sinov qutisi: /giftdemo yoki paneldan yuborilgan imzoli token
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
  tg("web_app_ready");
  tg("web_app_expand");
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
  const wait = (ms) => new Promise((ok) => setTimeout(ok, ms)), sleep = (ms) => wait(REDUCE ? Math.min(ms, 60) : ms);
  let heavy; // og'ir fayllar (3D, musiqa) birinchi plakat chiqqandan keyin yuklanadi: sekin internetda ham sahifa tez ochilsin
  const light = new Promise((ok) => { heavy = ok; });
  const pick = (a) => a[Math.floor(Math.random() * a.length)];
  const rnd = (a, b) => a + Math.random() * (b - a);

  // ---------- ovoz: fon musiqasi va effektlar (yozib olingan fayllar) ----------
  // Musiqa: "Jingle Bells (Calm)" - Kevin MacLeod (incompetech.com), CC BY 3.0 (Wikimedia Commons).
  // Qo'ng'iroqchalar: Wikimedia Commons "Sleigh bells.wav" (The Midnite Wolf, CC0). Ochilish va karta: Kenney "Music Jingles", "Interface Sounds" (CC0).
  const FILES = { music: "gift/music.mp3", tap1: "gift/tap1.mp3", tap2: "gift/tap2.mp3", charge: "gift/charge.mp3", reveal: "gift/reveal.mp3", flip: "gift/flip.mp3" };
  const Sound = (() => {
    const AC = window.AudioContext || window.webkitAudioContext, btn = $("mute");
    if (!AC) { btn.hidden = true; const no = () => {}; return { tap: no, charge: no, reveal: no, flip: no, shown: no }; }
    const ac = new AC(), master = ac.createGain(), music = ac.createGain(), lp = ac.createBiquadFilter(), bufs = {};
    let muted = false, away = false; // har kirishda musiqa yoqilgan (egasining talabi): o'chirilgani keyingi safarga eslab qolinmaydi
    music.gain.value = 0; lp.type = "lowpass"; lp.frequency.value = 16000;
    music.connect(lp).connect(master).connect(ac.destination);
    const get = (k) => fetch(asset(FILES[k])).then((r) => (r.ok ? r : Promise.reject(new Error(k))));
    for (const k of Object.keys(FILES)) if (k !== "music") { bufs[k] = light.then(() => get(k)).then((r) => r.arrayBuffer()).then((x) => ac.decodeAudioData(x)); bufs[k].catch(() => {}); }

    // Musiqa butun fayl kelishini kutmaydi: birinchi ~10 soniyasi kelishi bilan chalinadi, uzunroq bo'lagi va to'lig'i o'sha joydan ulanadi
    async function stream() {
      const rd = (await get("music")).body.getReader(), got = [];
      let n = 0, next = 160e3, src = null, t0 = 0;
      const join = async (full) => {
        const a = new Uint8Array(n); let o = 0;
        for (const x of got) { a.set(x, o); o += x.length; }
        const b = await ac.decodeAudioData(a.buffer), at = ac.currentTime + 0.08, s = ac.createBufferSource();
        s.buffer = b; s.loop = full; s.connect(music);
        if (src) { s.start(at, (at - t0) % b.duration); src.stop(at); } else { t0 = at; s.start(at); music.gain.setTargetAtTime(0.85, at, 0.5); }
        src = s;
      };
      for (let r; !(r = await rd.read()).done;) {
        got.push(r.value); n += r.value.length;
        if (n >= next) { next *= 4; await join(false).catch(() => {}); await light; } // qolgani birinchi plakatga yo'l beradi
      }
      await join(true);
    }
    stream().catch(() => { /* musiqasiz ham ishlaydi */ });

    // Telefondagi Telegram ovozni kirishdayoq beradi. Telegram Desktop va web - faqat birinchi bosish yoki tugmadan keyin
    const GESTURES = ["pointerdown", "pointerup", "touchend", "click", "keydown"];
    const unlock = (e) => { if (!(e.target.closest && e.target.closest("#mute"))) ac.resume(); };
    const awake = () => { if (document.hidden || away) ac.suspend(); else ac.resume(); };
    const paint = () => {
      btn.classList.toggle("on", ac.state === "running" && !muted);
      btn.setAttribute("aria-label", muted ? "Musiqani yoqish" : "Musiqani o'chirish");
    };
    GESTURES.forEach((g) => window.addEventListener(g, unlock, true));
    ac.onstatechange = () => { if (ac.state === "running") GESTURES.forEach((g) => window.removeEventListener(g, unlock, true)); paint(); };
    document.addEventListener("visibilitychange", awake);
    btn.onclick = (ev) => {
      ev.stopPropagation();
      if (ac.state === "running") muted = !muted; else { muted = false; ac.resume(); }
      master.gain.setTargetAtTime(muted ? 0 : 1, ac.currentTime, 0.15);
      paint();
    };
    awake(); paint();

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
    return {
      tap: (n) => play(n === 1 ? "tap1" : "tap2", 0.9),
      charge() { duck(420, 0.9); play("charge", 0.9); },
      reveal() { duck(16000, 1.8); play("reveal", 0.8); },
      flip: () => play("flip", 0.6),
      shown(v) { away = !v; awake(); },
    };
  })();
  // Telegram oynani yig'ib qo'ysa musiqa to'xtaydi, qaytganda davom etadi (telegram-web-app.js yuklanmaydi, faqat shu voqea kerak)
  const receiveEvent = (type, d) => { if (type === "visibility_changed") Sound.shown(!!(d && d.is_visible)); };
  window.Telegram = { WebView: { receiveEvent } };
  window.TelegramGameProxy = { receiveEvent };

  // ---------- maydon: barmoq tekkan joydan keyingi rang yoyiladi; Telegram sarlavhasi ham shu rangga o'tadi ----------
  const field = $("field"), fl = $("flood"), app = $("app"), mode = document.body.classList; // sahna holati: boot, story-on, ready, charge, burst, done, gl3d
  let ending = null;
  function flood(to, x = innerWidth / 2, y = innerHeight / 2, over = false, ms = 560) {
    if (ending) ending(); // oldingisi tugamagan bo'lsa darrov yakunlanadi
    fl.dataset.f = document.body.dataset.f = to;
    fl.classList.toggle("over", over);
    const color = "#" + getComputedStyle(fl).backgroundColor.match(/\d+/g).slice(0, 3).map((n) => (+n).toString(16).padStart(2, "0")).join("");
    for (const k of ["header", "background", "bottom_bar"]) tg(`web_app_set_${k}_color`, { color });
    return new Promise((done) => {
      let an = null;
      const end = () => { if (ending !== end) return; ending = null; field.dataset.f = to; fl.style.visibility = ""; if (an) an.cancel(); done(); };
      ending = end;
      if (REDUCE || !fl.animate) { end(); return; }
      const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)), c = (n) => ({ clipPath: `circle(${n}px at ${x}px ${y}px)` });
      fl.style.visibility = "visible";
      an = fl.animate([c(0), c(r)], { duration: ms, easing: "cubic-bezier(.55, 0, .2, 1)" });
      an.onfinish = end;
      setTimeout(end, ms + 250); // yashirin oynada animatsiya hodisasi kelmaydi
    });
  }

  // ---------- qor: bosilgan joydan shamol uchirib yuboradi ----------
  const Snow = (() => {
    const c = $("snow"), g = c.getContext("2d"), P = [];
    let W = 0, H = 0, last = 0;
    const size = () => { W = c.width = innerWidth; H = c.height = innerHeight; };
    size(); addEventListener("resize", size);
    for (let i = 0; i < 44; i++) { const z = Math.pow(Math.random(), 2.4); P.push({ x: Math.random() * W, y: Math.random() * H, r: 1.2 + z * 4.6, v: 26 + z * 74, p: Math.random() * 6.3, vx: 0, vy: 0 }); }
    function draw(t) {
      requestAnimationFrame(draw);
      if (document.hidden) return;
      const dt = Math.min(0.05, (t - last) / 1000); last = t;
      g.clearRect(0, 0, W, H);
      g.fillStyle = document.body.dataset.f === "snow" ? "#BCC9D4" : "#FFFFFF"; // oq maydonda ko'rinsin
      const k = Math.pow(0.12, dt);
      g.beginPath();
      for (const f of P) {
        f.vx *= k; f.vy *= k; f.p += dt;
        f.x += (Math.sin(f.p) * 14 + f.vx) * dt; f.y += (f.v + f.vy) * dt;
        if (f.y > H + 8) { f.y = -8; f.x = Math.random() * W; } else if (f.y < -60) f.y = -8;
        if (f.x < -8) f.x = W + 8; else if (f.x > W + 8) f.x = -8;
        g.moveTo(f.x + f.r, f.y); g.arc(f.x, f.y, f.r, 0, 6.3);
      }
      g.fill();
    }
    if (!REDUCE) requestAnimationFrame(draw);
    return { gust(x, y, s = 1) { for (const f of P) { const dx = f.x - x, dy = f.y - y, d = Math.hypot(dx, dy) + 40, q = s * 52000 / (d + 60); f.vx += dx / d * q; f.vy += dy / d * q; } } };
  })();

  // ---------- konfetti: canvas-confetti; "fx" hamma narsa ustida, "fw" karta ortida ----------
  let fire = null, sky = null;
  const at = (x, y) => ({ x: x / innerWidth, y: y / innerHeight });
  const burst = (x, y, o) => fire && fire(Object.assign({ origin: at(x, y), disableForReducedMotion: true }, o));
  import(asset("vendor/confetti.js")).then((m) => {
    fire = m.default.create($("fx"), { resize: true, useWorker: false });
    sky = m.default.create($("fw"), { resize: true, useWorker: false });
  }).catch(() => { /* effektsiz ham ishlaydi */ });
  function rocket() { // yassi mushak: ekranning yuqori yarmida, karta ortida
    if (!sky || REDUCE) return;
    const origin = at(rnd(0.08, 0.92) * innerWidth, rnd(0.06, 0.55) * innerHeight);
    for (const [c, v, n] of [["#F3F6F8", 30, 34], ["#120608", 19, 22]]) {
      sky({ origin, particleCount: n, spread: 360, startVelocity: v, gravity: 0.35, decay: 0.9, ticks: 75, scalar: 0.95, shapes: ["circle"], colors: [c] });
    }
  }

  // ---------- yozuvlar ----------
  const fonts = Promise.all(['900 40px "Big Shoulders"', "700 20px Commissioner"].map((f) => (document.fonts ? document.fonts.load(f, "Az 27") : 0))).catch(() => {});
  function words(n, text, each = false) { // so'z (each: harf) niqob ortidan ko'tariladi; so'z o'rtasida qator bo'linmaydi
    n.textContent = "";
    if (each) n.setAttribute("aria-label", text);
    let i = 0;
    text.split(" ").forEach((t, k) => {
      if (k) n.append(" ");
      const w = el("span", "w");
      for (const c of each ? [...t] : [t]) {
        const s = el("span", "", each ? null : c);
        if (each) s.append(el("span", "hop", c));
        s.style.setProperty("--i", i++);
        w.append(s);
      }
      n.append(w);
    });
    return n;
  }
  function fit(n, max, box) { // bitta qator: eniga to'lguncha kattalashadi (max dan oshmaydi)
    n.style.width = "max-content"; n.style.maxWidth = "none"; n.style.fontSize = "100px";
    const px = Math.min(max, Math.floor(100 * box / n.offsetWidth));
    n.style.width = n.style.maxWidth = ""; n.style.fontSize = `${px}px`;
    return px;
  }
  function fitName(n, max, box) { // ism yoki guruh nomi: ikki qatorda yirikroq chiqsa - ikki qator (so'z o'rtasidan bo'linmaydi)
    n.classList.add("one");
    const one = fit(n, max, box);
    if (one > max * 0.7) return;
    n.classList.remove("one");
    for (let px = Math.min(max * 0.8, one * 2); px > one * 1.2; px *= 0.95) {
      n.style.fontSize = `${Math.floor(px)}px`;
      if (n.scrollWidth <= box + 1 && n.offsetHeight <= px * 2.2) return;
    }
    n.classList.add("one"); n.style.fontSize = `${one}px`;
  }
  const fmt = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "\u00A0");
  function countUp(n, to, ms, f = String) {
    if (REDUCE) { n.textContent = f(to); return; }
    const t0 = performance.now();
    const step = (t) => {
      const k = Math.min(1, Math.max(0, (t - t0) / ms));
      n.textContent = f(Math.round(to * (1 - Math.pow(1 - k, 3))));
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  // ---------- soat: har bosishda yarim tunga bir daqiqa yaqinlashadi ----------
  const clock = $("clock"), TIMES = ["23:57", "23:58", "23:59", "00:00"], FIELDS = ["red", "sun", "snow", "ink"];
  const roll = (n, a, b, i) => n.animate([{ transform: `translateY(${a}%)` }, { transform: `translateY(${b}%)` }], { duration: 520, delay: i * 45, easing: "cubic-bezier(.2, 1.25, .35, 1)", fill: "both" });
  function setClock(t) {
    clock.setAttribute("aria-label", t);
    if (clock.children.length !== t.length) { clock.textContent = ""; for (let i = 0; i < t.length; i++) clock.append(el("span", "c")); }
    [...t].forEach((ch, i) => {
      const c = clock.children[i], old = c.lastChild;
      if (old && old.textContent === ch) return;
      const n = el("span", "", ch);
      c.append(n);
      if (REDUCE || !n.animate) { if (old) old.remove(); return; }
      roll(n, 104, 0, i);
      if (old) roll(old, 0, -104, i).onfinish = () => old.remove();
    });
  }

  // ---------- 3D quti (gift3d.js) ----------
  const box = $("box"), disc = $("disc");
  let G = null, locked = false;
  light.then(() => import(asset("gift3d.js"))).then((m) => m.mount($("gl"), { anchor: $("stage"), reduce: REDUCE, asset })).then((g) => {
    if (state === "opening" || state === "done") { g.dispose(); return; }
    G = g; G.lock(locked);
    mode.add("gl3d"); // shu paytgacha (yoki WebGL bo'lmasa oxirigacha) qutining rasmi turadi
  }).catch(() => { /* rasm bilan ham ishlaydi */ });
  const lock = (on) => { locked = on; box.classList.toggle("locked", on); if (G) G.lock(on); };

  // ---------- karta egilishi (barmoq, giroskop yoki o'zi sekin); orqadagi 2027 teskari siljiydi ----------
  const card = $("card"), rows = $("rows");
  let tiltOn = false, tx = 0, ty = 0, aimX = 0, aimY = 0, lastInput = 0;
  const clamp = (v, m) => Math.max(-m, Math.min(m, v));
  addEventListener("pointermove", (e) => {
    if (!tiltOn) return;
    const r = card.getBoundingClientRect();
    aimY = clamp((e.clientX - (r.left + r.width / 2)) / r.width, 1) * 18;
    aimX = clamp((e.clientY - (r.top + r.height / 2)) / r.height, 1) * -14;
    lastInput = performance.now();
  });
  addEventListener("deviceorientation", (e) => {
    if (!tiltOn || e.gamma == null) return;
    aimY = clamp(e.gamma * 0.6, 18); aimX = clamp((e.beta - 45) * -0.4, 14);
    lastInput = performance.now();
  });
  function tilt(t) {
    requestAnimationFrame(tilt);
    if (t - lastInput > 2500) { aimY = Math.sin(t * 0.0009) * 10; aimX = Math.cos(t * 0.0007) * 5; }
    tx += (aimX - tx) * 0.08; ty += (aimY - ty) * 0.08;
    card.style.transform = `perspective(1100px) rotateX(${tx.toFixed(2)}deg) rotateY(${ty.toFixed(2)}deg)`;
    card.style.setProperty("--mx", `${(50 + ty * 2.8).toFixed(1)}%`);
    card.style.setProperty("--my", `${(50 - tx * 2.8).toFixed(1)}%`);
    rows.style.transform = `translate(${(-ty * 0.9).toFixed(1)}px, ${(tx * 0.9).toFixed(1)}px) scale(1.06)`;
  }

  // ---------- sovg'a ----------
  const RARE = { // kalit - maydon rangi ham (gift.css [data-f])
    legend: { t: "Afsonaviy sovg'a", s: 4, foil: 0.38, codes: ["d2027", "pro3", "g5"] },
    epic: { t: "Epik sovg'a", s: 3, foil: 0.32, codes: ["pro2", "pro1"] },
    rare: { t: "Noyob sovg'a", s: 2, foil: 0.24, codes: ["g3", "maskv", "prot", "d600"] },
    common: { t: "Bayram sovg'asi", s: 1, foil: 0.16, codes: [] },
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
  const hint = $("hint"), actions = $("actions"), greet = $("greet"), stage = $("stage");
  let state = "load", tapped = 0, bot = "", got = null;

  function say(text) {
    if (hint.textContent === text) return;
    hint.textContent = text;
    hint.classList.remove("pop"); void hint.offsetWidth; hint.classList.add("pop");
  }
  const cheer = (text) => { words(greet, text, true); fit(greet, 96, app.clientWidth - 40); };
  const TEASE = ["Sizga sovg'a qutisi keldi!", "Ichida nima bor ekan?", "Balki 2027 dollar?", "Yoki Pro obuna?", "Omadingizni sinab ko'ring!"];
  const tease = $("tease");
  let teaseN = 0, teaseId = 0;
  function nextTease() {
    tease.className = "tease out";
    setTimeout(() => { tease.textContent = TEASE[teaseN++ % TEASE.length]; tease.className = "tease in"; }, tease.textContent ? 350 : 0);
  }

  function enter(t) { // quti sahnasi: soat aylanib chiqadi, doira ochiladi, shlyapa osmondan tushib kiyiladi
    mode.remove("boot", "story-on");
    setClock(t);
    cheer("Yangi yil muborak!");
    disc.classList.remove("in"); void disc.offsetWidth; disc.classList.add("in");
    if (G) G.enter();
    if (state === "ready" && !teaseId) { setTimeout(nextTease, 900); teaseId = setInterval(nextTease, 3400); }
  }

  let countTo = null;
  function fillCard(j) {
    const r = RARE[rarityOf(j.prize)];
    card.style.setProperty("--foil", r.foil);
    $("stars").textContent = "★".repeat(r.s);
    $("rarity").textContent = r.t;
    const icons = $("icons"), n = j.parts.length;
    icons.textContent = "";
    icons.classList.toggle("many", n > 1);
    j.parts.forEach(([e], i) => {
      // ikonka - botning o'z emoji rasmlari (emojies/); Maska - mint.gg "Venetian Carnival Mask" (CC0)
      const pic = j.prize.startsWith("r_") ? j.prize : PIC[e.replace(/\uFE0F/g, "")];
      const s = el(pic ? "img" : "span");
      if (pic) { s.src = asset(`gift/p-${pic}.webp`); s.alt = ""; s.draggable = false; s.classList.toggle("role", pic.startsWith("r_")); }
      else s.textContent = e.includes("\uFE0F") ? e : e + "\uFE0F";
      const x = n > 1 ? (i - (n - 1) / 2) * (n === 2 ? 2.1 : 1.1) : 0;
      s.style.setProperty("--x", x); s.style.setProperty("--y", Math.abs(x) * 9); s.style.setProperty("--d", `${0.34 + i * 0.13}s`);
      s.style.zIndex = 9 - Math.round(Math.abs(x) * 2);
      icons.append(s);
    });
    const title = $("title"), label = j.parts.map((p) => p[1]).join(" + ").replace(" — ", "\n"), m = n === 1 && /^(\d+)\s*(.*)$/.exec(label);
    title.textContent = "";
    countTo = null;
    if (m) {
      const num = el("span", "num", "0");
      if (m[1].length > 3) num.style.fontSize = "114px";
      title.append(num, m[2]);
      countTo = [num, +m[1]];
    } else title.textContent = label;
    $("note").hidden = !j.note; $("note").textContent = j.note || "";
    $("wish").textContent = pick(WISHES);
  }
  function fitTitle() { // nom ikki qatorgacha, imkon boricha yirik; keyin oyning yozuvga nisbatan o'rni
    const t = $("title"), moon = card.querySelector(".moon"), r = moon.offsetWidth / 2;
    if (!countTo) for (let px = 72; px > 28; px -= 2) { t.style.fontSize = `${px}px`; if (t.scrollWidth <= t.clientWidth && t.offsetHeight <= Math.min(px * 2.2, 112)) break; }
    for (const [k, v] of [["--r", r], ["--cx", moon.offsetLeft + r - t.offsetLeft], ["--cy", moon.offsetTop + r - t.parentNode.offsetTop - t.offsetTop]]) t.style.setProperty(k, `${v}px`);
  }
  function fitCard() { // past ekranda karta sahnaga sig'masa kichrayadi (yozuvlar va tugmalar ustiga chiqmasin)
    if (card.hidden) return;
    card.style.setProperty("--fit", Math.min(1.15, (stage.clientHeight - 8) / (card.offsetHeight + 34)).toFixed(3));
  }
  const refit = () => { fitCard(); if (greet.textContent) fit(greet, 96, app.clientWidth - 40); };
  addEventListener("resize", refit);
  fonts.then(refit); // shrift sekin internetda kechroq kelsa

  async function reveal(j) {
    state = "done"; got = j;
    clearInterval(teaseId);
    const key = rarityOf(j.prize), legend = key === "legend";
    const r = box.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height * 0.34;
    mode.remove("ready", "charge"); mode.add("burst");
    if (G) G.open();
    impact("heavy");
    Sound.reveal();
    fillCard(j);
    const colors = ["#120608", "#F3F6F8", "#E3121F", "#FFB21A", "#0B3B2E"], count = legend ? 260 : 170;
    setTimeout(() => [[0.25, { spread: 26, startVelocity: 58 }], [0.2, { spread: 60 }], [0.35, { spread: 100, decay: 0.91, scalar: 1.1 }],
      [0.1, { spread: 120, startVelocity: 25, decay: 0.92, scalar: 1.6 }], [0.1, { spread: 120, startVelocity: 45 }]] // canvas-confetti: "realistic"
      .forEach(([k, o]) => burst(cx, cy, Object.assign({ particleCount: Math.floor(count * k), colors, ticks: 240 }, o))), 160);
    Snow.gust(cx, cy, 3);
    await sleep(120);
    await flood(key, cx, cy, true, 520);
    mode.add("done");
    cheer("Tabriklaymiz!");
    say(j.status === "taken" ? "Bu qutini avval ochgansiz" : DEMO ? "Sinov: sovg'a hisobga tushmaydi" : "Sovg'a hisobingizga tushdi!");
    actions.hidden = false; actions.style.visibility = "hidden"; // tugmalar joyi oldindan: karta shunga qarab o'lchanadi
    card.hidden = false; fitTitle(); fitCard(); card.classList.add("show");
    await sleep(620);
    impact("medium");
    await sleep(480);
    card.classList.add("turn");
    Sound.flip();
    notify("success");
    await sleep(430);
    const cr = card.getBoundingClientRect();
    burst(cr.left + cr.width / 2, cr.top + cr.height * 0.35, { particleCount: legend ? 70 : 40, spread: 360, startVelocity: 24, ticks: 80, gravity: 0.35, shapes: ["star"], colors: ["#F3F6F8", "#120608"] });
    if (countTo) countUp(countTo[0], countTo[1], countTo[1] > 100 ? 1500 : 700);
    await sleep(620);
    mode.remove("burst");
    if (!REDUCE) { tiltOn = true; requestAnimationFrame(tilt); }
    actions.style.visibility = ""; actions.classList.add("show");
    for (let i = 0; i < (legend ? 9 : 5); i++) setTimeout(() => { rocket(); impact("soft"); }, i * (legend ? 340 : 560));
    setInterval(() => document.hidden || rocket(), legend ? 2200 : 3400); // keyin ham vaqti-vaqti bilan
  }

  // ---------- "2026-yil siz bilan": quti oldidan shaxsiy hikoya (raqamlar: /api/gift -> year) ----------
  // k - plakat tuzilishi (gift.css .k-*), f - maydon rangi: tun (red, fir) va kun (sun, snow) almashadi
  function slides(y) {
    const S = [{ k: "city", f: "red", art: "tun", name: `${(USER.first_name || "Do'stim").slice(0, 24)},`, text: "2026-yil siz uchun qanday o'tdi?", sub: "Keling, eslaymiz…" }];
    if (!y.games) {
      S.push({ k: "cast", f: "fir", art: "cast", lead: "Siz hali birorta o'yin o'ynamadingiz.", text: "2027-yilda shaharda kutamiz!" });
    } else {
      if (y.joined) S.push({ k: "tower", f: "sun", art: "kun", lead: "Siz Admiral Mafia'ga", name: y.joined, sub: "kuni qo'shildingiz" });
      const time = y.minutes >= 60 ? `${fmt(Math.round(y.minutes / 60))} soat` : y.minutes ? `${y.minutes} daqiqa` : "";
      S.push({ k: "cast", f: "fir", art: "cast", lead: "2026-yilda siz", num: y.games, unit: "ta o'yin", sub: "o'ynadingiz", dim: time && `Shaharda jami ${time} o'tkazdingiz` });
      if (y.wins) S.push({ k: "sun", f: "snow", art: "win", p: y.pct / 100, lead: "Shundan", num: y.wins, unit: "tasida", sub: `g'alaba qozondingiz — ${y.pct}%`,
        dim: y.better >= 10 ? `Bu o'yinchilarning ${y.better}% idan yaxshi natija!` : "" });
      S.push({ k: "role", f: "red", art: `r_${y.role}`, lead: "Sizning rolingiz", name: y.role_name, sub: `${y.role_n} marta`,
        dim: y.roles > 1 ? `Jami ${y.roles} xil rolda o'ynadingiz` : "" });
      S.push({ k: "teams", f: "snow", text: "Siz qaysi tarafdasiz?", teams: y.teams });
      if (y.alive) S.push({ k: "shield", f: "fir", art: "shield", num: y.alive, unit: "marta", sub: "o'yin oxirigacha tirik qoldingiz", dim: y.days ? `O'yinlarda jami ${fmt(y.days)} kun omon qoldingiz` : "" });
      if (y.group) S.push({ k: "town", f: "sun", art: "t_town", lead: "Sevimli guruhingiz", name: y.group, sub: `${y.group_n} o'yin` });
      if (y.mate) S.push({ k: "duo", f: "red", art: "duo", lead: "Eng ko'p birga o'ynagan sherigingiz", name: y.mate, sub: `${y.mate_n} o'yin` });
      if (y.partner) S.push({ k: "heart", f: "snow", art: "heart", lead: "Parangiz", name: y.partner });
      if (y.place) S.push({ k: "role", f: "fir", art: "r_podshoh", lead: "Umumiy reytingda", num: y.place, unit: "-o'rin", sub: y.rank ? `Unvoningiz: ${y.rank}` : "" });
      if (y.sent_d || y.sent_g) S.push({ k: "money", f: "sun", art: y.sent_d ? "money" : "gem", lead: "Do'stlaringizga", num: y.sent_d || y.sent_g,
        unit: y.sent_d ? "dollar" : "olmos", sub: "sovg'a qildingiz", dim: y.sent_d && y.sent_g ? `va ${fmt(y.sent_g)}` : "", dimPic: "gem" });
    }
    S.push({ k: "box", f: "snow", last: true, lead: "2026-yilda biz bilan bo'lganingiz uchun rahmat!", text: "Endi esa — sizning sovg'angiz…" });
    S.forEach((s, i) => { // slayd tushib qolsa ham qo'shni ikki maydon bir xil rangda bo'lmasin
      const prev = i ? S[i - 1].f : "", next = i + 1 < S.length ? S[i + 1].f : "";
      if (s.f === prev) s.f = ["red", "sun", "fir", "snow"].find((c) => c !== prev && c !== next);
    });
    return S;
  }
  const src = (s) => (s.last ? "gift/box.webp" : `gift/p-${s.art || "r_tinch"}.webp`);
  const load = (f) => { const im = new Image(); im.src = asset(f); return im.decode ? im.decode().catch(() => {}) : Promise.resolve(); };
  const img = (f, cls) => { const im = el("img", cls); im.src = asset(f); im.alt = ""; im.draggable = false; return im; };
  const TEAMS = [["mafia", "Mafiya", "r_mafiya", "#E3121F", "#F3F6F8"], ["town", "Tinch aholi", "r_tinch", "#0B3B2E", "#F3F6F8"], ["neutral", "Neytral", "r_tulki", "#FFB21A", "#120608"]];
  function teamBars(t) { // ekran kengligidagi ustunlar: balandligi - o'yinlar soni, ustida o'sha tomon odami
    const max = Math.max(1, t.mafia, t.town, t.neutral), row = el("div", "teams");
    TEAMS.forEach(([k, name, pic, c, ink], i) => {
      const col = el("div", "team"), n = el("b", "", "0");
      for (const [p, v] of [["--c", c], ["--t", ink], ["--h", (t[k] / max).toFixed(3)], ["--d", `${0.25 + i * 0.14}s`]]) col.style.setProperty(p, v);
      if (t[k] > 99) n.style.fontSize = `${t[k] > 999 ? 50 : 66}px`; // uch-to'rt xonali son ustunga sig'sin
      col.append(img(`gift/p-${pic}.webp`), n, el("span", "", name));
      row.append(col);
      setTimeout(() => countUp(n, t[k], 1000), 500 + i * 140);
    });
    return row;
  }
  function renderSlide(s) {
    const root = el("div", `slide k-${s.k}`), copy = el("div", "copy"), late = [];
    root.dataset.f = s.f;
    let d = 0.16;
    const put = (n, gap) => { n.style.setProperty("--d", `${d.toFixed(2)}s`); d += gap; copy.append(n); return n; };
    if (s.lead) words(put(el("p", "s-lead"), 0.12), s.lead);
    if (s.num != null) {
      const p = put(el("p", "s-num"), 0.2), w = el("span", "w"), n = el("span", "n", fmt(s.num));
      n.style.setProperty("--i", 0);
      w.append(n); p.append(w);
      if (s.unit) p.append(el("span", "unit" + (s.unit[0] === "-" ? " tight" : ""), s.unit));
      late.push((W, H) => { fit(p, H * 0.34, W); n.textContent = "0"; setTimeout(() => countUp(n, s.num, s.num > 30 ? 1300 : 800, fmt), 260); });
    }
    if (s.name) { // ism/guruh nomi: butunligicha (emoji, o'ngdan-chapga yozuv buzilmasin)
      const p = put(el("p", "s-hero"), 0.16), w = el("span", "w"), n = el("span", "", s.name);
      n.style.setProperty("--i", 0); n.style.whiteSpace = "inherit"; w.style.whiteSpace = "inherit";
      w.append(n); p.append(w);
      late.push((W, H) => fitName(p, H * (s.k === "role" ? 0.3 : s.k === "city" ? 0.15 : 0.22), W));
    }
    if (s.text) { const p = words(put(el("p", "s-hero"), 0.3), s.text); late.push((W, H) => { p.style.fontSize = `${Math.min(W / 5.9, H * 0.088)}px`; }); }
    if (s.sub) words(put(el("p", "s-sub"), 0.12), s.sub);
    if (s.dim) { const p = words(put(el("p", "s-dim"), 0.1), s.dim); if (s.dimPic) p.append(img(`gift/p-${s.dimPic}.webp`, "s-ico")); }
    root.append(copy);
    if (s.p != null) { root.style.setProperty("--p", s.p); root.append(el("div", "level")); }
    if (s.art || s.last) { const a = img(src(s), "art"), on = () => a.classList.add("in"); root.append(a); if (a.decode) a.decode().then(on, on); else on(); }
    if (s.teams) root.append(teamBars(s.teams));
    if (s.last) root.append(el("button", "btn s-go", "Sovg'ani ochish"));
    return { root, ready() { // yozuvlar o'lchangach rasmga qolgan joy: --free
      const W = copy.clientWidth - 40, H = root.clientHeight;
      late.forEach((f) => f(W, H));
      const n = s.k === "role" ? copy.children[1] : copy.lastElementChild; // rol: pastdagi yozuvlar rasm ustida
      root.style.setProperty("--free", `${H - n.offsetTop - n.offsetHeight + (s.k === "role" && s.name ? parseInt(n.style.fontSize, 10) * 0.3 : 0)}px`); // shlyapa ism ustiga chiqadi
    } };
  }
  async function story(y) { // o'zi o'tmaydi (egasi: to'liq o'qib chiqsin): o'ng tomon - keyingi, chap chetdan 30% - oldingi
    const S = slides(y), root = $("story"), bars = $("bars"), host = $("slides"), next = $("next");
    await Promise.race([Promise.all([fonts, load(src(S[0]))]), wait(1800)]); // birinchi plakat tayyor chiqsin
    return new Promise((done) => {
      let i = -1, over = false, last = 0;
      bars.textContent = "";
      S.forEach(() => bars.append(el("i")));
      async function go(k, x, yy) {
        if (over) return;
        if (k >= S.length) { end(x, yy); return; }
        const first = i < 0, old = host.lastElementChild;
        i = Math.max(0, k); last = performance.now();
        [...bars.children].forEach((b, j) => { b.className = j < i ? "done" : j === i ? "now" : ""; });
        next.hidden = !!S[i].last;
        for (const s of S.slice(i + 1, i + 3)) load(src(s)); // keyingi rasmlar oldindan
        impact("light");
        if (!first) { [...host.children].forEach((n) => n.classList.add("old")); Snow.gust(x, yy); }
        const water = document.body.dataset.f === S[i].f ? null : flood(S[i].f, x, yy);
        await sleep(water ? 240 : 0); // rang ekranning yarmini egallaganda yangi plakat kira boshlaydi
        if (over || S[i] !== S[Math.max(0, k)]) return;
        const v = renderSlide(S[i]);
        host.append(v.root); v.ready();
        if (water) await water;
        if (first) heavy();
        while (old && host.firstElementChild !== v.root && host.contains(v.root)) host.firstElementChild.remove();
      }
      async function end(x, yy) {
        if (over) return;
        over = true;
        store.set("gift-story", "1");
        removeEventListener("keydown", keys);
        [...host.children].forEach((n) => n.classList.add("old"));
        bars.hidden = $("skip").hidden = next.hidden = true;
        await flood("red", x, yy);
        root.hidden = true; host.textContent = "";
        done();
      }
      root.onclick = (e) => {
        if (e.target.closest("#skip") || e.target.closest(".s-go")) { end(e.clientX, e.clientY); return; }
        if (performance.now() - last < 350) return; // tez ikki bosish slaydni o'qimasdan o'tkazib yubormasin
        const back = e.clientX < innerWidth * 0.3;
        if (back && !i) return;
        go(back ? i - 1 : i + 1, e.clientX, e.clientY);
      };
      const keys = (e) => {
        if (e.target.closest && e.target.closest("button")) return;
        if (e.key === "ArrowLeft" ? i > 0 : e.key === "ArrowRight" || e.key === " ") go(i + (e.key === "ArrowLeft" ? -1 : 1), e.key === "ArrowLeft" ? 0 : innerWidth, innerHeight / 2);
      };
      addEventListener("keydown", keys);
      mode.add("story-on");
      mode.remove("boot");
      root.hidden = false;
      go(0);
    });
  }

  async function apply(j) {
    bot = j.bot || bot;
    if (j.year && (j.status === "ready" || store.get("gift-story") !== "1")) await story(j.year);
    heavy();
    await Promise.race([fonts, wait(1200)]);
    if (j.status === "ready") {
      state = "ready"; box.disabled = false; tapped = 0;
      lock(false);
      if (document.body.dataset.f !== "red") flood("red");
      enter(TIMES[0]);
      mode.add("ready");
      say("Qutini ochish uchun 3 marta bosing");
    } else if (j.status === "taken" || j.status === "ok") {
      state = "closed"; enter("00:00");
      await sleep(1100);
      reveal(j);
    } else {
      state = "closed"; box.disabled = j.status !== "wait"; lock(j.status !== "wait");
      flood("fir"); enter("2027");
      say({ none: "Sizga sovg'a qutisi yo'q. Qutilar 31-dekabrgacha botga kirganlarga berildi.",
        late: "Qutini ochish muddati 7-yanvarda tugadi.",
        wait: "Sovg'alar hammaga tarqatilmoqda. Bir necha daqiqadan keyin qutini bosing." }[j.status] || "Quti topilmadi.");
    }
  }
  function broken(text) { heavy(); state = "closed"; lock(true); flood("fir"); enter("2027"); say(text); }

  async function onTap(e) {
    if (state === "closed") { // wait: qayta tekshirish (javob kelguncha tugma yopiq: hikoya ikki marta ochilmasin)
      box.disabled = true;
      say("Tekshirilmoqda…");
      try { apply(await api(false)); } catch (err) { box.disabled = false; say("Internet bilan muammo. Qutini yana bosing."); }
      return;
    }
    if (state !== "ready") return;
    tapped++;
    const r = box.getBoundingClientRect(), key = !e.clientX && !e.clientY; // klaviatura bosishida koordinata yo'q
    const x = key ? r.left + r.width / 2 : e.clientX, y = key ? r.top + r.height / 2 : e.clientY;
    flood(FIELDS[tapped], x, y);
    setClock(TIMES[tapped]);
    disc.style.setProperty("--n", tapped);
    Snow.gust(x, y, 1.4);
    if (tapped < 3) {
      box.classList.remove("hit"); void box.offsetWidth; box.classList.add("hit");
      if (G) G.tap(tapped);
      impact(tapped === 1 ? "light" : "medium");
      Sound.tap(tapped);
      say(tapped === 1 ? "Yana ikki marta…" : "Yana bir marta!");
      return;
    }
    state = "opening";
    mode.remove("ready"); mode.add("charge");
    if (G) G.charge();
    impact("rigid");
    Sound.charge();
    say("Ochilmoqda…");
    const shake = setInterval(() => impact("light"), 140);
    const back = () => { mode.remove("charge"); if (G) G.cancel(); };
    try {
      const [j] = await Promise.all([api(true), sleep(1250)]);
      clearInterval(shake);
      if (j.status === "ok" || j.status === "taken") reveal(j);
      else { back(); apply(j); }
    } catch (err) {
      clearInterval(shake);
      back();
      state = "ready"; tapped = 2; mode.add("ready");
      flood(FIELDS[2], x, y); setClock(TIMES[2]); disc.style.setProperty("--n", 2);
      notify("error");
      say("Internet bilan muammo. Qutini yana bosing.");
    }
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
  for (const t of ["20", "27"]) rows.append(el("p", "", t));

  flood("red"); // Telegram sarlavhasi ham qizil bo'lsin
  if (!INIT) { fonts.then(() => broken("Bu sahifa Telegram'dagi sovg'a xabaridan ochiladi.")); return; }
  api(false).then(apply).catch((e) => broken(e.status === 403 ? "Sahifani sovg'a xabaridagi tugma orqali qayta oching." : "Internet bilan muammo. Sahifani qayta oching."));
})();
