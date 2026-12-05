// Shared bits for the "screen" faces: emotion parameters, smoothing, blink and gaze.

export const EMOTIONS = ["neutral", "happy", "excited", "sad", "angry", "surprised", "thinking", "doubtful", "teasing", "tender"];

// Per-emotion face shape (all faces read the same table):
//  lid:   upper-lid cut (0 open, 1 closed)       tilt: inner-corner tilt (+ = angry/slanted, - = sad)
//  arc:   happy "^ ^" eyes (0..1)                 size: eye scale
//  mouth: base curve (+ smile, - frown)           hue:  accent colour (deg)   energy: motion speed
export const SHAPES = {
  neutral:   { lid: 0.05, tilt: 0,    arc: 0,   size: 1,    mouth: 0.15, hue: 190, energy: 1 },
  happy:     { lid: 0,    tilt: 0,    arc: 1,   size: 1,    mouth: 0.8,  hue: 175, energy: 1.2 },
  excited:   { lid: 0,    tilt: 0,    arc: 0,   size: 1.2,  mouth: 0.9,  hue: 160, energy: 1.8 },
  sad:       { lid: 0.18, tilt: -0.35, arc: 0,   size: 0.9,  mouth: -0.6, hue: 220, energy: 0.6 },
  angry:     { lid: 0.3,  tilt: 0.8,  arc: 0,   size: 0.95, mouth: -0.5, hue: 0,   energy: 1.4 },
  surprised: { lid: 0,    tilt: 0,    arc: 0,   size: 1.35, mouth: 0,    hue: 195, energy: 1.5, mouthOpen: 0.7 },
  thinking:  { lid: 0.2,  tilt: 0.15, arc: 0,   size: 0.95, mouth: -0.1, hue: 260, energy: 0.8, lookUp: 1 },
  doubtful:  { lid: 0.25, tilt: 0.3,  arc: 0,   size: 0.95, mouth: -0.2, hue: 210, energy: 0.9, asym: 1 },
  teasing:   { lid: 0.3,  tilt: 0,    arc: 0,   size: 1,    mouth: 0.6,  hue: 300, energy: 1.1, wink: 1 },
  tender:    { lid: 0.1,  tilt: -0.2, arc: 1,   size: 1,    mouth: 0.6,  hue: 330, energy: 0.8, blush: 1 },
};

// The core's clock, shared by every screen (the app, browsers, other devices): what the face does is worked out
// from this time, not from when the page opened or from Math.random, so all screens move the same.
// The offset is measured by asking the core the time a few times (t0 sent, t1 back): the answer with the
// shortest round trip is the most exact, at about half of it (a page busy loading reads its messages late).
export const clock = {
  offset: 0, rtt: Infinity,
  now() { return Date.now() / 1000 + this.offset; },
  sample(t0, coreNow, t1) {
    if (t1 - t0 >= this.rtt) return;
    this.rtt = t1 - t0; this.offset = coreNow - (t0 + t1) / 2;
  },
};
// the same «random» number for the same (n, salt) on every screen
function rand(n, salt) {
  let h = Math.imul(n | 0, 0x9e3779b1) ^ Math.imul(salt + 1, 0x85ebca77);
  h = Math.imul(h ^ (h >>> 16), 0x7feb352d); h = Math.imul(h ^ (h >>> 15), 0x846ca68b);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}
// blinks: one somewhere in every 4 s (so 0.8 to 7 s apart), sometimes a double one; 0..1 how closed now
function blinkAt(T) {
  let v = 0;
  for (let n = Math.floor(T / 4) - 1; n <= Math.floor(T / 4); n++) {
    const s = n * 4 + rand(n, 2) * 3.2;
    for (const s2 of rand(n, 3) < 0.2 ? [s, s + 0.31] : [s]) {
      const d = T - s2;
      if (d >= 0 && d <= 0.16) v = Math.max(v, Math.sin(Math.PI * d / 0.16));
    }
  }
  return v;
}
// gaze: every half second she may glance somewhere else (on average every ~0.9 s)
function glanceAt(T) {
  let m = Math.floor(T / 0.5);
  for (let k = 0; k < 12 && rand(m, 4) >= 0.55; k++) m--;
  return [rand(m, 5) - 0.5, rand(m, 6) - 0.5];
}

