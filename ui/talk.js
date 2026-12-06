// Talking to her from a screen (a phone, a browser): the page records with its own mic and sends what you said, whole,
// to the core (Parakeet transcribes it there).
// - The button: tap to talk; it sends by itself when you stop talking, or on a second tap (holding the button and
//   letting go works too). No name needed: you pressed it.
// - Always listening (optional, «Escucha continua» in her menu, kept on this device): the mic stays open, each sentence
//   is cut by its silence and sent; the core decides as with the PC's mic (her name, or the moment after she answered).
// The browser cancels its own echo (her voice from this phone). Without always listening the mic is let go after each
// sentence, so the phone doesn't show it in use all the time.

const WORKLET = `
class Tap extends AudioWorkletProcessor {
  process(inputs) { const c = inputs[0] && inputs[0][0]; if (c) this.port.postMessage(c.slice(0)); return true; }
}
registerProcessor("echo-tap", Tap);`;

const PREROLL_MS = 400;      // kept from before the voice starts (the first syllable)

export class Talker {
  // send(msg): to the core; on(state): "idle" | "starting" | "listening" | "sending"; level(0..1) while listening
  constructor(send, on, level) {
    this.send = send; this.on = on; this.level = level;
    this.state = "idle";
    this.always = false;       // always listening
    this.seg = null;           // always listening: the sentence being heard
  }
  // a mic needs a secure page (https, or this PC's localhost)
  static possible() { return !!(window.isSecureContext && navigator.mediaDevices?.getUserMedia); }

  async _open() {
    if (this.stream) return;
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    this.ctx ??= new AudioContext();
    await this.ctx.resume();
    if (!this.ready) {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
      await this.ctx.audioWorklet.addModule(url);
      this.ready = true;
    }
    this.src = this.ctx.createMediaStreamSource(this.stream);
    this.tap = new AudioWorkletNode(this.ctx, "echo-tap");
    this.tap.port.onmessage = e => this._chunk(e.data);
    this.src.connect(this.tap);
    this.floor = null; this.pre = []; this.preN = 0;
    // the mic taken away (another app, the phone locked): always listening ends quietly
    this.stream.getTracks()[0].onended = () => { this._close(); if (this.always) { this.always = false; this.onAlways?.(false); } };
  }
  _close() {
    try { this.src?.disconnect(); this.tap?.disconnect(); } catch {}
    this.stream?.getTracks().forEach(t => t.stop());
    this.stream = this.src = this.tap = null;
  }

  // the button
  async start() {
    if (this.state !== "idle") return;
    this.state = "starting"; this.on("starting");
    try { await this._open(); }
    catch (e) { this.state = "idle"; this.on("idle"); throw e; }
    this.chunks = [...this.pre]; this.n = this.preN;        // with always listening, what was just said counts too
    this.seg = null;
    this.t0 = performance.now(); this.voiced = 0; this.quiet = 0; this.lastLevel = 0;
    this.state = "listening"; this.on("listening");
    this.send({ type: "talk_start" });
  }

  // always listening on or off
  async setAlways(on) {
    if (on === this.always) return;
    if (on) {
      await this._open();                                   // throws if the mic is refused
      this.always = true;
    } else {
      this.always = false; this.seg = null;
      if (this.state !== "listening") this._close();
    }
  }

  _level(rms) {
    const now = performance.now();
    if (now - this.lastLevel > 66) {
      this.lastLevel = now;
      const lv = Math.min(1, rms * 12);
      this.level(lv);
      this.send({ type: "talk_energy", value: Math.round(lv * 1000) / 1000 });
    }
  }

  _chunk(x) {
    let s = 0; for (let i = 0; i < x.length; i++) s += x[i] * x[i];
    const rms = Math.sqrt(s / x.length), ms = 1000 * x.length / this.ctx.sampleRate;
    // the room's own level, from the quietest moments; speech is well above it
    if (this.floor === null) this.floor = rms;
    else if (rms < this.floor) this.floor += (rms - this.floor) * 0.3;          // down quickly
    else this.floor = Math.min(rms, this.floor * (1 + 0.0003 * ms));           // up slowly (~30 % a second)
    const speech = rms > Math.max(0.012, this.floor * 3.2);

    if (this.state === "listening") {                       // the button
      this.chunks.push(x); this.n += x.length;
      if (speech) { this.voiced += ms; this.quiet = 0; } else this.quiet += ms;
      this._level(rms);
      // you stopped talking (after saying something), or it went on too long: send it
      if ((this.voiced > 300 && this.quiet > 1100) || performance.now() - this.t0 > 30000) this.stop(true);
      return;
    }
    if (!this.always) return;
    // always listening: a sentence starts with the voice (the moment before it included) and ends with its silence
    if (!this.seg) {
      this.pre.push(x); this.preN += x.length;
      while (this.pre.length > 1 && (this.preN - this.pre[0].length) * 1000 / this.ctx.sampleRate > PREROLL_MS) this.preN -= this.pre.shift().length;
      if (speech) this.seg = { chunks: [...this.pre], n: this.preN, voiced: ms, quiet: 0, t0: performance.now() };
      return;
    }
    const g = this.seg;
    g.chunks.push(x); g.n += x.length;
    if (speech) { g.voiced += ms; g.quiet = 0; } else g.quiet += ms;
    if (g.voiced > 200) this._level(rms);
    if (g.quiet > 900 || performance.now() - g.t0 > 30000) {
      this.seg = null; this.pre = []; this.preN = 0;
      this.level(0);
      if (g.voiced > 350)                                    // a cough or a knock is not a sentence
        this.send({ type: "talk_audio", continuous: true, sample_rate: 16000, pcm16: toPcm16(g.chunks, g.n, this.ctx.sampleRate) });
    }
  }

  // send = false: thrown away (a tap that said nothing, a cancel)
  stop(send = true) {
    if (this.state !== "listening") return;
    this.state = "sending"; this.on("sending");
    if (!this.always) this._close();
    this.level(0);
    if (!send || this.voiced < 250) {
      this.send({ type: "talk_cancel" });
    } else {
      this.send({ type: "talk_audio", sample_rate: 16000, pcm16: toPcm16(this.chunks, this.n, this.ctx.sampleRate) });
    }
    this.chunks = []; this.pre = []; this.preN = 0;
    this.state = "idle"; this.on("idle");
  }
}

// float chunks at the device's rate -> 16 kHz int16 little-endian, base64 (averaged over each step: no aliasing hiss)
function toPcm16(chunks, n, rate) {
  const all = new Float32Array(n); let o = 0;
  for (const c of chunks) { all.set(c, o); o += c.length; }
  const step = rate / 16000, m = Math.floor(n / step), out = new Uint8Array(m * 2);
  for (let i = 0; i < m; i++) {
    const a = Math.floor(i * step), b = Math.max(a + 1, Math.floor((i + 1) * step));
    let s = 0; for (let j = a; j < b; j++) s += all[j];
    const v = Math.max(-1, Math.min(1, s / (b - a))) * 32767 | 0;
    out[2 * i] = v & 255; out[2 * i + 1] = (v >> 8) & 255;
  }
  let bin = "";
  for (let i = 0; i < out.length; i += 0x8000) bin += String.fromCharCode.apply(null, out.subarray(i, i + 0x8000));
  return btoa(bin);
}
