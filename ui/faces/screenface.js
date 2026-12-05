// Face 1: a screen face made of light (two eyes + a mouth), very expressive with few elements.
// The motion is worked out here (FaceState, lids, gaze, visemes); the look is a shader (faces/gl.js): neon eyes
// with a lit rim and two glints, a mouth that opens onto a dark inside, glow worked out from the distance.
import { FaceState, Smooth } from "./common.js";
import { GLFace } from "./gl.js";

const FRAG = `
uniform vec2 uRes, uCenter; uniform float uU, uPx, uTime, uWake, uHue, uBg, uUser, uTalk, uSleep;
uniform vec4 uE0, uE1;     // eye: centre x, y, half width, half height (face units, y down)
uniform vec4 uL0, uL1;     // lid: top (from the eye's centre), slope, curve, how much of the eye shows (0..1)
uniform vec4 uA0, uA1;     // happy arc: centre x, y, radius, how much it shows
uniform vec2 uGlint;       // glints: offset with the gaze
uniform float uShine;
uniform vec2 uMA, uMC, uMB1, uMB2; uniform float uMW, uMOpen;   // mouth: corners, upper and lower control points
uniform vec4 uD0, uD1, uD2;           // thinking dots: x, y, r, alpha
uniform vec4 uBl0, uBl1; uniform float uBlush;
uniform float uRot, uPop, uSweep, uZ, uTear, uStar;   // head tilt, bounce, waking sweep, sleep Zs, tear, sparkles
uniform vec2 uTearAt;
out vec4 o;

// a four-pointed glint of light
float star(vec2 p, float s) { p = abs(p) / s; return exp(-p.x * 9. - p.y * 1.6) + exp(-p.y * 9. - p.x * 1.6) + .6 * exp(-length(p) * 6.); }

// an eye: its distance (lid cut included) and the inside shading
float eyeD(vec2 p, vec4 E, vec4 L) {
  vec2 q = p - E.xy;
  float d = sdEllipse(q, E.zw);
  float lid = L.x + L.y * q.x + L.z * q.x * q.x - q.y;            // > 0 above the lid: cut away
  return max(d, lid / sqrt(1. + L.y * L.y));
}
vec3 eyeFill(vec2 p, vec4 E, vec4 L, float d, vec3 base) {
  vec2 q = (p - E.xy) / E.zw;
  float top = max(-.4, L.x / E.w + .36);                              // the big glint stays under the lid
  float depth = clamp(-d / (E.z * .55), 0., 1.);
  vec3 c = base * (1.05 + .45 * q.y) ;                                 // lighter towards the bottom
  c += base * 1.6 * pow(1. - depth, 6.);                               // a lit rim
  // two glints, upper left big and lower right small, moving a little with the gaze
  vec2 g = q - vec2(-.32, top) - uGlint;
  float s1 = smoothstep(.27, .2, length(g * vec2(1., .8)));
  float s2 = smoothstep(.12, .07, length(q - vec2(.36, .38) - uGlint * .6));
  c += vec3(1.6) * (s1 + .8 * s2) * uShine * smoothstep(0., .06, -d);
  return c;
}
vec3 glow(float d, vec3 col, float k) {
  d = max(d, 0.);
  return col * k * (.55 * exp(-d * 7.) + .22 * exp(-d * 2.2) + .06 * exp(-d * .7));
}

void main() {
  vec2 fc = vec2(gl_FragCoord.x, uRes.y - gl_FragCoord.y);
  vec2 p = (fc - uCenter) / uU;
  float px = uPx * 1.2;
  vec3 base = hsl2rgb(uHue, .95, .58) * uWake;
  vec3 base2 = hsl2rgb(uHue + 25., .95, .62) * uWake;
  vec3 col = vec3(0.);

  // the screen behind: a soft light around the face, rings while you talk to her, a few motes drifting up
  if (uBg > .5) {
    float r = length(p * vec2(.8, 1.));
    col += base * .09 * exp(-r * r * .06) * (.6 + .4 * uTalk);
    for (int k = 0; k < 3; k++) {
      float ph = fract(uTime * .35 + float(k) / 3.);
      col += base * uUser * .25 * (1. - ph) * exp(-abs(r - 1.5 - ph * 5.) * 9.);
    }
    for (int l = 0; l < 2; l++) {
      float sc = l == 0 ? 1.1 : .6;
      vec2 m = p * sc + vec2(0., uTime * (.05 + .04 * float(l)));
      vec2 id = floor(m), f = fract(m) - .5;
      float h = hash(id + float(l) * 7.);
      vec2 at = vec2(hash(id + 3.1), hash(id + 5.7)) - .5;
      float tw = .5 + .5 * sin(uTime * (.6 + h) + h * 20.);
      if (h > .72) col += base2 * .18 * tw * exp(-length(f - at * .7) * (55. - 20. * float(l)));
    }
  }

  // the head: tilted a little, bouncing when the mood changes
  float cr = cos(uRot), sr = sin(uRot);
  p = mat2(cr, -sr, sr, cr) * p / uPop;
  px /= uPop;

  // eyes, or their happy arcs
  vec3 face = vec3(0.); float dAll = 1e3, cov = 0.;   // cov: how much of the pixel is solid (opaque on the desktop)
  for (int i = 0; i < 2; i++) {
    vec4 E = i == 0 ? uE0 : uE1, L = i == 0 ? uL0 : uL1, A = i == 0 ? uA0 : uA1;
    if (L.w > .01) {
      float d = eyeD(p, E, L);
      float a = smoothstep(px, -px, d) * L.w;
      face += eyeFill(p, E, L, d, base) * a; cov = max(cov, a);
      face += glow(d, base, L.w);
      dAll = min(dAll, d);
    }
    if (A.w > .01) {
      float d = sdArc(p, A.xy, A.z, -PI * .88, -PI * .12) - .15;
      face += base * 1.3 * smoothstep(px, -px, d) * A.w + glow(d, base, A.w); cov = max(cov, smoothstep(px, -px, d) * A.w);
      dAll = min(dAll, d);
    }
  }

  // mouth: a line, or open (between two curves) with a dark inside and the tongue below
  {
    vec2 A = uMA, C = uMC;
    float dl = sdBezier(p, A, (uMB1 + uMB2) * .5, C) - uMW * .5;
    float du = sdBezier(p, A, uMB1, C), dd = sdBezier(p, A, uMB2, C);
    float t = (p.x - A.x) / (C.x - A.x);
    float yu = mix(mix(A.y, uMB1.y, t), mix(uMB1.y, C.y, t), t), yd = mix(mix(A.y, uMB2.y, t), mix(uMB2.y, C.y, t), t);
    bool inside = t > 0. && t < 1. && p.y > min(yu, yd) && p.y < max(yu, yd);
    float df = inside ? -min(du, dd) : min(du, dd);
    // as it opens the line gives way to the open shape (its ends would show past the corners)
    float d = min(dl + smoothstep(.0, .12, uMOpen) * uMW, uMOpen > .001 ? df - uMW * .2 : 1e3);
    float a = smoothstep(px, -px, d);
    vec3 m = base * 1.25;
    if (uMOpen > .001) {
      float deep = smoothstep(.04, .16, -df) * smoothstep(.0, .25, uMOpen);
      vec3 in_ = base * .12;
      // the tongue: a soft lighter shape at the bottom of the opening
      float ty = mix(yu, yd, .5) + (max(yu, yd) - min(yu, yd)) * .42;
      float tongue = smoothstep(.0, -.08, sdEllipse(p - vec2((A.x + C.x) * .5, ty), vec2(abs(C.x - A.x) * .24, max(.02, abs(yd - yu) * .3))));
      in_ += hsl2rgb(uHue - 20., .9, .6) * uWake * .55 * tongue;
      m = mix(m, in_, deep);
    }
    face += m * a + glow(d, base, 1.); cov = max(cov, a);
    dAll = min(dAll, d);
  }

  // thinking: three dots drifting above, to the side she looks at
  for (int i = 0; i < 3; i++) {
    vec4 D = i == 0 ? uD0 : i == 1 ? uD1 : uD2;
    if (D.w > .001) { float d = sdCircle(p - D.xy, D.z); face += (base2 * 1.2 * smoothstep(px, -px, d) + glow(d, base2, .8)) * D.w; cov = max(cov, smoothstep(px, -px, d) * D.w); }
  }
  // blush
  if (uBlush > .01) for (int i = 0; i < 2; i++) {
    vec4 B = i == 0 ? uBl0 : uBl1;
    float d = sdEllipse(p - B.xy, B.zw);
    face += hsl2rgb(345., .9, .62) * uWake * uBlush * (.45 * smoothstep(.15, -.25, d) + .2 * exp(-max(d, 0.) * 3.));
  }

  // sad: a tear rolls down from the outer corner of an eye, now and then
  if (uTear > .01) {
    float ph = fract(uTime / 3.4);
    vec2 tp = p - uTearAt - vec2(0., ph * ph * 1.5);
    float d = smin(sdCircle(tp, .11), sdCircle(tp + vec2(0., .15), .025), .12);
    float a = uTear * smoothstep(0., .12, ph) * (1. - smoothstep(.65, 1., ph));
    vec3 tc = mix(base2, vec3(1.), .45);
    face += (tc * smoothstep(px, -px, d) * .9 + glow(d, tc, .6)) * a;
    cov = max(cov, smoothstep(px, -px, d) * a);
  }
  // excited: glints of light twinkling around the eyes
  if (uStar > .01) for (int i = 0; i < 3; i++) {
    float fi = float(i), ph = fract(uTime * .7 + fi * .37);
    vec2 at = vec2(fi == 1. ? 2.85 : -2.9 + fi * .1, -1.75 + fi * .55) + vec2(0., -ph * .25);
    face += vec3(1.) * mix(base2, vec3(1.), .6) * star(p - at, .2 + .1 * sin(ph * PI)) * sin(ph * PI) * uStar * .9;
  }
  // asleep: Zs drift up from her
  if (uZ > .01) for (int i = 0; i < 2; i++) {
    float ph = fract(uTime / 3.2 + float(i) * .5);
    vec2 at = vec2(2.7 + ph * .9, -1.6 - ph * 1.3);
    float d = sdZ(p - at, .22 + .2 * ph) - .035;
    vec3 zc = hsl2rgb(uHue, .9, .6) * .8;                         // its own light: she is dimmed while asleep
    face += (zc * smoothstep(px, -px, d) + glow(d, zc, .7)) * uZ * sin(ph * PI);
  }
  // waking up: a band of light sweeps down over her
  if (uSweep < 1.) {
    float ys = mix(-3.5, 3.5, uSweep), band = exp(-abs(p.y - ys) * 3.);
    face *= 1. + 1.8 * band * (1. - uSweep);
    if (uBg > .5) col += base * .5 * exp(-abs(p.y - ys) * 40.) * sin(uSweep * PI);
  }

  // the screen's own lines across the face, faint, and a slow shimmer
  float lines = .88 + .12 * sin(fc.y * 1.9);
  face *= lines * (.96 + .04 * sin(uTime * 2.3 + p.y * 1.5));
  col += face;

  col = tonemap(col * 1.15);
  float a = clamp(max(max(col.r, max(col.g, col.b)), cov * uWake), 0., 1.);
  o = vec4(col, a);
}`;

