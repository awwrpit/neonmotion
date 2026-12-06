import {fingerColors, H, Ink, orbit, palettes, W} from "./ink.js";
import {ColorHold, drawCamera, Hands} from "./camera.js";

const el = (id) => document.getElementById(id);
const canvas = el("stage"), video = el("camera-video");
const demoButton = el("demo"), cameraButton = el("camera"), recordButton = el("record");
const badge = el("source"), trackCount = el("hands"), touchTools = el("touch-tools");

const settings = {glow: 1.11, persistence: 3.2, amplitude: 7, frequency: 1.65, smoothing: .20, particles: .56, palette: "Rainbow"};
const controls = [
  ["Glow intensity", "glow", 0, 2.5, .01, (v) => v.toFixed(2)],
  ["Trail persistence", "persistence", .6, 8, .1, (v) => `${v.toFixed(1)} s`],
  ["Wiggle amplitude", "amplitude", 0, 24, 1, (v) => `${v} px`],
  ["Wiggle frequency", "frequency", 0, 5, .05, (v) => `${v.toFixed(2)} Hz`],
  ["Motion smoothing", "smoothing", 0, .94, .01, (v) => `${Math.round(v * 100)}%`],
  ["Particle density", "particles", 0, 1, .01, (v) => `${Math.round(v * 100)}%`],
];
for (const [name, key, min, max, step, label] of controls) {
  const row = document.createElement("label");
  row.className = "slider";
  const caption = document.createElement("span"), output = document.createElement("output");
  const input = document.createElement("input");
  caption.textContent = name;
  output.value = label(settings[key]);
  Object.assign(input, {type: "range", min, max, step, value: settings[key]});
  input.setAttribute("aria-label", name);
  input.addEventListener("input", () => { settings[key] = input.valueAsNumber; output.value = label(settings[key]); });
  row.append(caption, output, input);
  el("sliders").append(row);
}

function chooseColor(name) {
  settings.palette = name;
  el("color-name").value = name;
  for (const button of el("palette").children) {
    button.setAttribute("aria-pressed", String(button.dataset.color === name));
  }
}

for (const [name, hue] of Object.entries(palettes)) {
  const picker = document.createElement("button"), swatch = document.createElement("span");
  const finger = fingerColors.indexOf(name) + 1;
  picker.title = finger ? `${finger} · ${name}` : name;
  picker.dataset.color = name;
  picker.setAttribute("aria-label", picker.title);
  picker.setAttribute("aria-pressed", String(name === settings.palette));
  swatch.className = "swatch";
  if (finger) swatch.dataset.number = String(finger);
  swatch.style.setProperty("--swatch", hue === null
    ? "conic-gradient(#ff60dc,#aa83ff,#64eafa,#a9f986,#fff077,#ff826f,#ff60dc)" : `hsl(${hue} 93% 69%)`);
  picker.append(swatch);
  picker.onclick = () => chooseColor(name);
  el("palette").append(picker);
}

const ink = new Ink(canvas, settings);
const colorHold = new ColorHold();
el("hand-colors").addEventListener("change", () => colorHold.reset());
const epoch = performance.now() / 1000 - 2.15;
const pointers = new Map();
const demoHint = "Drag to draw, or turn on your camera.";
let mode = "demo", tool = "draw", generation = 0, demoPause = 0;
let cameraStream, detector, detectorPromise, lastInference = -Infinity;
let recording, clipURL, currentFile, capture, nextFrame, lastFrameTime;
let renderScale = 1, sampleFrames = 0, sampleTime, averageCost = 0, nextAdjustment = 0;
let lastCameraUpdate = -Infinity, decodedFrame, videoFrameRequest;
const fps = el("fps"), colorFeedback = el("color-feedback");
for (let i = 0; i <= 64; i++) ink.update(orbit(i / 30), i / 30);

