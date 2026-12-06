// Face 3: the classic core, the first orb (as it was on 6 Dec at 73b3191, drawn then with a 2D canvas): a sphere of
// soft light, three thin rings around it that ripple with the voice, and inside a face of light strokes: two eyes
// (or «^ ^»), a mouth that becomes the waveform while she talks, pink cheeks when tender.
// The same look, now as a shader (faces/gl.js): the canvas's shadow blur cost a lot of GPU at full screen. The glows
// are worked out from the distance, with the blur sizes the canvas used.
import { FaceState, Smooth } from "./common.js";
import { GLFace } from "./gl.js";

const N = 96;
// its shapes as they were then (common.js's table has changed since for the cute faces: a bigger smile, no lid, more blush)
const OLD = {
  neutral:   { lid: 0.05, tilt: 0,     size: 1,    mouth: 0.15, blush: 0 },
  happy:     { lid: 0,    tilt: 0,     size: 1,    mouth: 0.8, blush: 0 },
  excited:   { lid: 0,    tilt: 0,     size: 1.2,  mouth: 0.9, blush: 0 },
  sad:       { lid: 0.18, tilt: -0.35, size: 0.9,  mouth: -0.6, blush: 0 },
  angry:     { lid: 0.3,  tilt: 0.8,   size: 0.95, mouth: -0.5, blush: 0 },
  surprised: { lid: 0,    tilt: 0,     size: 1.35, mouth: 0, blush: 0 },
  thinking:  { lid: 0.2,  tilt: 0.15,  size: 0.95, mouth: -0.1, blush: 0 },
  doubtful:  { lid: 0.25, tilt: 0.3,   size: 0.95, mouth: -0.2, blush: 0 },
  teasing:   { lid: 0.3,  tilt: 0,     size: 1,    mouth: 0.6, blush: 0 },
  tender:    { lid: 0.1,  tilt: -0.2,  size: 1,    mouth: 0.6, blush: 1 },
};   // voice history, drawn around the rings

