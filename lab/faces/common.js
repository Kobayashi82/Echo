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

export class Smooth {
  constructor(v = 0) { this.v = v; }
  to(t, dt, tau = 0.2) { this.v += (t - this.v) * (1 - Math.exp(-dt / tau)); return this.v; }
}

// Blends the current SHAPES entry toward a new one smoothly; exposes .s (current shape values)
export class FaceState {
  constructor() {
    this.emotion = "neutral"; this.state = "idle";
    this.s = { ...SHAPES.neutral, lookUp: 0, asym: 0, blush: 0, wink: 0, mouthOpen: 0 };
    this.blink = { next: 2, t: -1, v: 0 };
    this.gaze = { x: new Smooth(), y: new Smooth(), tx: 0, ty: 0, next: 0 };
    this.wake = new Smooth(0);   // 0 asleep/dim .. 1 fully present
    this.time = 0; this.since = 0;
  }
  setEmotion(e) { this.emotion = SHAPES[e] ? e : "neutral"; this.since = this.time; }
  setState(s) { this.state = s; }
  update(dt, speaking) {
    this.time += dt;
    if (this.emotion !== "neutral" && this.time - this.since > 9) this.emotion = "neutral";
    const target = { lookUp: 0, asym: 0, blush: 0, wink: 0, mouthOpen: 0, ...SHAPES[this.emotion] };
    for (const k in target) {
      if (k === "hue") { let d = ((target.hue - this.s.hue + 540) % 360) - 180; this.s.hue += d * (1 - Math.exp(-dt / 0.4)); }
      else this.s[k] += (target[k] - (this.s[k] ?? 0)) * (1 - Math.exp(-dt / 0.18));
    }
    const st = speaking ? "speaking" : this.state;
    this.wake.to(st === "idle" ? 0.35 : 1, dt, st === "idle" ? 1.2 : 0.25);
    // blink
    const b = this.blink; b.next -= dt;
    if (b.t < 0 && b.next <= 0) b.t = 0;
    if (b.t >= 0) { b.t += dt; b.v = Math.sin(Math.PI * Math.min(1, b.t / 0.16)); if (b.t > 0.16) { b.t = -1; b.v = 0; b.next = Math.random() < 0.2 ? 0.15 : 2 + Math.random() * 4; } }
    // gaze: small saccades, up-aside when thinking, front when talking/listening
    const g = this.gaze; g.next -= dt;
    if (g.next <= 0) { g.next = 0.4 + Math.random() * 1.6; g.tx = (Math.random() - 0.5) * (st === "idle" ? 0.8 : 0.25); g.ty = (Math.random() - 0.5) * (st === "idle" ? 0.4 : 0.15); }
    const lx = st === "thinking" || this.s.lookUp > 0.5 ? 0.55 : 0, ly = st === "thinking" || this.s.lookUp > 0.5 ? 0.5 : 0;
    g.x.to(g.tx + lx, dt, 0.08); g.y.to(g.ty + ly, dt, 0.08);
    this.st = st;
  }
}

export const hsl = (h, s, l, a = 1) => `hsla(${h.toFixed(0)},${s}%,${l}%,${a})`;
