// Shared audio player + viseme track with coarticulation.
// Both avatars read the same smoothed weights, driven by AudioContext.currentTime.

export const VISEMES = ["aa", "ih", "ou", "ee", "oh"];

export class Speaker {
  constructor() {
    this.ctx = new AudioContext();
    this.clip = null;
    this.t0 = 0;
    this.leadMs = 45;     // mouth moves slightly before the sound
    this.attackMs = 45;   // time constant opening
    this.releaseMs = 75;  // time constant closing
    this.weights = Object.fromEntries(VISEMES.map(v => [v, 0]));
    this.energy = 0;      // 0..1 overall mouth openness (for simple avatars)
    this.speaking = false;
    this.buffers = new Map();
    this.onend = null;
  }

  async load(clip) {
    if (!this.buffers.has(clip.id)) {
      const data = await (await fetch(`audio/${clip.audio}`)).arrayBuffer();
      this.buffers.set(clip.id, await this.ctx.decodeAudioData(data));
    }
    return this.buffers.get(clip.id);
  }

  async play(clip) {
    await this.ctx.resume();
    this.stop();
    const buf = await this.load(clip);
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.connect(this.ctx.destination);
    this.t0 = this.ctx.currentTime + 0.05;
    src.start(this.t0);
    src.onended = () => { if (this.src === src) { this.speaking = false; this.clip = null; this.onend?.(); } };
    this.src = src;
    this.clip = clip;
    this.idx = 0;
    this.speaking = true;
  }

  stop() {
    if (this.src) { try { this.src.stop(); } catch {} this.src = null; }
    this.clip = null;
    this.speaking = false;
  }

  // Target weights at time t (ms) from the viseme track.
  _targets(t) {
    const tg = Object.fromEntries(VISEMES.map(v => [v, 0]));
    const vis = this.clip?.visemes;
    if (!vis || t < 0) return tg;
    while (this.idx > 0 && vis[this.idx].start_ms > t) this.idx--;
    while (this.idx < vis.length - 1 && vis[this.idx].end_ms <= t) this.idx++;
    const cur = vis[this.idx];
    if (!cur || t > cur.end_ms) return tg;
    if (cur.v in tg) tg[cur.v] = cur.weight;
    // anticipate the next viseme in the last 40% of the current one (coarticulation)
    const next = vis[this.idx + 1];
    if (next && next.v in tg) {
      const span = cur.end_ms - cur.start_ms;
      const k = span > 0 ? (t - (cur.end_ms - 0.4 * span)) / (0.4 * span) : 0;
      if (k > 0) tg[next.v] = Math.max(tg[next.v], next.weight * 0.5 * k);
    }
    return tg;
  }

  update(dt) {
    const t = this.speaking ? (this.ctx.currentTime - this.t0) * 1000 + this.leadMs : -1;
    const tg = this._targets(t);
    let e = 0;
    for (const v of VISEMES) {
      const cur = this.weights[v];
      const tau = tg[v] > cur ? this.attackMs : this.releaseMs;
      this.weights[v] = cur + (tg[v] - cur) * (1 - Math.exp(-dt * 1000 / tau));
      e = Math.max(e, this.weights[v]);
    }
    this.energy = e;
  }
}

// Smooth pseudo-noise (sum of sines with irrational ratios), cheap stand-in for simplex.
export function noise(t, seed = 0) {
  return (Math.sin(t * 0.73 + seed) * 0.5 + Math.sin(t * 1.37 + seed * 2.1) * 0.3 + Math.sin(t * 2.71 + seed * 3.7) * 0.2);
}