const FRAG = `
uniform vec2 uRes, uCenter; uniform float uR, uPx, uCss, uTime, uWake, uHue, uSpin;
uniform float uHist[${N}];
uniform vec4 uE0, uE1;        // eye: centre x, y, half width, half height (orb radius units, y down)
uniform vec2 uRotE;           // each eye's turn (the canvas's ellipse rotation)
uniform vec2 uArc;            // each eye as «^» (1) or open (0)
uniform vec2 uArcK;           // the arcs' size (eye scale)
uniform vec4 uM;              // mouth: half width, y, curve, voice
uniform float uBlush;
out vec4 o;

float hist(float u) { float x = fract(u) * ${N}.; int i = int(x); return mix(uHist[i], uHist[(i + 1) % ${N}], fract(x)); }
// ring k's radius at angle a: the voice history runs around it, plus a slight wobble
float ringR(float a, float k) {
  float dir = mod(k, 2.) > .5 ? -1. : 1.;
  float u = (a - uSpin * dir - k) / (2. * PI);
  float v = hist(u * 2.) * (k < .5 ? .22 : .12);
  float wob = vnoise(vec2(cos(a), sin(a)) * 1.6 + vec2(uTime, k * 7.)) * 2. - 1.;
  return 1. + k * .07 + v * sin(a * (5. + k * 3.) + uTime * 6.) + .012 * wob;
}
float mouthY(float x) {
  float u = clamp((x + uM.x) / (2. * uM.x), 0., 1.), e = 2. * u - 1.;
  float wave = uM.w * .11 * sin(u * PI) * sin(u * 22. + uTime * 30.) * (.6 + .4 * sin(uTime * 13. + u * 5.));
  return uM.y + uM.z * (1. - e * e) - uM.z * .5 + wave;
}
// a canvas shadow of blur b (CSS px) under a shape at distance d (CSS px): about a gaussian of sigma b / 2
float shadow(float d, float b) { float s = b * .5; return exp(-.5 * max(d, 0.) * max(d, 0.) / (s * s)); }

void main() {
  vec2 fc = vec2(gl_FragCoord.x, uRes.y - gl_FragCoord.y);
  vec2 p = (fc - uCenter) / uR;
  float r = length(p), a = atan(p.y, p.x), px = uPx, w = uWake;
  vec3 col = vec3(0.); float alpha = 0.;

  // the body: a radial glow from 0.1 to 1.25 radii (the canvas gradient's three stops)
  float g = clamp((r - .1) / 1.15, 0., 1.);
  vec3 bc = g < .55 ? mix(hsl2rgb(uHue, 1., .7), hsl2rgb(uHue, 1., .45), g / .55) : mix(hsl2rgb(uHue, 1., .45), hsl2rgb(uHue, 1., .3), (g - .55) / .45);
  float ba = (g < .55 ? mix(.55, .22, g / .55) : mix(.22, 0., (g - .55) / .45)) * w;
  col = bc * ba; alpha = ba;

  // the rings, added (lighter): a thin line each with its glow
  for (int k = 0; k < 3; k++) {
    float fk = float(k);
    float d = abs(r - ringR(a, fk)) / uCss;                    // CSS pixels
    float lw = 2.2 - fk * .5, ra = (.55 - fk * .13) * w;
    float line = smoothstep(lw * .5 + px / uCss, lw * .5 - px / uCss, d);
    vec3 rc = hsl2rgb(uHue + fk * 12., 1., .7);
    col += rc * ra * line + hsl2rgb(uHue, 1., .6) * .9 * ra * (lw / 17.5) * shadow(d - lw * .5, 14.) * 2.;
    alpha = max(alpha, ra * line);
  }

  // the face: eyes and mouth, light strokes with a soft glow, over the body
  if (r < 1.) {
    float dF = 1e3;
    for (int i = 0; i < 2; i++) {
      vec4 E = i == 0 ? uE0 : uE1;
      float th = i == 0 ? uRotE.x : uRotE.y, isArc = i == 0 ? uArc.x : uArc.y, k = i == 0 ? uArcK.x : uArcK.y;
      if (isArc > .5) dF = min(dF, sdArc(p, E.xy + vec2(0., .03), .09 * k, PI * 1.15, PI * 1.85) - .025);
      else {
        vec2 q = p - vec2(E.x, E.y);
        q = vec2(cos(th) * q.x + sin(th) * q.y, -sin(th) * q.x + cos(th) * q.y);
        dF = min(dF, sdEllipse(q, E.zw));
      }
    }
    // the mouth line: distance to the curve (its slope taken into account), round ends
    float x = clamp(p.x, -uM.x, uM.x);
    float sl = (mouthY(x + .004) - mouthY(x - .004)) / .008;
    float dm = length(vec2(p.x - x, (p.y - mouthY(x)) / sqrt(1. + sl * sl))) - .0175;
    dF = min(dF, dm);
    float fa = .85 * w, cover = smoothstep(px, -px, dF);
    vec3 fcol = hsl2rgb(uHue, .6, .92);
    float glow = .9 * fa * .3 * exp(-.5 * pow(max(dF, 0.) / .04, 2.));       // shadow blur R * .08: sigma .04 radii
    col += hsl2rgb(uHue, 1., .8) * glow * (1. - cover);
    col = col * (1. - fa * cover) + fcol * fa * cover;
    alpha = max(alpha, max(fa * cover, glow * .6));
    if (uBlush > .05) for (int i = -1; i <= 1; i += 2) {
      float d = sdEllipse(p - vec2(float(i) * .42, .08), vec2(.09, .04));
      float b = .25 * uBlush * w * smoothstep(.03, -.03, d);
      col = col * (1. - b) + hsl2rgb(345., .9, .7) * b;
    }
  }
  alpha = clamp(max(alpha, max(col.r, max(col.g, col.b))), 0., 1.);
  o = vec4(min(col, vec3(1.)), alpha);
}`;

