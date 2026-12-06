// Face 3: the classic core (face 2 as it was before the cute redesign). Plasma flows inside a glass sphere, the voice
// ripples around its rim, HUD rings turn around it (faster while she thinks), and inside are her eyes, white-hot,
// and a mouth that becomes the waveform as she talks. The light follows the voice smoothed (uGlow), like face 2.
import { FaceState, Smooth } from "./common.js";
import { GLFace } from "./gl.js";

const N = 64;   // voice history, drawn around the rim

const FRAG = `
uniform vec2 uRes, uCenter; uniform float uR, uPx, uTime, uWake, uHue, uEn, uGlow, uThink, uSpin, uBg, uListen, uFlow;
uniform float uHist[${N}];
uniform vec4 uE0, uE1;        // eye: centre x, y, half width, half height (orb radius units, y down)
uniform vec4 uA0, uA1;        // happy arc: centre x, y, radius, how much it shows (eye shows 1 - that)
uniform vec2 uTilt;           // eyes' tilt, each side
uniform vec4 uM;              // mouth: half width, y, curve, waveform amplitude
uniform vec4 uW;              // waveform: phase, frequency, second phase, how open (vowel)
uniform float uBlush;
uniform float uBoot, uShock, uZ, uSpark, uRot;   // HUD starting up, the mood-change wave, sleep Zs, sparks, face tilt
out vec4 o;

// the voice history around the rim, mirrored (newest in the middle, oldest at both ends): no seam where they meet
float hist(float x) { x = abs(fract(x) * 2. - 1.) * ${N - 1}.; int i = int(x); return mix(uHist[i], uHist[min(i + 1, ${N - 1})], fract(x)); }
// the rim's radius at angle a, for ring k: the recent voice runs around it
float rim(float a, float k) {
  float u = a / (2. * PI) + uSpin * (mod(k, 2.) > .5 ? -.08 : .08) + k * .17;
  float v = hist(u * 2.) * (k < .5 ? .11 : .065);
  return 1. + k * .045 + v * sin(a * (4. + k * 3.) + uTime * 5.) + .008 * sin(a * 7. + uTime * (1.3 + k));
}
// the mouth's middle line (the emotion's curve) and how far it opens there (the voice, rippling along it)
float mouthMid(float x) { float e = x / uM.x; return uM.y + uM.z * (1. - e * e) - uM.z * .5; }
float mouthOpen(float x) {
  float u = x / uM.x * .5 + .5, env = pow(max(0., sin(clamp(u, 0., 1.) * PI)), .6);
  return uM.w * env * (1. + .14 * sin(u * uW.y * .5 + uW.x) + .08 * sin(u * uW.y - uW.z));
}

void main() {
  vec2 fc = vec2(gl_FragCoord.x, uRes.y - gl_FragCoord.y);
  vec2 p = (fc - uCenter) / uR;
  float r = length(p), a = atan(p.y, p.x), px = uPx * 1.3;
  vec3 c1 = hsl2rgb(uHue, 1., .55), c2 = hsl2rgb(uHue + 40., 1., .6), c3 = hsl2rgb(uHue - 30., 1., .5);
  vec3 col = vec3(0.);
  float w = uWake, cov = 0.;   // cov: how solid the pixel is (the sphere is glass: mostly opaque on the desktop)

  if (r > 1.75) {                      // far from her: only the soft light behind
    if (uBg > .5) col += c1 * .06 * w * exp(-(r - 1.) * 1.2);
  } else {
    // halo around the sphere
    col += c1 * w * (.16 * exp(-max(r - 1., 0.) * 5.) + .05 * exp(-max(r - 1., 0.) * 1.5)) * (1. + uGlow * .6);

    // inside: plasma seen through a sphere (sampled on its curved surface), brighter toward the rim
    if (r < 1.06) {
      float z = sqrt(max(0., 1. - r * r));
      vec2 sp = p / (z + .35) * 1.3;
      float t = uFlow;
      vec2 q = vec2(fbm(sp + vec2(t * .15, -t * .1)), fbm(sp + vec2(-t * .12, t * .17) + 4.3));
      float n = fbm(sp * 1.4 + q * 2.2 + vec2(0., -t * .2));
      float rid = 1. - abs(2. * fbm(sp * 2.1 - q * 1.7 + vec2(t * .1, 0.)) - 1.);   // thin bright filaments
      float fres = pow(clamp(r, 0., 1.), 3.);
      vec3 body = mix(c3, c1, n) * (.06 + .3 * n * n);
      body += mix(c1, c2, n) * pow(rid, 7.) * (.55 + .5 * fres);
      body *= .45 + 1.1 * fres;
      body += c1 * .4 * fres * fres;
      body *= 1. + uGlow * .18 + uThink * .35;
      // her voice: soft waves of light rising from the centre
      body += c2 * uGlow * .1 * pow(max(0., sin(r * 7. - uTime * 2.4)), 4.) * (1. - r) * (.5 + n);
      body += c1 * uGlow * .08 * exp(-r * r * 4.);
      // glass: a soft highlight up left, the bottom a little darker
      float hl = smoothstep(.5, .0, length((p - vec2(-.38, -.5)) * vec2(1., 1.6)));
      body += vec3(.9, .95, 1.) * hl * .18;
      body *= 1. - .25 * smoothstep(.2, 1., p.y);
      float inS = smoothstep(1. + px, 1. - px, r / rim(a, 0.));
      col += body * w * inS; cov = inS * (.55 + .4 * w);
    }

    // the rim: three thin rings rippling with the voice
    for (int k = 0; k < 3; k++) {
      float fk = float(k), d = abs(r - rim(a, fk)) - .004;
      vec3 rc = k == 1 ? c2 : c1;
      col += rc * w * (1. - fk * .28) * (smoothstep(px, 0., d) * 1.2 + .25 * exp(-max(d, 0.) * 60.) + .08 * exp(-max(d, 0.) * 14.));
    }

    // sparks drifting just outside the rim
    for (int k = 0; k < 2; k++) {
      float fk = float(k), cells = 18. + fk * 10.;
      float aa = a / (2. * PI) + uSpin * (.05 + fk * .04) * (k == 0 ? 1. : -1.);
      float id = floor(aa * cells), f = fract(aa * cells) - .5;
      float h = hash(vec2(id, fk));
      float rr = 1.1 + .14 * h + .03 * sin(uTime * (1. + h) + id);
      vec2 dp = vec2(f * 2. * PI * r / cells, r - rr);
      float tw = .5 + .5 * sin(uTime * (2. + 3. * h) + h * 30.);
      col += c2 * w * tw * step(.55 - .35 * uSpark, h) * (1. + uGlow * .8 + uSpark * 1.5) * exp(-length(dp) * 90.) * .9;
    }

    // HUD rings: a dashed one, three arcs turning the other way (a bright one runs while she thinks), the ticks
    {
      // starting up (waking, the page opening): the rings grow out to their place
      float boot = 1. - pow(1. - uBoot, 3.), r0 = r;
      float r = r0 / mix(.6, 1., boot);
      float s = (.5 + .5 * w) * boot;
      float d1 = abs(r - 1.3) - .0025;
      float dash = step(.4, fract((a / (2. * PI) + uSpin * .03) * 72.));
      col += c1 * s * .55 * dash * smoothstep(px, 0., d1);
      float d2 = abs(r - 1.4) - .007;
      float u2 = fract(a / (2. * PI) - uSpin * .05);
      float arcs = step(.12, fract(u2 * 3.)) * step(fract(u2 * 3.), .38);
      col += c1 * s * (.5 + .4 * uThink) * arcs * (smoothstep(px, 0., d2) + .15 * exp(-max(d2, 0.) * 40.));
      // the runner: an arc of light chasing round while she thinks
      float run = fract(a / (2. * PI) - uTime * .55);
      float tail = smoothstep(.0, .22, run) * step(run, .22);
      col += c2 * uThink * boot * 1.6 * tail * (smoothstep(px, 0., abs(r - 1.4) - .01) + .3 * exp(-abs(r - 1.4) * 30.));
      float d3 = abs(r - 1.52) - .0015;
      float ta = (a / (2. * PI) + .5) * 120., tick = fract(ta), big = step(mod(floor(ta), 10.), .5);
      col += c1 * s * .28 * step(tick, .18) * smoothstep(px, 0., d3 - big * .012);
      // while you talk to her: the inner ring lights up with your voice
      col += c2 * uListen * boot * .9 * smoothstep(px, 0., abs(r - 1.3) - .004) * (.4 + .6 * hist(a / (2. * PI) * 2.));
    }

    // a change of mood: a ring of light leaves the rim
    if (uShock < 1.) {
      float rs = 1. + uShock * .85, k = (1. - uShock) * (1. - uShock);
      col += c2 * w * k * (smoothstep(px, 0., abs(r - rs) - .006) * 1.3 + .35 * exp(-abs(r - rs) * 22.));
    }
    // the face: two eyes (or happy arcs) and the mouth, white-hot in the plasma's colour
    if (r < 1.) {
      p = mat2(cos(uRot), -sin(uRot), sin(uRot), cos(uRot)) * p;     // the face leans a little
      vec3 fcol = mix(vec3(1.), c1, .25) * 1.6 * w;
      float dF = 1e3;
      for (int i = 0; i < 2; i++) {
        vec4 E = i == 0 ? uE0 : uE1, A = i == 0 ? uA0 : uA1;
        float t = i == 0 ? uTilt.x : uTilt.y;
        vec2 q = p - E.xy; q = mat2(cos(t), sin(t), -sin(t), cos(t)) * q;
        float de = sdEllipse(q, E.zw);
        dF = min(dF, mix(de, 1e3, step(.99, A.w)) + A.w * .2);
        if (A.w > .01) dF = min(dF, sdArc(p, A.xy, A.z, -PI * .85, -PI * .15) - .022 + (1. - A.w) * .2);
      }
      col += fcol * smoothstep(px, -px, dF) + c2 * w * (.5 * exp(-max(dF, 0.) * 45.) + .15 * exp(-max(dF, 0.) * 12.));
      float x = clamp(p.x, -uM.x, uM.x);
      float sl = (mouthMid(x + .01) - mouthMid(x - .01)) / .02;
      float dy = p.y - mouthMid(x), mo = mouthOpen(x);
      float dIn = (dy > 0. ? dy - mo : -dy - mo * .4) / sqrt(1. + sl * sl);   // < 0 inside the opening (the lower lip drops more)
      float dm = length(vec2(p.x - x, max(dIn, 0.))) + min(dIn, 0.) - .014;
      float edge = smoothstep(px, -px, dm), deep = smoothstep(.005, .03, -dIn - .014);
      col += fcol * edge * (1. - .7 * deep) + c2 * w * (.5 * exp(-max(dm, 0.) * 45.) + .15 * exp(-max(dm, 0.) * 12.));
      col = mix(col, c3 * w * .25, deep * .85);       // the inside of the open mouth: dark
      if (uBlush > .01) for (int i = -1; i <= 1; i += 2) {
        float d = sdEllipse(p - vec2(float(i) * .42, .1), vec2(.1, .045));
        col += hsl2rgb(345., .9, .65) * w * uBlush * .5 * smoothstep(.04, -.04, d);
      }
    }
  }
  // asleep: Zs drift up from her
  if (uZ > .01) for (int i = 0; i < 2; i++) {
    float ph = fract(uTime / 3.2 + float(i) * .5);
    float d = sdZ(p - vec2(.85 + ph * .45, -.95 - ph * .55), .08 + .07 * ph) - .012;
    vec3 zc = c1 * .6;
    col += (zc * smoothstep(px, -px, d) * 1.4 + zc * .4 * exp(-max(d, 0.) * 30.)) * uZ * sin(ph * PI);
  }
  col = tonemap(col * 1.1);
  o = vec4(col, clamp(max(max(col.r, max(col.g, col.b)), cov), 0., 1.));
}`;

