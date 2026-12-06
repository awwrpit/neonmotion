"""Time-based neon ribbons and particles, rendered into an OpenCV BGR frame."""

from collections import deque
from dataclasses import dataclass
import math

import cv2
import numpy as np

WIDTH, HEIGHT = 960, 540
FPS = 30
MAX_POINTS = 1400
MAX_PARTICLES = 280
PALETTES = {
    "Rainbow": None,
    "Magenta": 152,
    "Cyan": 93,
    "Lime": 47,
    "Amber": 24,
    "Violet": 131,
    "Coral": 7,
}

hsv = np.empty((1, 180, 3), np.uint8)
hsv[0, :, 0] = np.arange(180)
hsv[0, :, 1:] = 255
COLORS = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0].astype(np.float32)
CORE_COLORS = COLORS * 0.48 + 255 * 0.52


@dataclass
class Settings:
    glow: float = 1.05
    persistence: float = 3.0
    amplitude: float = 6.0
    frequency: float = 1.65
    smoothing: float = 0.54
    particles: float = 0.56
    palette: str = "Rainbow"


@dataclass
class Brush:
    point: tuple[float, float]
    gesture: str = "HOVER"


@dataclass
class Stroke:
    points: list
    seed: float


@dataclass
class Particle:
    point: complex
    velocity: complex
    born: float
    lifetime: float
    hue: int
    size: int


def pixel(point):
    return tuple(np.asarray(point).round().astype(int))


def animated_points(data, seed, now, settings):
    positions = data[:, :2]
    age = now - data[:, 2]
    tangent = positions[np.minimum(np.arange(len(data)) + 1, len(data) - 1)]
    tangent -= positions[np.maximum(np.arange(len(data)) - 1, 0)]
    normal = np.column_stack((-tangent[:, 1], tangent[:, 0]))
    normal /= np.maximum(1, np.linalg.norm(normal, axis=1))[:, None]
    distance = data[:, 4]
    phase = math.tau * settings.frequency * now
    ripple = np.sin(distance * 0.054 - phase + seed)
    ripple += 0.40 * np.sin(distance * 0.108 + phase * 0.69 + seed + 0.9)
    ripple *= (0.74 + 0.26 * np.sin(distance * 0.018 + seed))
    offset = settings.amplitude * ripple * np.clip(age * 7, 0, 1)
    return positions + normal * offset[:, None]


def smooth_curve(points):
    """Sample each Catmull–Rom span twice while preserving the recorded knots."""
    if len(points) < 3:
        return points
    padded = np.vstack((points[0], points, points[-1]))
    midpoints = (
        -padded[:-3] + 9 * padded[1:-2] + 9 * padded[2:-1] - padded[3:]
    ) / 16
    curve = np.empty((len(points) * 2 - 1, 2), dtype=points.dtype)
    curve[::2], curve[1::2] = points, midpoints
    return curve


