from dataclasses import dataclass
from math import dist, hypot


CAPTURE_TIMEOUT = 0.38
PINCH_CLOSE = 0.30
PINCH_OPEN = 0.42
DRAG_DELAY = 0.34

Point = tuple[float, float]


@dataclass(frozen=True)
class Hand:
    palm: Point
    aspect: float
    index_pinch: float
    middle_pinch: float
    index_extended: bool
    middle_extended: bool
    ring_extended: bool
    pinky_extended: bool
    finger_spread: float = 0.0
    ring_pinch: float = 1.0

    @classmethod
    def from_landmarks(cls, landmarks, aspect):
        points = [(x * aspect, y, z * aspect) for x, y, z in landmarks]
        palm_size = max(dist(points[5], points[17]), 0.015)

        def extended(base):
            knuckle, joint, tip = points[base], points[base + 1], points[base + 3]
            return dist(knuckle, tip) > 1.54 * dist(knuckle, joint)

        return cls(
            palm=tuple(sum(landmarks[i][axis] for i in (0, 5, 9, 13, 17)) / 5 for axis in (0, 1)),
            aspect=aspect,
            index_pinch=dist(points[4], points[8]) / palm_size,
            middle_pinch=dist(points[4], points[12]) / palm_size,
            index_extended=extended(5),
            middle_extended=extended(9),
            ring_extended=extended(13),
            pinky_extended=extended(17),
            finger_spread=dist(points[8], points[12]) / palm_size,
            ring_pinch=dist(points[4], points[16]) / palm_size,
        )


@dataclass(frozen=True)
class Gesture:
    label: str
    motion: Point | None = None
    button: str | None = None
    wheel: int = 0
    show_keyboard: bool = False