export class ScreenFace extends GLFace {
  constructor(host, speaker) {
    super(host, FRAG);
    this.speaker = speaker;
    this.f = new FaceState();
    this.userE = new Smooth(0);      // your voice, while she listens
    this.userTarget = 0;
    this.sleepy = new Smooth(0);
    this.talk = new Smooth(0);
    this.scale = 1;                  // desktop mode draws smaller
    this.bg = 1;                     // the soft light and motes behind (not on the desktop)
    this.resize();
  }
  setEmotion(e) { this.f.setEmotion(e); }
  setState(s, since) { this.f.setState(s, since); }
  setUserEnergy(e) { this.userTarget = e; }
  // desktop mode: is (x, y) (CSS pixels) on her?
  hit(x, y) {
    const b = this.box; if (!b) return false;
    return x > b[0] && x < b[2] && y > b[1] && y < b[3];
  }

  update(dt) {
    const sp = this.speaker, f = this.f;
    f.update(dt, sp.speaking);
    this.userE.to(f.st === "listening" ? this.userTarget : 0, dt, 0.08);
    const idleFor = f.st === "idle" ? f.time - f.stateSince : 0;      // the same on every screen
    this.sleepy.to(idleFor > 45 ? 1 : 0, dt, 1.5);
    this.talk.to(sp.speaking ? sp.energy : 0, dt, 0.12);
    const s = f.s, W = this.w, H = this.h, t = f.time, ue = this.userE.v, d = this.d;
    const U = Math.min(W / 8.5, H / 10) * this.scale;      // a tall screen (a phone): as wide as it fits
    // breathing: a slow rise and fall, a bounce while you talk to her, a nod with her own voice
    const bob = Math.sin(t * 1.3) * 0.04 * s.energy + ue * 0.12 * Math.sin(t * 9) + this.talk.v * 0.06;
    // angry: a small tremble
    const shake = s.tilt > 0.5 ? (s.tilt - 0.5) * 0.12 : 0;
    const cx = W / 2 + Math.sin(t * 43) * shake * U, cy = H * 0.45 + Math.sin(t * 37 + 1) * shake * U * 0.5;
    const gx = f.gaze.x.v * 0.6, gy = -f.gaze.y.v * 0.4 + bob;
    const sleepy = this.sleepy.v;
    const u = {
      uRes: [this.canvas.width, this.canvas.height], uCenter: [cx * d, cy * d], uU: U * d, uPx: 1 / (U * d),
      uTime: t % 3600, uWake: f.wake.v, uHue: s.hue, uBg: this.bg, uUser: ue, uTalk: this.talk.v, uSleep: sleepy,
      uGlint: [f.gaze.x.v * 0.08, -f.gaze.y.v * 0.06], uShine: (0.55 + 0.35 * Math.min(1, s.size - 0.9) + 0.25 * s.blush) * (1 - 0.75 * this.sleepy.v),
    };
    // eyes (a little wider while you talk to her); the lid comes down with the blink, sleep and the emotion
    for (const side of [-1, 1]) {
      const i = side < 0 ? 0 : 1;
      const size = s.size * (1 + s.asym * (side > 0 ? 0.12 : -0.05)) * (1 + ue * 0.12);
      const w = 1.05 * size, h = 1.45 * size;
      const hh = Math.max(0.12, h * (1 - 0.92 * f.blink.v));
      const lidCut = Math.min(0.85, s.lid + s.asym * (side > 0 ? 0.25 : -0.1) + sleepy * 0.6);
      const arc = Math.min(1, s.arc + (side < 0 ? s.wink : 0)), open = 1 - arc;
      const ex = side * 1.9 + gx, ey = -0.6 + gy;
      u["uE" + i] = [ex, ey + (h - hh) * 0.08, w / 2, hh / 2];
      const slope = s.tilt * hh * 0.45 * -side / (w / 2);
      u["uL" + i] = [-hh / 2 + hh * lidCut, slope, lidCut > 0.08 ? 0.25 : 0, open];
      u["uA" + i] = [ex, ey + h * 0.18, w * 0.55, arc];
      u["uBl" + i] = [side * 2.2 + gx, 0.45 + gy, 0.55, 0.22];
    }
    u.uBlush = s.blush;
    // mouth: width/height from the vowel being spoken, curve from the emotion
    const wv = sp.weights, open = sp.speaking ? sp.energy : 0;
    const ro = s.mouthOpen * (1 - Math.min(1, open * 2));        // "o" of surprise, while not talking
    const mw = 1.5 + wv.ee * 0.9 + wv.ih * 0.6 - wv.ou * 0.7 - wv.oh * 0.3 - ro * 0.75;
    const mh = 0.08 + open * 1.1 * (0.6 + wv.aa * 0.6 + wv.oh * 0.5 + wv.ou * 0.3) + ro * 0.75;
    const my = 1.55 + bob, curve = s.mouth * 0.45;
    const corner = my - curve * 0.3 * Math.min(1, mh / 0.3) - curve * 0.5 * (1 - Math.min(1, mh / 0.3));
    u.uMA = [gx * 0.3 - mw / 2, corner]; u.uMC = [gx * 0.3 + mw / 2, corner];
    u.uMB1 = [gx * 0.3, my - mh * 0.55 * Math.min(1, mh / 0.3) + curve * (0.4 * Math.min(1, mh / 0.3) + (1 - Math.min(1, mh / 0.3)))];
    u.uMB2 = [gx * 0.3, my + mh * Math.min(1, mh / 0.3) + curve];
    u.uMW = 0.2; u.uMOpen = Math.max(0, mh - 0.12);
    // thinking: three dots drifting above, to the side she looks at
    this.think = (this.think ?? 0) + ((f.st === "thinking" ? 1 : 0) - (this.think ?? 0)) * (1 - Math.exp(-dt / 0.15));
    const dx = Math.min(2.9, W / (2 * U) - 1.75);              // a narrow screen: closer, so they stay on it
    for (let i = 0; i < 3; i++) {
      const a = Math.max(0, Math.sin(t * 4 - i * 0.7));
      u["uD" + i] = [dx + i * 0.55, -(2.1 + i * 0.35) - a * 0.12 + bob, 0.1 + i * 0.03, (0.25 + 0.75 * a) * this.think];
    }
    // the head: a slow sway, more when doubtful or teasing; the bounce from the mood change
    const lean = { doubtful: 0.07, teasing: -0.06, thinking: 0.05, tender: -0.04, sad: 0.03 }[f.emotion] ?? 0;
    this.lean = (this.lean ?? 0) + (lean - (this.lean ?? 0)) * (1 - Math.exp(-dt / 0.35));
    u.uRot = f.sway() * 0.02 * s.energy + this.lean;
    u.uPop = 1 + f.pop * 0.06;
    u.uSweep = f.sweep;
    u.uZ = sleepy > 0.6 ? (sleepy - 0.6) / 0.4 : 0;
    this.sad = (this.sad ?? 0) + ((f.emotion === "sad" ? 1 : 0) - (this.sad ?? 0)) * (1 - Math.exp(-dt / 0.4));
    u.uTear = this.sad; u.uTearAt = [u.uE1[0] + 0.32, u.uE1[1] + u.uE1[3] * 0.8];
    this.excite = (this.excite ?? 0) + ((f.emotion === "excited" || f.emotion === "surprised" && sp.speaking ? 1 : 0) - (this.excite ?? 0)) * (1 - Math.exp(-dt / 0.3));
    u.uStar = this.excite;
    // the area she covers, for the desktop's click-through
    this.box = [cx - 3.4 * U, cy - 2.6 * U, cx + 3.4 * U, cy + 2.8 * U];
    this.draw(u);
  }
}
