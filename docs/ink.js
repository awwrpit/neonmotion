export const W = 960;
export const H = 540;
export const TAU = 2 * Math.PI;
export const palettes = {
  Magenta: 304, Cyan: 186, Lime: 94, Amber: 48, Violet: 262, Coral: 14, Rainbow: null,
};
export const fingerColors = Object.keys(palettes);

function plate() {
  const image = Object.assign(document.createElement("canvas"), {width: W, height: H});
  const ctx = image.getContext("2d");
  const halo = ctx.createRadialGradient(475, 248, 20, 475, 248, 525);
  halo.addColorStop(0, "#26162e");
  halo.addColorStop(.66, "#151123");
  halo.addColorStop(1, "#0c0b16");
  ctx.fillStyle = halo;
  ctx.fillRect(0, 0, W, H);
  ctx.fillStyle = "#56405666";
  for (let y = 30; y < H; y += 30) {
    for (let x = 30; x < W; x += 30) ctx.fillRect(x, y, 2, 2);
  }
  ctx.strokeStyle = "#63496955";
  ctx.beginPath();
  ctx.moveTo(74, 265); ctx.lineTo(886, 265);
  ctx.moveTo(480, 55); ctx.lineTo(480, 485);
  for (const r of [82, 141, 201]) {
    ctx.moveTo(480 + r, 265);
    ctx.arc(480, 265, r, 0, TAU);
  }
  ctx.stroke();
  ctx.strokeStyle = "#9c7aab77";
  ctx.beginPath();
  for (const [x, y, sx, sy] of [[36,36,1,1], [924,36,-1,1], [36,504,1,-1], [924,504,-1,-1]]) {
    ctx.moveTo(x, y + sy * 20);
    ctx.lineTo(x, y);
    ctx.lineTo(x + sx * 20, y);
  }
  ctx.stroke();
  return image;
}

export class Ink {
  constructor(canvas, settings) {
    this.settings = settings;
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.glow = Object.assign(document.createElement("canvas"), {width: W / 4, height: H / 4});
    this.bloom = this.glow.getContext("2d");
    this.bloom.scale(.25, .25);
    this.bloom.lineJoin = this.bloom.lineCap = "round";
    this.resize(1);
    this.plate = plate();
    this.phase = 0;
    this.clear();
  }

  resize(scale) {
    this.canvas.width = Math.round(W * scale);
    this.canvas.height = Math.round(H * scale);
    this.ctx.setTransform(this.canvas.width / W, 0, 0, this.canvas.height / H, 0, 0);
    this.ctx.lineJoin = this.ctx.lineCap = "round";
  }

  clear() {
    this.strokes = [];
    this.brushes = new Map();
    this.sparks = [];
  }

  hue(id, time, distance = 0) {
    const base = palettes[this.settings.palette];
    const secondary = id === "hand-1" || id === "orbit-1";
    return base === null
      ? (time * 80 + (secondary ? 177 : 300) + distance * .34) % 360
      : base + (secondary ? 13 : -7) + 9 * Math.sin(time * 3 + distance / 42);
  }

  animate(point, before, after, now, phase, seed) {
    const dx = after.x - before.x, dy = after.y - before.y;
    const length = Math.max(1, Math.hypot(dx, dy));
    const wave = Math.sin(point.d * .054 - phase + seed) + .38 * Math.sin(point.d * .108 + phase * .69 + seed);
    const offset = this.settings.amplitude * wave * Math.min(1, Math.max(0, (now - point.t) * 7));
    return {x: point.x - dy * offset / length, y: point.y + dx * offset / length};
  }

  draw(id, brush, now) {
    let stroke = brush.stroke;
    let point = stroke?.points.at(-1);
    const gap = point ? Math.hypot(brush.x - point.x, brush.y - point.y) : Infinity;
    if (gap > 135) {
      const h = this.hue(id, now);
      point = {x: brush.x, y: brush.y, t: now, d: 0, h};
      stroke = {points: [point], seed: h * .045};
      this.strokes.push(stroke);
      brush.stroke = stroke;
      this.burst(id, brush, now, .12);
    } else if (gap < 2.5) {
      point.t = now;
    } else {
      const steps = Math.ceil(gap / 9);
      for (let i = 1; i <= steps; i++) {
        const f = i / steps;
        const t = point.t + (now - point.t) * f;
        const d = point.d + gap * f;
        stroke.points.push({x: point.x + (brush.x - point.x) * f, y: point.y + (brush.y - point.y) * f, t, d, h: this.hue(id, t, d)});
      }
    }
  }

