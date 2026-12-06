// Talking to her from a screen (a phone, a browser): the page records with its own mic and sends what you said, whole,
// to the core (Parakeet transcribes it there). Tap to talk; it sends by itself when you stop talking, or on a second
// tap (holding the button and letting go works too). The browser cancels its own echo; the mic is let go after
// each sentence, so the phone doesn't show it in use all the time.

const WORKLET = `
class Tap extends AudioWorkletProcessor {
  process(inputs) { const c = inputs[0] && inputs[0][0]; if (c) this.port.postMessage(c.slice(0)); return true; }
}
registerProcessor("echo-tap", Tap);`;

export class Talker {
  // send(msg): to the core; on(state): "idle" | "listening" | "sending"; level(0..1) while listening
  constructor(send, on, level) {
    this.send = send; this.on = on; this.level = level;
    this.state = "idle";
  }
  // a mic needs a secure page (https, or this PC's localhost)
  static possible() { return !!(window.isSecureContext && navigator.mediaDevices?.getUserMedia); }

  async start() {
    if (this.state !== "idle") return;
    this.state = "starting"; this.on("starting");
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    } catch (e) {
      this.state = "idle"; this.on("idle");
      throw e;
    }
    this.ctx ??= new AudioContext();
    await this.ctx.resume();
    if (!this.ready) {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
      await this.ctx.audioWorklet.addModule(url);
      this.ready = true;
    }
    this.src = this.ctx.createMediaStreamSource(this.stream);
    this.tap = new AudioWorkletNode(this.ctx, "echo-tap");
    this.chunks = []; this.n = 0;
    this.t0 = performance.now(); this.voiced = 0; this.quiet = 0; this.floor = null; this.lastLevel = 0;
    this.tap.port.onmessage = e => this._chunk(e.data);
    this.src.connect(this.tap);
    this.state = "listening"; this.on("listening");
    this.send({ type: "talk_start" });
  }

  _chunk(x) {
    if (this.state !== "listening") return;
    this.chunks.push(x); this.n += x.length;
    let s = 0; for (let i = 0; i < x.length; i++) s += x[i] * x[i];
    const rms = Math.sqrt(s / x.length), ms = 1000 * x.length / this.ctx.sampleRate;
    // the room's own level, from the quietest moments; speech is well above it
    if (this.floor === null) this.floor = rms;
    else if (rms < this.floor) this.floor += (rms - this.floor) * 0.3;          // down quickly
    else this.floor = Math.min(rms, this.floor * (1 + 0.0003 * ms));           // up slowly (~30 % a second)
    const speech = rms > Math.max(0.012, this.floor * 3.2);
    if (speech) { this.voiced += ms; this.quiet = 0; } else this.quiet += ms;
    const now = performance.now();
    if (now - this.lastLevel > 66) {
      this.lastLevel = now;
      const lv = Math.min(1, rms * 12);
      this.level(lv);
      this.send({ type: "talk_energy", value: Math.round(lv * 1000) / 1000 });
    }
    // you stopped talking (after saying something), or it went on too long: send it
    if ((this.voiced > 300 && this.quiet > 1100) || now - this.t0 > 30000) this.stop(true);
  }

  // send = false: thrown away (a tap that said nothing, a cancel)
  stop(send = true) {
    if (this.state !== "listening") return;
    this.state = "sending"; this.on("sending");
    try { this.src.disconnect(); this.tap.disconnect(); } catch {}
    this.stream.getTracks().forEach(t => t.stop());
    this.level(0);
    if (!send || this.voiced < 250) {
      this.send({ type: "talk_cancel" });
    } else {
      this.send({ type: "talk_audio", sample_rate: 16000, pcm16: toPcm16(this.chunks, this.n, this.ctx.sampleRate) });
    }
    this.chunks = [];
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
