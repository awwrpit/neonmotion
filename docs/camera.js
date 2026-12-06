import {H, W} from "./ink.js";

const diff = (a, b) => [a.x - b.x, a.y - b.y, a.z - b.z];
const size = (vector) => Math.hypot(...vector);
const distance = (a, b) => size(diff(a, b));
const mean = (a, b) => ({x: (a.x + b.x) / 2, y: (a.y + b.y) / 2});
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

function extended(points, tip) {
  const base = points[tip - 3], joint = points[tip - 2], end = points[tip];
  const a = diff(joint, base), b = diff(end, joint);
  return dot(a, b) > .5 * size(a) * size(b)
    && distance(points[0], end) > 1.13 * distance(points[0], joint);
}

function thumbRaised(p, palm) {
  const a = diff(p[3], p[2]), b = diff(p[4], p[3]);
  return dot(a, b) > .5 * size(a) * size(b)
    && distance(p[4], p[5]) > .53 * palm
    && distance(p[4], p[17]) > distance(p[3], p[17]) + .06 * palm;
}

export function recognize(p, previous) {
  const palm = Math.max(distance(p[0], p[9]), distance(p[5], p[17]), .001);
  if (distance(p[4], p[8]) < palm * (previous ? .46 : .34)) return {...p[8], gesture: "draw", count: 0, color: 0};
  const [index, middle, ring, pinky] = [8, 12, 16, 20].map((tip) => extended(p, tip));
  const thumb = thumbRaised(p, palm);
  const count = Number(index) + Number(middle) + Number(ring) + Number(pinky) + Number(thumb);
  if (index && middle && !ring && !pinky && !thumb) return {...mean(p[8], p[12]), gesture: "erase", count, color: 0};
  if (thumb && pinky && !index && !middle && !ring) return {...p[20], gesture: "hover", count, color: 6};
  if (index && pinky && !thumb && !middle && !ring) return {...p[8], gesture: "hover", count, color: 7};
  if (index && middle && ring && pinky && thumb) return {...mean(p[0], p[9]), gesture: "burst", count, color: 5};
  return {...p[8], gesture: "hover", count, color: count};
}

const COLOR_HOLD_MS = 1000;
const HOLD_RADIUS = 32;

export class ColorHold {
  reset() {
    this.state = null;
  }

  update(brushes, timestamp) {
    const visible = [...brushes].filter(([, brush]) => brush.count > 0);
    const alias = visible.find(([, brush]) => brush.color > 5);
    const total = visible.reduce((sum, [, brush]) => sum + brush.count, 0);
    const pair = !alias && visible.length === 2 && (total === 6 || total === 7);
    const single = alias || visible.find(([id, brush]) => brush.color > 0
      && this.state?.key === `${id}/${brush.color}`)
      || visible.find(([, brush]) => brush.color > 0);
    const count = pair ? total : single?.[1].color || 0;
    if (!count) {
      this.reset();
      return {selected: 0, pending: 0, muted: []};
    }

    const used = pair ? visible : [single];
    const centers = used.map(([, brush]) => brush.center);
    const key = `${used.map(([id, brush]) => pair ? `${id}:${brush.count}` : id).join("+")}/${count}`;
    let state = this.state;
    const changed = state?.key !== key;
    const gap = state && timestamp - state.last > 270;
    const moving = state && !state.fired && centers.some((center, i) => {
      const anchor = state.centers[i];
      return !anchor || Math.hypot(center.x - anchor.x, center.y - anchor.y) > HOLD_RADIUS;
    });
    if (changed || gap || moving) {
      state = this.state = {key, centers, started: timestamp, fired: false};
    }
    state.last = timestamp;
    const selected = !state.fired && timestamp - state.started >= COLOR_HOLD_MS ? count : 0;
    if (selected) state.fired = true;
    return {selected, pending: state.fired ? 0 : count, muted: pair ? used.map(([id]) => id) : []};
  }
}

export function cameraFit(sourceWidth, sourceHeight, width = W, height = H) {
  const scale = Math.min(width / sourceWidth, height / sourceHeight);
  const w = sourceWidth * scale, h = sourceHeight * scale;
  return {x: (width - w) / 2, y: (height - h) / 2, w, h};
}