class GestureTracker:
    def __init__(self):
        self.reset()

    def reset(self, label="Show your hand"):
        release = "left_up" if getattr(self, "dragging", False) else None
        self.last_seen = None
        self.anchor = None
        self.last_aimed = None
        self.index_opened = None
        self.middle_opened = None
        self.pinch = None
        self.pinch_at = 0.0
        self.dragging = False
        self.keyboard_since = None
        self.keyboard_shown = False
        self.reset_scroll()
        return Gesture(label, button=release)

    def reset_scroll(self):
        self.scroll_origin = self.scroll_y = None
        self.scroll_direction = 0
        self.next_scroll = 0.0

    def update(self, hand, now, speed=1.0):
        if hand is None:
            self.anchor = None
            self.keyboard_since = None
            self.reset_scroll()
            if self.last_seen is not None and now - self.last_seen <= 0.14:
                if not self.dragging:
                    self.pinch = None
                    self.last_aimed = self.index_opened = self.middle_opened = None
                return Gesture("Hold your hand in view")
            return self.reset()

        elapsed = now - self.last_seen if self.last_seen is not None else 1 / 30
        if elapsed > CAPTURE_TIMEOUT:
            return self.reset("Show your hand")
        self.last_seen = now

        if self.pinch:
            return self.update_pinch(hand, now, elapsed, speed)

        keyboard_pose = (hand.ring_pinch < 0.30 and min(hand.index_pinch, hand.middle_pinch) > PINCH_OPEN
                         and (hand.index_extended or hand.pinky_extended))
        if keyboard_pose:
            self.anchor = None
            self.reset_scroll()
            if self.keyboard_since is None:
                self.keyboard_since = now
            if not self.keyboard_shown and now - self.keyboard_since >= 0.85:
                self.keyboard_shown = True
                return Gesture("Keyboard shown", show_keyboard=True)
            return Gesture("Release ring-finger pinch" if self.keyboard_shown else "Hold to show keyboard")
        self.keyboard_since = None
        if hand.ring_pinch >= PINCH_OPEN:
            self.keyboard_shown = False

        moving = hand.index_extended or sum((hand.middle_extended, hand.ring_extended, hand.pinky_extended)) >= 2
        curled = not (hand.ring_extended or hand.pinky_extended)
        relaxed_v = not (hand.ring_extended and hand.pinky_extended) and hand.finger_spread >= 0.48
        v_sign = hand.index_extended and hand.middle_extended and (curled or relaxed_v)
        if v_sign and min(hand.index_pinch, hand.middle_pinch) > PINCH_CLOSE:
            self.anchor = None
            self.last_aimed = self.index_opened = self.middle_opened = None
            return self.scroll(hand.palm[1], now)

        self.reset_scroll()
        recently_aimed = self.last_aimed is not None and now - self.last_aimed <= 0.26
        if recently_aimed and any((hand.index_extended, hand.middle_extended, hand.ring_extended, hand.pinky_extended)):
            if self.is_pinch(hand.index_pinch, hand.middle_pinch, self.index_opened, now):
                self.pinch = "left"
            elif self.is_pinch(hand.middle_pinch, hand.index_pinch, self.middle_opened, now):
                self.pinch = "right"
            if self.pinch:
                self.pinch_at = now
                self.anchor = None
                return Gesture("Pinching")

        if not moving:
            self.anchor = None
            self.last_aimed = self.index_opened = self.middle_opened = None
            return Gesture("Hand relaxed · pointer stays put")

        self.last_aimed = now
        if hand.index_pinch >= PINCH_OPEN:
            self.index_opened = now
        if hand.middle_pinch >= PINCH_OPEN:
            self.middle_opened = now
        return Gesture("Hand ready", self.motion(hand, elapsed, speed))

    @staticmethod
    def is_pinch(ratio, other_ratio, opened_at, now):
        return opened_at is not None and now - opened_at <= 0.30 and ratio <= PINCH_CLOSE and other_ratio > ratio + 0.11

    def update_pinch(self, hand, now, elapsed, speed):
        ratio = hand.index_pinch if self.pinch == "left" else hand.middle_pinch
        held = now - self.pinch_at
        if ratio >= PINCH_OPEN:
            action = None
            if self.dragging:
                action = "left_up"
            elif 0.055 <= held <= (0.48 if self.pinch == "left" else 0.65):
                action = f"{self.pinch}_click"
            self.pinch = None
            self.dragging = False
            self.anchor = None
            self.last_aimed = self.index_opened = self.middle_opened = None
            label = {"left_up": "Dropped", "left_click": "Click", "right_click": "Right-click"}
            return Gesture(label.get(action, "Hand ready"), button=action)

        if self.pinch == "right" or held < DRAG_DELAY:
            return Gesture("Pinching")
        if not self.dragging:
            self.dragging = True
            self.anchor = hand.palm
            return Gesture("Dragging", button="left_down")
        return Gesture("Dragging", self.motion(hand, elapsed, speed))

    def motion(self, hand, elapsed, speed):
        if self.anchor is None:
            self.anchor = hand.palm
            return None
        dx, dy = hand.palm[0] - self.anchor[0], hand.palm[1] - self.anchor[1]
        distance = hypot(dx * hand.aspect, dy)
        if distance > 0.22:
            self.anchor = hand.palm
            return None
        if distance < 0.005:
            return None
        # Keep small adjustments precise and let a short, quick swipe travel farther.
        response = min(0.87, 0.54 + distance * 3.4)
        self.anchor = self.anchor[0] + dx * response, self.anchor[1] + dy * response
        velocity = distance / max(elapsed, 0.028)
        acceleration = max(0.0, min(1.0, (velocity - 0.12) / 1.12))
        scale = (1_200 + 4_200 * acceleration) * response * speed
        return dx * hand.aspect * scale, dy * scale

    def scroll(self, y, now):
        if self.scroll_origin is None:
            self.scroll_origin = self.scroll_y = y
            self.next_scroll = now + 0.10
        self.scroll_y += (y - self.scroll_y) * 0.55
        shift = self.scroll_y - self.scroll_origin
        direction = -1 if shift > 0 else 1
        threshold = 0.012 if direction == self.scroll_direction else 0.022
        if abs(shift) < threshold:
            self.scroll_direction = 0
            return Gesture("Scroll ready · move your hand slightly up or down")
        self.scroll_direction = direction
        label = "Scrolling up · relax your hand to stop" if direction > 0 else "Scrolling down · relax your hand to stop"
        if now < self.next_scroll:
            return Gesture(label)
        self.next_scroll = now + max(0.075, 0.19 - abs(shift) * 1.2)
        return Gesture(label, wheel=direction)