function say(message, error = false) {
  const line = el("status");
  line.textContent = message;
  line.classList.toggle("error", error);
}

function stageMode(next, title) {
  mode = next;
  const demo = next === "demo";
  ink.resize(renderScale = demo ? 1 : .8);
  nextAdjustment = performance.now() + 1200;
  canvas.dataset.live = String(!demo);
  demoButton.setAttribute("aria-pressed", String(demo));
  cameraButton.setAttribute("aria-pressed", String(!demo));
  cameraButton.disabled = !demo;
  trackCount.hidden = next !== "camera";
  touchTools.hidden = !demo;
  badge.textContent = title;
  badge.classList.toggle("live", next === "camera");
}

function stopCamera(message = demoHint, error = false) {
  generation++;
  cameraStream?.getTracks().forEach((track) => track.stop());
  cameraStream = undefined;
  video.pause();
  video.srcObject = null;
  if (videoFrameRequest !== undefined) video.cancelVideoFrameCallback?.(videoFrameRequest);
  videoFrameRequest = decodedFrame = undefined;
  detector?.reset();
  colorHold.reset();
  colorFeedback.hidden = true;
  pointers.clear();
  ink.clear();
  trackCount.value = "0 / 2 hands";
  stageMode("demo", "◆ Demo");
  say(message, error);
}

function watchVideo(request) {
  if (!video.requestVideoFrameCallback) return;
  const onFrame = (_now, frame) => {
    if (request !== generation) return;
    decodedFrame = frame.presentedFrames;
    videoFrameRequest = video.requestVideoFrameCallback(onFrame);
  };
  videoFrameRequest = video.requestVideoFrameCallback(onFrame);
}

cameraButton.addEventListener("click", async () => {
  if (mode !== "demo") return;
  if (!navigator.mediaDevices?.getUserMedia) {
    say("Open this page in a browser over HTTPS to use your camera.", true);
    return;
  }
  const request = ++generation;
  pointers.clear();
  ink.clear();
  stageMode("loading", "Opening camera");
  say("Allow camera access when prompted.");
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: {facingMode: "user", width: {ideal: 640}, height: {ideal: 480}, frameRate: {ideal: 30, max: 30}},
    });
    if (request !== generation) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    cameraStream = stream;
    for (const track of stream.getVideoTracks()) track.addEventListener("ended", () => {
      if (request === generation) stopCamera("Camera disconnected. Tap Use camera to reconnect.", true);
    }, {once: true});
    video.srcObject = stream;
    await video.play();
    if (request !== generation) return;
    badge.textContent = "Loading hand tracking";
    say("Loading hand tracking…");
    detectorPromise ||= Hands.create().catch((error) => {
      detectorPromise = null;
      throw error;
    });
    detector = await detectorPromise;
    if (request !== generation) return;
    detector.reset();
    lastInference = lastCameraUpdate = -Infinity;
    stageMode("camera", "● Camera live");
    watchVideo(request);
    say("Pinch to draw, raise a V to erase, or hold a color pose for one second.");
  } catch (error) {
    if (request !== generation) return;
    console.warn("Camera startup", error);
    let message = "Camera or hand tracking couldn’t start. Reload the page and try again.";
    if (error.name === "NotAllowedError" || error.name === "SecurityError") {
      message = "Camera access is blocked. Allow it in your browser’s site settings, then try again.";
    } else if (error.name === "NotFoundError" || error.name === "NotReadableError") {
      message = "Couldn’t open the camera. Close any other app using it and try again.";
    }
    stopCamera(message, true);
  }
});
demoButton.onclick = () => { if (mode !== "demo") stopCamera(); };
el("clear").onclick = () => { ink.clear(); demoPause = performance.now() + 1700; };

