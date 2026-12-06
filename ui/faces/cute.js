// Her features, shared by both faces: big anime eyes (iris, a pupil that really looks around, two glints, a lit
// lid line with a little lash), a small mouth close under them (a line, an open «D» with a pink tongue, or «ω»),
// rosy cheeks, «^ ^» when happy and «‿ ‿» asleep. The GLSL draws them in face units (y down, the face's centre at
// 0,0, the eyes about 1.45 apart); faceUniforms() works out every value from the FaceState.

export const FACE_GLSL = `
uniform vec4 uE0, uE1;     // eye: centre x, y, half width, half height (squashed by the blink)
uniform vec4 uL0, uL1;     // lid: top (from the eye's centre), slope, curve, how much the open eye shows
uniform vec4 uI0, uI1;     // iris: offset x, y (eye units), radius, pupil radius (in half heights)
uniform vec4 uA0, uA1;     // happy arc «^»: centre x, y, radius, how much it shows
uniform vec4 uC0, uC1;     // closed eye «‿»: centre x, y, radius, how much it shows
uniform float uShine, uFWake, uFLight;   // uFLight: lines closer to white (over the orb's bright light)
uniform vec2 uMA, uMC, uMB1, uMB2; uniform float uMW, uMOpen;   // mouth: corners, upper and lower control points
uniform vec4 uCat;         // «ω»: centre x, y, radius of each half, how much it shows
uniform vec4 uBl0, uBl1; uniform float uBlush;

// her colours: a straight fade from the last emotion's colour (uHueA) to the new one (uHueB), not a trip round the
// colour wheel (cyan to red went through purple and pink)
uniform float uHueA, uHueB, uHueT;
// (a plain mix of two opposite colours goes grey halfway: the colourfulness is put back)
vec3 pal(float off, float s, float l) {
  vec3 a = hsl2rgb(uHueA + off, s, l), b = hsl2rgb(uHueB + off, s, l), m = mix(a, b, uHueT);
  const vec3 Y = vec3(.299, .587, .114);
  float lm = dot(m, Y), cm = length(m - lm), want = mix(length(a - dot(a, Y)), length(b - dot(b, Y)), uHueT);
  return max(vec3(0.), lm + (m - lm) * (cm > .02 ? min(want / cm, 3.) : 1.));
}
// an arc thick in the middle and thin at its ends, like a closed eye drawn with a brush
float sdTaper(vec2 p, vec2 c, float r, float a0, float a1, float t0, float t1) {
  vec2 q = p - c; float a = atan(q.y, q.x);
  float mid = (a0 + a1) * .5, half_ = (a1 - a0) * .5, da = mod(a - mid + PI, 2. * PI) - PI;
  if (abs(da) <= half_) { float u = da / half_; return abs(length(q) - r) - mix(t0, t1, u * u); }
  float e = mid + sign(da) * half_;
  return length(p - c - r * vec2(cos(e), sin(e))) - t1;
}
// a lash: from a, thinning toward b
float sdLash(vec2 p, vec2 a, vec2 b, float t) {
  vec2 pa = p - a, ba = b - a; float k = clamp(dot(pa, ba) / dot(ba, ba), 0., 1.);
  return length(pa - ba * k) - t * (1. - .7 * k);
}
// a closed eye: «^» (happy, up) or «‿» (asleep, down), with two lashes at the outer end
float closedEye(vec2 p, vec4 A, bool up) {
  float side = sign(A.x), r = A.z;
  float a0 = up ? -PI * .86 : PI * .16, a1 = up ? -PI * .14 : PI * .84;
  float d = sdTaper(p, A.xy, r, a0, a1, .085, .028);
  float outer = up ? (side > 0. ? a1 : a0) : (side > 0. ? a0 : a1);
  float inward = (side > 0.) == up ? -1. : 1.;            // which way along the arc goes back toward the nose
  for (int k = 0; k < 2; k++) {
    float ang = outer + inward * float(k) * .2;
    vec2 at = A.xy + r * vec2(cos(ang), sin(ang));
    vec2 dir = up ? normalize(vec2(side, -.7)) : normalize(vec2(cos(ang) + side * .5, sin(ang)));
    d = min(d, sdLash(p, at, at + dir * (k == 0 ? .2 : .15), .035));
  }
  return d;
}

vec3 fglow(float d, vec3 c, float k) { d = max(d, 0.); return c * k * (.5 * exp(-d * 9.) + .18 * exp(-d * 2.6) + .05 * exp(-d * .8)); }

void eye(vec2 p, vec4 E, vec4 L, vec4 I, float px, inout vec3 col, inout float cov) {
  if (L.w < .01) return;
  float w = uFWake, side = sign(E.x);
  vec3 rim = mix(pal(0., .95, .66), vec3(1.), uFLight) * w * 1.25;
  vec2 q = p - E.xy;
  // (the quick ellipse formula fails for a very flat one, as the eye shuts: a near-zero band along its whole line)
  float d = max(sdEllipse(q, E.zw), max(abs(q.x) - E.z, abs(q.y) - E.w));
  float lid = L.x + L.y * q.x + L.z * q.x * q.x - q.y;                 // > 0 above the lid: cut away
  d = max(d, lid / sqrt(1. + L.y * L.y));
  // the little lash at the outer top corner
  vec2 c0 = vec2(side * E.z * .86, -E.w * .42 + max(0., L.x + E.w) * .6);
  float lash = sdSegment(q, c0, c0 + vec2(side * .2, -.13)) - mix(.055, .02, clamp(abs(q.x - c0.x) / .2, 0., 1.));
  lash = max(lash, -d - .01);
  float a = smoothstep(px, -px, d) * L.w;
  if (a > .001) {
    vec2 n = q / E.zw;                                                  // the eye as a unit circle
    vec2 iq = (q - I.xy * E.zw) / E.w;                                 // iris space: round, in half heights
    float ir = length(iq) / I.z, fw = px / (I.z * E.w) * 1.5;
    vec3 c = mix(pal(0., .6, .9), vec3(1.), .55) * w;              // the white, tinted
    vec3 iris = mix(pal(15., .85, .2), pal(-10., .95, .6), smoothstep(-.7, .9, iq.y / I.z));
    iris = mix(iris, pal(-25., 1., .72), .5 * smoothstep(.35, .95, iq.y / I.z) * smoothstep(1., .5, ir));   // light from below
    iris *= (1. - .45 * smoothstep(.75, 1., ir)) * w;                  // a darker ring at its edge
    c = mix(c, iris, smoothstep(1. + fw, 1. - fw, ir));
    c = mix(c, pal(0., .7, .07) * w, smoothstep(I.w / I.z + fw, I.w / I.z - fw, ir));
    c *= 1. - .16 * smoothstep(-.1, -.95, n.y) * step(L.x + E.w, .05);   // the lid's shadow on top
    // glints: a big one up and to one side, a small one below; they ride with the iris
    vec2 g = I.xy * .7;
    float s1 = smoothstep(.25, .19, length((n - g - vec2(.3, -.36)) * vec2(1., 1.2)));
    float s2 = smoothstep(.12, .08, length(n - g - vec2(-.3, .33)));
    c = mix(c, vec3(1.25) * w, clamp((s1 + .85 * s2) * uShine, 0., 1.) * smoothstep(0., .04, -d));
    // the outline: thick on top (the lid line), thin below
    float th = mix(.045, .13, smoothstep(.3, -.8, n.y));
    c = mix(c, rim, smoothstep(-th - px, -th + px, d));
    col = mix(col, c, a); cov = max(cov, a);
  }
  float la = smoothstep(px, -px, lash) * L.w * smoothstep(.5, .1, L.x / E.w + 1.);
  col = mix(col, rim, la); cov = max(cov, la);
  col += fglow(min(d, lash), rim * .55, L.w);
}

void face(vec2 p, float px, inout vec3 col, inout float cov) {
  float w = uFWake;
  vec3 rim = mix(pal(0., .95, .66), vec3(1.), uFLight) * w * 1.25;
  // cheeks
  if (uBlush > .01) for (int i = 0; i < 2; i++) {
    vec4 B = i == 0 ? uBl0 : uBl1;
    float d = sdEllipse(p - B.xy, B.zw);
    col += hsl2rgb(348., .95, .66) * w * uBlush * (.55 * smoothstep(.12, -.22, d) + .12 * exp(-max(d, 0.) * 4.));
  }
  eye(p, uE0, uL0, uI0, px, col, cov);
  eye(p, uE1, uL1, uI1, px, col, cov);
  // «^ ^» and «‿ ‿»
  for (int i = 0; i < 4; i++) {
    vec4 A = i == 0 ? uA0 : i == 1 ? uA1 : i == 2 ? uC0 : uC1;
    if (A.w < .01) continue;
    float d = closedEye(p, A, i < 2);
    float a = smoothstep(px, -px, d) * A.w;
    col = mix(col, rim, a); cov = max(cov, a);
    col += fglow(d, rim * .55, A.w);
  }
  // mouth: the line gives way to the open shape (dark inside, the tongue at the bottom); «ω» when teasing
  {
    vec2 A = uMA, C = uMC;
    float lineA = 1. - uCat.w;
    float dl = sdBezier(p, A, (uMB1 + uMB2) * .5, C) - uMW * .5 + smoothstep(.0, .1, uMOpen) * uMW;
    float du = sdBezier(p, A, uMB1, C), dd = sdBezier(p, A, uMB2, C);
    float t = (p.x - A.x) / (C.x - A.x);
    float yu = mix(mix(A.y, uMB1.y, t), mix(uMB1.y, C.y, t), t), yd = mix(mix(A.y, uMB2.y, t), mix(uMB2.y, C.y, t), t);
    bool inside = t > 0. && t < 1. && p.y > min(yu, yd) && p.y < max(yu, yd);
    float df = inside ? -min(du, dd) : min(du, dd);
    float d = min(dl, uMOpen > .001 ? df - uMW * .25 : 1e3);
    float a = smoothstep(px, -px, d) * lineA;
    vec3 m = rim;
    if (uMOpen > .001) {
      float deep = smoothstep(.02, .07, -df) * smoothstep(.0, .12, uMOpen);
      vec3 in_ = pal(0., .6, .09) * w;
      float bot = max(yu, yd), ht = abs(yd - yu);
      float tg = smoothstep(.02, -.03, sdEllipse(p - vec2((A.x + C.x) * .5, bot - ht * .12), vec2(abs(C.x - A.x) * .26, max(.02, ht * .38))));
      in_ = mix(in_, hsl2rgb(350., .85, .64) * w, tg);
      m = mix(m, in_, deep);
    }
    col = mix(col, m, a); cov = max(cov, a);
    col += fglow(d, rim * .55, lineA);
    if (uCat.w > .01) {
      float dc = min(sdArc(p, uCat.xy - vec2(uCat.z, 0.), uCat.z, PI * .05, PI * .95), sdArc(p, uCat.xy + vec2(uCat.z, 0.), uCat.z, PI * .05, PI * .95)) - uMW * .45;
      float ac = smoothstep(px, -px, dc) * uCat.w;
      col = mix(col, rim, ac); cov = max(cov, ac);
      col += fglow(dc, rim * .55, uCat.w);
    }
  }
}
`;

