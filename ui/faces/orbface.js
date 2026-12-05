// Face 2: an energy core. The voice ripples around its rim; inside, faint eyes and a mouth line.
import { FaceState, Smooth, hsl, canvasScale } from "./common.js";
import { noise } from "../lipsync.js";

export class OrbFace {
  constructor(host, speaker) {
    this.speaker = speaker;
    this.canvas = document.createElement("canvas");
    host.append(this.canvas);
    this.ctx = this.canvas.getContext("2d");
    this.f = new FaceState();
    this.hist = new Float32Array(96);   // recent voice energy, drawn around the rim
    this.extra = 0;                     // rim turn beyond the steady one (thinking, voice, emotion)
    this.userE = new Smooth(0); this.userTarget = 0;
    this.scale = 1;
    this.resize();
  }
  resize() {
    const r = this.canvas.parentElement.getBoundingClientRect(), d = this.d = canvasScale(r.width, r.height);
    this.canvas.width = r.width * d; this.canvas.height = r.height * d;
    this.w = r.width; this.h = r.height; this.ctx.setTransform(d, 0, 0, d, 0, 0);
  }
  setEmotion(e) { this.f.setEmotion(e); }
  setState(s, since) { this.f.setState(s, since); }
  setUserEnergy(e) { this.userTarget = e; }
  destroy() { this.canvas.remove(); }

  update(dt) {
    const sp = this.speaker, f = this.f;
    f.update(dt, sp.speaking);
    const s = f.s, c = this.ctx, W = this.w, H = this.h, t = f.time, wake = f.wake.v;
    this.userE.to(f.st === "listening" ? this.userTarget : 0, dt, 0.08);
    const en = sp.speaking ? sp.energy : this.userE.v * 0.7;   // her voice, or yours while she listens
    this.hist.copyWithin(1, 0); this.hist[0] = en;
    const thinking = f.st === "thinking";
    // the steady turn comes from the shared clock, so screens opened at different times turn alike
    this.extra = (this.extra + dt * (((thinking ? 1.6 : 0) + en * 0.8) * s.energy + 0.15 * (s.energy - 1))) % (Math.PI * 2);
    this.spin = t * 0.15 + this.extra;
    c.clearRect(0, 0, W, H);
    const cx = W / 2, cy = H * 0.46, R = Math.min(W, H) * 0.28 * this.scale * (0.85 + 0.15 * wake) * (1 + en * 0.06);

    // body: layered radial glow
    const g = c.createRadialGradient(cx, cy, R * 0.1, cx, cy, R * 1.25);
    g.addColorStop(0, hsl(s.hue, 100, 70, 0.55 * wake));
    g.addColorStop(0.55, hsl(s.hue, 100, 45, 0.22 * wake));
    g.addColorStop(1, hsl(s.hue, 100, 30, 0));
    c.fillStyle = g; c.beginPath(); c.arc(cx, cy, R * 1.25, 0, Math.PI * 2); c.fill();

    // rim rings: deformed by the voice history (newest at the top, flowing around)
    c.save(); c.globalCompositeOperation = "lighter";
    for (let ring = 0; ring < 3; ring++) {
      c.beginPath();
      const N = 180;
      for (let i = 0; i <= N; i++) {
        const a = (i / N) * Math.PI * 2 + this.spin * (ring % 2 ? -1 : 1) + ring;
        const k = Math.floor(((i / N) * this.hist.length * 2) % this.hist.length);
        const v = this.hist[k] * (ring === 0 ? 0.22 : 0.12);
        const r = R * (1 + ring * 0.07) + R * v * Math.sin(a * (5 + ring * 3) + t * 6) + R * 0.012 * noise(a * 3 + t, ring);
        const x = cx + Math.cos(a) * r, y = cy + Math.sin(a) * r;
        i ? c.lineTo(x, y) : c.moveTo(x, y);
      }
      c.strokeStyle = hsl(s.hue + ring * 12, 100, 70, (0.55 - ring * 0.13) * wake);
      c.lineWidth = 2.2 - ring * 0.5;
      c.shadowColor = hsl(s.hue, 100, 60, 0.9); c.shadowBlur = 14 * this.d;
      c.stroke();
    }
    c.restore();

    // face inside: soft eyes (lids/arcs like the screen face) and a waveform mouth
    c.save();
    c.shadowColor = hsl(s.hue, 100, 80, 0.9); c.shadowBlur = R * 0.08 * this.d;
    const fc = hsl(s.hue, 60, 92, 0.85 * wake);
    c.strokeStyle = fc; c.fillStyle = fc; c.lineCap = "round";
    const gx = f.gaze.x.v * R * 0.12, gy = -f.gaze.y.v * R * 0.1;
    for (const side of [-1, 1]) {
      const ex = cx + side * R * 0.3 + gx, ey = cy - R * 0.12 + gy;
      const k = s.size * (1 + s.asym * (side > 0 ? 0.12 : -0.05));
      const lid = Math.min(1, s.lid + f.blink.v);
      c.lineWidth = R * 0.05;
      if (s.arc + (side < 0 ? s.wink : 0) > 0.5) {
        c.beginPath(); c.arc(ex, ey + R * 0.03, R * 0.09 * k, Math.PI * 1.15, Math.PI * 1.85); c.stroke();
      } else {
        const eh = R * 0.2 * k * (1 - lid), ew = R * 0.1 * k;
        c.beginPath(); c.ellipse(ex, ey + R * 0.1 * k * lid, ew / 2, Math.max(R * 0.012, eh / 2), s.tilt * 0.35 * -side, 0, Math.PI * 2); c.fill();
      }
    }
    // mouth: a line that becomes the live waveform while speaking
    const mw = R * (0.42 + sp.weights.ee * 0.15 - sp.weights.ou * 0.15), my = cy + R * 0.28, curve = s.mouth * R * 0.08;
    c.lineWidth = R * 0.035;
    c.beginPath();
    const M = 48;
    for (let i = 0; i <= M; i++) {
      const u = i / M, x = cx - mw / 2 + u * mw;
      const env = Math.sin(u * Math.PI);
      const wave = en * R * 0.11 * env * Math.sin(u * 22 + t * 30) * (0.6 + 0.4 * Math.sin(t * 13 + u * 5));
      const y = my + curve * (1 - Math.pow(2 * u - 1, 2)) - curve * 0.5 + wave;
      i ? c.lineTo(x, y) : c.moveTo(x, y);
    }
    c.stroke();
    if (s.blush > 0.05) {
      c.fillStyle = hsl(345, 90, 70, 0.25 * s.blush * wake); c.shadowBlur = 20 * this.d;
      for (const side of [-1, 1]) { c.beginPath(); c.ellipse(cx + side * R * 0.42, cy + R * 0.08, R * 0.09, R * 0.04, 0, 0, Math.PI * 2); c.fill(); }
    }
    c.restore();
  }
}