export class ClassicOrbFace extends GLFace {
  constructor(host, speaker) {
    super(host, FRAG);
    this.speaker = speaker;
    this.f = new FaceState();
    this.hist = new Float32Array(N);   // recent voice energy, drawn around the rim
    this.histAt = 0;
    this.extra = 0;                    // rim turn beyond the steady one (thinking, voice, emotion)
    this.flow = 0;                     // the plasma's own time: faster while she thinks or talks
    this.userE = new Smooth(0); this.userTarget = 0;
    this.think = new Smooth(0); this.en = new Smooth(0); this.glow = new Smooth(0);   // glow: the voice, slowed (no flicker)
    this.sleepy = new Smooth(0); this.spark = new Smooth(0); this.lean = new Smooth(0);
    this.scale = 1; this.bg = 1;
    this.desktopScale = 1.3;          // on the desktop its rings must fit the window
    this.resize();
  }
  setEmotion(e) { this.f.setEmotion(e); }
  setState(s, since) { this.f.setState(s, since); }
  setUserEnergy(e) { this.userTarget = e; }
  setActivity(a) { this.f.setActivity(a); }
  // where a thought bubble starts: up and to the right of the sphere (CSS pixels)
  anchor() { return this.R ? [this.cx + 0.82 * this.R, this.cy - 0.78 * this.R] : null; }
  hit(x, y) { return this.R ? Math.hypot(x - this.cx, y - this.cy) < this.R * 1.45 : false; }

