// Expressive layer for Live2D models with the standard Cubism parameter set (Hiyori, Haru, ...).
// Runs right after the motion update, so focus, breath and PHYSICS react to everything set here.
//
//   state:   idle | listening | thinking | speaking   (gaze + posture)
//   emotion: neutral | happy | sad | angry | surprised | thinking | doubtful | teasing | tender | excited
//   speech:  reads the shared Speaker (viseme weights, energy) for nods, brow raises and body sway

import { noise } from "./lipsync.js";

// Emotion poses: absolute targets for face params, offsets for angles. Values in each param's own range.
export const EMOTIONS = {
  // Hiyori: brows sit under the bangs; ParamMouthForm 1 = smile, 0 = flat, -1 = rounded, -2 = small (no frown).
  // Expression is carried by eyes, mouth, head, body and shoulders. _beam = closed smiling eyes at the start (s).
  neutral:   { ParamMouthForm: 0.6, ParamMouthOpenY: 0 },
  happy:     { _eyeOpen: 0.9, ParamEyeLSmile: 0.3, ParamEyeRSmile: 0.3, ParamCheek: 0.5, ParamMouthForm: 1, ParamMouthOpenY: 0.25, ParamBrowLY: 0.4, ParamBrowRY: 0.4, _tilt: 5, _bounce: 1.2, _beam: 1.3 },
  excited:   { _eyeOpen: 1.2, ParamMouthForm: 1, ParamMouthOpenY: 0.45, ParamCheek: 0.4, ParamBrowLY: 0.9, ParamBrowRY: 0.9, _pitch: 5, _bounce: 2, _lift: 0.5, _beam: 0.6 },
  sad:       { _eyeOpen: 0.55, ParamBrowLY: -0.5, ParamBrowRY: -0.5, ParamBrowLAngle: 1, ParamBrowRAngle: 1, ParamMouthForm: 0, ParamMouthOpenY: 0, ParamShoulder: -0.8, _pitch: -16, _tilt: -6, _bounce: 0.3, _gazeDown: 0.6 },
  angry:     { _eyeOpen: 0.7, ParamBrowLY: -0.6, ParamBrowRY: -0.6, ParamBrowLAngle: -1, ParamBrowRAngle: -1, ParamBrowLForm: -1, ParamBrowRForm: -1, ParamMouthForm: -1, ParamMouthOpenY: 0, ParamShoulder: 0.4, _pitch: -8, _bounce: 1.4 },
  surprised: { _eyeOpen: 1.2, ParamBrowLY: 1, ParamBrowRY: 1, ParamMouthForm: -1, ParamMouthOpenY: 0.6, ParamShoulder: 0.8, _pitch: 9, _lift: 1 },
  thinking:  { _eyeOpen: 0.9, ParamBrowLY: 0.6, ParamBrowRY: -0.2, ParamMouthForm: -1, ParamMouthOpenY: 0, _yaw: 16, _pitch: 12, _tilt: 7, _gazeAway: 1 },
  doubtful:  { _eyeOpen: 0.75, ParamBrowLY: 0.7, ParamBrowRY: -0.4, ParamMouthForm: -0.5, ParamMouthOpenY: 0, ParamShoulder: 0.6, _tilt: 13, _yaw: -7 },
  teasing:   { _eyeOpen: 0.7, ParamEyeLSmile: 0.5, ParamEyeRSmile: 0.5, ParamBrowLY: 0.6, ParamBrowRY: 0.1, ParamMouthForm: 1, ParamMouthOpenY: 0.1, ParamCheek: 0.2, _tilt: 11, _yaw: 6 },
  tender:    { _eyeOpen: 0.7, ParamEyeLSmile: 0.6, ParamEyeRSmile: 0.6, ParamCheek: 1, ParamBrowLY: 0.3, ParamBrowRY: 0.3, ParamBrowLAngle: 0.4, ParamBrowRAngle: 0.4, ParamMouthForm: 1, ParamMouthOpenY: 0, _tilt: 9, _pitch: -5, _beam: 0.8 },
};
export const EMOTION_NAMES = Object.keys(EMOTIONS);

// Smoothed value with separate rise/fall time constants
class Smooth {
  constructor(v = 0) { this.v = v; }
  to(target, dt, tau = 0.25) { this.v += (target - this.v) * (1 - Math.exp(-dt / tau)); return this.v; }
}

