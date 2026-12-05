import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";
import { VRMAnimationLoaderPlugin, createVRMAnimationClip } from "@pixiv/three-vrm-animation";
import { VISEMES, noise } from "./lipsync.js";

const EMOTIONS = ["happy", "angry", "sad", "relaxed", "surprised"];

export class VrmAvatar {
  constructor(canvas, speaker) {
    this.canvas = canvas;
    this.speaker = speaker;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "low-power" });
    this.renderer.setPixelRatio(window.devicePixelRatio);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.setClearColor(0x000000, 0);
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(22, 1, 0.1, 20);

    // three-point lighting (MToon reads the main directional light + ambient)
    const key = new THREE.DirectionalLight(0xfff4ea, 1.35); key.position.set(-1.2, 1.8, 2.2);
    const fill = new THREE.DirectionalLight(0xcfdcff, 0.25); fill.position.set(1.5, 0.8, 1.5);
    const rim = new THREE.DirectionalLight(0xbfd4ff, 0.6); rim.position.set(0.5, 2, -2);
    this.scene.add(key, fill, rim, new THREE.AmbientLight(0xffffff, 0.15));

    this.lookTarget = new THREE.Object3D();
    this.scene.add(this.lookTarget);
    this.mouse = { x: 0, y: 0, active: false, lastMove: 0 };
    this.emotion = { name: null, value: 0, target: 0 };
    this.blink = { next: 2, t: -1, double: false };
    this.saccade = { next: 0.5, x: 0, y: 0 };
    this.time = 0;
  }

  async load(url) {
    const loader = new GLTFLoader();
    loader.register(p => new VRMLoaderPlugin(p));
    const gltf = await loader.loadAsync(url);
    const vrm = gltf.userData.vrm;
    VRMUtils.removeUnnecessaryVertices(gltf.scene);
    VRMUtils.combineSkeletons?.(gltf.scene);
    VRMUtils.rotateVRM0(vrm);
    vrm.scene.traverse(o => { o.frustumCulled = false; });
    this.scene.add(vrm.scene);
    this.vrm = vrm;
    if (vrm.lookAt) vrm.lookAt.target = this.lookTarget;
    this.meta = vrm.meta;

    // frame upper body from the head bone
    vrm.scene.updateMatrixWorld(true);
    const head = vrm.humanoid.getNormalizedBoneNode("head").getWorldPosition(new THREE.Vector3());
    this.headY = head.y;
    this.camera.position.set(0, head.y - 0.05, 2.6);
    this.camera.lookAt(0, head.y - 0.28, 0);
    this.resize();
    return vrm;
  }

  // --- motion-capture animations (.vrma), cross-faded; the face layer stays procedural on top
  async loadAnimation(name, url) {
    const loader = new GLTFLoader();
    loader.register(p => new VRMAnimationLoaderPlugin(p));
    const gltf = await loader.loadAsync(url);
    const clip = createVRMAnimationClip(gltf.userData.vrmAnimations[0], this.vrm);
    // keep the face ours: drop expression and look-at tracks from the clip
    clip.tracks = clip.tracks.filter(t => !/expression|lookAt/i.test(t.name));
    // in place: keep the hips' vertical bob, drop forward/sideways travel (the app moves the avatar itself)
    for (const tr of clip.tracks) {
      if (tr.name.endsWith(".position") && tr.values.length) {
        const x0 = tr.values[0], z0 = tr.values[2];
        for (let i = 0; i < tr.values.length; i += 3) { tr.values[i] = x0; tr.values[i + 2] = z0; }
      }
    }
    this.mixer ??= new THREE.AnimationMixer(this.vrm.scene);
    (this.actions ??= {})[name] = this.mixer.clipAction(clip);
    return clip;
  }

  play(name, fade = 0.5) {
    const next = this.actions?.[name]; if (!next || next === this.current) return;
    next.reset().setEffectiveWeight(1).fadeIn(fade).play();
    if (this.current) this.current.fadeOut(fade);
    this.current = next;
    this.animName = name;
  }

  resize() {
    const r = this.canvas.parentElement.getBoundingClientRect();
    this.renderer.setSize(r.width, r.height, false);
    this.camera.aspect = r.width / r.height;
    this.camera.updateProjectionMatrix();
  }

  setState(s) { this.state = s; }

  frame(mode) { // "bust" | "full"
    const h = this.headY;
    if (mode === "full") { this.camera.position.set(0, h * 0.55, 4.2); this.camera.lookAt(0, h * 0.52, 0); }
    else { this.camera.position.set(0, h - 0.05, 2.6); this.camera.lookAt(0, h - 0.28, 0); }
  }

  setMouse(nx, ny) { // normalized -1..1 over the panel
    this.mouse.x = nx; this.mouse.y = ny; this.mouse.lastMove = this.time;
  }

  setEmotion(name, intensity = 1) {
    if (this.emotion.name && this.emotion.name !== name) this.vrm.expressionManager.setValue(this.emotion.name, 0);
    this.emotion = { name, value: this.emotion.name === name ? this.emotion.value : 0, target: name ? intensity : 0, since: this.time };
  }

  bone(n) { return this.vrm.humanoid.getNormalizedBoneNode(n); }

  update(dt) {
    const vrm = this.vrm; if (!vrm) return;
    this.time += dt;
    const t = this.time, em = vrm.expressionManager, sp = this.speaker;

    if (this.mixer && this.current) {
      this.mixer.update(dt);
      this._layerOnTop(dt);
    } else {
      this._proceduralBody(t);
    }

    this._face(dt);
  }

  // head nods/turns while talking, added on top of whatever the animation does
  _layerOnTop(dt) {
    const t = this.time, sp = this.speaker, talk = sp.speaking ? sp.energy : 0;
    const head = this.bone("head"), neck = this.bone("neck");
    const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(
      talk * 0.06 * Math.sin(t * 7) + (this.emotion.name === "sad" ? 0.25 * this.emotion.value : 0),
      noise(t * 0.3, 11) * 0.05,
      (this.emotion.name === "relaxed" ? 0.08 * this.emotion.value : 0) + noise(t * 0.27, 12) * 0.03));
    head.quaternion.multiply(q);
    // look toward the viewer while talking: damp the animation's head yaw
    if (sp.speaking && neck) neck.quaternion.slerp(new THREE.Quaternion(), 0.4);
  }

  _proceduralBody(t) {
    const sp = this.speaker;
    // --- rest pose: arms down, slight elbow bend
    this.bone("leftUpperArm").rotation.set(0.05, 0, -1.22 + noise(t * 0.3, 1) * 0.02);
    this.bone("rightUpperArm").rotation.set(0.05, 0, 1.22 - noise(t * 0.3, 2) * 0.02);
    this.bone("leftLowerArm").rotation.set(0, -0.25, -0.08);
    this.bone("rightLowerArm").rotation.set(0, 0.25, 0.08);
    // relaxed hands: wrist in line with the forearm, fingers gently curled toward the palm
    for (const s of ["left", "right"]) {
      const k = s === "left" ? 1 : -1;
      const h = this.bone(`${s}Hand`); if (h) h.rotation.set(0, 0, k * 0.18);
      for (const f of ["Index", "Middle", "Ring", "Little"]) {
        const curl = 0.25 + (f === "Little" ? 0.15 : f === "Ring" ? 0.1 : 0);
        for (const seg of ["Proximal", "Intermediate", "Distal"]) {
          const n = this.bone(`${s}${f}${seg}`); if (n) n.rotation.set(0, 0, -k * curl);
        }
      }
      const th = this.bone(`${s}ThumbProximal`); if (th) th.rotation.set(0, k * 0.3, 0);
    }

    // --- breathing (≈ 15 breaths/min) + body sway
    const br = Math.sin(t * 2 * Math.PI / 4.2);
    this.bone("spine").rotation.set(0.02 + br * 0.012, noise(t * 0.2, 5) * 0.03, noise(t * 0.25, 6) * 0.015);
    const chest = this.bone("upperChest") || this.bone("chest");
    chest.rotation.set(br * 0.018, 0, 0);
    for (const s of ["left", "right"]) {
      const sh = this.bone(`${s}Shoulder`); if (sh) sh.rotation.z = (s === "left" ? 1 : -1) * br * 0.02;
    }

    // --- head: idle noise + nods while speaking
    const talk = sp.speaking ? sp.energy : 0;
    const neck = this.bone("neck"), head = this.bone("head");
    head.rotation.set(
      noise(t * 0.35, 10) * 0.05 + talk * 0.05 * Math.sin(t * 7),
      noise(t * 0.3, 11) * 0.08,
      noise(t * 0.27, 12) * 0.04 + (this.emotion.name === "relaxed" ? 0.06 * this.emotion.value : 0));
    neck.rotation.set(noise(t * 0.2, 13) * 0.02, 0, 0);

  }

  _face(dt) {
    const vrm = this.vrm, t = this.time, em = vrm.expressionManager, sp = this.speaker;
    // --- gaze: follow cursor when it moved recently, else wander; plus micro-saccades
    this.saccade.next -= dt;
    if (this.saccade.next <= 0) {
      this.saccade.next = 0.25 + Math.random() * 1.2;
      this.saccade.x = (Math.random() - 0.5) * 0.06;
      this.saccade.y = (Math.random() - 0.5) * 0.04;
    }
    const follow = t - this.mouse.lastMove < 3;
    const gx = (follow ? this.mouse.x * 0.8 : noise(t * 0.15, 20) * 0.3) + this.saccade.x;
    const gy = (follow ? this.mouse.y * 0.5 : noise(t * 0.13, 21) * 0.1) + this.saccade.y;
    if (sp.speaking || this.state === "listening") this.lookTarget.position.copy(this.camera.position).add(new THREE.Vector3(this.saccade.x * 0.3, this.saccade.y * 0.3, 0));
    else this.lookTarget.position.set(gx, this.headY + gy, 1.6);

    // --- blink: random 2–6 s, sometimes double
    const b = this.blink;
    b.next -= dt;
    if (b.next <= 0 && b.t < 0) { b.t = 0; b.double = Math.random() < 0.2; }
    let blink = 0;
    if (b.t >= 0) {
      b.t += dt;
      const d = this.emotion.name === "relaxed" ? 0.22 : 0.15;
      blink = b.t < d ? Math.sin(Math.PI * b.t / d) : 0;
      if (b.t >= d) {
        if (b.double) { b.double = false; b.t = -0.08; b.next = 0; setTimeout(() => { b.t = 0; }, 80); }
        else { b.t = -1; b.next = 2 + Math.random() * 4; }
      }
    }

    // --- emotion: ease in/out, decay to neutral after 6 s
    const e = this.emotion;
    if (e.name && t - e.since > 6) e.target = 0;
    e.value += (e.target - e.value) * (1 - Math.exp(-dt / 0.12));
    if (e.name) {
      // emotions that reshape the mouth are damped while speaking
      const damp = sp.speaking && ["happy", "angry", "surprised"].includes(e.name) ? 0.55 : 1;
      em.setValue(e.name, e.value * damp);
      if (e.value < 0.01 && e.target === 0) { em.setValue(e.name, 0); e.name = null; }
    }
    const eyeClosingEmotion = e.name === "happy" || e.name === "relaxed" ? e.value : 0;
    em.setValue("blink", Math.min(1, blink * (1 - eyeClosingEmotion)));

    // --- mouth
    for (const v of VISEMES) em.setValue(v, sp.weights[v]);

    vrm.update(dt);
    this.renderer.render(this.scene, this.camera);
  }
}

export { EMOTIONS };