for (const button of touchTools.children) {
  button.onclick = () => {
    tool = button.dataset.tool;
    for (const other of touchTools.children) other.setAttribute("aria-pressed", String(other === button));
  };
}
function pointer(event) {
  const box = canvas.getBoundingClientRect();
  const x = Math.max(0, Math.min(W, (event.clientX - box.left) / box.width * W));
  const y = Math.max(0, Math.min(H, (event.clientY - box.top) / box.height * H));
  const id = `touch-${event.pointerId}`;
  pointers.set(id, {x, y, gesture: tool});
  demoPause = performance.now() + 2400;
  ink.update(pointers, performance.now() / 1000 - epoch);
}
canvas.addEventListener("pointerdown", (event) => {
  if (mode !== "demo" || event.button !== 0) return;
  canvas.setPointerCapture(event.pointerId);
  pointer(event);
});
canvas.addEventListener("pointermove", (event) => {
  if (pointers.has(`touch-${event.pointerId}`)) pointer(event);
});
for (const kind of ["pointerup", "pointercancel", "lostpointercapture"]) {
  canvas.addEventListener(kind, (event) => {
    if (pointers.delete(`touch-${event.pointerId}`)) demoPause = performance.now() + 2400;
  });
}

function handleHands(inputs, timestamp) {
  lastCameraUpdate = timestamp;
  if (el("hand-colors").checked) {
    const {selected, pending, muted} = colorHold.update(inputs, timestamp);
    colorFeedback.hidden = !pending;
    if (pending) colorFeedback.value = `Hold for ${fingerColors[pending - 1]}`;
    if (selected) {
      const name = fingerColors[selected - 1];
      chooseColor(name);
      say(`Color ${selected} · ${name}`);
    }
    for (const id of muted) inputs.get(id).gesture = "hover";
  } else {
    colorFeedback.hidden = true;
  }
  ink.update(inputs, timestamp / 1000 - epoch);
  trackCount.value = `${inputs.size} / 2 hands`;
}

function trackFrame() {
  const timestamp = performance.now();
  if (video.requestVideoFrameCallback ? decodedFrame === undefined : timestamp - lastInference < 24) return;
  lastInference = timestamp;
  try {
    const inputs = detector.read(video, timestamp, decodedFrame);
    if (inputs) handleHands(inputs, timestamp);
  } catch (error) {
    console.warn("Hand tracking", error);
    detector.close();
    detector = undefined;
    detectorPromise = null;
    stopCamera("Tracking stopped. Tap Use camera to retry.", true);
  }
}

function render(timestamp) {
  requestAnimationFrame(render);
  const step = 1000 / 60;
  nextFrame ??= timestamp;
  if (timestamp + 2 < nextFrame) return;
  nextFrame = Math.max(nextFrame + step, timestamp);
  if (lastFrameTime !== undefined && timestamp - lastFrameTime > 500) {
    averageCost = 0;
    sampleFrames = 0;
    sampleTime = timestamp;
  }
  lastFrameTime = timestamp;
  const started = performance.now();
  const now = timestamp / 1000 - epoch;
  if (mode === "demo") {
    ink.update(pointers.size ? pointers : timestamp < demoPause ? new Map() : orbit(now), now);
  } else if (mode === "camera") {
    trackFrame();
    if (timestamp - lastCameraUpdate > 240 && ink.brushes.size) {
      ink.update(new Map(), now);
      colorHold.reset();
      colorFeedback.hidden = true;
      trackCount.value = "0 / 2 hands";
    }
  }
  const live = mode !== "demo" && video.readyState >= 2;
  ink.render(performance.now() / 1000 - epoch, !live);
  if (capture && timestamp - capture.last >= 31) {
    capture.last = timestamp;
    const {ctx} = capture;
    if (live) drawCamera(ctx, video);
    else {
      ctx.fillStyle = "#0d0d16";
      ctx.fillRect(0, 0, W, H);
    }
    ctx.drawImage(canvas, 0, 0, W, H);
  }
  const cost = performance.now() - started;
  averageCost = averageCost * .93 + cost * .07;
  if (timestamp >= nextAdjustment) {
    const scale = averageCost > 12 ? Math.max(.55, renderScale - .1)
      : averageCost < 6 ? Math.min(mode === "demo" ? 1 : .8, renderScale + .1) : renderScale;
    if (Math.abs(scale - renderScale) > .01) ink.resize(renderScale = scale);
    nextAdjustment = timestamp + 950;
  }
  sampleTime ??= timestamp;
  sampleFrames++;
  if (timestamp - sampleTime >= 750) {
    fps.value = `${Math.round(sampleFrames * 1000 / (timestamp - sampleTime))} FPS`;
    sampleFrames = 0;
    sampleTime = timestamp;
  }
}
requestAnimationFrame(render);