export class Performer {
  constructor(model, speaker) {
    this.model = model;
    this.core = model.internalModel.coreModel;
    this.speaker = speaker;
    const ids = this.core._parameterIds ?? this.core.getModel().parameters.ids;
    this.has = new Set(ids);
    this.state = "idle";
    this.emotion = { name: "neutral", weight: new Smooth(0), target: 0, since: 0, hold: 8 };
    this.pose = {};           // smoothed emotion face targets
    this.gazeUser = new Smooth(0);   // 1 = look straight at the viewer
    this.gazeAway = new Smooth(0);   // 1 = look up/aside (thinking)
    this.head = { x: new Smooth(), y: new Smooth(), z: new Smooth() };
    this.body = { x: new Smooth(), z: new Smooth() };
    this.nod = new Smooth(); this.brow = new Smooth(); this.shoulder = new Smooth();
    this.arm = new Smooth();
    this.phrase = { yaw: 0, tilt: 0, next: 0 };
    this.prevEnergy = 0; this.peakCool = 0; this.nodKick = 0; this.browKick = 0;
    this.time = 0;
    this.blink = { next: 2 + Math.random() * 3, t: -1, double: false, v: 1 };
    model.internalModel.on("afterMotionUpdate", () => this._apply());
  }

  setState(s) { this.state = s; }

  setEmotion(name, intensity = 1, hold = 8) {
    if (!EMOTIONS[name]) name = "neutral";
    const e = this.emotion;
    if (e.name !== name) { e.name = name; e.weight.v = Math.min(e.weight.v, 0.3); }
    e.target = name === "neutral" ? 0 : intensity;
    e.since = this.time; e.hold = hold;
  }

  get(id) { return this.core.getParameterValueById(id); }
  set(id, v) { if (this.has.has(id)) this.core.setParameterValueById(id, v); }
  mix(id, target, w) { if (this.has.has(id)) this.set(id, this.get(id) * (1 - w) + target * w); }
  add(id, d) { if (this.has.has(id)) this.set(id, this.get(id) + d); }

  update(dt) {
    this.time += dt;
    const sp = this.speaker, t = this.time;
    const speaking = sp.speaking;
    const state = speaking ? "speaking" : this.state;

    // --- emotion envelope: fade in, hold, fade back to neutral
    const e = this.emotion;
    if (e.target > 0 && t - e.since > e.hold) e.target = 0;
    e.weight.to(e.target, dt, e.target > e.weight.v ? 0.18 : 0.6);
    const pose = EMOTIONS[e.name] || {};
    this.cur = { pose, w: e.weight.v };

    // --- gaze mode
    const lookUser = state === "speaking" || state === "listening" ? 1 : 0;
    this.gazeUser.to(lookUser, dt, 0.35);
    this.gazeAway.to(state === "thinking" || pose._gazeAway ? 1 : 0, dt, 0.4);

    // --- speech rhythm: syllable peaks -> nods + brow raises; new head target every phrase chunk
    const en = speaking ? sp.energy : 0;
    this.peakCool -= dt;
    if (speaking && en > 0.55 && this.prevEnergy <= 0.55 && this.peakCool <= 0) {
      this.nodKick = 0.6 + Math.random() * 0.6;
      if (Math.random() < 0.35) this.browKick = 0.5 + Math.random() * 0.5;
      this.peakCool = 0.22;
    }
    this.prevEnergy = en;
    this.nodKick *= Math.exp(-dt / 0.12);
    this.browKick *= Math.exp(-dt / 0.25);
    if (speaking && t > this.phrase.next) {
      this.phrase.yaw = (Math.random() - 0.5) * 12;
      this.phrase.tilt = (Math.random() - 0.5) * 10;
      this.phrase.next = t + 0.9 + Math.random() * 1.4;
    } else if (!speaking) { this.phrase.yaw *= 0.98; this.phrase.tilt *= 0.98; }

    // blink (2-6 s, sometimes double, slower when tender/sad) - works on top of any emotion
    const b = this.blink;
    b.next -= dt;
    if (b.t < 0 && b.next <= 0) { b.t = 0; b.double = Math.random() < 0.2; }
    if (b.t >= 0) {
      b.t += dt;
      const d = e.name === "tender" || e.name === "sad" ? 0.24 : 0.16;
      b.v = 1 - Math.sin(Math.PI * Math.min(1, b.t / d));
      if (b.t >= d) {
        b.v = 1;
        if (b.double) { b.double = false; b.t = -1; b.next = 0.12; }
        else { b.t = -1; b.next = 2 + Math.random() * 4; }
      }
    }

    const bounce = pose._bounce ?? 1;
    this.head.x.to(this.phrase.yaw + (pose._yaw ?? 0) * e.weight.v, dt, 0.35);
    this.head.y.to(-this.nodKick * 6 * bounce + (pose._pitch ?? 0) * e.weight.v + en * 2, dt, 0.08);
    this.head.z.to(this.phrase.tilt + (pose._tilt ?? 0) * e.weight.v, dt, 0.4);
    this.body.x.to(this.head.x.v * 0.35 + noise(t * 0.4, 3) * 2, dt, 0.5);
    this.body.z.to(this.head.z.v * 0.4, dt, 0.5);
    this.brow.to(this.browKick * 0.6 + en * 0.15, dt, 0.08);
    this.shoulder.to((pose._lift ?? 0) * e.weight.v + this.nodKick * 0.15 * bounce, dt, 0.15);
    this.arm.to(speaking ? Math.sin(t * 1.7) * 2 + this.nodKick * 2 * bounce : 0, dt, 0.4);
  }