  burst(id, origin, now, strength = 1) {
    const hue = this.hue(id, now);
    for (let i = 0; i < Math.round(47 * this.settings.particles * strength); i++) {
      const angle = Math.random() * TAU, speed = 35 + Math.random() * 152;
      this.sparks.push({x: origin.x, y: origin.y, dx: Math.cos(angle) * speed, dy: Math.sin(angle) * speed,
        t: now, life: .36 + Math.random() * .72, h: hue + 20 * Math.random() - 10, r: .7 + Math.random() * 1.8});
    }
    if (this.sparks.length > 280) this.sparks.splice(0, this.sparks.length - 280);
  }

  erase(start, end, now) {
    const dx = end.x - start.x, dy = end.y - start.y;
    const length = dx * dx + dy * dy;
    this.strokes = this.strokes.flatMap((stroke) => {
      const {points, seed} = stroke;
      const pieces = [];
      let hit = false, piece = [];
      for (const [i, point] of points.entries()) {
        const pos = this.animate(point, points[i - 1] || point, points[i + 1] || point, now, this.phase, seed);
        const v = length ? Math.min(1, Math.max(0, ((pos.x - start.x) * dx + (pos.y - start.y) * dy) / length)) : 0;
        if (Math.hypot(pos.x - start.x - v * dx, pos.y - start.y - v * dy) < 34) {
          hit = true;
          if (piece.length) pieces.push({points: piece, seed});
          piece = [];
        } else {
          piece.push(point);
        }
      }
      if (!hit) return [stroke];
      const tail = piece.length ? {points: piece, seed} : null;
      if (tail) pieces.push(tail);
      for (const brush of this.brushes.values()) {
        if (brush.stroke === stroke) brush.stroke = tail;
      }
      return pieces;
    });
  }

  update(inputs, now) {
    const erasers = [];
    for (const id of this.brushes.keys()) if (!inputs.has(id)) this.brushes.delete(id);
    for (const [id, input] of inputs) {
      const old = this.brushes.get(id);
      const keep = old && Math.hypot(input.x - old.x, input.y - old.y) < 150;
      const cameraBrush = id.startsWith("hand-");
      const dt = keep ? Math.max(now - old.t, .008) : 0;
      const movement = keep ? Math.hypot(input.x - old.x, input.y - old.y) : 0;
      const smoothing = this.settings.smoothing * (cameraBrush ? .056 / (1 + movement / 15) : .119);
      const alpha = keep ? 1 - Math.exp(-dt / Math.max(.001, smoothing)) : 1;
      const raw = input.gesture;
      const since = old?.raw === raw ? old.since : now;
      const gesture = id.startsWith("hand-") && (raw === "erase" || raw === "burst") && now - since < .065 ? "hover" : raw;
      const brush = {
        x: keep ? old.x + (input.x - old.x) * alpha : input.x,
        y: keep ? old.y + (input.y - old.y) * alpha : input.y,
        stroke: keep && gesture === "draw" ? old.stroke : null,
        t: now, raw, since, gesture,
      };
      this.brushes.set(id, brush);
      if (gesture === "draw") this.draw(id, brush, now);
      if (gesture === "erase") {
        const anchor = keep && old.gesture === "erase" ? old.eraseAnchor : brush;
        brush.eraseAnchor = anchor;
        if (!id.startsWith("hand-") || Math.hypot(brush.x - anchor.x, brush.y - anchor.y) >= 6) {
          erasers.push([anchor, brush]);
          brush.eraseAnchor = brush;
        }
      }
      if (gesture === "burst" && old?.gesture !== "burst") this.burst(id, brush, now);
    }
    for (const [start, end] of erasers) this.erase(start, end, now);
  }

  prune(now) {
    let allowance = 1250;
    for (let i = this.strokes.length - 1; i >= 0; i--) {
      const pts = this.strokes[i].points;
      const cutoff = pts.findIndex((point) => now - point.t < this.settings.persistence);
      pts.splice(0, cutoff < 0 ? pts.length : Math.max(cutoff, pts.length - allowance));
      allowance -= pts.length;
    }
    this.strokes = this.strokes.filter((stroke) => stroke.points.length);
    this.sparks = this.sparks.filter((spark) => now - spark.t < spark.life);
  }

