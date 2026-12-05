// Live2D avatar via pixi.js v6 + pixi-live2d-display (Cubism 4/5 core), loaded as globals.
import { Performer } from "./performer.js";
const PIXI = window.PIXI;
const { Live2DModel } = PIXI.live2d;

// viseme -> parameters, per mouth rig
const RIGS = {
  vowels: { // models with ParamA/I/U/E/O (e.g. Mao)
    apply(core, w) {
      core.setParameterValueById("ParamA", w.aa);
      core.setParameterValueById("ParamI", w.ih);
      core.setParameterValueById("ParamU", w.ou);
      core.setParameterValueById("ParamE", w.ee);
      core.setParameterValueById("ParamO", w.oh);
    },
  },
  openForm: { // classic ParamMouthOpenY + ParamMouthForm
    apply(core, w) {
      const open = Math.min(1, w.aa * 1.0 + w.oh * 0.8 + w.ee * 0.55 + w.ou * 0.45 + w.ih * 0.3);
      const sum = w.aa + w.ih + w.ou + w.ee + w.oh + 1e-4;
      const form = (w.ih * 0.7 + w.ee * 0.6 - w.ou * 0.8 - w.oh * 0.4) / sum;
      // speech on top of the emotion's mouth: the more the mouth is moving, the more the visemes win
      const s = Math.min(1, open * 2.5);
      const baseOpen = core.getParameterValueById("ParamMouthOpenY");
      const baseForm = core.getParameterValueById("ParamMouthForm");
      core.setParameterValueById("ParamMouthOpenY", Math.max(baseOpen * (1 - s), open));
      core.setParameterValueById("ParamMouthForm", baseForm * (1 - 0.6 * s) + Math.max(-1, Math.min(1, form)) * 0.6 * s);
    },
  },
};

export class Live2DAvatar {
  constructor(canvas, speaker) {
    this.canvas = canvas;
    this.speaker = speaker;
    this.app = new PIXI.Application({
      view: canvas, backgroundAlpha: 0, antialias: true, autoStart: false,
      resolution: window.devicePixelRatio, autoDensity: true,
    });
    this.app.ticker.stop();
  }

  async load(url) {
    if (this.model) { this.app.stage.removeChild(this.model); this.model.destroy(); }
    const model = await Live2DModel.from(url, { autoInteract: false, autoUpdate: false });
    this.model = model;
    this.app.stage.addChild(model);
    const core = model.internalModel.coreModel;
    const ids = new Set(core._parameterIds ?? core.getModel?.().parameters.ids ?? []);
    this.rig = ids.has("ParamA") ? RIGS.vowels : RIGS.openForm;
    this.expressions = (model.internalModel.settings.expressions || []).map(e => e.Name ?? e.name);
    model.internalModel.on("beforeModelUpdate", () => this.rig.apply(core, this.speaker.weights));
    this.performer = new Performer(model, this.speaker);
    this.resize();
    return model;
  }

  resize() {
    const r = this.canvas.parentElement.getBoundingClientRect();
    this.app.renderer.resize(r.width, r.height);
    const m = this.model; if (!m) return;
    // frame upper body: scale so the model is ~1.9x the panel height, anchored at the top
    m.scale.set(1);
    m.anchor.set(0.5, 0);
    const s = (r.height * 1.75) / m.height;
    m.scale.set(s);
    m.x = r.width / 2 + (this.offsetX || 0) * s;
    m.y = -r.height * 0.06;
  }

  setMouse(px, py) { this.model?.focus(px, py); }

  setExpression(name) { if (name) this.model?.expression(name); else this.model?.internalModel.motionManager.expressionManager?.resetExpression(); }

  tap() { this.model?.motion("TapBody"); }

  setState(s) { this.performer?.setState(s); }
  setEmotion(name, intensity = 1) { this.performer?.setEmotion(name || "neutral", intensity); }

  update(dt) {
    if (!this.model) return;
    this.performer?.update(dt);
    this.model.update(dt * 1000);
    this.app.render();
  }
}
