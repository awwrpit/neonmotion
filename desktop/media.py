"""Webcam capture, two-hand landmark gestures, and local video export."""

from dataclasses import dataclass
import os
from pathlib import Path
from tempfile import mkstemp
from threading import Event, Lock, Thread
from time import monotonic

import cv2
import numpy as np

from effects import Brush, FPS, HEIGHT, WIDTH

MODEL = Path(__file__).resolve().parent.parent / "docs" / "vision" / "hand_landmarker.task"


def distance(a, b):
    return float(np.linalg.norm(a - b))


def extended(points, tip):
    wrist = points[0]
    base, joint, end = points[tip - 3], points[tip - 2], points[tip]
    first, second = joint - base, end - joint
    straight = float(first @ second) > 0.50 * distance(first, 0) * distance(second, 0)
    return straight and distance(end, wrist) > distance(joint, wrist) * 1.13


def interpret(points, pinched):
    palm = max(distance(points[0], points[9]), distance(points[5], points[17]), 0.001)
    gap = distance(points[4], points[8]) / palm
    index, middle, ring, pinky = (extended(points, tip) for tip in (8, 12, 16, 20))
    if gap < (0.46 if pinched else 0.34):
        return "DRAW", points[8]
    if index and middle and not ring and not pinky:
        return "ERASE", (points[8] + points[12]) / 2
    if index and middle and ring and pinky:
        return "BURST", (points[0] + points[9]) / 2
    return "HOVER", points[8]


@dataclass
class Hand:
    center: np.ndarray
    label: str
    seen: float
    pinched: bool


class HandTracker:
    def __init__(self):
        import mediapipe as mp

        self.mp = mp
        self.slots = {}
        self.timestamp = -1
        options = mp.tasks.vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.55,
            min_hand_presence_confidence=0.55,
            min_tracking_confidence=0.55,
        )
        self.detector = mp.tasks.vision.HandLandmarker.create_from_options(options)

    def close(self):
        self.detector.close()

    def detect(self, frame, now):
        small = cv2.resize(frame, (480, 270), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        self.timestamp = max(self.timestamp + 1, int(now * 1000))
        result = self.detector.detect_for_video(image, self.timestamp)
        return self.brushes(result, now)

    def brushes(self, result, now):
        detections = []
        for landmarks, sides in zip(result.hand_landmarks, result.handedness):
            coordinates = np.array([(p.x * WIDTH, p.y * HEIGHT, p.z * WIDTH) for p in landmarks])
            label = sides[0].category_name if sides else ""
            detections.append((coordinates, coordinates[[0, 5, 9, 17], :2].mean(axis=0), label))

        recent = {slot: hand for slot, hand in self.slots.items() if now - hand.seen < 0.35}

        def cost(slot, center, label):
            previous = recent.get(slot)
            if previous is None:
                return 150 + (55 if label and label[0] != slot else 0)
            return min(330, distance(previous.center, center)) + (62 if label != previous.label else 0)

        candidates = (("L", "R"), ("R", "L"))
        assignment = min(candidates, key=lambda slots: sum(
            cost(slot, center, label) for slot, (_, center, label) in zip(slots, detections)
        ))
        brushes = {}
        for slot, (coordinates, center, label) in zip(assignment, detections):
            previous = recent.get(slot)
            pinched = bool(
                previous and previous.pinched and now - previous.seen < 0.14
                and distance(previous.center, center) < 155
            )
            gesture, point = interpret(coordinates, pinched)
            self.slots[slot] = Hand(center, label, now, gesture == "DRAW")
            brushes[slot] = Brush(tuple(np.clip(point[:2], (0, 0), (WIDTH - 1, HEIGHT - 1))), gesture)
        return brushes


def camera_frame(frame):
    height, width = frame.shape[:2]
    scale = max(WIDTH / width, HEIGHT / height)
    resized = cv2.resize(frame, (round(width * scale), round(height * scale)),
                         interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    y = (resized.shape[0] - HEIGHT) // 2
    x = (resized.shape[1] - WIDTH) // 2
    return cv2.flip(resized[y:y + HEIGHT, x:x + WIDTH], 1)


@dataclass(frozen=True)
class CameraPacket:
    frame: np.ndarray
    brushes: dict
    time: float


class Camera:
    """The worker owns the camera and tracker. The UI pulls only the latest result."""

    def __init__(self, index):
        self.index = index
        self.stop = Event()
        self.lock = Lock()
        self.latest = None
        self.error = None
        self.thread = Thread(target=self.run, name="webcam", daemon=True)
        self.thread.start()

    def poll(self):
        with self.lock:
            return self.latest, self.error

    def run(self):
        camera = None
        tracker = None
        try:
            camera = cv2.VideoCapture(self.index)
            if not camera.isOpened():
                raise RuntimeError(f"Camera {self.index} is unavailable. Check the connection and camera permissions.")
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
            camera.set(cv2.CAP_PROP_FPS, FPS)
            camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            tracker = HandTracker()
            failures = 0
            while not self.stop.is_set():
                ok, frame = camera.read()
                now = monotonic()
                if not ok:
                    failures += 1
                    if failures >= 20:
                        raise RuntimeError("Camera stopped sending frames. Reconnect it and choose Webcam again.")
                    self.stop.wait(0.05)
                    continue
                failures = 0
                frame = camera_frame(frame)
                brushes = tracker.detect(frame, now)
                with self.lock:
                    self.latest = CameraPacket(frame, brushes, now)
        except Exception as error:
            with self.lock:
                self.error = str(error)
        finally:
            if camera is not None:
                camera.release()
            if tracker is not None:
                tracker.close()


class Recorder:
    """Write composed frames at a fixed rate and promote the completed file on stop."""

    def __init__(self, path, now):
        self.path = Path(path)
        extension = self.path.suffix.lower()
        codecs = {".mp4": "mp4v", ".avi": "MJPG"}
        if extension not in codecs:
            raise ValueError("Choose an .mp4 or .avi filename.")
        descriptor, temporary = mkstemp(
            dir=self.path.parent, prefix=f".{self.path.stem}-", suffix=extension,
        )
        os.close(descriptor)
        self.temporary = Path(temporary)
        self.writer = cv2.VideoWriter(
            str(self.temporary), cv2.VideoWriter_fourcc(*codecs[extension]), FPS, (WIDTH, HEIGHT),
        )
        if not self.writer.isOpened():
            self.writer.release()
            self.temporary.unlink(missing_ok=True)
            fallback = " Try an AVI filename." if extension == ".mp4" else ""
            raise RuntimeError(f"OpenCV could not open the recording encoder.{fallback}")
        self.started = now
        self.count = 0
        self.latest = None

    def push(self, frame, now):
        target = max(1, int((now - self.started) * FPS) + 1)
        if target <= self.count:
            self.latest = frame
            return
        # Backfill render delays with the last frame to preserve playback timing.
        if self.latest is not None:
            for _ in range(target - self.count - 1):
                self.writer.write(self.latest)
        else:
            target = 1
        self.writer.write(frame)
        self.latest = frame
        self.count = target

    def stop(self):
        self.writer.release()
        try:
            if self.count == 0:
                return None
            saved = cv2.VideoCapture(str(self.temporary))
            try:
                ok, _ = saved.read()
                count = int(saved.get(cv2.CAP_PROP_FRAME_COUNT))
            finally:
                saved.release()
            if not ok or count < self.count:
                raise RuntimeError("The encoder could not complete the recording. Check available disk space.")
            self.temporary.replace(self.path)
            return self.path
        finally:
            self.temporary.unlink(missing_ok=True)