export class ClassicOrbFace extends GLFace {
  constructor(host, speaker) {
    super(host, FRAG);
    this.speaker = speaker;
    this.f = new FaceState();
    this.hist = new Float32Array(N);   // recent voice energy, drawn around the rings
    this.histAt = 0;
    this.extra = 0;                    // ring turn beyond the steady one (thinking, voice, emotion)
    this.userE = new Smooth(0); this.userTarget = 0; this.en = new Smooth(0);
    this.old = { ...OLD.neutral };
    this.scale = 1; this.bg = 1;
    this.desktopScale = 1.1;           // on the desktop its rings must fit the window
    this.resize();
  }
  setEmotion(e) { this.f.setEmotion(e); }
  setState(s, since) { this.f.setState(s, since); }
  setUserEnergy(e) { this.userTarget = e; }
  setActivity(a) { this.f.setActivity(a); }
  // where a thought bubble starts: up and to the right of the sphere (CSS pixels)
  anchor() { return this.R ? [this.cx + 0.85 * this.R, this.cy - 0.85 * this.R] : null; }
  hit(x, y) { return this.R ? Math.hypot(x - this.cx, y - this.cy) < this.R * 1.3 : false; }

  update(dt) {
    const sp = this.speaker, f = this.f;
    f.update(dt, sp.speaking);
    const s = f.s, o = this.old, want = OLD[f.emotion] ?? OLD.neutral, W = this.w, H = this.h, t = f.time, wake = f.wake.v, d = this.d;
    for (const k in o) o[k] += (want[k] - o[k]) * (1 - Math.exp(-dt / 0.18));
    this.userE.to(f.st === "listening" ? this.userTarget : 0, dt, 0.08);
    const en = this.en.to(sp.speaking ? sp.energy : this.userE.v * 0.7, dt, 0.03);   // her voice, or yours while she listens
    this.histAt += dt * 60;                          // a steady 60 steps a second, whatever the frame rate
    while (this.histAt >= 1) { this.hist.copyWithin(1, 0); this.hist[0] = en; this.histAt--; }
    const thinking = f.st === "thinking";
    // the steady turn comes from the shared clock, so screens opened at different times turn alike
    this.extra = (this.extra + dt * (((thinking ? 1.6 : 0) + en * 0.8) * s.energy + 0.15 * (s.energy - 1))) % (Math.PI * 2);
    const spin = (t * 0.15 + this.extra) % (Math.PI * 2);
    const cx = W / 2 + (this.shift ?? 0), cy = H * 0.46;
    const R = Math.min(W, H) * 0.28 * this.scale * (0.85 + 0.15 * wake) * (1 + en * 0.06 + f.pop * 0.04);
    this.cx = cx; this.cy = cy; this.R = R;
    const u = {
      uRes: [this.canvas.width, this.canvas.height], uCenter: [cx * d, cy * d], uR: R * d, uPx: 1 / (R * d), uCss: 1 / R,
      uTime: t % 3600, uWake: wake, uHue: s.hue, uSpin: spin, uHist: this.hist, uBlush: o.blush,
    };
    // eyes: filled ellipses squashed by the lid, or «^» arcs
    const gx = f.gaze.x.v * 0.12, gy = -f.gaze.y.v * 0.1 + f.nod * 0.03, rot = [0, 0], arcs = [0, 0], ks = [1, 1];
    for (const side of [-1, 1]) {
      const i = side < 0 ? 0 : 1;
      const ex = side * 0.3 + gx, ey = -0.12 + gy;
      const k = o.size * (1 + s.asym * (side > 0 ? 0.12 : -0.05));
      const lid = Math.min(1, o.lid + f.blink.v);
      const wink = f.wink[1] === side ? f.wink[0] : 0;
      let arc = s.arc + (side < 0 ? s.wink : 0) + wink;
      if (f.peek[1] === side) arc *= 1 - f.peek[0];
      arcs[i] = arc > 0.5 ? 1 : 0; ks[i] = k;
      const eh = 0.2 * k * (1 - lid), ew = 0.1 * k;
      u["uE" + i] = [ex, ey + 0.1 * k * lid, ew / 2, Math.max(0.012, eh / 2)];
      rot[i] = o.tilt * 0.35 * -side;
    }
    u.uRotE = rot; u.uArc = arcs; u.uArcK = ks;
    // mouth: a line that becomes the live waveform while she speaks; its width from the vowel
    const wv = sp.weights;
    u.uM = [(0.42 + wv.ee * 0.15 - wv.ou * 0.15) / 2, 0.28, o.mouth * 0.08, sp.speaking ? en : 0];
    this.draw(u);
  }
}
