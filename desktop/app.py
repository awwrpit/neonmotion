"""Neon Motion Studio. Run with Python 3.10–3.12 and a local desktop."""

import argparse
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, font, messagebox
from time import monotonic

import cv2
from PIL import Image, ImageTk

from effects import Brush, FPS, HEIGHT, NeonScene, PALETTES, WIDTH, demo_background, demo_brushes
from media import Camera, Recorder

BG = "#0c0d14"
SURFACE = "#12131e"
FIELD = "#181a27"
BORDER = "#282a3c"
TEXT = "#f2f0fb"
SECONDARY = "#bcbad0"
MUTED = "#9090aa"
ACCENT = "#a99bff"
ACTIVE = "#d9cdfd"
LIME = "#cce994"
DARK_ACCENT = "#28233d"
DANGER = "#ff87a9"
SWATCHES = ("#bea4ff", "#f26bdc", "#63e8fb", "#aaf587", "#f9d477", "#9b82ff", "#ff8c77")


class Slider(tk.Frame):
    def __init__(self, parent, name, low, high, initial, units, callback, fonts):
        super().__init__(parent, bg=SURFACE)
        self.low, self.high, self.value = low, high, initial
        self.units, self.callback = units, callback
        title = tk.Frame(self, bg=SURFACE)
        title.pack(fill="x")
        tk.Label(title, text=name, bg=SURFACE, fg=SECONDARY, font=fonts["body"]).pack(side="left")
        self.label = tk.Label(title, bg=SURFACE, fg=ACTIVE, font=fonts["mono"])
        self.label.pack(side="right")
        self.bar = tk.Canvas(self, height=17, bg=SURFACE, highlightthickness=0, takefocus=True, cursor="hand2")
        self.bar.pack(fill="x", pady=(0, 2))
        self.bar.bind("<Configure>", lambda _: self.paint())
        self.bar.bind("<Button-1>", self.drag)
        self.bar.bind("<B1-Motion>", self.drag)
        self.bar.bind("<FocusIn>", lambda _: self.paint())
        self.bar.bind("<FocusOut>", lambda _: self.paint())
        self.bar.bind("<Left>", lambda _: self.nudge(-1))
        self.bar.bind("<Right>", lambda _: self.nudge(1))
        self.paint()

    def paint(self):
        fraction = (self.value - self.low) / (self.high - self.low)
        self.label.config(text=self.units.format(self.value))
        end = max(9, self.bar.winfo_width() - 8)
        knob = 8 + fraction * (end - 8)
        self.bar.delete("all")
        self.bar.create_line(8, 8, end, 8, fill=BORDER, width=3, capstyle="round")
        self.bar.create_line(8, 8, knob + 0.1, 8, fill=ACCENT, width=3, capstyle="round")
        outline = TEXT if self.bar.focus_get() == self.bar else ACCENT
        self.bar.create_oval(knob - 4, 4, knob + 4, 12, fill=ACTIVE, outline=outline)

    def change(self, value):
        self.value = max(self.low, min(self.high, value))
        self.callback(self.value)
        self.paint()

    def drag(self, event):
        self.bar.focus_set()
        fraction = (event.x - 8) / max(1, self.bar.winfo_width() - 16)
        self.change(self.low + (self.high - self.low) * fraction)

    def nudge(self, direction):
        self.change(self.value + direction * (self.high - self.low) / 50)
        return "break"


