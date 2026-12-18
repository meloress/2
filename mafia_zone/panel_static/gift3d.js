// 🎁 Yangi yil qutisi: haqiqiy 3D (three.js r171, MIT).
// Model: "Wrapped Red Gift Box" - mint.gg/free-3d-models, CC0. Yoritish: Poly Haven "Christmas Photo Studio 01" HDRI, CC0.
// gift.js buni import() bilan yuklaydi; WebGL yoki fayllar bo'lmasa gift.js rasmdagi qutiga qaytadi.
import * as THREE from "./three/three.module.min.js";
import { GLTFLoader } from "./three/GLTFLoader.js";
import { RGBELoader } from "./three/RGBELoader.js";

const CUT = 0.3; // modelning o'z o'lchamida: qopqoq shu balandlikdan yuqorisi (quti tepasi 0.41, bant 0.42..0.95)
const BOTTOM = -0.94, SCALE = 1.15;

export async function mount(host, { reduce = false, asset = (f) => f } = {}) {
  const [gltf, hdr] = await Promise.all([
    new GLTFLoader().loadAsync(asset("gift/box.glb")),
    new RGBELoader().loadAsync(asset("gift/studio.hdr")),
  ]);
  const canvas = document.createElement("canvas");
  canvas.className = "gl";
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.25;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.localClippingEnabled = true;

  const scene = new THREE.Scene();
  hdr.mapping = THREE.EquirectangularReflectionMapping;
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromEquirectangular(hdr).texture;
  scene.environmentRotation = new THREE.Euler(0, 1.2, 0);
  scene.environmentIntensity = 1.2;
  hdr.dispose(); pmrem.dispose();

  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 60);
  const look = new THREE.Vector3(0, 0.95, 0);

  // tepadan iliq projektor (soya beradi), orqadan sovuq kontur, ichkaridan oltin nur
  const key = new THREE.SpotLight(0xfff0d6, 60, 0, 0.42, 0.65, 2);
  key.position.set(1.2, 7.5, 4); key.target.position.set(0, 0.8, 0);
  key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.bias = -0.0004; key.shadow.radius = 6;
  scene.add(key, key.target);
  const rim = new THREE.DirectionalLight(0x9db4ff, 1.4); rim.position.set(-4, 3, -4); scene.add(rim);
  const inner = new THREE.PointLight(0xffd27a, 0, 6, 1.6); scene.add(inner);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(8, 8), new THREE.ShadowMaterial({ opacity: 0.5 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);

  // model ikki nusxa: pastki qism (quti) va yuqori qism (qopqoq + bant), kesish tekisligi bilan
  const src = gltf.scene;
  src.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
  function part(keepUp) {
    const g = src.clone(true);
    const local = new THREE.Plane(new THREE.Vector3(0, keepUp ? 1 : -1, 0), keepUp ? -CUT : CUT);
    const world = new THREE.Plane();
    g.traverse((o) => {
      if (!o.isMesh) return;
      o.material = o.material.clone();
      o.material.side = THREE.DoubleSide; // kesilgan joydan ichki devor ko'rinadi
      o.material.clippingPlanes = [world];
      o.material.clipShadows = true;
    });
    const wrap = new THREE.Group(); wrap.add(g);
    return { wrap, inner: g, sync() { world.copy(local).applyMatrix4(g.matrixWorld); } };
  }
  const rig = new THREE.Group(); scene.add(rig);
  const boxG = new THREE.Group(); boxG.scale.setScalar(SCALE); rig.add(boxG);
  const bodyP = part(false), lidP = part(true);
  for (const p of [bodyP, lidP]) p.inner.position.y = -BOTTOM;
  // qopqoq aylanishi uchun markazi kesish chizig'ida bo'lsin
  const LID_Y = CUT - BOTTOM;
  lidP.wrap.position.y = LID_Y; lidP.inner.position.y = -BOTTOM - LID_Y;
  boxG.add(bodyP.wrap, lidP.wrap);
  inner.position.set(0, LID_Y * SCALE, 0);

  // ichidagi nur: kesish joyida yorug' tekislik
  const glowMat = new THREE.MeshBasicMaterial({ color: 0xffe6a0, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false });
  const glowPlane = new THREE.Mesh(new THREE.PlaneGeometry(1.36, 1.36), glowMat);
  glowPlane.rotation.x = -Math.PI / 2; glowPlane.position.y = LID_Y - 0.01; bodyP.wrap.add(glowPlane);

  host.prepend(canvas);
  canvas.style.opacity = "0";
  requestAnimationFrame(() => { canvas.style.transition = "opacity .6s"; canvas.style.opacity = ""; });

  const st = { glow: 0, glowT: 0, lift: 0, liftT: 0, tilt: 0, tiltT: 0, sq: 0, sqV: 0, spin: 0, spinV: 0, shake: 0,
    open: -1, flash: 0, lidV: new THREE.Vector3(), lidW: new THREE.Vector3(), done: false };
  const clock = new THREE.Clock();
  let w = 0, h = 0, raf = 0, alive = true;
  function size() {
    const r = host.getBoundingClientRect();
    if (!r.width || !r.height || (r.width === w && r.height === h)) return;
    w = r.width; h = r.height;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    // tor ekranda kamerani uzoqlashtiramiz, quti doim sig'adi
    const dist = Math.max(9, 4.2 / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.aspect));
    camera.position.set(0, dist * 0.3, dist);
    camera.lookAt(look);
    camera.updateProjectionMatrix();
  }
  const ro = new ResizeObserver(size); ro.observe(host); size();

  function frame() {
    if (!alive) return;
    raf = requestAnimationFrame(frame);
    if (document.hidden || document.body.classList.contains("story-on")) return; // hikoya paytida quti ko'rinmaydi: GPU bo'sh turadi
    const dt = Math.min(clock.getDelta(), 0.05), t = clock.elapsedTime;
    const k = 1 - Math.pow(0.0015, dt); // silliq yaqinlashish
    st.glow += (st.glowT - st.glow) * k; st.lift += (st.liftT - st.lift) * k * 1.4; st.tilt += (st.tiltT - st.tilt) * k;
    st.sqV += (-170 * st.sq - 11 * st.sqV) * dt; st.sq += st.sqV * dt; // prujina
    st.spinV *= Math.pow(0.12, dt); st.spin += st.spinV * dt;
    rig.rotation.y = (reduce ? -0.5 : -0.5 + Math.sin(t * 0.5) * 0.42) + st.spin;
    rig.position.y = reduce ? 0 : Math.sin(t * 1.7) * 0.04 + 0.04;
    boxG.scale.set(SCALE * (1 - st.sq * 0.6), SCALE * (1 + st.sq), SCALE * (1 - st.sq * 0.6));
    if (st.shake) {
      rig.position.x = (Math.random() - 0.5) * 0.06 * st.shake; rig.position.z = (Math.random() - 0.5) * 0.06 * st.shake;
      boxG.rotation.z = (Math.random() - 0.5) * 0.07 * st.shake;
    } else { rig.position.x = rig.position.z = 0; boxG.rotation.z *= 0.8; }
    const lid = lidP.wrap, body = bodyP.wrap;
    if (st.open < 0) {
      lid.position.y = LID_Y + st.lift; lid.rotation.z = st.tilt; lid.rotation.x = st.tilt * 0.5;
    } else { // qopqoq uchib ketadi, quti cho'kadi
      const o = (st.open += dt);
      st.lidV.y -= 3.2 * dt;
      lid.position.addScaledVector(st.lidV, dt);
      lid.rotation.x += st.lidW.x * dt; lid.rotation.y += st.lidW.y * dt; lid.rotation.z += st.lidW.z * dt;
      if (o > 0.25) {
        const s = Math.max(0.001, 1 - Math.pow(Math.min(1, (o - 0.25) / 0.75), 2));
        body.scale.setScalar(s); body.position.y = -(1 - s) * 0.4;
      }
      lid.visible = lid.position.y < 14; body.visible = body.scale.x > 0.01;
      st.flash *= Math.pow(0.25, dt);
      if (o > 2.6 && !st.done) { st.done = true; boxG.visible = false; ground.visible = false; }
    }
    glowMat.opacity = Math.min(1, st.glow * 1.2);
    inner.intensity = st.glow * 9 + st.flash * 60;
    scene.updateMatrixWorld();
    bodyP.sync(); lidP.sync();
    renderer.render(scene, camera);
  }
  frame();

  return {
    tap(n) {
      st.sqV -= n === 1 ? 2.6 : 3.4; st.spinV += n === 1 ? 4.5 : -6;
      st.glowT = n === 1 ? 0.35 : 0.7; st.liftT = n === 1 ? 0.04 : 0.11; st.tiltT = n === 1 ? 0.03 : -0.08;
    },
    charge() { st.shake = 1; st.glowT = 1; st.liftT = 0.2; st.tiltT = 0.06; st.spinV += 10; },
    cancel() { st.shake = 0; st.glowT = 0.7; st.liftT = 0.11; },
    open() {
      st.shake = 0; st.open = 0; st.flash = 1; st.glowT = 1.4;
      st.lidV.set(-1.0, 6.5, 0.6); st.lidW.set(2.2, 3.5, -2.6);
      st.sqV -= 2;
    },
    lock(on) { canvas.style.filter = on ? "grayscale(.8) brightness(.55)" : ""; },
    dispose() { alive = false; cancelAnimationFrame(raf); ro.disconnect(); renderer.dispose(); },
  };
}