  render(now, demo) {
    const elapsed = Math.min(.12, Math.max(0, now - (this.lastTime ?? now)));
    this.lastTime = now;
    this.phase = (this.phase + elapsed * TAU * this.settings.frequency) % (TAU * 100);
    this.prune(now);
    const c = this.ctx, b = this.bloom;
    c.clearRect(0, 0, W, H);
    if (demo) c.drawImage(this.plate, 0, 0);
    b.clearRect(0, 0, W, H);
    const glow = this.settings.glow;
    for (const {points, seed} of this.strokes) {
      const path = points.map((p, i) => this.animate(p, points[i - 1] || p, points[i + 1] || p, now, this.phase, seed));
      const count = points.length;
      for (let i = 0; i < Math.max(1, count - 1); i += 4) {
        const end = Math.min(i + 4, count - 1);
        const point = points[Math.round((i + end) / 2)];
        const life = Math.max(0, 1 - (now - point.t) / this.settings.persistence) ** .85;
        const light = life * (.92 + .08 * Math.sin(point.d * .06 - now * 7 + seed));
        this.line(c, path, i, end, 2.6, `hsl(${point.h} 100% 77% / ${light})`);
        if (glow) this.line(b, path, i, end, 13, `hsl(${point.h} 100% 54% / ${light * .66})`);
      }
    }
    for (const spark of this.sparks) {
      const age = now - spark.t, life = Math.max(0, 1 - age / spark.life);
      const drag = (1 - Math.exp(-2.1 * age)) / 2.1;
      const x = spark.x + drag * spark.dx, y = spark.y + drag * spark.dy + 46 * age ** 2;
      c.fillStyle = `hsl(${spark.h} 100% 78% / ${life})`;
      c.beginPath(); c.arc(x, y, spark.r, 0, TAU); c.fill();
      if (glow) {
        b.fillStyle = `hsl(${spark.h} 100% 57% / ${life * .72})`;
        b.beginPath(); b.arc(x, y, spark.r + 2, 0, TAU); b.fill();
      }
    }
    if (glow) {
      c.save();
      c.globalCompositeOperation = "lighter";
      c.globalAlpha = Math.min(.9, glow * .49);
      c.imageSmoothingQuality = "low";
      c.drawImage(this.glow, -2, -2, W + 4, H + 4);
      c.globalAlpha *= .38;
      c.drawImage(this.glow, 2, 2, W - 4, H - 4);
      c.restore();
    }
    this.cursors(c, now);
  }

  line(ctx, path, first, last, width, color) {
    ctx.beginPath();
    ctx.moveTo(path[first].x, path[first].y);
    if (first === last) ctx.lineTo(path[first].x + .2, path[first].y);
    for (let j = first + 1; j <= last; j++) {
      const from = path[j - 1], to = path[j], prev = path[j - 2] || from, next = path[j + 1] || to;
      ctx.bezierCurveTo(from.x + (to.x - prev.x) / 6, from.y + (to.y - prev.y) / 6,
        to.x - (next.x - from.x) / 6, to.y - (next.y - from.y) / 6, to.x, to.y);
    }
    ctx.lineWidth = width;
    ctx.strokeStyle = color;
    ctx.stroke();
  }

  cursors(ctx, now) {
    for (const [id, brush] of this.brushes) {
      if (now - brush.t > .2 || brush.gesture === "burst") continue;
      const erasing = brush.gesture === "erase";
      const r = erasing ? 34 : brush.gesture === "draw" ? 6 : 4;
      ctx.strokeStyle = erasing ? "#ffb8e2" : `hsl(${this.hue(id, now)} 100% 82%)`;
      ctx.lineWidth = 1.4;
      ctx.beginPath(); ctx.arc(brush.x, brush.y, r, 0, TAU); ctx.stroke();
    }
  }
}

export function orbit(now) {
  const phase = now % 21;
  let blend = Math.max(0, Math.min(1, (phase - 4.1) / 1.7, (20.2 - phase) / 1.7));
  blend *= blend * (3 - 2 * blend);
  return new Map([0, 1].map((i) => {
    const angle = TAU * now / 2.55 + i * Math.PI, side = i ? 1 : -1;
    const x = (480 + side * 139 + 120 * Math.cos(angle)) * (1 - blend) + (480 + 278 * Math.cos(angle)) * blend;
    const y = (257 + 108 * Math.sin(angle) + 13 * Math.sin(2 * angle)) * (1 - blend)
      + (256 + 132 * Math.sin(2 * angle + side * .56) + side * 34 * Math.sin(angle)) * blend;
    const gesture = phase > 10.9 && phase < 11.22 ? "burst" : phase > 7.4 && phase < 8.25 ? "hover" : "draw";
    return [`orbit-${i}`, {x, y, gesture}];
  }));
}
