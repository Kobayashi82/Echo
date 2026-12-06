// WebGL2 base for the faces: one full-screen fragment shader per face, drawn as a single triangle.
// The shapes are signed distance fields, so the glow is worked out per pixel (no blur passes) and the edges stay
// sharp at any size. The canvas is premultiplied: a pixel's alpha is its brightness, so on the dark screen the
// light adds up, and on the desktop (a transparent window) only the face and its glow are seen.

const VERT = `#version 300 es
void main() { vec2 p = vec2(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1.); gl_Position = vec4(p, 0., 1.); }`;

// GLSL shared by every face: signed distances (negative inside), noise, colour
export const LIB = `
precision highp float;
#define PI 3.14159265
float sdCircle(vec2 p, float r) { return length(p) - r; }
// ellipse, the cheap way: exact enough near the edge, which is where it matters for the glow
float sdEllipse(vec2 p, vec2 r) { float k0 = length(p / r), k1 = length(p / (r * r)); return k0 * (k0 - 1.) / max(k1, 1e-5); }
float sdSegment(vec2 p, vec2 a, vec2 b) { vec2 pa = p - a, ba = b - a; float h = clamp(dot(pa, ba) / dot(ba, ba), 0., 1.); return length(pa - ba * h); }
// an arc of a circle centred on c with radius r, from angle a0 to a1 (y down, as the canvas)
float sdArc(vec2 p, vec2 c, float r, float a0, float a1) {
  vec2 q = p - c; float a = atan(q.y, q.x);
  float mid = (a0 + a1) * .5, half_ = (a1 - a0) * .5;
  float da = mod(a - mid + PI, 2. * PI) - PI;
  if (abs(da) <= half_) return abs(length(q) - r);
  vec2 e0 = c + r * vec2(cos(a0), sin(a0)), e1 = c + r * vec2(cos(a1), sin(a1));
  return min(length(p - e0), length(p - e1));
}
// distance to a quadratic Bézier (Inigo Quilez)
float dot2(vec2 v) { return dot(v, v); }
float sdBezier(vec2 pos, vec2 A, vec2 B, vec2 C) {
  vec2 a = B - A, b = A - 2. * B + C, c = a * 2., d = A - pos;
  if (abs(b.x) + abs(b.y) < 1e-4) return sdSegment(pos, A, C);
  float kk = 1. / dot(b, b), kx = kk * dot(a, b), ky = kk * (2. * dot(a, a) + dot(d, b)) / 3., kz = kk * dot(d, a);
  float res, p = ky - kx * kx, p3 = p * p * p, q = kx * (2. * kx * kx - 3. * ky) + kz, h = q * q + 4. * p3;
  if (h >= 0.) {
    h = sqrt(h); vec2 x = (vec2(h, -h) - q) / 2.; vec2 uv = sign(x) * pow(abs(x), vec2(1. / 3.));
    float t = clamp(uv.x + uv.y - kx, 0., 1.); res = dot2(d + (c + b * t) * t);
  } else {
    float z = sqrt(-p), v = acos(q / (p * z * 2.)) / 3., m = cos(v), n = sin(v) * 1.732050808;
    vec3 t = clamp(vec3(m + m, -n - m, n - m) * z - kx, 0., 1.);
    res = min(dot2(d + (c + b * t.x) * t.x), dot2(d + (c + b * t.y) * t.y));
  }
  return sqrt(res);
}
// a Z for sleeping, size s
float sdZ(vec2 p, float s) {
  vec2 a = vec2(-.5, -.5) * s, b = vec2(.5, -.5) * s, c = vec2(-.5, .5) * s, d = vec2(.5, .5) * s;
  return min(min(sdSegment(p, a, b), sdSegment(p, b, c)), sdSegment(p, c, d));
}
float smin(float a, float b, float k) { float h = clamp(.5 + .5 * (b - a) / k, 0., 1.); return mix(b, a, h) - k * h * (1. - h); }
float hash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float vnoise(vec2 p) {
  vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) { float s = 0., a = .5; for (int i = 0; i < 4; i++) { s += a * vnoise(p); p = mat2(1.6, 1.2, -1.2, 1.6) * p; a *= .5; } return s; }
vec3 hsl2rgb(float h, float s, float l) {
  vec3 k = mod(vec3(0., 8., 4.) + h / 30., 12.);
  return l - s * min(l, 1. - l) * clamp(min(k - 3., 9. - k), -1., 1.);
}
// light -> screen colour: bright cores turn white like a neon tube, nothing clips hard
vec3 tonemap(vec3 c) { return 1. - exp(-c); }
`;

// How many canvas pixels per CSS pixel. The shaders cost by area: up to ~6 MP at full quality (a 3440×1440 screen draws at its own
// resolution, not blurred; 0.3 ms a frame at 2.4 MP on an RTX 4070), and the
// quality factor (lowered when frames come late, see Renderer.pace) shrinks it further.
export const MAX_PIXELS = 6e6;

export class GLFace {
  // host: the element to fill; frag: the fragment shader's body (after LIB)
  constructor(host, frag) {
    this.canvas = document.createElement("canvas");
    host.append(this.canvas);
    this.frag = frag;
    this.quality = 1;
    this.canvas.addEventListener("webglcontextlost", e => { e.preventDefault(); this.gl = null; });
    this.canvas.addEventListener("webglcontextrestored", () => this._init());
    this._init();
    if (!this.gl) throw new Error("WebGL2 unavailable");
  }
  _init() {
    const gl = this.canvas.getContext("webgl2", { premultipliedAlpha: true, alpha: true, antialias: false, depth: false, stencil: false, powerPreference: "low-power" });
    if (!gl) return;
    const sh = (type, src) => {
      const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s));
      return s;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT));
    gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, `#version 300 es\n${LIB}\n${this.frag}`));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(prog));
    gl.useProgram(prog);
    gl.bindVertexArray(gl.createVertexArray());
    this.gl = gl; this.prog = prog; this.loc = {};
    this._sized = null;
  }
  resize() {
    const r = this.canvas.parentElement.getBoundingClientRect();
    this.w = r.width; this.h = r.height;
    this.d = Math.min(devicePixelRatio, Math.sqrt(MAX_PIXELS / Math.max(1, r.width * r.height))) * this.quality;
    const cw = Math.max(1, Math.round(r.width * this.d)), ch = Math.max(1, Math.round(r.height * this.d));
    if (this.canvas.width !== cw || this.canvas.height !== ch) { this.canvas.width = cw; this.canvas.height = ch; }
  }
  setQuality(q) { if (Math.abs(q - this.quality) > 0.01) { this.quality = q; this.resize(); } }
  // uniforms: { name: number | [x, y, ...] | Float32Array }; vectors by length, arrays of floats as uniform float x[N]
  draw(u) {
    const gl = this.gl; if (!gl) return;
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    for (const k in u) {
      const loc = k in this.loc ? this.loc[k] : (this.loc[k] = gl.getUniformLocation(this.prog, k));   // null too: not asked again
      if (loc === null) continue;
      const v = u[k];
      if (typeof v === "number") gl.uniform1f(loc, v);
      else if (v instanceof Float32Array) gl.uniform1fv(loc, v);
      else if (v.length === 2) gl.uniform2fv(loc, v);
      else if (v.length === 3) gl.uniform3fv(loc, v);
      else if (v.length === 4) gl.uniform4fv(loc, v);
      else gl.uniform1fv(loc, v);
    }
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  destroy() { this.gl?.getExtension("WEBGL_lose_context")?.loseContext(); this.canvas.remove(); }
}