export class Smooth {
  constructor(v = 0) { this.v = v; }
  to(t, dt, tau = 0.2) { this.v += (t - this.v) * (1 - Math.exp(-dt / tau)); return this.v; }
}

// Blends the current SHAPES entry toward a new one smoothly; exposes .s (current shape values)
export class FaceState {
  constructor() {
    this.emotion = "neutral"; this.state = "idle";
    this.s = { ...SHAPES.neutral, lookUp: 0, asym: 0, blush: 0, wink: 0, mouthOpen: 0 };
    this.blink = { v: 0 };
    this.gaze = { x: new Smooth(), y: new Smooth(), tx: 0, ty: 0 };
    this.wake = new Smooth(0);   // 0 asleep/dim .. 1 fully present
    this.time = clock.now(); this.since = this.time;
    this.stateSince = this.time;   // when the current state began (the core says it on connecting)
  }
  setEmotion(e) { this.emotion = SHAPES[e] ? e : "neutral"; this.since = this.time; }
  setState(s, since) { if (s !== this.state) { this.state = s; this.stateSince = since ?? clock.now(); } else if (since) this.stateSince = since; }
  update(dt, speaking) {
    // smooth time: frame by frame, nudged toward the shared clock (some browsers give Date.now in coarse steps,
    // and a busy GPU makes frames uneven: reading the clock every frame looked jerky). Far off: it jumps.
    this.time += dt;
    const off = clock.now() - this.time;
    if (Math.abs(off) > 0.5) this.time += off;
    else this.time += off * Math.min(1, dt * 2);
    if (this.emotion !== "neutral" && this.time - this.since > 9) this.emotion = "neutral";
    const target = { lookUp: 0, asym: 0, blush: 0, wink: 0, mouthOpen: 0, ...SHAPES[this.emotion] };
    for (const k in target) {
      if (k === "hue") { let d = ((target.hue - this.s.hue + 540) % 360) - 180; this.s.hue += d * (1 - Math.exp(-dt / 0.4)); }
      else this.s[k] += (target[k] - (this.s[k] ?? 0)) * (1 - Math.exp(-dt / 0.18));
    }
    const st = speaking ? "speaking" : this.state;
    this.wake.to(st === "idle" ? 0.35 : 1, dt, st === "idle" ? 1.2 : 0.25);
    // blink
    this.blink.v = blinkAt(this.time);
    // gaze: small saccades, up-aside when thinking, front when talking/listening
    const g = this.gaze, [gx, gy] = glanceAt(this.time);
    g.tx = gx * (st === "idle" ? 0.8 : 0.25); g.ty = gy * (st === "idle" ? 0.4 : 0.15);
    const lx = st === "thinking" || this.s.lookUp > 0.5 ? 0.55 : 0, ly = st === "thinking" || this.s.lookUp > 0.5 ? 0.5 : 0;
    g.x.to(g.tx + lx, dt, 0.08); g.y.to(g.ty + ly, dt, 0.08);
    this.st = st;
  }
}

// How many canvas pixels per CSS pixel: the screen's own, but never more than MAX_PIXELS in all. The glow (shadowBlur)
// costs by area: a big browser window drew at ~15 fps, and worse while the model and the voice used the GPU.
// Above that the face is drawn a little softer and scaled up; blurs are given in CSS pixels times this (canvas
// shadows ignore the transform), so the glow looks the same at any scale.
export const MAX_PIXELS = 1.0e6;
export function canvasScale(w, h) {
  return Math.min(devicePixelRatio, Math.sqrt(MAX_PIXELS / Math.max(1, w * h)));
}

export const hsl = (h, s, l, a = 1) => `hsla(${h.toFixed(0)},${s}%,${l}%,${a})`;