export function drawCamera(ctx, video, w = W, h = H) {
  if (!video.videoWidth || video.readyState < 2) return;
  const bounds = cameraFit(video.videoWidth, video.videoHeight, w, h);
  ctx.fillStyle = "#0e0d17";
  ctx.fillRect(0, 0, w, h);
  ctx.save();
  ctx.translate(w, 0);
  ctx.scale(-1, 1);
  ctx.drawImage(video, bounds.x, bounds.y, bounds.w, bounds.h);
  ctx.restore();
}

const trackerOptions = {
  baseOptions: {modelAssetPath: new URL("./vision/hand_landmarker.task", import.meta.url).href},
  runningMode: "VIDEO",
  numHands: 2,
  minHandDetectionConfidence: .45,
  minHandPresenceConfidence: .48,
  minTrackingConfidence: .5,
};

export class Hands {
  static async create() {
    const {FilesetResolver, HandLandmarker} = await import("./vision/vision_bundle.mjs");
    const assets = new URL("./vision/wasm", import.meta.url).href;
    const detector = await HandLandmarker.createFromOptions(await FilesetResolver.forVisionTasks(assets), trackerOptions);
    return new Hands(detector);
  }

  constructor(detector) {
    this.detector = detector;
    this.frame = document.createElement("canvas");
    this.ctx = this.frame.getContext("2d", {alpha: false});
    this.reset();
  }

  reset() {
    this.lastFrame = -1;
    this.slots = [null, null];
  }

  close() {
    this.detector.close();
  }

  read(video, timestamp, frameToken = video.currentTime) {
    const {videoWidth: width, videoHeight: height} = video;
    if (!width || video.readyState < 2 || frameToken === this.lastFrame) return null;
    this.lastFrame = frameToken;
    let input = video;
    if (Math.max(width, height) > 640) {
      const scale = 576 / Math.max(width, height);
      const w = Math.round(width * scale), h = Math.round(height * scale);
      if (this.frame.width !== w || this.frame.height !== h) {
        this.frame.width = w;
        this.frame.height = h;
      }
      this.ctx.drawImage(video, 0, 0, w, h);
      input = this.frame;
    }
    const result = this.detector.detectForVideo(input, timestamp);
    return this.getBrushes(result, timestamp, cameraFit(width, height));
  }

  getBrushes(result, t, bounds) {
    const detections = result.landmarks.map((landmarks, i) => {
      const points = landmarks.map(({x, y, z}) => ({
        x: bounds.x + (1 - x) * bounds.w, y: bounds.y + y * bounds.h, z: z * bounds.w,
      }));
      const center = mean(mean(points[0], points[5]), mean(points[9], points[17]));
      const label = result.handedness[i]?.[0]?.categoryName;
      return {points, center, label};
    });
    const cost = (slots) => detections.reduce((sum, {center, label}, i) => {
      const slot = slots[i], previous = this.slots[slot];
      if (!previous || t - previous.t > 350) return sum + 150 + (label && label !== ["Left", "Right"][slot] ? 55 : 0);
      return sum + Math.min(330, Math.hypot(center.x - previous.center.x, center.y - previous.center.y))
        + (label === previous.label ? 0 : 62);
    }, 0);
    const order = cost([0, 1]) <= cost([1, 0]) ? [0, 1] : [1, 0];
    const brushes = new Map();
    detections.forEach(({points, center, label}, i) => {
      const slot = order[i], previous = this.slots[slot];
      const pinched = previous?.pinched && t - previous.t < 140
        && Math.hypot(center.x - previous.center.x, center.y - previous.center.y) < 155;
      const brush = recognize(points, pinched);
      brush.x = Math.max(0, Math.min(brush.x, W - 1));
      brush.y = Math.max(0, Math.min(brush.y, H - 1));
      brushes.set(`hand-${slot}`, {...brush, center});
      this.slots[slot] = {center, label, t, pinched: brush.gesture === "draw"};
    });
    return brushes;
  }
}