class NeonScene:
    def __init__(self, settings=None):
        self.settings = settings or Settings()
        self.rng = np.random.default_rng(12)
        self.ink = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
        self.core = np.zeros_like(self.ink)
        self.clear()

    def clear(self):
        self.strokes = deque()
        self.active = {}
        self.previous = {}
        self.stable = {}
        self.sparks = deque(maxlen=MAX_PARTICLES)

    def color(self, slot, now, distance=0):
        base = PALETTES[self.settings.palette]
        secondary = slot in ("R", "D2")
        if base is None:
            if slot in ("D1", "D2"):
                # The demo opens on the reel's magenta/cyan pairing.
                sweep = max(0.0, now - 1.35) * 40
                return int((89 if secondary else 151) + sweep + distance * 0.22) % 180
            return int(now * 44 + (92 if secondary else 151) + distance * 0.17) % 180
        return int(base + (8 if secondary else -4) + 5 * math.sin(now * 3 + distance / 42)) % 180

    def draw(self, slot, position, now):
        stroke = self.active.get(slot)
        if stroke is None or np.linalg.norm(position - stroke.points[-1][:2]) > 135:
            hue = self.color(slot, now)
            stroke = Stroke([(float(position[0]), float(position[1]), now, hue, 0.0)], hue * 0.08)
            self.strokes.append(stroke)
            self.active[slot] = stroke
            self.burst(position, hue, now, 0.10)
            return
        previous = stroke.points[-1]
        travel = position - previous[:2]
        length = float(np.linalg.norm(travel))
        if length < 2.2:
            stroke.points[-1] = previous[:2] + (now,) + previous[3:]
            return
        steps = math.ceil(length / 9.0)
        for step in range(1, steps + 1):
            fraction = step / steps
            point_time = previous[2] + (now - previous[2]) * fraction
            travelled = previous[4] + length * fraction
            x, y = previous[:2] + travel * fraction
            stroke.points.append((float(x), float(y), point_time, self.color(slot, point_time, travelled), travelled))

    def burst(self, position, hue, now, strength=1.0):
        count = round(48 * self.settings.particles * strength)
        angles = self.rng.uniform(0, math.tau, count)
        speeds = self.rng.uniform(26, 170, count) * (0.65 + 0.35 * strength)
        center = complex(*position)
        for i in range(count):
            velocity = complex(math.cos(angles[i]), math.sin(angles[i])) * speeds[i]
            self.sparks.append(Particle(
                center, velocity, now, float(self.rng.uniform(0.35, 1.14)),
                (hue + int(self.rng.integers(-11, 12))) % 180, int(self.rng.integers(1, 3)),
            ))

    def erase(self, start, end, now, radius=34):
        if np.linalg.norm(end - start) > 140:
            start = end
        direction = end - start
        length_sq = max(1.0, float(direction @ direction))
        kept = deque()
        for stroke in self.strokes:
            data = np.asarray(stroke.points)
            positions = animated_points(data, stroke.seed, now, self.settings)
            along = np.clip((positions - start) @ direction / length_sq, 0, 1)
            delta = positions - (start + along[:, None] * direction)
            hit = np.einsum("ij,ij->i", delta, delta) <= radius ** 2
            if not np.any(hit):
                kept.append(stroke)
                continue
            starts = np.flatnonzero(~hit & np.r_[True, hit[:-1]])
            ends = np.flatnonzero(~hit & np.r_[hit[1:], True]) + 1
            tail = None
            for first, last in zip(starts, ends):
                piece = Stroke(stroke.points[first:last], stroke.seed)
                kept.append(piece)
                if last == len(hit):
                    tail = piece
            for slot, active in list(self.active.items()):
                if active is stroke:
                    self.active.pop(slot)
                    if tail is not None:
                        self.active[slot] = tail
        self.strokes = kept

    def advance(self, brushes, now):
        erasers = []
        for slot in self.previous.keys() - brushes.keys():
            self.active.pop(slot, None)
            self.stable.pop(slot, None)
        for slot, brush in brushes.items():
            old = self.previous.get(slot)
            raw = np.asarray(brush.point, dtype=np.float64)
            if old is None or np.linalg.norm(raw - old.point) > 145:
                position = raw
            else:
                dt = max(1 / 120, now - old.time)
                tau = self.settings.smoothing * 0.119
                alpha = -math.expm1(-dt / max(0.001, tau))
                position = old.point + alpha * (raw - old.point)

            gesture = brush.gesture
            # Require a short hold before acting on destructive or one-shot gestures.
            last_gesture, since = self.stable.get(slot, ("HOVER", now))
            if last_gesture != gesture:
                since = now
            self.stable[slot] = (gesture, since)
            if gesture in ("ERASE", "BURST") and not slot.startswith(("D", "M")) and now - since < 0.06:
                gesture = "HOVER"

            if gesture == "DRAW":
                self.draw(slot, position, now)
            else:
                self.active.pop(slot, None)
            if gesture == "ERASE":
                start = old.point if old is not None and old.gesture == "ERASE" else position
                erasers.append((start, position))
            if gesture == "BURST" and (old is None or old.gesture != "BURST"):
                self.burst(position, self.color(slot, now), now)
            self.previous[slot] = BrushState(position, gesture, now)
        for start, end in erasers:
            self.erase(start, end, now)

        live = [particle for particle in self.sparks if now - particle.born < particle.lifetime]
        self.sparks = deque(live, maxlen=MAX_PARTICLES)

    def prune(self, now):
        cutoff = now - self.settings.persistence
        self.strokes = deque(stroke for stroke in self.strokes if stroke.points[-1][2] >= cutoff)
        self.active = {slot: stroke for slot, stroke in self.active.items() if stroke.points[-1][2] >= cutoff}
        spare = MAX_POINTS
        for stroke in reversed(self.strokes):
            first = next((i for i, point in enumerate(stroke.points) if point[2] >= cutoff), len(stroke.points))
            first = max(first, len(stroke.points) - max(0, spare))
            if first:
                del stroke.points[:first]
            spare -= len(stroke.points)
        self.strokes = deque(stroke for stroke in self.strokes if stroke.points)
        self.active = {slot: stroke for slot, stroke in self.active.items() if stroke.points}

    def render(self, background, now):
        self.prune(now)
        self.ink.fill(0)
        self.core.fill(0)
        for stroke in self.strokes:
            data = np.asarray(stroke.points)
            age = np.maximum(0, now - data[:, 2])
            light = np.clip(1 - age / self.settings.persistence, 0, 1) ** 0.92
            light *= 0.91 + 0.09 * np.sin(data[:, 4] * 0.048 - now * 7 + stroke.seed)
            hue = data[:, 3].astype(int)
            points = animated_points(data, stroke.seed, now, self.settings)
            curve = (smooth_curve(points) * 16).round().astype(int)
            halo_colors = (COLORS[hue] * light[:, None]).astype(int).tolist()
            core_colors = (CORE_COLORS[hue] * light[:, None]).astype(int).tolist()
            if len(points) == 1:
                cv2.circle(self.ink, tuple(curve[0]), 34, halo_colors[0], -1, cv2.LINE_AA, 4)
                cv2.circle(self.core, tuple(curve[0]), 22, core_colors[0], -1, cv2.LINE_AA, 4)
            for i, (start, end) in enumerate(zip(curve[:-1], curve[1:])):
                color_index = min(len(points) - 1, (i + 1) // 2) if len(points) > 2 else i
                cv2.line(self.ink, tuple(start), tuple(end), halo_colors[color_index], 5, cv2.LINE_AA, 4)
                cv2.line(self.core, tuple(start), tuple(end), core_colors[color_index], 1, cv2.LINE_AA, 4)

        for spark in self.sparks:
            age = max(0.0, now - spark.born)
            strength = max(0.0, 1 - age / spark.lifetime)
            drag = -math.expm1(-2.1 * age) / 2.1
            position = spark.point + spark.velocity * drag + complex(0, 44 * age ** 2)
            center = (round(position.real), round(position.imag))
            color = (COLORS[spark.hue] * strength).astype(int).tolist()
            core = (CORE_COLORS[spark.hue] * strength).astype(int).tolist()
            cv2.circle(self.ink, center, spark.size + 1, color, -1, cv2.LINE_AA)
            cv2.circle(self.core, center, spark.size, core, -1, cv2.LINE_AA)

        frame = background.copy()
        if self.settings.glow > 0:
            half = cv2.resize(self.ink, (WIDTH // 2, HEIGHT // 2), interpolation=cv2.INTER_AREA)
            quarter = cv2.resize(half, (WIDTH // 4, HEIGHT // 4), interpolation=cv2.INTER_AREA)
            near = cv2.GaussianBlur(half, (0, 0), 2.4)
            far = cv2.GaussianBlur(quarter, (0, 0), 4.5)
            frame = cv2.addWeighted(frame, 1, cv2.resize(far, (WIDTH, HEIGHT)), self.settings.glow * 2.05, 0)
            frame = cv2.addWeighted(frame, 1, cv2.resize(near, (WIDTH, HEIGHT)), self.settings.glow * 0.85, 0)
            frame = cv2.addWeighted(frame, 1, self.ink, self.settings.glow * 0.23, 0)
        return cv2.add(frame, self.core)

    def cursors(self, frame, now):
        """Tracking UI is composed separately from exported pixels."""
        for slot, state in self.previous.items():
            if now - state.time > 0.2:
                continue
            center = pixel(state.point)
            if state.gesture == "ERASE":
                cv2.circle(frame, center, 34, (192, 143, 241), 1, cv2.LINE_AA)
                cv2.circle(frame, center, 3, (253, 219, 255), 1, cv2.LINE_AA)
            elif state.gesture == "DRAW":
                color = CORE_COLORS[self.color(slot, now)].astype(int).tolist()
                cv2.circle(frame, center, 6, color, 1, cv2.LINE_AA)
                cv2.circle(frame, center, 2, (255, 255, 255), -1, cv2.LINE_AA)
            else:
                cv2.circle(frame, center, 5, (188, 209, 218), 1, cv2.LINE_AA)
        return frame


@dataclass
class BrushState:
    point: np.ndarray
    gesture: str
    time: float


def demo_background():
    yy, xx = np.mgrid[:HEIGHT, :WIDTH].astype(np.float32)
    halo = np.exp(-(((xx - 480) / 345) ** 2 + ((yy - 246) / 185) ** 2))
    left = np.exp(-(((xx - 254) / 174) ** 2 + ((yy - 245) / 156) ** 2))
    right = np.exp(-(((xx - 710) / 168) ** 2 + ((yy - 220) / 151) ** 2))
    base = np.stack((24 + 11 * halo + 9 * right, 12 + 5 * halo + 4 * right, 17 + 9 * halo + 11 * left), axis=-1)
    frame = base.astype(np.uint8)
    for x in range(30, WIDTH, 30):
        for y in range(30, HEIGHT, 30):
            cv2.circle(frame, (x, y), 1, (42, 30, 43), -1)
    for radius in (82, 141, 201):
        cv2.circle(frame, (480, 264), radius, (48, 31, 48), 1, cv2.LINE_AA)
    cv2.line(frame, (73, 264), (887, 264), (46, 33, 47), 1, cv2.LINE_AA)
    cv2.line(frame, (480, 52), (480, 476), (46, 33, 47), 1, cv2.LINE_AA)
    for corner_x, corner_y, dx, dy in ((38, 38, 1, 1), (922, 38, -1, 1), (38, 502, 1, -1), (922, 502, -1, -1)):
        cv2.line(frame, (corner_x, corner_y), (corner_x + dx * 21, corner_y), (82, 66, 87), 1, cv2.LINE_AA)
        cv2.line(frame, (corner_x, corner_y), (corner_x, corner_y + dy * 21), (82, 66, 87), 1, cv2.LINE_AA)
    return frame


def demo_brushes(now):
    """Two virtual fingertips cycle through orbits, a figure eight, and bloom."""
    phase = now % 21.0
    orbit = math.tau * now / 2.55
    blend = max(0.0, min(1.0, (phase - 4.1) / 1.7, (20.2 - phase) / 1.7))
    blend = blend * blend * (3 - 2 * blend)
    result = {}
    for slot, side, offset in (("D1", -1, 0.0), ("D2", 1, math.pi)):
        angle = orbit + offset
        orbit_x = 480 + side * 139 + 120 * math.cos(angle)
        orbit_y = 257 + 108 * math.sin(angle) + 13 * math.sin(angle * 2)
        ribbon_x = 480 + 278 * math.cos(angle)
        ribbon_y = 256 + 132 * math.sin(angle * 2 + side * 0.56) + side * 34 * math.sin(angle)
        x = orbit_x * (1 - blend) + ribbon_x * blend
        y = orbit_y * (1 - blend) + ribbon_y * blend
        gesture = "DRAW"
        if 10.9 < phase < 11.15 or (17.0 < phase < 17.26 and side > 0):
            gesture = "BURST"
        elif 7.4 < phase < 8.28 or 11.15 <= phase < 11.55:
            gesture = "HOVER"
        result[slot] = Brush((x, y), gesture)
    return result
