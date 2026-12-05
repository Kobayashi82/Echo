// Face 3: the VRM character rendered as a hologram (texture luminance tinted, scanlines, signal flicker).
import * as THREE from "three";
import { VrmAvatar } from "../vrm-avatar.js";
import { FaceState } from "./common.js";

const VRM_EMOTION = { happy: "happy", excited: "happy", sad: "sad", angry: "angry", surprised: "surprised", tender: "relaxed", teasing: "relaxed", doubtful: null, thinking: null, neutral: null };

export class HoloFace {
  constructor(host, speaker) {
    this.speaker = speaker;
    this.canvas = document.createElement("canvas");
    host.append(this.canvas);
    this.canvas.style.opacity = "0.88";
    this.canvas.style.filter = "drop-shadow(0 0 18px rgba(70,224,255,.45))";
    this.av = new VrmAvatar(this.canvas, speaker);
    this.f = new FaceState();
    this.uniforms = { uTime: { value: 0 }, uTint: { value: new THREE.Color(0x46e0ff) }, uWake: { value: 1 }, uGlitch: { value: 0 } };
    this.ready = this._load();
  }
  async _load() {
    const av = this.av;
    await av.load("assets/vrm/avatar-sample-b.vrm");
    await av.loadAnimation("idle", "assets/vrma/idle.vrma");
    av.play("idle", 0);
    // bust framing, a bit closer
    this._frame();
    const U = this.uniforms;
    av.vrm.scene.traverse(o => {
      if (!o.isMesh) return;
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      const out = mats.map(m => {
        const h = new THREE.MeshBasicMaterial({ map: m.map ?? null, transparent: true, depthWrite: true,
          alphaTest: Math.max(0.3, m.alphaTest ?? 0.5), side: THREE.FrontSide });
        h.onBeforeCompile = sh => {
          Object.assign(sh.uniforms, U);
          sh.fragmentShader = "uniform float uTime; uniform vec3 uTint; uniform float uWake; uniform float uGlitch;\n" + sh.fragmentShader.replace(
            "#include <opaque_fragment>",
            `float lum = dot(diffuseColor.rgb, vec3(0.299, 0.587, 0.114));
             float scan = 0.75 + 0.25 * sin(gl_FragCoord.y * 1.6 + uTime * 6.0);
             float band = smoothstep(0.0, 0.02, abs(fract(gl_FragCoord.y / 900.0 - uTime * 0.12) - 0.5) - 0.48);
             // tinted monochrome: dark lines stay dark, bright areas glow in the tint (never white)
             vec3 col = mix(uTint * 0.08, uTint * 1.05, pow(lum, 1.3)) * scan + uTint * 0.35 * (1.0 - band);
             float flick = 0.93 + 0.07 * sin(uTime * 53.0) * sin(uTime * 7.0) - uGlitch * 0.35;
             gl_FragColor = vec4(col * flick * uWake, 1.0);`);
        };
        return h;
      });
      o.material = Array.isArray(o.material) ? out : out[0];
    });
    // hologram base: a projector ring under the bust
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.18, 0.2, 64), new THREE.MeshBasicMaterial({ color: 0x46e0ff, transparent: true, opacity: 0.5, blending: THREE.AdditiveBlending, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.set(0, av.headY - 0.55, 0);
    av.scene.add(ring); this.ring = ring;
    this.loaded = true;
  }
  _frame() { const a = this.av; a.camera.position.set(0, a.headY - 0.02, 2.1); a.camera.lookAt(0, a.headY - 0.1, 0); }
  resize() { this.av.resize(); if (this.av.vrm) this._frame(); }
  setEmotion(e) { this.f.setEmotion(e); if (this.loaded) this.av.setEmotion(VRM_EMOTION[e] ?? null, 1); }
  setState(s) { this.f.setState(s); this.av.setState(s); }
  destroy() { this.canvas.remove(); this.av.renderer.dispose(); }
  update(dt) {
    if (!this.loaded) return;
    this.f.update(dt, this.speaker.speaking);
    const U = this.uniforms, s = this.f.s;
    U.uTime.value += dt; U.uWake.value = 0.35 + 0.65 * this.f.wake.v;
    U.uTint.value.setHSL(s.hue / 360, 0.9, 0.6);
    U.uGlitch.value = Math.random() < 0.01 ? 1 : U.uGlitch.value * 0.85;
    this.ring.material.color.setHSL(s.hue / 360, 0.9, 0.6);
    this.av.update(dt);
  }
}
