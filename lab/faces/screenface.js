// Face 1: a screen face made of light (two eyes + a mouth), very expressive with few elements.
import { FaceState, hsl } from "./common.js";

export class ScreenFace {
  constructor(host, speaker) {
    this.speaker = speaker;
    this.canvas = document.createElement("canvas");
    host.append(this.canvas);
    this.ctx = this.canvas.getContext("2d");
    this.f = new FaceState();
    this.resize();
  }
  resize() {
    const r = this.canvas.parentElement.getBoundingClientRect(), d = devicePixelRatio;
    this.canvas.width = r.width * d; this.canvas.height = r.height * d;
    this.w = r.width; this.h = r.height; this.ctx.setTransform(d, 0, 0, d, 0, 0);
  }
  setEmotion(e) { this.f.setEmotion(e); }
  setState(s) { this.f.setState(s); }
  destroy() { this.canvas.remove(); }

  update(dt) {
    const sp = this.speaker, f = this.f;
    f.update(dt, sp.speaking);
    const s = f.s, c = this.ctx, W = this.w, H = this.h, t = f.time;
    c.clearRect(0, 0, W, H);
    const U = Math.min(W, H) / 10;           // unit
    const cx = W / 2, cy = H * 0.45 + Math.sin(t * 1.3) * U * 0.04 * s.energy;
    const wake = f.wake.v, col = hsl(s.hue, 95, 62, wake), glow = hsl(s.hue, 100, 60, 0.9 * wake);
    c.save();
    c.shadowColor = glow; c.shadowBlur = U * 0.6;
    c.fillStyle = col; c.strokeStyle = col; c.lineCap = "round"; c.lineJoin = "round";

    // eyes
    const gx = f.gaze.x.v * U * 0.6, gy = -f.gaze.y.v * U * 0.4;
    for (const side of [-1, 1]) {
      const ex = cx + side * U * 1.9 + gx, ey = cy - U * 0.6 + gy;
      const asymK = s.asym * (side > 0 ? 1 : -0.4);
      const size = s.size * (1 + asymK * 0.12);
      const ew = U * 1.05 * size, eh = U * 1.45 * size;
      const lid = Math.min(1, s.lid + asymK * 0.25 + f.blink.v * (1 - s.arc * 0.7));
      if (s.arc > 0.5) {
        // happy arcs ^ ^
        c.lineWidth = U * 0.32;
        c.beginPath();
        c.arc(ex, ey + eh * 0.15, ew * 0.55, Math.PI * 1.12, Math.PI * 1.88);
        c.stroke();
      } else {
        c.save();
        c.beginPath();
        c.ellipse(ex, ey, ew / 2, eh / 2, 0, 0, Math.PI * 2);
        c.clip();
        c.fillRect(ex - ew, ey - eh, ew * 2, eh * 2);
        // upper lid cut, slanted by tilt (inner corner = toward the centre)
        c.globalCompositeOperation = "destination-out";
        c.shadowBlur = 0;
        const top = ey - eh / 2 + eh * lid, slope = s.tilt * eh * 0.45 * -side;
        c.beginPath();
        c.moveTo(ex - ew, top - slope - eh); c.lineTo(ex + ew, top + slope - eh);
        c.lineTo(ex + ew, top + slope); c.lineTo(ex - ew, top - slope); c.closePath();
        c.fill();
        // pupil highlight
        c.globalCompositeOperation = "destination-out";
        c.beginPath(); c.arc(ex + ew * 0.18, ey - eh * 0.18, ew * 0.13, 0, Math.PI * 2); c.fill();
        c.restore();
      }
      if (s.blush > 0.05) {
        c.save(); c.shadowBlur = U * 0.5; c.fillStyle = hsl(345, 90, 65, 0.35 * s.blush * wake);
        c.beginPath(); c.ellipse(ex + side * U * 0.3, ey + eh * 0.75, U * 0.55, U * 0.22, 0, 0, Math.PI * 2); c.fill(); c.restore();
      }
    }

    // mouth: width/height from the vowel being spoken, curve from the emotion
    const w = sp.weights, open = sp.speaking ? sp.energy : 0;
    const mw = U * (1.5 + w.ee * 0.9 + w.ih * 0.6 - w.ou * 0.7 - w.oh * 0.3) * (1 + s.energy * 0.02);
    const mh = U * (0.08 + open * 1.1 * (0.6 + w.aa * 0.6 + w.oh * 0.5 + w.ou * 0.3));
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
    c.restore();
  }
}
