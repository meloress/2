// 🎁 Yangi yil qutisi: haqiqiy 3D (three.js r171, MIT). Quti Donning o'zidek: yo'l-yo'l kostyum, qizil lenta, fedora.
// gift/box.glb: mint.gg "Gold Gift Box" (body, bow) + "Gray Felt Fedora Hat" (hat), CC0; ranglar shu yerda, shaderda.
// gift.js buni import() bilan yuklaydi; WebGL yoki fayllar bo'lmasa gift.js rasmdagi qutiga (box.webp) qaytadi.
import * as THREE from "./three/three.module.min.js";
import { GLTFLoader } from "./three/GLTFLoader.js";
import { RoomEnvironment } from "./three/RoomEnvironment.js";

const BOTTOM = 0.965, TOP = BOTTOM + 0.515; // model o'lchamida: quti tagi 0 ga tushsin, tepasi TOP
const HAT = 1.24, HAT_Y = TOP + 0.545, BOW_IN = 0.62; // shlyapa kiyilganda bant uning ichiga sig'adigan o'lcham
const GRAV = 15, FOV = 28;

// asl rang (sariq qog'oz / qizil lenta, kulrang namat / qora tasma) faqat niqob: qaysi joy nima ekanini aytadi
const SUIT = {
  map: `float paper = smoothstep(.12, .30, diffuseColor.g);
    float u = abs(vON.x) > .5 ? vObj.z : vObj.x;
    float line = 1. - smoothstep(.0045, .0045 + fwidth(u), abs(fract(u * 10. + .5) - .5) * .1);
    line *= smoothstep(.93, .98, max(max(abs(vON.x), abs(vON.y)), abs(vON.z))); // yumaloq qirralarda chiziq uzuq chiqmasin
    diffuseColor.rgb = mix(vec3(.60, .004, .014) * (.45 + .8 * diffuseColor.r), mix(vec3(.006, .005, .007), vec3(.50, .48, .47), line * .8), paper);`,
  rough: "roughnessFactor = mix(.30, .74, smoothstep(.12, .30, texture2D(map, vMapUv).g));", metal: "",
};
const FELT = {
  map: `float felt = smoothstep(.02, .06, dot(diffuseColor.rgb, vec3(.333)));
    diffuseColor.rgb = mix(vec3(1., .56, .10), vec3(.008, .007, .009), felt);`,
  rough: "float fm = smoothstep(.02, .06, dot(texture2D(map, vMapUv).rgb, vec3(.333))); roughnessFactor = mix(.26, .82, fm);",
  metal: "metalnessFactor = mix(.8, 0., fm);",
};
function dress(m, c) {
  m.onBeforeCompile = (s) => {
    const v = "varying vec3 vObj; varying vec3 vON;\n";
    s.vertexShader = v + s.vertexShader.replace("#include <begin_vertex>", "#include <begin_vertex>\nvObj = position; vON = normal;");
    s.fragmentShader = v + s.fragmentShader.replace("#include <map_fragment>", `#include <map_fragment>\n${c.map}`)
      .replace("#include <roughnessmap_fragment>", `#include <roughnessmap_fragment>\n${c.rough}`)
      .replace("#include <metalnessmap_fragment>", `#include <metalnessmap_fragment>\n${c.metal}`);
  };
  m.customProgramCacheKey = () => c.map;
}