function recordingLabel(active) {
  recordButton.dataset.active = String(active);
  recordButton.textContent = active ? "■ Stop" : "● Record";
}

function showRecording(blob) {
  if (clipURL) URL.revokeObjectURL(clipURL);
  const mp4 = blob.type.includes("mp4");
  const name = `neon-motion-${new Date().toISOString().slice(0, 19).replaceAll(":", "-")}.${mp4 ? "mp4" : "webm"}`;
  currentFile = new File([blob], name, {type: blob.type});
  clipURL = URL.createObjectURL(currentFile);
  const save = el("save");
  save.href = clipURL;
  save.download = name;
  el("share").hidden = !navigator.canShare?.({files: [currentFile]});
  el("export").hidden = false;
}

el("share").onclick = async () => {
  try {
    await navigator.share({files: [currentFile], title: "Neon Motion recording"});
  } catch (error) {
    if (error.name !== "AbortError") say("Sharing unavailable. You can use Download video to save your clip.", true);
  }
};

recordButton.onclick = () => {
  if (recording) {
    if (recording.state === "recording") {
      recordButton.disabled = true;
      recording.stop();
    }
    return;
  }
  if (!canvas.captureStream || !window.MediaRecorder) {
    say("Video recording is unavailable in this browser. Try your device’s screen recorder.", true);
    return;
  }
  let stream;
  try {
    const mimeType = ['video/mp4;codecs="avc1.42001f"', "video/mp4", "video/webm;codecs=vp8", "video/webm"]
      .find((type) => MediaRecorder.isTypeSupported(type));
    const output = Object.assign(document.createElement("canvas"), {width: W, height: H});
    capture = {ctx: output.getContext("2d", {alpha: false}), last: -Infinity};
    stream = output.captureStream(30);
    recording = new MediaRecorder(stream, mimeType ? {mimeType, videoBitsPerSecond: 4_000_000} : undefined);
    const chunks = [];
    const finish = () => {
      recording = undefined;
      capture = undefined;
      stream.getTracks().forEach((track) => track.stop());
      recordButton.disabled = false;
      recordingLabel(false);
    };
    recording.addEventListener("dataavailable", (event) => { if (event.data.size) chunks.push(event.data); });
    recording.addEventListener("stop", () => {
      const result = new Blob(chunks, {type: chunks[0]?.type || mimeType || "video/webm"});
      finish();
      if (result.size) {
        showRecording(result);
        say("Your recording is ready to share or download.");
      } else {
        say("No video was captured. Try recording for a few seconds before stopping.", true);
      }
    }, {once: true});
    recording.addEventListener("error", () => {
      finish();
      say("Recording failed. Try your device’s screen recorder.", true);
    }, {once: true});
    recording.start();
    recordingLabel(true);
    say("Recording the stage. Tap Stop to save your clip.");
  } catch (error) {
    stream?.getTracks().forEach((track) => track.stop());
    recording = undefined;
    capture = undefined;
    recordingLabel(false);
    say("Video recording is unavailable in this browser. Try your device’s screen recorder.", true);
  }
};

window.addEventListener("pagehide", () => {
  if (mode !== "demo") stopCamera();
});
