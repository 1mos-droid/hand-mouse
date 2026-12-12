import contextlib
import io
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gestures import Gestures, cursor_target, pose
from run_mouse import main, run


def hand(fingers=(), thumb_up=False):
    p = [SimpleNamespace(x=.5, y=.65) for _ in range(21)]
    p[0].y = .9
    p[9].y = .65
    for tip in (8, 12, 16, 20):
        p[tip - 2].y = .6
        p[tip].y = .4 if tip in fingers else .72
    for idx, y in zip((4, 3, 2), (.35, .45, .55) if thumb_up else (.65, .62, .55)):
        p[idx].y = y
    return p


class GestureTests(unittest.TestCase):
    def test_camera_border_keeps_pointer_off_failsafe_corners(self):
        self.assertEqual(cursor_target(0, 0, 1366, 768), (1, 1))
        self.assertEqual(cursor_target(1, 1, 1366, 768), (1364, 766))
        self.assertEqual(cursor_target(.5, .5, 1366, 768), (682, 384))

    def test_thumbs_up_is_not_a_fist(self):
        self.assertEqual(pose(hand(thumb_up=True)), "volume")
        self.assertEqual(pose(hand()), "fist")

    def test_held_pinch_clicks_only_once_and_rearms_after_release(self):
        g = Gestures(1366, 768)
        p = hand((8,))
        self.assertNotIn(("click",), g.step(p, 1.33, 0))
        p[4].y = .42
        self.assertIn(("click",), g.step(p, 1.33, 1))
        self.assertNotIn(("click",), g.step(p, 1.33, 2))
        g.step(None, 1.33, 3)
        self.assertNotIn(("click",), g.step(p, 1.33, 4))
        p[4].y = .65
        g.step(p, 1.33, 5)
        p[4].y = .43
        self.assertIn(("click",), g.step(p, 1.33, 6))

    def test_open_palm_swipes_horizontal_and_vertical(self):
        for delta, expected in (((.04, 0), ("switch", True)),
                                ((-.04, 0), ("switch", False)),
                                ((0, .04), ("minimize",))):
            with self.subTest(delta=delta):
                g = Gestures(1366, 768)
                p = hand((8, 12, 16, 20))
                for i in range(4):
                    p[0].x += delta[0]
                    p[0].y += delta[1]
                    self.assertEqual(g.step(p, 1.33, i / 30), [])
                p[0].x += delta[0]
                p[0].y += delta[1]
                self.assertEqual(g.step(p, 1.33, 4 / 30), [expected])

    def test_fist_close_is_opt_in_and_once_per_hold(self):
        for allow in (False, True):
            g = Gestures(1366, 768, allow_close=allow)
            self.assertEqual(g.step(hand(), 1.33, 0), [])
            self.assertEqual(g.step(hand(), 1.33, 2), [])
            g.step(hand((8,)), 1.33, 3)
            self.assertEqual(g.step(hand(), 1.33, 4), [])
            self.assertEqual(g.step(hand(), 1.33, 5), [("close",)] if allow else [])
            self.assertEqual(g.step(hand(), 1.33, 6), [])


class StartupTests(unittest.TestCase):
    def test_missing_camera_releases_capture(self):
        released = []
        cap = SimpleNamespace(isOpened=lambda: False, release=lambda: released.append(True))
        cv2 = SimpleNamespace(VideoCapture=lambda _: cap)
        args = SimpleNamespace(video=None, camera=2, headless=True)
        with self.assertRaisesRegex(RuntimeError, "Could not open camera 2"):
            run(args, cv2, None, None)
        self.assertEqual(released, [True])

    def test_wayland_explains_preview_without_importing_desktop_backend(self):
        with patch("run_mouse.platform.system", return_value="Linux"), patch.dict(
            os.environ, {"XDG_SESSION_TYPE": "wayland"}
        ), contextlib.redirect_stderr(io.StringIO()) as out, self.assertRaises(SystemExit) as err:
            main([])
        self.assertEqual(err.exception.code, 2)
        self.assertIn("X11 session", out.getvalue())
