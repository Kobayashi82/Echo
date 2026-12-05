// Face 1: a screen face made of light (two eyes + a mouth), very expressive with few elements.
import { FaceState, Smooth, hsl, canvasScale } from "./common.js";

export class ScreenFace {
  constructor(host, speaker) {
    this.speaker = speaker;
    this.canvas = document.createElement("canvas");
    host.append(this.canvas);
    this.ctx = this.canvas.getContext("2d");
    this.f = new FaceState();
    this.userE = new Smooth(0);      // your voice, while she listens
    this.userTarget = 0;
    this.sleepy = new Smooth(0);
    this.scale = 1;                  // desktop mode draws smaller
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

  // Each eye is shaped on its own small canvas (lid cut included) and then drawn with the glow,
  // so the glow follows the final shape (no halo where the lid cut it).
  _eye(c, x, y, w, h, s, side, U) {
    const k = this.f, lidCut = Math.min(0.85, s.lid + s.asym * (side > 0 ? 0.25 : -0.1) + this.sleepy.v * 0.45);
    const blinkSquash = 1 - 0.9 * k.blink.v;
    const arc = Math.min(1, s.arc + (side < 0 ? s.wink : 0)), open = 1 - arc;   // wink: the left eye closes in an arc
    if (open > 0.02) {
      const pad = U, cw = Math.ceil(w + 2 * pad), ch = Math.ceil(h + 2 * pad), d = this.d;
      const o = this._off ??= document.createElement("canvas");
      if (o.width !== cw * d || o.height !== ch * d) { o.width = cw * d; o.height = ch * d; }
      const g = o.getContext("2d");
      g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, cw, ch);
      const ox = cw / 2, oy = ch / 2, hh = Math.max(U * 0.12, h * blinkSquash);
      g.fillStyle = c.fillStyle;
      g.beginPath(); g.ellipse(ox, oy, w / 2, hh / 2, 0, 0, Math.PI * 2); g.fill();
      g.globalCompositeOperation = "destination-out";
      const top = oy - hh / 2 + hh * lidCut, slope = s.tilt * hh * 0.45 * -side;
      g.beginPath();
      g.moveTo(0, top - slope * (ox / (w / 2)) - ch); g.lineTo(cw, top + slope * (ox / (w / 2)) - ch);
      g.lineTo(cw, top + slope * (ox / (w / 2))); g.lineTo(0, top - slope * (ox / (w / 2))); g.closePath(); g.fill();
      g.globalCompositeOperation = "source-over";
      c.save(); c.globalAlpha *= open;
      c.drawImage(o, x - ox, y - oy, cw, ch);
      c.restore();
    }
    // happy arc ^ ^
    if (arc > 0.02) {
      c.save(); c.globalAlpha *= arc; c.lineWidth = U * 0.3;
      c.beginPath(); c.arc(x, y + h * 0.18, w * 0.55, Math.PI * 1.12, Math.PI * 1.88); c.stroke();
      c.restore();
    }
  }

  update(dt) {
    const sp = this.speaker, f = this.f;
    f.update(dt, sp.speaking);
    this.userE.to(f.st === "listening" ? this.userTarget : 0, dt, 0.08);
    const idleFor = f.st === "idle" ? f.time - f.stateSince : 0;      // the same on every screen
    this.sleepy.to(idleFor > 45 ? 1 : 0, dt, 1.5);
    const s = f.s, c = this.ctx, W = this.w, H = this.h, t = f.time, ue = this.userE.v;
    c.clearRect(0, 0, W, H);
    const U = Math.min(W, H) / 10 * this.scale;
    const bob = Math.sin(t * 1.3) * U * 0.04 * s.energy + ue * U * 0.12 * Math.sin(t * 9);
    const cx = W / 2, cy = H * 0.45 + bob;
    const wake = f.wake.v, col = hsl(s.hue, 95, 62, wake), glow = hsl(s.hue, 100, 60, 0.9 * wake);
    c.save();
    c.shadowColor = glow; c.shadowBlur = U * 0.6 * this.d;
    c.fillStyle = col; c.strokeStyle = col; c.lineCap = "round"; c.lineJoin = "round";

    // eyes (a little wider while you talk to her)
    const gx = f.gaze.x.v * U * 0.6, gy = -f.gaze.y.v * U * 0.4;
    for (const side of [-1, 1]) {
      const size = s.size * (1 + s.asym * (side > 0 ? 0.12 : -0.05)) * (1 + ue * 0.12);
      this._eye(c, cx + side * U * 1.9 + gx, cy - U * 0.6 + gy, U * 1.05 * size, U * 1.45 * size, s, side, U);
      if (s.blush > 0.05) {
        c.save(); c.shadowBlur = U * 0.5 * this.d; c.fillStyle = hsl(345, 90, 65, 0.35 * s.blush * wake);
        c.beginPath(); c.ellipse(cx + side * U * 2.2 + gx, cy + U * 0.45 + gy, U * 0.55, U * 0.22, 0, 0, Math.PI * 2); c.fill(); c.restore();
      }
    }

    // mouth: width/height from the vowel being spoken, curve from the emotion
    const w = sp.weights, open = sp.speaking ? sp.energy : 0;
    const ro = s.mouthOpen * (1 - Math.min(1, open * 2));        // "o" of surprise, while not talking
    const mw = U * (1.5 + w.ee * 0.9 + w.ih * 0.6 - w.ou * 0.7 - w.oh * 0.3 - ro * 0.75);
    const mh = U * (0.08 + open * 1.1 * (0.6 + w.aa * 0.6 + w.oh * 0.5 + w.ou * 0.3) + ro * 0.75);
    const my = cy + U * 1.55, curve = s.mouth * U * 0.45;
    c.lineWidth = U * 0.2;
    c.beginPath();
    if (mh < U * 0.14) {
      c.moveTo(cx - mw / 2, my - curve * 0.5);
      c.quadraticCurveTo(cx, my + curve, cx + mw / 2, my - curve * 0.5);
      c.stroke();
    } else {
      c.moveTo(cx - mw / 2, my - curve * 0.3);
      c.quadraticCurveTo(cx, my - mh * 0.55 + curve * 0.4, cx + mw / 2, my - curve * 0.3);
      c.quadraticCurveTo(cx, my + mh + curve, cx - mw / 2, my - curve * 0.3);
      c.globalAlpha = 0.9; c.fill(); c.globalAlpha = 1;
    }

    // thinking: three dots drifting above, to the side she looks at
    if (f.st === "thinking") {
      for (let i = 0; i < 3; i++) {
        const a = Math.max(0, Math.sin(t * 4 - i * 0.7));
        c.globalAlpha = 0.25 + 0.75 * a;
        c.beginPath(); c.arc(cx + U * (2.9 + i * 0.55), cy - U * (2.1 + i * 0.35) - a * U * 0.12, U * (0.1 + i * 0.03), 0, Math.PI * 2); c.fill();
      }
      c.globalAlpha = 1;
    }
    c.restore();
  }
}
