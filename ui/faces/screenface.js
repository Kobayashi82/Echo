// Face 1: a face made of light on the screen: big anime eyes, a small mouth, rosy cheeks (faces/cute.js).
// The motion is worked out in JS (FaceState); the look is a shader (faces/gl.js).
import { FaceState, Smooth } from "./common.js";
import { GLFace } from "./gl.js";
import { FACE_GLSL, faceUniforms } from "./cute.js";

const FRAG = FACE_GLSL + `
uniform vec2 uRes, uCenter; uniform float uU, uPx, uTime, uWake,  uBg, uUser, uTalk;
uniform float uRot, uPop, uSweep, uZ, uTear, uStar;   // head tilt, bounce, waking sweep, sleep Zs, tear, sparkles
uniform vec2 uTearAt;
out vec4 o;

// a four-pointed glint of light
float star(vec2 p, float s) { p = abs(p) / s; return exp(-p.x * 9. - p.y * 1.6) + exp(-p.y * 9. - p.x * 1.6) + .6 * exp(-length(p) * 6.); }

void main() {
  vec2 fc = vec2(gl_FragCoord.x, uRes.y - gl_FragCoord.y);
  vec2 p = (fc - uCenter) / uU;
  float px = uPx * 1.2;
  vec3 base = pal(0., .95, .58) * uWake, base2 = pal(25., .95, .62) * uWake;
  vec3 col = vec3(0.);
  float cov = 0.;              // how solid the pixel is (opaque on the desktop)

  // the screen behind: a soft light around her, rings while you talk to her, a few motes drifting up
  if (uBg > .5) {
    float r = length(p * vec2(.75, 1.));
    col += base * .1 * exp(-r * r * .08) * (.7 + .2 * uTalk);
    for (int k = 0; k < 3; k++) {
      float ph = fract(uTime * .35 + float(k) / 3.);
      col += base * uUser * .25 * (1. - ph) * exp(-abs(r - 1.8 - ph * 4.) * 9.);
    }
    for (int l = 0; l < 2; l++) {
      float sc = l == 0 ? 1.1 : .6;
      vec2 m = p * sc + vec2(0., uTime * (.05 + .04 * float(l)));
      vec2 id = floor(m), f = fract(m) - .5;
      float h = hash(id + float(l) * 7.);
      vec2 at = vec2(hash(id + 3.1), hash(id + 5.7)) - .5;
      float tw = .5 + .5 * sin(uTime * (.6 + h) + h * 20.);
      if (h > .72) col += base2 * .16 * tw * exp(-length(f - at * .7) * (55. - 20. * float(l)));
    }
  }

  // the head: tilted a little, bouncing when the mood changes
  float cr = cos(uRot), sr = sin(uRot);
  p = mat2(cr, -sr, sr, cr) * p / uPop;
  px /= uPop;
  vec3 back = col;
  face(p, px, col, cov);

  // sad: a tear rolls down from the outer corner of an eye, now and then
  if (uTear > .01) {
    float ph = fract(uTime / 3.4);
    vec2 tp = p - uTearAt - vec2(0., ph * ph * 1.3);
    float d = smin(sdCircle(tp, .09), sdCircle(tp + vec2(0., .13), .02), .1);
    float a = uTear * smoothstep(0., .12, ph) * (1. - smoothstep(.65, 1., ph));
    vec3 tc = mix(base2, vec3(1.), .5);
    col = mix(col, tc, smoothstep(px, -px, d) * a * .9); col += fglow(d, tc * .5, a);
    cov = max(cov, smoothstep(px, -px, d) * a);
  }
  // excited: glints of light twinkling around her eyes
  if (uStar > .01) for (int i = 0; i < 3; i++) {
    float fi = float(i), ph = fract(uTime * .7 + fi * .37);
    vec2 at = vec2(fi == 1. ? 2.3 : -2.35 + fi * .1, -1.25 + fi * .5) + vec2(0., -ph * .25);
    col += mix(base2, vec3(1.), .6) * star(p - at, .18 + .09 * sin(ph * PI)) * sin(ph * PI) * uStar * .9;
  }
  // asleep: Zs drift up from her
  if (uZ > .01) for (int i = 0; i < 2; i++) {
    float ph = fract(uTime / 3.2 + float(i) * .5);
    float d = sdZ(p - vec2(2.1 + ph * .8, -1.2 - ph * 1.1), .2 + .17 * ph) - .03;
    vec3 zc = pal(0., .9, .62) * .75;
    col += (zc * smoothstep(px, -px, d) + fglow(d, zc, .6)) * uZ * sin(ph * PI);
  }
  // her light: the screen's faint lines across it, a slow shimmer; waking up, a band of light sweeps down
  vec3 lit = col - back;
  float k = (.9 + .1 * sin(fc.y * 1.9)) * (.97 + .03 * sin(uTime * 2.3 + p.y * 1.5));
  if (uSweep < 1.) {
    float ys = mix(-3., 3., uSweep);
    k *= 1. + 1.6 * exp(-abs(p.y - ys) * 3.) * (1. - uSweep);
    if (uBg > .5) back += base * .45 * exp(-abs(p.y - ys) * 40.) * sin(uSweep * PI);
  }
  col = back + lit * k;

  col = tonemap(col * 1.1);
  o = vec4(col, clamp(max(max(col.r, max(col.g, col.b)), cov * uWake), 0., 1.));
}`;