const lerp = (a, b, k) => a + (b - a) * k;
const sstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

// Every value FACE_GLSL needs, in face units. o: { ue: your voice while she listens, sleepy: 0..1, bob, look: 1 }
export function faceUniforms(f, sp, o) {
  const s = f.s, ue = o.ue ?? 0, sleepy = o.sleepy ?? 0, bob = (o.bob ?? 0) + f.nod * 0.12;
  const gx = f.gaze.x.v, gy = -f.gaze.y.v;                 // gaze: x right, y down
  const u = { uHueA: f.pal[0], uHueB: f.pal[1], uHueT: f.pal[2], uFWake: f.wake.v };
  const closed = Math.min(1, Math.max(sleepy, s.closed ?? 0));
  for (const side of [-1, 1]) {
    const i = side < 0 ? 0 : 1;
    const size = s.size * (1 + s.asym * (side > 0 ? 0.1 : -0.04)) * (1 + ue * 0.08);
    const w2 = 0.58 * size, h2 = 0.71 * size;
    // closing into «^» (happy) or «‿» (asleep): the eye shuts like a blink toward where the arc will be, and only
    // then the arc appears (both at once looked like a double image)
    // «^» from the emotion, a teasing wink, a passing wink; a peek opens one of the «^ ^» for a moment
    let arc = Math.min(1, s.arc + (side < 0 ? s.wink : 0) + (f.wink[1] === side ? f.wink[0] : 0));
    if (f.peek[1] === side) arc *= 1 - f.peek[0];
    const shut = Math.max(arc, closed), sq = sstep(0, 0.6, shut);
    const hh2 = Math.max(0.05, h2 * (1 - 0.94 * Math.max(f.blink.v, sq)));
    const toward = arc + closed > 0.01 ? (arc * -0.4 + closed * 0.35) / (arc + closed) : 0.55;
    const lidCut = Math.min(0.8, s.lid + s.asym * (side > 0 ? 0.22 : -0.08)) * (1 - sq);
    const ex = side * 1.48 + gx * 0.22, ey = -0.22 + gy * 0.15 + bob;
    u["uE" + i] = [ex, ey + (h2 - hh2) * lerp(0.55, toward, sq), w2, hh2];
    const slope = s.tilt * 0.9 * -side * (hh2 / h2);
    u["uL" + i] = [-hh2 + 2 * hh2 * lidCut, slope, lidCut > 0.06 ? 0.3 : 0, 1 - sstep(0.45, 0.62, shut)];
    // the iris looks where she looks; bigger pupils when happy or tender, small when surprised or angry
    const pupil = 0.27 * (1 + 0.25 * (s.grin ?? 0) + 0.25 * s.blush - 0.3 * Math.max(0, s.size - 1.1) * 3 - 0.2 * Math.max(0, s.tilt - 0.4));
    u["uI" + i] = [gx * 0.3, gy * 0.22 + 0.04, 0.66, Math.max(0.12, pupil)];
    const showC = sstep(0.55, 0.8, closed), showA = sstep(0.55, 0.8, arc) * (1 - showC);
    u["uA" + i] = [ex, ey + h2 * 0.2, w2 * 0.95 * lerp(0.75, 1, showA), showA];
    u["uC" + i] = [ex, ey - h2 * 0.45, w2 * 0.95 * lerp(0.75, 1, showC), showC];
    u["uBl" + i] = [side * 1.85 + gx * 0.15, 0.42 + gy * 0.1 + bob, 0.36, 0.16];
  }
  u.uBlush = 0.35 + 0.65 * s.blush + 0.2 * (s.grin ?? 0);
  u.uShine = 0.9;
  // mouth: width and height from the vowel being spoken, curve from the emotion; a grin opens it while silent
  const wv = sp.weights, talk = sp.speaking ? sp.energy : 0;
  const silent = 1 - Math.min(1, talk * 3);
  const ro = (s.mouthOpen ?? 0) * silent, grin = (s.grin ?? 0) * silent;
  const mw = 0.6 + wv.ee * 0.32 + wv.ih * 0.18 - wv.ou * 0.28 - wv.oh * 0.1 - ro * 0.22 + grin * 0.22;
  const mh = 0.04 + talk * 0.5 * (0.6 + wv.aa * 0.6 + wv.oh * 0.5 + wv.ou * 0.3) + ro * 0.42 + grin * 0.26;
  const my = 0.86 + bob + gy * 0.05, curve = s.mouth * 0.2, mx = gx * 0.12;
  const k = Math.min(1, mh / 0.2);
  const corner = my - curve * lerp(0.5, 0.15, k);
  u.uMA = [mx - mw / 2, corner]; u.uMC = [mx + mw / 2, corner];
  u.uMB1 = [mx, my - mh * 0.35 * k + curve * lerp(1, 0.55, k)];        // the top lip: almost flat
  u.uMB2 = [mx, my + mh * 1.25 * k + curve * lerp(1, 1.1, k)];        // the bottom: round and deep
  u.uMW = 0.11; u.uMOpen = Math.max(0, mh - 0.07);
  const cat = (s.cat ?? 0) * silent;
  u.uCat = [mx, my - 0.06, 0.15, cat];
  return u;
}