  update(dt) {
    const sp = this.speaker, f = this.f;
    f.update(dt, sp.speaking);
    const s = f.s, W = this.w, H = this.h, t = f.time, wake = f.wake.v, d = this.d;
    this.userE.to(f.st === "listening" ? this.userTarget : 0, dt, 0.08);
    const en = this.en.to(sp.speaking ? sp.energy : this.userE.v * 0.7, dt, 0.05);   // her voice, or yours while she listens
    // the history moves at a steady 60 steps a second, whatever the frame rate
    this.histAt += dt * 60;
    while (this.histAt >= 1) { this.hist.copyWithin(1, 0); this.hist[0] = en; this.histAt--; }
    const thinking = f.st === "thinking";
    const th = this.think.to(thinking ? 1 : 0, dt, 0.3);
    // the steady turn comes from the shared clock, so screens opened at different times turn alike
    this.extra = (this.extra + dt * (((thinking ? 1.6 : 0) + en * 0.8) * s.energy + 0.15 * (s.energy - 1))) % 1000;
    this.flow += dt * (0.5 + th * 1.2 + en * 1.5) * s.energy;
    this.extra += dt * (1 - f.sweep) * 6;          // starting up: the rings spin into place
    const spin = t * 0.15 + this.extra;
    const cx = W / 2 + (this.shift ?? 0), cy = H * (this.bg ? 0.46 : 0.5), R = Math.min(W * 0.3, H * 0.235) * this.scale * (0.9 + 0.1 * wake) * (1 + this.glow.v * 0.025 + Math.sin(t * 1.3) * 0.006 + f.pop * 0.05 + Math.sin(t * 1.05) * 0.02 * this.sleepy.v);   // asleep: she breathes
    this.cx = cx; this.cy = cy; this.R = R;
    const u = {
      uRes: [this.canvas.width, this.canvas.height], uCenter: [cx * d, cy * d], uR: R * d, uPx: 1 / (R * d),
      uTime: t % 3600, uWake: wake, uHue: s.hue, uEn: en, uGlow: this.glow.to(en, dt, 0.4), uThink: th, uSpin: spin % 3600, uBg: this.bg,
      uListen: this.userE.v, uFlow: this.flow % 3600, uHist: this.hist, uBlush: s.blush,
      uBoot: f.sweep, uShock: Math.min(1, f.kick / 0.9),
    };
    const idleFor = f.st === "idle" ? f.time - f.stateSince : 0;
    this.sleepy.to(idleFor > 45 ? 1 : 0, dt, 1.5);
    u.uZ = this.sleepy.v > 0.6 ? (this.sleepy.v - 0.6) / 0.4 : 0;
    u.uSpark = this.spark.to(f.emotion === "excited" || f.emotion === "happy" && sp.speaking ? 1 : 0, dt, 0.3);
    const lean = { doubtful: 0.08, teasing: -0.07, thinking: 0.05, tender: -0.05 }[f.emotion] ?? 0;
    u.uRot = this.lean.to(lean, dt, 0.35) + f.sway() * 0.025 * s.energy + f.tilt.v * 0.12;
    // eyes: soft ellipses (lid = squash), or happy arcs
    const gx = f.gaze.x.v * 0.12, gy = -f.gaze.y.v * 0.1 + f.nod * 0.03;
    for (const side of [-1, 1]) {
      const i = side < 0 ? 0 : 1;
      const k = s.size * (1 + s.asym * (side > 0 ? 0.12 : -0.05)) * (1 + this.userE.v * 0.1);
      const lid = Math.min(1, s.lid + f.blink.v + this.sleepy.v * 0.6);
      let arc = Math.min(1, s.arc + (side < 0 ? s.wink : 0) + (f.wink[1] === side ? f.wink[0] : 0));     // a wink now and then
      if (f.peek[1] === side) arc *= 1 - f.peek[0];                                                    // or an eye peeking open
      const ex = side * 0.3 + gx, ey = -0.12 + gy;
      const eh = 0.2 * k * (1 - lid), ew = 0.1 * k;
      u["uE" + i] = [ex, ey + 0.1 * k * lid, ew / 2, Math.max(0.012, eh / 2)];
      u["uA" + i] = [ex, ey + 0.03, 0.09 * k, arc > 0.5 ? 1 : arc * 0.6];
    }
    u.uTilt = [s.tilt * 0.35, -s.tilt * 0.35];
    // mouth: a line that becomes the live waveform while speaking; its width from the vowel
    const wv = sp.weights;
    const mw = 0.42 + wv.ee * 0.15 - wv.ou * 0.15;
    u.uM = [mw / 2, 0.28 + gy * 0.5, s.mouth * 0.08, (sp.speaking ? en : 0) * (0.09 + 0.11 * (wv.aa + wv.oh * 0.8 + wv.ou * 0.5))];
    const tw = t % 3600;          // the shader's floats can't hold the clock's seconds since 1970
    u.uW = [tw * 26 % (Math.PI * 2), 18 + wv.ee * 6 - wv.ou * 6, tw * 13 % (Math.PI * 2), wv.aa + wv.oh];
    this.draw(u);
  }
}