// host - butun ekran (shlyapa bemalol uchsin), anchor - quti turadigan joy
export async function mount(host, { anchor, reduce = false, asset = (f) => f } = {}) {
  const gltf = await new GLTFLoader().loadAsync(asset("gift/box.glb"));
  const canvas = document.createElement("canvas");
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  let pr = Math.min(window.devicePixelRatio || 1, 2);
  renderer.setPixelRatio(pr);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.55;
  pmrem.dispose();
  const camera = new THREE.PerspectiveCamera(FOV, 1, 0.1, 80);

  const key = new THREE.DirectionalLight(0xfff2df, 3.4);
  key.position.set(2.5, 5, 4); key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024); key.shadow.bias = -0.0005; key.shadow.radius = 5;
  Object.assign(key.shadow.camera, { left: -3.2, right: 3.2, top: 5, bottom: -2.4 });
  const rim = new THREE.DirectionalLight(0xffffff, 2.4); rim.position.set(-4, 3, -3);
  const inner = new THREE.PointLight(0xffc45a, 0, 5, 1.4); inner.position.set(0, TOP + 0.25, 0);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(14, 14), new THREE.ShadowMaterial({ opacity: 0.36 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true;
  const rig = new THREE.Group(), box = new THREE.Group();
  scene.add(key, rim, ground, rig); rig.add(box, inner); // chiroq quti ichida bo'lsa, quti yo'qolganda shaderlar qayta yig'ilib qotadi

  const part = {};
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    const n = ["body", "bow", "hat"].find((k) => k === o.name || k === o.parent.name);
    o.castShadow = o.receiveShadow = true;
    dress(o.material, n === "hat" ? FELT : SUIT);
    o.material.side = THREE.DoubleSide;
    part[n] = o;
  });
  const { body, bow, hat } = part, bowG = new THREE.Group(), hatG = new THREE.Group();
  body.position.y = BOTTOM;
  bow.position.y = BOTTOM - TOP; bowG.position.y = TOP; bowG.add(bow); // bant quti tepasidan o'sadi
  hatG.scale.setScalar(HAT); hatG.add(hat);
  box.add(body, bowG); rig.add(hatG);

  // shlyapa ostidan sizib chiqadigan nur: yumshoq dog'
  const gc = document.createElement("canvas"); gc.width = gc.height = 128;
  const g2 = gc.getContext("2d"), gr = g2.createRadialGradient(64, 64, 0, 64, 64, 64);
  gr.addColorStop(0, "rgba(255,226,150,1)"); gr.addColorStop(0.25, "rgba(255,190,70,.75)"); gr.addColorStop(1, "rgba(255,150,30,0)");
  g2.fillStyle = gr; g2.fillRect(0, 0, 128, 128);
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(gc), transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending }));
  glow.position.y = TOP + 0.12; rig.add(glow);

  canvas.style.opacity = "0";
  host.append(canvas);
  requestAnimationFrame(() => { canvas.style.opacity = ""; });

  const st = { spin: 0, spinV: 0, sq: 0, sqV: 0, y: 0, v: 0, jump: null, tilt: -0.05, tiltT: -0.05, bow: BOW_IN,
    glow: 0, glowT: 0, shake: 0, open: -1, fly: new THREE.Vector3(), W: 0, H: 0 };
  function place() { // quti doim anchor markazida: kamera burchagi o'zgarmaydi, ko'rinish suriladi
    const W = host.clientWidth, H = host.clientHeight, a = anchor.getBoundingClientRect();
    if (!W || !H || !a.height) return;
    if (W !== st.W || H !== st.H) { renderer.setSize(W, H, false); st.W = W; st.H = H; }
    const px = Math.min(a.width / 2.55, a.height / 3.05); // 1 birlik necha piksel
    const dist = H / (px * 2 * Math.tan(THREE.MathUtils.degToRad(FOV / 2)));
    camera.aspect = W / H;
    camera.position.set(0, 1.12 + dist * 0.17, dist);
    camera.lookAt(0, 1.12, 0);
    camera.setViewOffset(W, H, W / 2 - (a.left + a.width / 2), H / 2 - (a.top + a.height / 2), W, H);
  }
  const ro = new ResizeObserver(place); ro.observe(host); ro.observe(anchor); place();

  const clock = new THREE.Clock(), TAU = Math.PI * 2;
  let raf = 0, alive = true, slow = 0;
  const jump = (v, axis) => { st.v = v; st.jump = { t: 0, T: (v + Math.sqrt(v * v + 2 * GRAV * st.y)) / GRAV, axis }; };
  function frame() {
    if (!alive) return;
    raf = requestAnimationFrame(frame);
    if (document.hidden || document.body.classList.contains("story-on")) { clock.getDelta(); return; } // hikoya paytida GPU bo'sh
    const raw = clock.getDelta(), dt = Math.min(raw, 0.04), t = clock.elapsedTime, k = 1 - Math.pow(0.002, dt);
    if (pr > 1 && (slow = raw > 0.028 ? slow + 1 : Math.max(0, slow - 1)) > 24) { slow = 0; pr = Math.max(1, pr - 0.4); renderer.setPixelRatio(pr); renderer.setSize(st.W, st.H, false); } // sekin telefon: aniqlik pasayadi, harakat silliq qoladi
    st.glow += (st.glowT - st.glow) * k; st.tilt += (st.tiltT - st.tilt) * k;
    st.sqV += (-190 * st.sq - 12 * st.sqV) * dt; st.sq += st.sqV * dt; // prujina
    st.spinV *= Math.pow(0.1, dt); st.spin += st.spinV * dt;
    if (st.open < 0) rig.rotation.y = (reduce ? -0.38 : -0.38 + Math.sin(t * 0.7) * 0.2) + st.spin;
    const s = st.open < 0 ? 1 : Math.max(0.001, 1 - Math.pow(Math.min(1, st.open / 0.28), 2)); // ochilganda tepasiga so'riladi
    box.scale.set((1 - st.sq * 0.6) * s, (1 + st.sq) * s, (1 - st.sq * 0.6) * s); box.position.y = TOP * (1 - s);
    const j = () => (Math.random() - 0.5) * st.shake;
    rig.position.set(j() * 0.07, 0, j() * 0.07); box.rotation.z = j() * 0.06;

    let rx = 0.02, ry = 0;
    if (st.open < 0) {
      if (st.shake) { st.y += (0.2 + Math.random() * 0.12 - st.y) * 0.3; rx += j() * 0.2; } // ichidan nimadir turtyapti
      else if (st.y > 0 || st.v > 0) {
        st.v -= GRAV * dt; st.y += st.v * dt;
        if (st.jump) {
          const q = Math.min(1, (st.jump.t += dt) / st.jump.T), a = TAU * q * q * (3 - 2 * q);
          if (st.jump.axis === "x") rx -= a; else ry += a;
        }
        if (st.y <= 0) { // qo'ndi: quti ozgina cho'kadi, shlyapa bir marta yengil sakraydi
          st.y = 0; st.sqV -= Math.min(3.2, -st.v * 0.5); st.v = st.jump ? 1.3 : 0; st.jump = null;
        }
      }
      hatG.position.set(0, HAT_Y + TOP * st.sq + st.y + (reduce ? 0 : Math.sin(t * 2.2) * 0.012), 0);
      hatG.rotation.set(rx, ry, st.tilt + j() * 0.1);
      st.bow += (Math.min(1.05, BOW_IN + st.y * 0.9) - st.bow) * Math.min(1, dt * 22); bowG.scale.setScalar(st.bow);
    } else { // shlyapa kameraga qarab otiladi, quti nur ichida yo'qoladi
      const o = (st.open += dt);
      hatG.position.addScaledVector(st.fly, dt); hatG.rotation.x -= 6 * dt; hatG.rotation.z += 2.2 * dt;
      box.visible = s > 0.01; ground.visible = false; st.glowT = 0;
      if (hatG.position.z > camera.position.z || o > 1.6) { host.hidden = true; alive = false; cancelAnimationFrame(raf); return; }
    }
    glow.material.opacity = Math.min(1, st.glow); glow.scale.setScalar(2.6 + st.glow * 1.4 + j() * 0.5); inner.intensity = st.glow * 26;
    renderer.render(scene, camera);
  }
  // birinchi kadr (shader, tekstura, soya) shu yerda, hikoya o'qilayotganda: quti sahnasi qotmasdan ochiladi
  await renderer.compileAsync(scene, camera);
  renderer.render(scene, camera);
  clock.getDelta();
  frame();

  return {
    enter() { if (reduce) return; st.y = 2.7; jump(0, "y"); st.sqV += 5; }, // osmondan tushib kiyiladi
    tap(n) { // 1: shlyapa aylanib sakraydi, 2: havoda umbaloq oshadi
      if (reduce) return;
      st.sqV -= 2.4; st.spinV += n === 1 ? 3 : -4.5;
      jump(n === 1 ? 5 : 6.4, n === 1 ? "y" : "x");
      st.tiltT = n === 1 ? 0.06 : -0.08; st.glowT = n === 1 ? 0 : 0.25;
    },
    charge() { st.shake = reduce ? 0 : 1; st.glowT = 1; st.jump = null; st.v = 0; st.spinV += 9; },
    cancel() { st.shake = 0; st.glowT = 0.25; },
    open() {
      st.shake = 0; st.open = 0; st.sqV -= 3;
      st.spinV = 0;
      rig.updateMatrixWorld(); st.fly.copy(camera.position); st.fly.y += 0.9; rig.worldToLocal(st.fly).sub(hatG.position).multiplyScalar(1.25); // 0,8 s da kamera tepasidan o'tadi
    },
    lock(on) { canvas.style.filter = on ? "grayscale(1) brightness(.8)" : ""; },
    dispose() { alive = false; cancelAnimationFrame(raf); ro.disconnect(); renderer.dispose(); canvas.remove(); },
  };
}