export class ScreenFace extends GLFace {
  constructor(host, speaker) {
    super(host, FRAG);
    this.speaker = speaker;
    this.f = new FaceState();
    this.userE = new Smooth(0);      // your voice, while she listens
    this.userTarget = 0;
    this.sleepy = new Smooth(0); this.talk = new Smooth(0); this.lean = new Smooth(0);
    this.sad = new Smooth(0); this.excite = new Smooth(0);
    this.scale = 1;
    this.desktopScale = 1.15;        // the desktop's small window: she fills it
    this.bg = 1;                     // the soft light and motes behind (not on the desktop)
    this.resize();
  }
  setEmotion(e) { this.f.setEmotion(e); }
  setState(s, since) { this.f.setState(s, since); }
  setActivity(a) { this.f.setActivity(a); }
  setUserEnergy(e) { this.userTarget = e; }
  // desktop mode: is (x, y) (CSS pixels) on her?
  hit(x, y) { const b = this.box; return !!b && x > b[0] && x < b[2] && y > b[1] && y < b[3]; }
  // where a thought bubble starts: up and to the right of her head (CSS pixels)
  anchor() { return this.U ? [this.cx + 2.0 * this.U, this.cy - 1.25 * this.U] : null; }

  update(dt) {
    const sp = this.speaker, f = this.f;
    f.update(dt, sp.speaking);
    this.userE.to(f.st === "listening" ? this.userTarget : 0, dt, 0.08);
    const idleFor = f.st === "idle" ? f.time - f.stateSince : 0;      // the same on every screen
    this.sleepy.to(idleFor > 45 ? 1 : 0, dt, 1.2);
    this.talk.to(sp.speaking ? sp.energy : 0, dt, 0.35);      // slowed: the light breathes with the sentence, no flicker
    const s = f.s, W = this.w, H = this.h, t = f.time, ue = this.userE.v, d = this.d;
    const U = Math.min(W / 7, H / 7.5) * this.scale;      // a tall screen (a phone): as wide as it fits
    // a slow float, a bounce while you talk to her, a little nod with each syllable of her own voice
    // asleep: a slow, deep breath instead
    const sl = this.sleepy.v;
    const bob = Math.sin(t * 1.4) * 0.05 * s.energy * (1 - sl) + Math.sin(t * 1.05) * 0.07 * sl + ue * 0.06 * Math.sin(t * 9) + this.talk.v * 0.07;
    const shake = s.tilt > 0.45 ? (s.tilt - 0.45) * 0.1 : 0;              // angry: a small tremble
    const cx = W / 2 + (this.shift ?? 0) + Math.sin(t * 43) * shake * U, cy = H * 0.47 + Math.sin(t * 37 + 1) * shake * U * 0.5;
    this.U = U; this.cx = cx; this.cy = cy;
    const u = faceUniforms(f, sp, { ue, sleepy: this.sleepy.v, bob });
    Object.assign(u, {
      uRes: [this.canvas.width, this.canvas.height], uCenter: [cx * d, cy * d], uU: U * d, uPx: 1 / (U * d),
      uTime: t % 3600, uWake: f.wake.v, uBg: this.bg, uUser: ue, uTalk: this.talk.v,
    });
    const lean = { doubtful: 0.08, teasing: -0.07, thinking: 0.06, tender: -0.06, sad: 0.03, happy: -0.03 }[f.emotion] ?? 0;
    u.uRot = f.sway() * 0.03 * s.energy * (1 - sl) + this.lean.to(lean, dt, 0.35) + f.tilt.v * 0.11;   // a question: head on one side
    u.uPop = (1 + f.pop * 0.07) * (1 + Math.sin(t * 1.05 - 0.6) * 0.025 * sl);
    u.uSweep = f.sweep;
    u.uZ = this.sleepy.v > 0.6 ? (this.sleepy.v - 0.6) / 0.4 : 0;
    u.uTear = this.sad.to(f.emotion === "sad" ? 1 : 0, dt, 0.4);
    u.uTearAt = [u.uE1[0] + u.uE1[2] * 0.6, u.uE1[1] + u.uE1[3] * 0.85];
    u.uStar = this.excite.to(f.emotion === "excited" ? 1 : 0, dt, 0.3);
    this.box = [cx - 2.7 * U, cy - 1.7 * U, cx + 2.7 * U, cy + 1.9 * U];
    this.draw(u);
  }
}
