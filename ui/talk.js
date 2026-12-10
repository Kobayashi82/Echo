// Talking to her from a screen (a phone, a browser): the page records with its own mic and sends what you said, whole,
// to the core (Parakeet transcribes it there).
// - Held down: one sentence. It is heard while you hold it and sent when you let go; then the mic is let go.
// - A tap: a conversation. It is sent by itself when you stop talking (or on a second tap), and the mic stays open:
//   after she answers you go on without her name, until you leave her a while without talking (the core's follow-up,
//   mic.follow_up_s) and the conversation ends by itself; then the mic is let go. A tap while she waits for you ends it.
//   No name needed for the first sentence: you pressed it.
// - Always listening (optional, «Escuchar siempre» in her menu, kept on this device, off unless asked): the mic stays
//   open, each sentence is cut by its silence and sent; the core decides as with the PC's mic (her name, or the moment
//   after she answered).
// The browser cancels its own echo (her voice from this phone); the core still lets only her name or «para» cut her off
// while she talks, so her voice leaking back, or people talking in the room, doesn't.

const WORKLET = `
class Tap extends AudioWorkletProcessor {
  process(inputs) { const c = inputs[0] && inputs[0][0]; if (c) this.port.postMessage(c.slice(0)); return true; }
}
registerProcessor("echo-tap", Tap);`;

const PREROLL_MS = 400;      // kept from before the voice starts (the first syllable)
export const HOLD_MS = 450;         // pressed longer than this: held down (one sentence), shorter: a tap (a conversation)

export class Talker {
  // send(msg): to the core; on(state): "idle" | "starting" | "listening" | "sending"; level(0..1) while listening
  constructor(send, on, level) {
    this.send = send; this.on = on; this.level = level;
    this.state = "idle";
    this.always = false;       // always listening
    this.convo = false;        // a conversation started with a tap: the mic stays open until it ends
    this.seg = null;           // always listening or a conversation: the sentence being heard
  }
  get open() { return this.always || this.convo; }
  // a mic needs a secure page (https, or this PC's localhost)
  static possible() { return !!(window.isSecureContext && navigator.mediaDevices?.getUserMedia); }

  // once at a time: the button and «always listening» may ask together (the first touch of the page)
  _open() { return this.opening ??= this._openNow().finally(() => this.opening = null); }
  async _openNow() {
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
    this.stream.getTracks()[0].onended = () => {
      this._close();
      if (this.always) { this.always = false; this.onAlways?.(false); }
      this.endConvo();
    };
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
    this.down = true;          // the button is still pressed: held down, only letting go sends it
    try { await this._open(); }
    catch (e) { this.state = "idle"; this.on("idle"); throw e; }
    this.chunks = [...this.pre]; this.n = this.preN;        // with always listening, what was just said counts too
    this.seg = null;
    this.t0 = performance.now(); this.voiced = 0; this.quiet = 0; this.lastLevel = 0;
    this.state = "listening"; this.on("listening");
    this.send({ type: "talk_start" });
    if (this.released !== undefined) { const held = this.released; this.released = undefined; this.release(held); }
  }

  // the button let go: held down, the sentence goes now and nothing stays open; a tap, the conversation goes on.
  // (let go while the mic was still opening: decided as soon as it is open)
  release(held) {
    this.down = false;
    if (this.state === "starting") { this.released = held; return; }
    if (this.state !== "listening") return;
    if (held) { this.convo = false; this.stop(true); this.endConvo(true); }
    else if (!this.convo) { this.convo = true; this.onConvo?.(true); }
  }

  // the conversation is over (the core stopped waiting for you, a tap, the mic taken away): the mic is let go
  endConvo(force = false) {
    if (!this.convo && !force) return;
    this.convo = false; this.seg = null; this.pre = []; this.preN = 0;
    if (!this.always && this.state !== "listening") this._close();
    this.level(0);
    this.onConvo?.(false);
  }

  // always listening on or off
  async setAlways(on) {
    if (on === this.always) return;
    if (on) {
      await this._open();                                   // throws if the mic is refused
      this.always = true;
    } else {
      this.always = false;
      if (!this.convo) { this.seg = null; if (this.state !== "listening") this._close(); }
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
      // you stopped talking (after saying something), or it went on too long: send it; nothing said: let it go.
      // While the button is held down a pause doesn't end it: letting go does
      const long = performance.now() - this.t0;
      if ((this.voiced > 300 && this.quiet > 1100 && !this.down) || long > 30000) this.stop(true);
      else if (this.voiced < 250 && long > 8000 && !this.down) this.stop(false);
      return;
    }
    if (!this.open) return;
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
      if (g.voiced > 180)                    // a knock is not a sentence (a short «para» is; a cough comes back empty)
        this.send({ type: "talk_audio", continuous: true, convo: this.convo, sample_rate: 16000, pcm16: toPcm16(g.chunks, g.n, this.ctx.sampleRate) });
    }
  }

  // send = false: thrown away (a tap that said nothing, a cancel)
  stop(send = true) {
    if (this.state !== "listening") return;
    this.state = "sending"; this.on("sending");
    if (!this.open) this._close();
    this.level(0);
    if (!send || this.voiced < 250) {
      this.send({ type: "talk_cancel" });
    } else {
      this.send({ type: "talk_audio", convo: this.convo, sample_rate: 16000, pcm16: toPcm16(this.chunks, this.n, this.ctx.sampleRate) });
    }
    this.chunks = []; this.pre = []; this.preN = 0; this.seg = null;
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
