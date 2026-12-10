// Shared bits for the "screen" faces: emotion parameters, smoothing, blink and gaze.

// optional values of SHAPES, 0 when an emotion leaves them out
const ZERO = { lookUp: 0, asym: 0, blush: 0, wink: 0, mouthOpen: 0, grin: 0, cat: 0, closed: 0 };
export const EMOTIONS = ["neutral", "happy", "excited", "sad", "angry", "surprised", "thinking", "doubtful", "teasing", "tender"];

// Per-emotion face shape (all faces read the same table):
//  lid:   upper-lid cut (0 open, 1 closed)       tilt: inner-corner tilt (+ = angry/slanted, - = sad)
//  arc:   happy «^ ^» eyes (0..1)                 size: eye scale        closed: eyes shut «‿ ‿» (0..1)
//  mouth: base curve (+ smile, - frown)           grin: mouth open in a smile while silent    cat: «ω» mouth
//  hue:   accent colour (deg)   energy: motion speed   blush: rosy cheeks (there is always a little)
// Each emotion has its own colour, spread round the wheel so no two look alike: neutral her cyan, sad blue, thinking
// violet, teasing magenta, tender pink, angry red, excited orange, happy gold, surprised lemon, doubtful sea green
export const SHAPES = {
  neutral:   { lid: 0,    tilt: 0,     arc: 0, size: 1,    mouth: 0.45, hue: 190, energy: 1 },
  happy:     { lid: 0,    tilt: 0,     arc: 1, size: 1,    mouth: 0.9,  hue: 45, energy: 1.2, grin: 1, blush: 0.4 },
  excited:   { lid: 0,    tilt: 0,     arc: 0, size: 1.14, mouth: 1,    hue: 25, energy: 1.8, grin: 1, blush: 0.3 },
  sad:       { lid: 0.14, tilt: -0.4,  arc: 0, size: 1.02, mouth: -0.55, hue: 225, energy: 0.6 },
  angry:     { lid: 0.26, tilt: 0.55,  arc: 0, size: 0.94, mouth: -0.45, hue: 0,  energy: 1.4 },
  surprised: { lid: 0,    tilt: 0,     arc: 0, size: 1.18, mouth: 0,    hue: 70, energy: 1.5, mouthOpen: 1 },
  thinking:  { lid: 0.12, tilt: 0.1,   arc: 0, size: 0.97, mouth: 0.05, hue: 265, energy: 0.8, lookUp: 1, asym: 0.6 },
  doubtful:  { lid: 0.18, tilt: 0.22,  arc: 0, size: 0.97, mouth: -0.1, hue: 150, energy: 0.9, asym: 1 },
  teasing:   { lid: 0.1,  tilt: 0,     arc: 0, size: 1,    mouth: 0.5,  hue: 295, energy: 1.1, wink: 1, cat: 1, blush: 0.3 },
  tender:    { lid: 0,    tilt: -0.15, arc: 1, size: 1,    mouth: 0.7,  hue: 330, energy: 0.8, blush: 1 },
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
// blinks: one somewhere in every 4 s (so 0.8 to 7 s apart), sometimes a double one; 0..1 how closed now.
// Like a real one: the lid drops fast (80 ms), stays shut a moment and opens slower (140 ms), eased at both ends, so
// every frame shows a different step of it, not a jump
const smooth = x => x * x * (3 - 2 * x);
function blinkAt(T) {
  let v = 0;
  for (let n = Math.floor(T / 4) - 1; n <= Math.floor(T / 4); n++) {
    const s = n * 4 + rand(n, 2) * 3.2;
    for (const s2 of rand(n, 3) < 0.2 ? [s, s + 0.36] : [s]) {
      const d = T - s2;
      if (d < 0 || d > 0.25) continue;
      v = Math.max(v, d < 0.08 ? smooth(d / 0.08) : d < 0.11 ? 1 : 1 - smooth((d - 0.11) / 0.14));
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

// little gestures, now and then, the same on every screen: in each 7 s stretch maybe one, at a random moment.
// kind (by salt): a wink, or when her eyes are «^ ^», one of them peeking open. 0..1 how far, and which eye (-1, 1)
function gestureAt(T, salt, chance, length) {
  const n = Math.floor(T / 7);
  for (const k of [n - 1, n]) {
    if (rand(k, salt) >= chance) continue;
    const s = k * 7 + 0.5 + rand(k, salt + 1) * 5, d = T - s;
    if (d >= 0 && d <= length) {
      const e = Math.min(1, d / 0.12, (length - d) / 0.16);            // in fast, hold, out
      return [e * e * (3 - 2 * e), rand(k, salt + 2) < 0.5 ? -1 : 1];
    }
  }
  return [0, 1];
}

// between two hues the short way round
function hueLerp(a, b, k) { const d = ((b - a + 540) % 360) - 180; return (a + d * k + 360) % 360; }

export class Smooth {
  constructor(v = 0) { this.v = v; }
  to(t, dt, tau = 0.2) { this.v += (t - this.v) * (1 - Math.exp(-dt / tau)); return this.v; }
}

// Blends the current SHAPES entry toward a new one smoothly; exposes .s (current shape values)
export class FaceState {
  constructor() {
    this.emotion = "neutral"; this.state = "idle";
    this.s = { ...SHAPES.neutral, ...ZERO };
    this.pal = [SHAPES.neutral.hue, SHAPES.neutral.hue, 1];   // colour fading from [0] to [1], [2] how far (0..1)
    this.blink = { v: 0 };
    this.gaze = { x: new Smooth(), y: new Smooth(), tx: 0, ty: 0 };
    this.wake = new Smooth(0);   // 0 asleep/dim .. 1 fully present
    this.time = clock.now(); this.since = this.time;
    this.stateSince = this.time;   // when the current state began (the core says it on connecting)
    this.pop = 0; this.popV = 0;   // a springy bounce when the mood changes (faces scale by 1 + pop)
    this.kick = 99;                // seconds since the mood changed, for one-off effects
    this.sweep = 0;                // a light sweeping down as she wakes up (and when the page opens): 0..1, 1 done
    this.nod = 0; this.nodV = 0;   // a small nod (face units, down): you finished talking, she heard you
    this.tilt = new Smooth(0);     // head tilt: curious while she asks something
    this.asking = false;
    this.look = null;              // [x, y, until]: the pointer, which she follows with her eyes for a moment
    this.wink = [0, 1]; this.peek = [0, 1];
  }
  // a nod: «got it»
  nodNow(k = 1) { this.nodV += 1.6 * k; }
  // her eyes follow the pointer (x, y from -1 to 1 around her face) for a couple of seconds
  lookAt(x, y) { this.look = [Math.max(-1, Math.min(1, x)), Math.max(-1, Math.min(1, y)), this.time + 2]; }
  // poked: a giggle (happy, a bounce)
  poke() { this.setEmotion("happy"); this.popV += 2.5; this.nodV -= 1.2; }
  // what she is doing (from the core's «doing»: web, weather, time, calc, pc, notes, memory, kdesktop…) moves her eyes
  setActivity(a) { this.activity = a || null; }
  // long asleep: nothing moves fast, the page may draw fewer frames
  quiet() { return this.st === "idle" && this.time - this.stateSince > 45 && this.emotion === "neutral"; }
  setEmotion(e) {
    e = SHAPES[e] ? e : "neutral";
    if (e !== this.emotion && e !== "neutral") { this.popV += SHAPES[e].energy * 1.6; this.kick = 0; }
    this.emotion = e; this.since = this.time;
  }
  // a slow sway of the head, the same on every screen (from the shared time)
  sway() { const T = this.time; return Math.sin(T * 0.37) * 0.6 + Math.sin(T * 0.61 + 1) * 0.4; }
  setState(s, since) {
    if (s !== this.state) {
      if (this.state === "listening" && s === "thinking") this.nodNow();      // you finished: she nods
      this.state = s; this.stateSince = since ?? clock.now();
    } else if (since) this.stateSince = since;
  }
  update(dt, speaking) {
    // smooth time: frame by frame, nudged toward the shared clock (some browsers give Date.now in coarse steps,
    // and a busy GPU makes frames uneven: reading the clock every frame looked jerky). Far off: it jumps.
    this.time += dt;
    const off = clock.now() - this.time;
    if (Math.abs(off) > 0.5) this.time += off;
    else this.time += off * Math.min(1, dt * 2);
    if (this.emotion !== "neutral" && this.time - this.since > 9) this.emotion = "neutral";
    const target = { ...ZERO, ...SHAPES[this.emotion] };
    for (const k in target) if (k !== "hue") this.s[k] += (target[k] - (this.s[k] ?? 0)) * (1 - Math.exp(-dt / 0.22));
    // colour: a straight fade from where it was to the new emotion's colour (the shaders mix the two, pal())
    const P = this.pal;
    if (target.hue !== P[1]) {
      const now = hueLerp(P[0], P[1], P[2]);             // mid-fade: start again from about where it is
      P[0] = P[2] > 0.5 ? P[1] : P[2] < 0.05 ? P[0] : now; P[1] = target.hue; P[2] = 0; this.palT = 0;
    }
    this.palT = Math.min(1, (this.palT ?? 1) + dt / 0.8);
    P[2] = this.palT * this.palT * (3 - 2 * this.palT);
    this.s.hue = hueLerp(P[0], P[1], P[2]);                 // for the page around her (the HUD's colour)
    const st = speaking ? "speaking" : this.state;
    if (this.st === "idle" && st !== "idle" && this.wake.v < 0.6) this.sweep = 0;     // waking up
    this.sweep = Math.min(1, this.sweep + dt / 0.9);
    // the bounce: a damped spring
    this.popV += (-170 * this.pop - 11 * this.popV) * dt; this.pop += this.popV * dt;
    this.nodV += (-90 * this.nod - 9 * this.nodV) * dt; this.nod += this.nodV * dt;
    this.tilt.to(this.asking && speaking ? 1 : 0, dt, 0.35);
    // a wink now and then while she is at ease (awake, not sad or cross, eyes open); a peek when they are «^ ^»
    const easy = st !== "idle" && !["sad", "angry", "thinking", "doubtful"].includes(this.emotion);
    this.wink = easy && this.s.arc < 0.3 ? gestureAt(this.time, 20, 0.18, 0.5) : [0, 1];
    this.peek = easy && this.s.arc > 0.7 ? gestureAt(this.time, 30, 0.35, 0.8) : [0, 1];
    this.kick += dt;
    this.wake.to(st === "idle" ? 0.35 : 1, dt, st === "idle" ? 1.2 : 0.25);
    // blink
    this.blink.v = blinkAt(this.time);
    // gaze: small saccades, up-aside when thinking, front when talking/listening
    const g = this.gaze, [gx, gy] = glanceAt(this.time);
    g.tx = gx * (st === "idle" ? 0.8 : 0.25); g.ty = gy * (st === "idle" ? 0.4 : 0.15);
    let lx = st === "thinking" || this.s.lookUp > 0.5 ? 0.55 : 0, ly = st === "thinking" || this.s.lookUp > 0.5 ? 0.5 : 0;
    const act = this.activity, T = this.time;
    const reading = act === "web" || act === "screen" || act === "files" || act === "docs";
    if (reading) { lx = Math.sin(T * 2.6) * 0.8; ly = -0.1; g.tx *= 0.2; g.ty *= 0.2; }        // reading: eyes sweep side to side
    else if (act === "memory" || act === "notes") { lx = -0.55; ly = 0.5; }                         // remembering: up, the other side
    else if (act) { lx = Math.sin(T * 1.1) * 0.25; ly = -0.55; }                                    // working on something: looking down at it
    if (this.look && this.time < this.look[2] && !act) {                                       // the pointer
      lx = this.look[0] * 0.9; ly = -this.look[1] * 0.7; g.tx *= 0.15; g.ty *= 0.15;
    }
    g.x.to(g.tx + lx, dt, reading ? 0.05 : 0.08); g.y.to(g.ty + ly, dt, 0.08);
    this.st = st;
  }
}

