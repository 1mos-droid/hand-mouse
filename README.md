# Hand Mouse

Use a webcam to move and click the mouse, scroll, switch apps and control volume. Hand tracking runs locally; footage isn't uploaded. The first run downloads a verified MediaPipe hand model.

## Run on Arch Linux

Use an **X11** desktop session (for example, XFCE on X11) for real cursor control. In a native Wayland session, use preview mode to check the camera and hand tracking; this app does not inject Wayland input.

```bash
git clone https://github.com/1mos-droid/hand-mouse.git
cd hand-mouse
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run_mouse.py --preview
python run_mouse.py
```

If your system Python cannot install the dependency wheels, use Python 3.12, then recreate `.venv` with it. Don't activate the old `venv` folder from earlier versions: it was built on Windows and is not portable. On Windows, use `.venv\Scripts\activate` in Command Prompt; on macOS use the same activation command as Linux and grant Accessibility and Camera permissions if prompted. Camera and desktop integration on macOS and Windows have not been tested for this update.

Press **Q** with the camera window focused or **Ctrl+C** in the terminal to stop. Moving the physical mouse into a screen corner triggers PyAutoGUI's emergency stop.

## Gestures

| Pose | Action |
|---|---|
| Index finger out | Move the pointer. The outlined area maps to the primary screen. |
| Bring your thumb and index finger together, then release | One click per pinch. Open your fingers first if you lose tracking. |
| Index and middle fingers out, others folded | Move up/down to scroll. |
| Open palm, swipe left/right | Switch applications. |
| Open palm, swipe down | Minimize the active window. On Arch/X11, install the optional `xdotool` package. |
| Thumbs up, move left/right | Lower/raise volume. On PipeWire, uses `wpctl` when available. |
| Close and hold your fist | Off by default. Pass `--allow-close` to enable, and start from an open pose. |

## If it doesn't work

- Camera won't open: close apps using it, check system camera permissions, and try `python run_mouse.py --preview --camera 1`. Try `0` for the built-in camera.
- Preview shows landmarks but the pointer doesn't move: drop `--preview` and on Linux check `echo "$XDG_SESSION_TYPE"`. Native Wayland isn't supported for pointer actions.
- The first-run download cannot finish: download the [official Hand Landmarker model](https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task) on a network that can reach it, then pass `--model /path/to/hand_landmarker.task`.
- Test safely from a recording: `python run_mouse.py --video hand-test.mp4 --headless`. Without `--headless`, it opens the preview. A saved clip **never** controls the desktop.
- Run the regression suite: `python -m unittest discover -v`. No camera or display is needed.
