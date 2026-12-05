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
    this.envs = new Map();      // clip id -> mouth-openness envelope (10 ms frames) from the audio itself
    this.lastShape = { aa: 0.6, ih: 0.2, ou: 0, ee: 0.2, oh: 0 };
    this.onend = null;
  }

  async load(clip) {
    if (!this.buffers.has(clip.id)) {
      const data = await (await fetch(`audio/${clip.audio}`)).arrayBuffer();
      const buf = await this.ctx.decodeAudioData(data);
      this.buffers.set(clip.id, buf);
      this.envs.set(clip.id, envelope(buf));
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
    this.env = this.envs.get(clip.id);
    this.idx = 0;
    this.speaking = true;
  }

  stop() {
    if (this.src) { try { this.src.stop(); } catch {} this.src = null; }
    for (const u of this.queue ?? []) { try { u.src.stop(); } catch {} }
    this.queue = [];
    this.clip = null;
    this.speaking = false;
  }

  // --- streaming: utterances from the core, played back to back on the AudioContext clock
  // u = { id, text, emotion, sample_rate, visemes, pcm16 (base64) }
  async enqueue(u) {
    await this.ctx.resume();
    this.queue ??= [];
    const bin = atob(u.pcm16), n = bin.length >> 1, f = new Float32Array(n);
    for (let i = 0; i < n; i++) { let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8); if (v > 32767) v -= 65536; f[i] = v / 32768; }
    const buf = this.ctx.createBuffer(1, n, u.sample_rate);
    buf.copyToChannel(f, 0);
    const src = this.ctx.createBufferSource();
    src.buffer = buf; src.connect(this.ctx.destination);
    const last = this.queue[this.queue.length - 1];
    const start = Math.max(this.ctx.currentTime + 0.05, last ? last.end + 0.12 : 0);
    src.start(start);
    const item = { ...u, src, start, end: start + buf.duration, env: envelope(buf), started: false };
    this.queue.push(item);
  }

  // which queued utterance is sounding now; fires onstart/onfinish once each
  _tickQueue() {
    if (!this.queue?.length) return;
    const now = this.ctx.currentTime;
    for (const u of this.queue) {
      if (!u.started && now >= u.start) { u.started = true; this.onstart?.(u); }
    }
    while (this.queue.length && now >= this.queue[0].end) { const u = this.queue.shift(); this.onfinish?.(u); }
    const cur = this.queue.find(u => now >= u.start && now < u.end);
    if (cur) {
      if (this.clip !== cur) { this.clip = cur; this.env = cur.env; this.idx = 0; this.t0 = cur.start; }
      this.speaking = true;
    } else if (!this.src) {
      this.speaking = false; this.clip = null;
    }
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

  // Mouth = how open (from the audio's own loudness: always in sync) x which vowel (from the text's phonemes).
  update(dt) {
    this._tickQueue();
    const t = this.speaking ? (this.ctx.currentTime - this.t0) * 1000 + this.leadMs : -1;
    let open = 0;
    if (t >= 0 && this.env) {
      const k = t / 10, i = Math.floor(k), f = k - i, e = this.env;
      open = i + 1 < e.length ? e[i] * (1 - f) + e[i + 1] * f : 0;
    }
    // vowel shape around t from the viseme track (consonants keep the previous vowel's shape)
    const tg = this._targets(t);
    let sum = 0;
    for (const v of VISEMES) sum += tg[v];
    if (sum > 0.15) {
      for (const v of VISEMES) this.lastShape[v] = tg[v] / sum;
    }
    const closing = this.clip && this._current(t)?.v === "mm" ? 0.25 : 1;  // p/b/m: lips together
    let e = 0;
    for (const v of VISEMES) {
      const target = Math.min(1, open * 1.15 * closing) * this.lastShape[v];
      const cur = this.weights[v];
      const tau = target > cur ? 25 : 45;
      this.weights[v] = cur + (target - cur) * (1 - Math.exp(-dt * 1000 / tau));
      e = Math.max(e, this.weights[v]);
    }
    this.energy = Math.min(1, open);
  }

  _current(t) {
    const vis = this.clip?.visemes; if (!vis || t < 0) return null;
    const c = vis[this.idx];
    return c && t >= c.start_ms && t <= c.end_ms ? c : null;
  }
}

// Loudness envelope -> mouth openness, 10 ms frames: RMS, smoothed, normalized to the clip, gated and compressed.
function envelope(buf) {
  const x = buf.getChannelData(0), hop = Math.round(buf.sampleRate / 100), n = Math.floor(x.length / hop);
  const env = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    let s = 0; for (let j = i * hop; j < (i + 1) * hop; j++) s += x[j] * x[j];
    env[i] = Math.sqrt(s / hop);
  }
  const sorted = Float32Array.from(env).sort(), ref = sorted[Math.floor(n * 0.95)] || 1;
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const a = (env[i - 1] ?? env[i]) * 0.25 + env[i] * 0.5 + (env[i + 1] ?? env[i]) * 0.25;
    const v = Math.max(0, a / ref - 0.06) / 0.94;
    out[i] = Math.min(1, Math.pow(v, 0.7));
  }
  return out;
}

// Smooth pseudo-noise (sum of sines with irrational ratios), cheap stand-in for simplex.
export function noise(t, seed = 0) {
  return (Math.sin(t * 0.73 + seed) * 0.5 + Math.sin(t * 1.37 + seed * 2.1) * 0.3 + Math.sin(t * 2.71 + seed * 3.7) * 0.2);
}
