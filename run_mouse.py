"""Track a hand locally and translate gestures into desktop input."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import monotonic, sleep
from urllib.request import urlopen

from gestures import Gestures

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")
MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"
WINDOW = "Hand Mouse (Q: quit)"


def model_path(custom):
    if custom is not None:
        if not custom.is_file():
            raise RuntimeError(f"Model does not exist: {custom}")
        return custom
    cache = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "hand-mouse"
    path = cache / "hand_landmarker-v1.task"

    def valid(p):
        return p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == MODEL_SHA256

    if valid(path):
        return path
    cache.mkdir(parents=True, exist_ok=True)
    print("Downloading the MediaPipe hand model (first run only)…", flush=True)
    tmp = None
    try:
        with NamedTemporaryFile(dir=cache, delete=False) as f:
            tmp = Path(f.name)
            with urlopen(MODEL_URL, timeout=25) as response:
                f.write(response.read(12_000_001))
        if not valid(tmp):
            raise RuntimeError("The downloaded hand model did not match its checksum.")
        tmp.replace(path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return path


def is_wayland():
    return (os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
            or bool(os.environ.get("WAYLAND_DISPLAY")))


class Desktop:
    def __init__(self):
        import pyautogui

        self.gui = pyautogui
        self.system = platform.system()
        self.xdotool = shutil.which("xdotool") if self.system == "Linux" else None
        self.wpctl = shutil.which("wpctl") if self.system == "Linux" else None
        self.warned = set()
        self.gui.FAILSAFE = True
        self.gui.PAUSE = 0  # default 100 ms pause makes every camera frame lag
        self.size = tuple(self.gui.size())

    def warn(self, message):
        if message not in self.warned:
            print(message, file=sys.stderr)
            self.warned.add(message)

    def command(self, args):
        try:
            subprocess.run(args, check=True, timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            self.warn(f"{Path(args[0]).name} could not perform this gesture on your desktop.")

    def send(self, action):
        gui = self.gui
        kind, *args = action
        app_key = "command" if self.system == "Darwin" else "alt"
        if kind == "move":
            gui.moveTo(*args)
        elif kind == "click":
            gui.click()
        elif kind == "scroll":
            gui.scroll(*args)
        elif kind == "switch":
            gui.hotkey(app_key, *(() if args[0] else ("shift",)), "tab")
        elif kind == "close":
            gui.hotkey("command", "w") if self.system == "Darwin" else gui.hotkey("alt", "f4")
        elif kind == "minimize":
            if self.xdotool:
                self.command([self.xdotool, "getactivewindow", "windowminimize"])
            elif self.system == "Darwin":
                gui.hotkey("command", "m")
            elif self.system == "Windows":
                gui.hotkey("win", "down")
            else:
                self.warn("Install xdotool to enable the minimize gesture on X11.")
        elif kind == "volume":
            if self.wpctl:
                self.command([self.wpctl, "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+" if args[0] else "5%-"])
            else:
                gui.press("volumeup" if args[0] else "volumedown")


def run(args, cv2, mp, desktop):
    cap = cv2.VideoCapture(str(args.video) if args.video else args.camera)
    tracked = frames = missed = 0
    try:
        source = f"video {args.video}" if args.video else f"camera {args.camera}"
        if not cap.isOpened():
            raise RuntimeError(f"Could not open {source}. Check camera access, close other camera apps, or try --camera 1.")
        vision = mp.tasks.vision
        config = vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path(args.model))),
            running_mode=vision.RunningMode.VIDEO, num_hands=1,
        )
        gestures = Gestures(*(desktop.size if desktop else (1280, 720)), allow_close=args.allow_close)
        last_ts = -1
        print("Hand Mouse started." + (" Preview only: no desktop input." if desktop is None else ""), flush=True)
        with vision.HandLandmarker.create_from_options(config) as detector:
            while True:
                ok, frame = cap.read()
                if not ok:
                    if args.video:
                        if not frames:
                            raise RuntimeError(f"No decodable frames in {source}.")
                        break
                    missed += 1
                    gestures.reset()
                    if missed >= 15:
                        raise RuntimeError(f"No frames from {source}. Check the camera or try another index.")
                    if not args.headless and cv2.waitKey(10) & 255 == ord("q"):
                        break
                    sleep(.05)
                    continue
                missed = 0
                frames += 1
                frame = cv2.flip(frame, 1)
                height, width = frame.shape[:2]
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                now = monotonic()
                clock_ms = cap.get(cv2.CAP_PROP_POS_MSEC) if args.video else now * 1000
                ts = max(last_ts + 1, int(clock_ms))
                last_ts = ts
                hands = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts).hand_landmarks
                points = hands[0] if hands else None
                tracked += bool(points)
                actions = gestures.step(points, width / height, ts / 1000)
                if desktop:
                    try:
                        for action in actions:
                            desktop.send(action)
                    except desktop.gui.FailSafeException:
                        print("Stopped by PyAutoGUI failsafe.")
                        break
                if not args.headless:
                    cv2.rectangle(frame, (int(.15 * width), int(.15 * height)),
                                  (int(.85 * width), int(.85 * height)), (255, 0, 255), 2)
                    if points:
                        for p in points:
                            cv2.circle(frame, (int(p.x * width), int(p.y * height)), 3, (0, 255, 0), -1)
                    label = ("PREVIEW | " if not desktop else "") + (gestures.mode or "Show one hand")
                    cv2.putText(frame, label, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, .65, (0, 255, 0), 2)
                    cv2.imshow(WINDOW, frame)
                    if cv2.waitKey(1) & 255 == ord("q") or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                        break
    finally:
        cap.release()
        if not args.headless:
            cv2.destroyAllWindows()
    print(f"Tracked a hand in {tracked}/{frames} frames.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0, help="webcam index (default: 0)")
    parser.add_argument("--preview", action="store_true", help="show tracking without moving the real mouse")
    parser.add_argument("--video", type=Path, help="test on a saved clip without sending desktop input")
    parser.add_argument("--headless", action="store_true", help="skip the GUI in preview or video mode")
    parser.add_argument("--model", type=Path, help="use an existing MediaPipe Hand Landmarker task file")
    parser.add_argument("--allow-close", action="store_true", help="enable the optional held-fist close shortcut")
    args = parser.parse_args(argv)
    preview = args.preview or args.video is not None
    if args.headless and not preview:
        parser.error("--headless requires --preview or --video")
    if args.camera < 0:
        parser.error("--camera must be non-negative")
    if platform.system() == "Linux":
        if is_wayland() and not preview:
            parser.error("Native Wayland input is not supported. Log into an X11 session for mouse control, or add --preview to test tracking.")
        if not args.headless and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            parser.error("No graphical display. Open a desktop session, or use --preview --headless.")
    try:
        import cv2
        import mediapipe as mp

        return run(args, cv2, mp, None if preview else Desktop())
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        print(f"Hand Mouse: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
