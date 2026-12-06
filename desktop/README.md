# Neon Motion Desktop

Requires Python 3.12 on Windows x64, macOS Apple silicon, or Linux x64. Run these commands from `desktop/`. Keep `docs/` alongside it for the hand tracking model.

### Windows

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

### macOS and Linux

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

On Debian and Ubuntu, install Tkinter for your Python version and `libgl1` if OpenCV needs it.

The app starts in **Demo**. Drag to draw. Right-drag or Shift-drag to erase. To use a camera, click **Webcam**. If you have more than one camera, add `--camera 1` to the launch command to try the second one.

Pinch to draw, move two raised fingers to erase, and open your palm for a burst. Click **Record** to save an MP4 or AVI at 960 × 540 and 30 fps. Recordings contain the stage without audio.

**Shortcuts:** **D** for Demo, **W** for Webcam, **C** to clear, and **R** to start or stop recording.