class Studio:
    def __init__(self, root, index, start_camera):
        self.root = root
        self.index = index
        self.camera = None
        self.camera_packet = None
        self.recorder = None
        self.scene = NeonScene()
        self.demo_plate = demo_background()
        self.source = None
        self.view_bounds = (0, 0, 1, 1)
        self.mouse = None
        self.demo_pause = 0.0
        self.last_display = monotonic()
        self.display_count = 0
        self.window_alive = True
        self.origin = monotonic()

        root.title("Neon Motion Studio")
        root.configure(bg=BG)
        root.minsize(960, 720)
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(1320, max(960, screen_w - 80))}x{min(790, max(720, screen_h - 95))}")
        families = {family.casefold(): family for family in font.families(root)}
        sans = next((families[family] for family in
                     ("inter", "segoe ui", "helvetica neue", "dejavu sans", "nimbus sans l", "helvetica")
                     if family in families), font.nametofont("TkDefaultFont").actual("family"))
        mono = next((families[family] for family in
                     ("ibm plex mono", "consolas", "menlo", "dejavu sans mono", "nimbus mono l", "courier")
                     if family in families), font.nametofont("TkFixedFont").actual("family"))
        self.fonts = {
            "brand": (sans, 22, "bold"),
            "heading": (sans, 15, "bold"),
            "body": (sans, 10),
            "bold": (sans, 10, "bold"),
            "small": (sans, 9),
            "mono": (mono, 9),
            "tag": (mono, 8, "bold"),
        }

        self.layout()
        self.change_source("webcam" if start_camera else "demo")
        root.bind("<KeyPress-r>", lambda _: self.record())
        root.bind("<KeyPress-c>", lambda _: self.clear())
        root.bind("<KeyPress-d>", lambda _: self.change_source("demo"))
        root.bind("<KeyPress-w>", lambda _: self.change_source("webcam"))
        root.bind("<ButtonRelease-1>", self.release_mouse, add="+")
        root.bind("<ButtonRelease-3>", self.release_mouse, add="+")
        root.bind("<FocusOut>", self.release_on_blur, add="+")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(20, self.tick)

    def label(self, parent, text="", fg=TEXT, style="body", bg=None, **kwargs):
        return tk.Label(parent, text=text, fg=fg, font=self.fonts[style],
                        bg=bg or parent.cget("bg"), **kwargs)

    def button(self, parent, text, callback, primary=False, width=None):
        return tk.Button(
            parent, text=text, command=callback, width=width, font=self.fonts["bold"], cursor="hand2",
            bg=ACTIVE if primary else FIELD, fg=BG if primary else TEXT, relief="flat", bd=0,
            activebackground="#eee3ff" if primary else DARK_ACCENT, activeforeground=BG if primary else TEXT,
            highlightthickness=1, highlightcolor=ACCENT, highlightbackground=ACTIVE if primary else BORDER,
            padx=13, pady=7,
        )

    def layout(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=25, pady=(18, 16))
        brand = tk.Frame(header, bg=BG)
        brand.pack(side="left")
        mark = tk.Canvas(brand, width=42, height=42, bg=BG, highlightthickness=0)
        mark.pack(side="left", padx=(0, 12))
        mark.create_rectangle(2, 2, 40, 40, fill=DARK_ACCENT, outline="#3e355c", width=1)
        mark.create_line(8, 27, 14, 25, 19, 13, 24, 28, 28, 17, 35, 15,
                         fill=ACTIVE, width=2, smooth=True, capstyle="round", joinstyle="round")
        mark.create_oval(32, 12, 36, 16, fill="#80ecf0", outline="")
        self.label(brand, "Neon / Motion", style="brand").pack(side="left")

        actions = tk.Frame(header, bg=BG)
        actions.pack(side="right")
        self.demo_button = self.button(actions, "Demo", lambda: self.change_source("demo"), width=7)
        self.demo_button.pack(side="left", padx=(0, 6))
        self.cam_button = self.button(actions, "Webcam", lambda: self.change_source("webcam"), width=8)
        self.cam_button.pack(side="left", padx=(0, 14))
        self.rec_button = self.button(actions, "●  Record", self.record, primary=True, width=13)
        self.rec_button.pack(side="left")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=25)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        main = tk.Frame(body, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER)
        main.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        side = tk.Frame(body, bg=SURFACE, width=289, highlightthickness=1, highlightbackground=BORDER)
        side.grid(row=0, column=1, sticky="nsew")
        side.pack_propagate(False)

        stage_title = tk.Frame(main, bg=SURFACE)
        stage_title.pack(fill="x", padx=15, pady=(12, 11))
        self.label(stage_title, "Stage", style="heading").pack(side="left")
        self.source_badge = self.label(stage_title, style="tag", padx=9, pady=5)
        self.source_badge.pack(side="right")

        self.stage = tk.Canvas(main, bg="#090a12", highlightthickness=0, takefocus=False)
        self.stage.pack(fill="both", expand=True, padx=1)
        self.photo = ImageTk.PhotoImage(Image.new("RGB", (1, 1)), master=self.root)
        self.stage_image = self.stage.create_image(0, 0, image=self.photo, anchor="nw")
        self.stage.bind("<Button-1>", lambda e: self.mouse_event(e, "DRAW"))
        self.stage.bind("<B1-Motion>", lambda e: self.mouse_event(e, "DRAW"))
        self.stage.bind("<Button-3>", lambda e: self.mouse_event(e, "ERASE"))
        self.stage.bind("<B3-Motion>", lambda e: self.mouse_event(e, "ERASE"))
        self.stage.bind("<Shift-Button-1>", lambda e: self.mouse_event(e, "ERASE"))
        self.stage.bind("<Shift-B1-Motion>", lambda e: self.mouse_event(e, "ERASE"))

        metrics = tk.Frame(main, bg=SURFACE)
        metrics.pack(fill="x", padx=14, pady=10)
        self.metric_fps = self.metric(metrics, "FPS", "--")
        self.metric_hands = self.metric(metrics, "INPUTS", "0 / 2")
        self.metric_gesture = self.metric(metrics, "GESTURE", "Ready")
        self.button(metrics, "Clear  C", self.clear).pack(side="right")
        self.sidebar(side)

        footer = tk.Frame(self.root, bg=BG)
        footer.pack(fill="x", padx=25, pady=(9, 12))
        self.footer = self.label(footer, fg=MUTED, style="small", anchor="w", justify="left")
        self.footer.pack(side="left")
        self.label(footer, "960 × 540   /   30 FPS EXPORT", fg=MUTED, style="tag").pack(side="right", padx=(12, 0))
        footer.bind("<Configure>", lambda e: self.footer.config(wraplength=max(400, e.width - 255)))

    def metric(self, parent, name, value):
        metric = tk.Frame(parent, bg=SURFACE)
        metric.pack(side="left", padx=(0, 21))
        self.label(metric, name, fg=MUTED, style="tag", anchor="w").pack(fill="x")
        display = self.label(metric, value, style="bold", anchor="w")
        display.pack(fill="x")
        return display

    def sidebar(self, side):
        inside = tk.Frame(side, bg=SURFACE)
        inside.pack(fill="both", expand=True, padx=15, pady=(13, 8))
        self.label(inside, "Effect controls", style="heading", anchor="w").pack(fill="x", pady=(0, 10))
        settings = self.scene.settings
        sliders = (
            ("Glow intensity", "glow", 0, 2.5, "{:.2f}"),
            ("Trail persistence", "persistence", 0.6, 8, "{:.1f} s"),
            ("Wiggle amplitude", "amplitude", 0, 24, "{:.0f} px"),
            ("Wiggle frequency", "frequency", 0, 5, "{:.1f} Hz"),
            ("Motion smoothing", "smoothing", 0, 0.94, "{:.0%}"),
            ("Particle density", "particles", 0, 1, "{:.0%}"),
        )
        for title, name, low, high, units in sliders:
            Slider(inside, title, low, high, getattr(settings, name), units,
                   lambda value, key=name: setattr(settings, key, value), self.fonts).pack(fill="x", pady=(0, 7))

        tk.Frame(inside, bg=BORDER, height=1).pack(fill="x", pady=(4, 9))
        palette_header = tk.Frame(inside, bg=SURFACE)
        palette_header.pack(fill="x")
        self.label(palette_header, "Trail color", style="bold").pack(side="left")
        self.palette_name = self.label(palette_header, "Rainbow", fg=ACTIVE, style="mono")
        self.palette_name.pack(side="right")
        palette = tk.Frame(inside, bg=SURFACE)
        palette.pack(fill="x", pady=(5, 1))
        self.swatches = {}
        for i, (name, color) in enumerate(zip(PALETTES, SWATCHES)):
            swatch = tk.Canvas(palette, width=31, height=31, bg=SURFACE, highlightthickness=0,
                               cursor="hand2", takefocus=True)
            swatch.pack(side="left", padx=(0, 4))
            swatch.create_oval(4, 4, 27, 27, outline=BORDER, width=1, tags="ring")
            if i == 0:
                for j, hue in enumerate(SWATCHES[1:]):
                    swatch.create_arc(8, 8, 23, 23, start=j * 60, extent=60, fill=hue, outline=hue)
            else:
                swatch.create_oval(8, 8, 23, 23, fill=color, outline="")
            swatch.bind("<Button-1>", lambda _, name=name: self.choose_palette(name))
            swatch.bind("<Return>", lambda _, name=name: self.choose_palette(name))
            swatch.bind("<space>", lambda _, name=name: self.choose_palette(name))
            swatch.bind("<FocusIn>", lambda _, swatch=swatch: swatch.config(bg=FIELD))
            swatch.bind("<FocusOut>", lambda _, swatch=swatch: swatch.config(bg=SURFACE))
            self.swatches[name] = swatch
        self.choose_palette(settings.palette)

        tk.Frame(inside, bg=BORDER, height=1).pack(fill="x", pady=(7, 9))
        self.label(inside, "Webcam gestures", style="bold", anchor="w").pack(fill="x", pady=(0, 5))
        for action, hint, color in (("Draw", "Thumb + index pinch", ACCENT),
                                    ("Erase", "Index + middle raised", DANGER),
                                    ("Burst", "Open palm", LIME)):
            row = tk.Frame(inside, bg=SURFACE)
            row.pack(fill="x", pady=1)
            dot = tk.Canvas(row, width=10, height=12, bg=SURFACE, highlightthickness=0)
            dot.pack(side="left")
            dot.create_oval(1, 3, 6, 8, fill=color, outline="")
            self.label(row, action, style="small").pack(side="left")
            self.label(row, hint, fg=MUTED, style="small").pack(side="right")

    def choose_palette(self, name):
        self.scene.settings.palette = name
        self.palette_name.config(text=name)
        for key, swatch in self.swatches.items():
            swatch.itemconfigure("ring", outline=ACTIVE if name == key else BORDER, width=2 if name == key else 1)

    def change_source(self, source, error=""):
        if self.source == source:
            return
        self.source = source
        self.scene.clear()
        self.mouse = None
        self.camera_packet = None
        self.demo_pause = 0.0
        if source == "demo":
            if self.camera is not None:
                self.camera.stop.set()
            self.origin = monotonic() - 2.2
            for i in range(67):
                self.scene.advance(demo_brushes(i / FPS), i / FPS)
        else:
            self.origin = monotonic()
        for button, selected in ((self.demo_button, source == "demo"), (self.cam_button, source == "webcam")):
            button.config(bg=DARK_ACCENT if selected else FIELD, fg=ACTIVE if selected else TEXT,
                          highlightbackground="#433865" if selected else BORDER)
        self.source_badge.config(text="◆  DEMO" if source == "demo" else "○  CONNECTING",
                                 bg=DARK_ACCENT, fg=ACTIVE)
        tip = "Try the brushes with your mouse. Drag to draw · Right-drag or Shift-drag to erase."
        if source == "webcam":
            tip = "Position your hands inside the camera frame. Use the gestures in the sidebar."
        self.footer.config(text=error or tip, fg=DANGER if error else MUTED)

    def mouse_event(self, event, gesture):
        if self.source != "demo":
            return
        x, y, width, height = self.view_bounds
        inside = x <= event.x < x + width and y <= event.y < y + height
        if inside:
            self.mouse = Brush(((event.x - x) * WIDTH / width, (event.y - y) * HEIGHT / height), gesture)
            self.demo_pause = monotonic() + 1.7
        else:
            self.mouse = None
        return "break"

    def release_mouse(self, _event):
        self.mouse = None

    def release_on_blur(self, event):
        if event.widget is self.root:
            self.mouse = None

    def clear(self):
        self.scene.clear()
        self.demo_pause = monotonic() + 0.9

    def record(self):
        if self.recorder is not None:
            self.stop_recording()
            return
        if self.source == "webcam" and self.camera_packet is None:
            messagebox.showinfo("Camera connecting", "Wait for the camera image or switch to Demo.", parent=self.root)
            return
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Save recording", defaultextension=".mp4",
            initialfile=f"neon-motion-{datetime.now():%Y%m%d-%H%M%S}.mp4",
            filetypes=(("MP4 video", "*.mp4"), ("AVI video", "*.avi")),
        )
        if path:
            try:
                self.recorder = Recorder(path, monotonic())
                self.rec_button.config(text="■  Stop  00:00", bg=DANGER, highlightbackground=DANGER)
            except (OSError, RuntimeError, ValueError, cv2.error) as error:
                messagebox.showerror("Recording unavailable", str(error), parent=self.root)

    def stop_recording(self):
        recorder, self.recorder = self.recorder, None
        self.rec_button.config(text="●  Record", bg=ACTIVE, highlightbackground=ACTIVE)
        try:
            path = recorder.stop()
            if path:
                self.footer.config(text=f"Saved to {Path(path).resolve()}", fg=LIME)
        except (OSError, RuntimeError, cv2.error) as error:
            messagebox.showerror("Recording could not be saved", str(error), parent=self.root)

    def camera_tick(self, now):
        if self.camera is None or (self.camera.stop.is_set() and not self.camera.thread.is_alive()):
            self.camera = Camera(self.index)
        packet, error = (None, None) if self.camera.stop.is_set() else self.camera.poll()
        if error:
            self.change_source("demo", error)
            return self.demo_plate, monotonic() - self.origin
        if packet is not None and packet is not self.camera_packet:
            self.camera_packet = packet
            if monotonic() - packet.time < 0.23:
                self.scene.advance(packet.brushes, max(0.0, packet.time - self.origin))
        if self.camera_packet is not None and monotonic() - self.camera_packet.time < 0.30:
            self.source_badge.config(text="●  WEBCAM LIVE", bg="#202b25", fg=LIME)
        elif self.camera_packet is not None:
            self.source_badge.config(text="○  SIGNAL LOST", bg=DARK_ACCENT, fg=DANGER)
            self.scene.advance({}, now)
        plate = self.camera_packet.frame if self.camera_packet is not None else self.demo_plate
        return plate, now

    def show_frame(self, frame):
        canvas_width = self.stage.winfo_width()
        canvas_height = self.stage.winfo_height()
        scale = min(canvas_width / WIDTH, canvas_height / HEIGHT)
        width, height = max(1, round(WIDTH * scale)), max(1, round(HEIGHT * scale))
        x, y = (canvas_width - width) // 2, (canvas_height - height) // 2
        self.view_bounds = (x, y, width, height)
        if (width, height) != (WIDTH, HEIGHT):
            interpolation = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
            frame = cv2.resize(frame, (width, height), interpolation=interpolation)
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        if (width, height) == (self.photo.width(), self.photo.height()):
            self.photo.paste(image)
        else:
            self.photo = ImageTk.PhotoImage(image, master=self.root)
            self.stage.itemconfigure(self.stage_image, image=self.photo)
        self.stage.coords(self.stage_image, x, y)

    def tick(self):
        if not self.window_alive:
            return
        started = monotonic()
        now = started - self.origin
        if self.source == "webcam":
            plate, now = self.camera_tick(now)
        else:
            plate = self.demo_plate
            brushes = {"M1": self.mouse} if self.mouse else demo_brushes(now) if started >= self.demo_pause else {}
            self.scene.advance(brushes, now)
        frame = self.scene.render(plate, now)
        if self.recorder:
            self.recorder.push(frame, started)
            seconds = int(started - self.recorder.started)
            self.rec_button.config(text=f"■  Stop  {seconds // 60:02d}:{seconds % 60:02d}")
        self.show_frame(self.scene.cursors(frame.copy(), now))
        self.display_count += 1
        elapsed = started - self.last_display
        if elapsed >= 0.42:
            self.metric_fps.config(text=f"{self.display_count / elapsed:.0f}")
            active = [state.gesture for state in self.scene.previous.values() if now - state.time < 0.2]
            self.metric_hands.config(text=f"{len(active)} / 2")
            gestures = list(dict.fromkeys(gesture.title() for gesture in active if gesture != "HOVER"))
            self.metric_gesture.config(text=" + ".join(gestures) or ("Hover" if active else "Ready"))
            self.last_display = started
            self.display_count = 0
        self.root.after(max(1, round(1000 / FPS - 1000 * (monotonic() - started))), self.tick)

    def close(self):
        self.window_alive = False
        if self.camera is not None:
            self.camera.stop.set()
        if self.recorder is not None:
            self.stop_recording()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="Draw and record live neon ribbons with your webcam.")
    parser.add_argument("--camera", type=int, nargs="?", const=0, metavar="INDEX",
                        help="start in webcam mode, optionally using a specific camera index (default 0)")
    options = parser.parse_args()
    cv2.setNumThreads(2)
    root = tk.Tk()
    Studio(root, 0 if options.camera is None else options.camera, options.camera is not None)
    root.mainloop()


if __name__ == "__main__":
    main()