  _apply() {
    const g = this.gazeUser.v, away = this.gazeAway.v, w = this.cur?.w ?? 0, pose = this.cur?.pose ?? {};
    // looking at the viewer: pull the idle motion's head/eye wander toward the front
    const front = Math.max(g, away) * 0.8;
    for (const id of ["ParamAngleX", "ParamAngleY", "ParamAngleZ", "ParamEyeBallX", "ParamEyeBallY", "ParamBodyAngleX"]) {
      this.mix(id, 0, front);
    }
    if (away > 0.01) {
      this.add("ParamEyeBallX", 0.6 * away); this.add("ParamEyeBallY", 0.7 * away);
    }
    if (pose._gazeDown) this.add("ParamEyeBallY", -pose._gazeDown * w);

    this.add("ParamAngleX", this.head.x.v);
    this.add("ParamAngleY", this.head.y.v);
    this.add("ParamAngleZ", this.head.z.v);
    this.add("ParamBodyAngleX", this.body.x.v);
    this.add("ParamBodyAngleZ", this.body.z.v);
    this.add("ParamBrowLY", this.brow.v); this.add("ParamBrowRY", this.brow.v);
    this.add("ParamShoulder", this.shoulder.v);
    this.add("ParamArmLA", this.arm.v); this.add("ParamArmRA", -this.arm.v * 0.8);

    // neutral face underneath (the idle motions open the mouth now and then), then the emotion on top
    for (const [id, v] of Object.entries(EMOTIONS.neutral)) {
      const k = id.startsWith("ParamMouth") && this.speaker.speaking ? 0.4 : 1;
      this.mix(id, v, (1 - w) * k * 0.85);
    }
    // emotion face (absolute targets, weighted); mouth params are softened while talking so visemes read well
    for (const [id, v] of Object.entries(pose)) {
      if (id.startsWith("_")) continue;
      const k = id.startsWith("ParamMouth") && this.speaker.speaking ? 0.4 : 1;
      this.mix(id, v, w * k);
    }
    // eyes: emotion openness x our blink (overrides the motion's own eye curves)
    let open = 1 + ((pose._eyeOpen ?? 1) - 1) * w;
    // beaming: closed, smiling eyes for the first moments of a happy emotion, easing back open
    const since = this.time - this.emotion.since;
    if (pose._beam && since < pose._beam + 0.4) {
      const k = since < pose._beam ? Math.min(1, since / 0.15) : 1 - (since - pose._beam) / 0.4;
      open = open * (1 - k);
      this.mix("ParamEyeLSmile", 1, k); this.mix("ParamEyeRSmile", 1, k);
    }
    const bv = this.blink.v;
    this.set("ParamEyeLOpen", open * bv);
    this.set("ParamEyeROpen", open * bv);
  }

  // eyes opening limit when the emotion squints (keeps blinks working on top)
}
