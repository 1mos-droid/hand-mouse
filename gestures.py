"""Frame-to-action logic, independent of camera, ML and desktop I/O."""
from collections import deque
from math import hypot


def pose(points):
    up = tuple(points[tip].y < points[tip - 2].y for tip in (8, 12, 16, 20))
    if all(up):
        return "palm"
    if up == (True, True, False, False):
        return "scroll"
    if not any(up):
        return "volume" if points[4].y < points[3].y < points[2].y else "fist"
    return "pointer"


def cursor_target(x, y, width, height, margin=.15):
    def axis(value, size):
        # Keep PyAutoGUI's emergency-stop corners reachable only by hand
        # using a physical mouse, not via the camera mapping.
        fraction = max(0.0, min(1.0, (value - margin) / (1 - 2 * margin)))
        return round(1 + fraction * (size - 3))

    return axis(x, width), axis(y, height)


class Gestures:
    def __init__(self, width, height, *, allow_close=False):
        self.width, self.height = width, height
        self.allow_close = allow_close
        self.mode = None
        self.anchor_time = 0
        self.history = deque(maxlen=10)
        self.cursor = None
        self.pinched = True  # open before clicking, including after tracking loss
        self.closed = False
        self.close_ready = False
        self.last_shortcut = float("-inf")

    def reset(self):
        self.mode = None
        self.history.clear()
        self.cursor = None
        self.pinched = True
        self.closed = False
        self.close_ready = False

    def step(self, points, aspect, now):
        if points is None:
            self.reset()
            return []
        mode = pose(points)
        if mode != self.mode:
            self.mode = mode
            self.history.clear()
            self.cursor = None
            self.anchor_time = now
            self.pinched = True
            self.closed = False

        if mode == "fist":
            if self.allow_close and self.close_ready and not self.closed and now - self.anchor_time >= .85:
                self.closed = True
                self.close_ready = False
                return [("close",)]
            return []
        self.close_ready = True

        if mode == "pointer":
            tip, thumb = points[8], points[4]
            target = cursor_target(tip.x, tip.y, self.width, self.height)
            if self.cursor is None:
                self.cursor = target
            else:
                self.cursor = tuple(old + (new - old) * .32 for old, new in zip(self.cursor, target))
            actions = [("move", *map(round, self.cursor))]
            dist = lambda a, b: hypot((a.x - b.x) * aspect, a.y - b.y)
            size = dist(points[0], points[9])
            if size <= .01:
                return actions
            ratio = dist(tip, thumb) / size
            if ratio > .38:
                self.pinched = False
            elif ratio < .24 and not self.pinched:
                actions.append(("click",))
                self.pinched = True
            return actions

        point = points[0 if mode == "palm" else 8 if mode == "scroll" else 4]
        self.history.append((point.x, point.y))
        if len(self.history) < 5:
            return []
        dx, dy = point.x - self.history[0][0], point.y - self.history[0][1]
        action = None
        if mode == "scroll" and abs(dy) >= .045:
            action = ("scroll", 3 if dy < 0 else -3)
        elif now - self.last_shortcut >= .8:
            if mode == "palm" and dy >= .11 and dy > abs(dx):
                action = ("minimize",)
            elif mode == "palm" and abs(dx) >= .12 and abs(dx) > abs(dy):
                action = ("switch", dx > 0)
            elif mode == "volume" and abs(dx) >= .12:
                action = ("volume", dx > 0)
            if action:
                self.last_shortcut = now
        if action:
            self.history.clear()
            return [action]
        return []
